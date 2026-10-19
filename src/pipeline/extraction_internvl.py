"""Direct-image extraction with InternVL3-2B, run locally through transformers.

Same contract as the other photo readers: takes the conditioned page image,
returns the extracted fields as a dict (or a dict with an "error" key).
The page is split into 448px tiles plus a thumbnail, as the model expects.
"""

from __future__ import annotations

import json

import numpy as np
import torch
import torchvision.transforms as T
from PIL import Image
from torchvision.transforms.functional import InterpolationMode
from transformers import AutoConfig, AutoModel, AutoTokenizer
from transformers.dynamic_module_utils import get_class_from_dynamic_module

from pipeline.extraction_medgemma import PLAIN_TRANSCRIPTION_PROMPT, parse_json_text, photo_output_prompt
from pipeline.output_templates import template_schema
from pipeline.torch_lock import TORCH_LOCK

MODEL_ID = "OpenGVLab/InternVL3-2B"
DEVICE = "mps" if torch.backends.mps.is_available() else "cpu"
IMAGE_SIZE = 448
MAX_TILES = 6
IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)

_tokenizer = None
_model = None


def _load():
    global _tokenizer, _model
    if _model is None:
        default_dtype = torch.get_default_dtype()
        _tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, trust_remote_code=True, use_fast=False)
        model_cls = get_class_from_dynamic_module(
            AutoConfig.from_pretrained(MODEL_ID, trust_remote_code=True).auto_map["AutoModel"], MODEL_ID
        )
        # The model's remote code predates a transformers attribute that loading now reads.
        model_cls.all_tied_weights_keys = {}
        _model = (
            AutoModel.from_pretrained(
                MODEL_ID,
                dtype=torch.bfloat16,
                low_cpu_mem_usage=True,
                use_flash_attn=False,
                trust_remote_code=True,
            )
            .eval()
            .to(DEVICE)
        )
        torch.set_default_dtype(default_dtype)
    return _tokenizer, _model


def _closest_aspect_ratio(aspect, target_ratios, width, height):
    best_diff, best = float("inf"), (1, 1)
    area = width * height
    for ratio in target_ratios:
        diff = abs(aspect - ratio[0] / ratio[1])
        if diff < best_diff:
            best_diff, best = diff, ratio
        elif diff == best_diff and area > 0.5 * IMAGE_SIZE * IMAGE_SIZE * ratio[0] * ratio[1]:
            best = ratio
    return best


def _tiles(image: Image.Image) -> list[Image.Image]:
    w, h = image.size
    ratios = sorted(
        {(i, j) for n in range(1, MAX_TILES + 1) for i in range(1, n + 1) for j in range(1, n + 1) if i * j <= MAX_TILES},
        key=lambda r: r[0] * r[1],
    )
    cols, rows = _closest_aspect_ratio(w / h, ratios, w, h)
    resized = image.resize((IMAGE_SIZE * cols, IMAGE_SIZE * rows))
    out = []
    for i in range(cols * rows):
        x, y = (i % cols) * IMAGE_SIZE, (i // cols) * IMAGE_SIZE
        out.append(resized.crop((x, y, x + IMAGE_SIZE, y + IMAGE_SIZE)))
    if len(out) != 1:
        out.append(image.resize((IMAGE_SIZE, IMAGE_SIZE)))
    return out


def _pixel_values(image: np.ndarray) -> torch.Tensor:
    transform = T.Compose([
        T.Resize((IMAGE_SIZE, IMAGE_SIZE), interpolation=InterpolationMode.BICUBIC),
        T.ToTensor(),
        T.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
    ])
    pil = Image.fromarray(image).convert("RGB")
    return torch.stack([transform(t) for t in _tiles(pil)])


def _chat(image: np.ndarray, instruction: str) -> str:
    with TORCH_LOCK, torch.no_grad():
        tokenizer, model = _load()
        pixel_values = _pixel_values(image).to(DEVICE, dtype=torch.bfloat16)
        return model.chat(
            tokenizer,
            pixel_values,
            "<image>\n" + instruction,
            dict(max_new_tokens=2048, do_sample=False),
            num_patches_list=[pixel_values.shape[0]],
        )


def _conform_to_template(value, example):
    """Without grammar-constrained decoding the model may drop keys, add extras
    or return numbers where the template asks for text. Conform the output to the
    template: missing facts become null or [], extra keys go, numbers become text."""
    if isinstance(example, dict):
        value = value if isinstance(value, dict) else {}
        return {k: _conform_to_template(value.get(k), ex) for k, ex in example.items()}
    if isinstance(example, list):
        if not isinstance(value, list):
            return []
        return [_conform_to_template(v, example[0]) for v in value if v is not None]
    if value is None or isinstance(value, bool):
        return value
    if (example is None or isinstance(example, str)) and isinstance(value, (int, float)):
        return str(value)
    return value


def extract_fields_from_image_internvl(image: np.ndarray, *, template: dict | None = None) -> dict:
    raw = _chat(image, photo_output_prompt(template))
    if template is None:
        return parse_json_text(raw)
    try:
        fields = json.loads(raw)
    except json.JSONDecodeError:
        return parse_json_text(raw)
    conformed = _conform_to_template(fields, template)
    return parse_json_text(json.dumps(conformed, ensure_ascii=False), template_schema(template))


def transcribe_image_internvl(image: np.ndarray) -> dict:
    return {"text": _chat(image, PLAIN_TRANSCRIPTION_PROMPT), "structured": False}

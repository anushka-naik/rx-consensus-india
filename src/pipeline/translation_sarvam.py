"""Translation with Sarvam-Translate (Gemma-3-4B fine-tune for Indian
languages), run locally through transformers.

Unlike the MedGemma translator, this model is a dedicated translator, so
it is called once per non-Latin string rather than on the whole JSON
object: it is trained on prose, not on structured output. Strings already
in Latin script are left alone, as are keys and structure.
"""

from __future__ import annotations

import copy
import re

import torch

from pipeline.clinical_glossary import normalize_clinical_terms
from pipeline.torch_lock import TORCH_LOCK
from pipeline.translation_medgemma import _is_non_latin_letter

MODEL_ID = "sarvamai/sarvam-translate"
DEVICE = "mps" if torch.backends.mps.is_available() else "cpu"

_tokenizer = None
_model = None


def _load():
    global _tokenizer, _model
    if _model is None:
        try:
            from transformers import AutoModelForCausalLM, AutoTokenizer
        except ImportError as exc:
            raise RuntimeError("Sarvam translation requires the optional transformers package in the backend environment.") from exc
        default_dtype = torch.get_default_dtype()
        _tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
        _model = AutoModelForCausalLM.from_pretrained(MODEL_ID, dtype=torch.bfloat16).to(DEVICE)
        _model.eval()
        torch.set_default_dtype(default_dtype)
    return _tokenizer, _model


def _has_non_latin(text: str) -> bool:
    return any(_is_non_latin_letter(ch) for ch in text)


# "हाइपोथायरॉइडिज़्म (Hypothyroidism)": the page already gives the English.
_GLOSS = re.compile(r"^[^()]*\(\s*([A-Za-z][A-Za-z0-9 .,'+/-]*?)\s*\)\s*$")
# A translator that starts explaining ("Osteoarthritis is a condition that
# causes...") has stopped translating; keep only what came before.
_EXPLANATION = re.compile(r"\s+(?:is|are|refers to|means)\s+(?:a|an|the|when|used)\b.*$", re.IGNORECASE | re.DOTALL)


def english_gloss(text: str) -> str | None:
    """The English given in brackets after a non-Latin term, if any."""
    m = _GLOSS.match(text)
    if m and _has_non_latin(text[: m.start(1)]):
        return m.group(1).strip()
    return None


def _trim(source: str, output: str) -> str:
    """Drops an explanation the model appended to a short field value."""
    if len(source.split()) > 6:
        return output  # long free text: leave it alone
    first = re.split(r"(?<=[.!?])\s", output, maxsplit=1)[0].rstrip(".")
    return _EXPLANATION.sub("", first).strip() or output


def translate_text(text: str, max_new_tokens: int | None = None) -> str:
    # Field values are short; a budget proportional to the input stops the
    # model from running on into definitions.
    if max_new_tokens is None:
        max_new_tokens = min(128, 8 + 3 * len(text.split()))
    messages = [
        {"role": "system", "content": "Translate the text below to English."},
        {"role": "user", "content": text},
    ]
    with TORCH_LOCK, torch.no_grad():
        tokenizer, model = _load()
        prompt = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = tokenizer([prompt], return_tensors="pt").to(model.device)
        out = model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False)
    return _trim(text, tokenizer.decode(out[0][inputs.input_ids.shape[1]:], skip_special_tokens=True).strip())


def _translate_structure(value, counter: list[int]):
    if isinstance(value, str):
        value = normalize_clinical_terms(value)
        if _has_non_latin(value):
            counter[0] += 1
            return normalize_clinical_terms(english_gloss(value) or translate_text(value))
        return value
    if isinstance(value, dict):
        return {k: _translate_structure(v, counter) for k, v in value.items()}
    if isinstance(value, list):
        return [_translate_structure(v, counter) for v in value]
    return value


def translate_fields_sarvam(fields: dict) -> dict:
    """Returns {"fields": <English fields>, "translated": bool}, plus
    "translation_error" (with the original fields) if the model failed."""
    counter = [0]
    try:
        translated = _translate_structure(copy.deepcopy(fields), counter)
    except Exception as e:
        return {"fields": fields, "translated": False, "translation_error": f"Sarvam-Translate failed: {e}"}
    return {"fields": translated, "translated": counter[0] > 0}

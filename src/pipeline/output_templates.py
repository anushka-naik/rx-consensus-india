"""JSON example templates shared by the API, extractor and demo editor."""
from __future__ import annotations

import hashlib
import json

from jsonschema import Draft202012Validator

DEFAULT_TEMPLATE = {
    "patient": {"name": None, "age": None},
    "conditions": [None],
    "medications": [{"name": None, "dose": None, "frequency": None}],
    "vitals": {"bp": None, "pulse": None, "other": [None]},
    "allergies": [None],
}
PRESETS = [
    {"id": "clinical", "label": "Full clinical record", "template": DEFAULT_TEMPLATE},
    {"id": "medications", "label": "Medications only", "template": {
        "medications": [{"name": None, "dose": None, "frequency": None, "duration": None}],
    }},
    {"id": "vitals", "label": "Patient & vitals", "template": {
        "patient": {"name": None, "age": None},
        "vitals": {"bp": None, "pulse": None, "temperature": None, "spo2": None},
    }},
]


def template_schema(template: dict) -> dict:
    """Infer a strict nullable schema from one example output object.

    null denotes optional source text; numbers/bools preserve their type.
    Arrays contain exactly one example describing each eventual list item.
    """
    if not isinstance(template, dict) or not template:
        raise ValueError("Template must be a non-empty JSON object.")
    if "error" in template:
        raise ValueError("The top-level key 'error' is reserved for pipeline errors.")
    if len(json.dumps(template, ensure_ascii=False)) > 20000:
        raise ValueError("Template must be smaller than 20,000 characters.")

    def build(value, depth=0):
        if depth > 10:
            raise ValueError("Template nesting must not exceed 10 levels.")
        if isinstance(value, dict):
            return {"type": "object", "properties": {k: build(v, depth + 1) for k, v in value.items()},
                    "required": list(value), "additionalProperties": False}
        if isinstance(value, list):
            if len(value) != 1:
                raise ValueError("Each template list must contain exactly one example item, e.g. [null].")
            return {"type": "array", "items": build(value[0], depth + 1)}
        if isinstance(value, bool):
            return {"type": ["boolean", "null"]}
        if isinstance(value, (int, float)):
            return {"type": ["number", "null"]}
        return {"type": ["string", "null"]}

    return build(template)


def validation_error(fields, schema: dict) -> str | None:
    error = next(Draft202012Validator(schema).iter_errors(fields), None)
    if error is None:
        return None
    path = ".".join(str(p) for p in error.absolute_path) or "root"
    return f"{path}: {error.message}"


def output_cache_key(structured: bool, template: dict | None) -> str:
    config = {"version": 3, "structured": structured, "template": template if structured else None}
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:16]


def conform_to_template(value, example):
    """Without grammar-constrained decoding the model may drop keys, add extras
    or return numbers where the template asks for text. Conform the output to the
    template: missing facts become null or [], extra keys go, numbers become text."""
    if isinstance(example, dict):
        value = value if isinstance(value, dict) else {}
        return {k: conform_to_template(value.get(k), ex) for k, ex in example.items()}
    if isinstance(example, list):
        if not isinstance(value, list):
            return []
        return [conform_to_template(v, example[0]) for v in value if v is not None]
    if value is None or isinstance(value, bool):
        return value
    if (example is None or isinstance(example, str)) and isinstance(value, (int, float)):
        return str(value)
    return value

"""Serialized local inference, streaming progress, and bounded loop recovery."""
from __future__ import annotations

import json
import re
import threading
import time
from contextlib import contextmanager
from typing import Callable

import requests

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "medgemma:latest"
DEFAULT_TIMEOUT = 600.0
MAX_OUTPUT_TOKENS = 2048
_QUEUE_TIMEOUT = 600.0
_MODEL_SLOT = threading.Lock()
_PROGRESS = threading.local()


class ModelReadingError(requests.RequestException):
    """A model abstention; partial output must never be treated as a reading."""
    error_code = "model_unavailable"

    def __init__(self, message: str, partial_output: str = ""):
        super().__init__(message)
        self.partial_output = partial_output
        self.inference: list[dict] = []


class RepetitionError(ModelReadingError):
    """The decoder or client detected a repetition loop."""
    error_code = "model_repetition"


class IncompleteReadingError(ModelReadingError):
    """Incomplete output is diagnostic only, even if a prefix looks useful."""
    error_code = "model_incomplete"


@contextmanager
def progress_updates(callback: Callable[[str], None]):
    previous = getattr(_PROGRESS, "callback", None)
    _PROGRESS.callback = callback
    try:
        yield
    finally:
        _PROGRESS.callback = previous


@contextmanager
def inference_trace():
    """Collect sampling/outcome metadata outside the requested field schema."""
    previous = getattr(_PROGRESS, "trace", None)
    trace: list[dict] = []
    _PROGRESS.trace = trace
    try:
        yield trace
    finally:
        _PROGRESS.trace = previous


def _notify(message: str) -> None:
    callback = getattr(_PROGRESS, "callback", None)
    if callback:
        callback(message)


def _raise_model_error(message: str, partial: str = "") -> None:
    if "token repeat limit" in message.lower():
        raise RepetitionError(message, partial)
    raise requests.RequestException(f"Ollama: {message}")


def repetitive_tail(text: str) -> bool:
    """Conservative plain-text guard for short word/phrase loops.

    Applied only to unstructured transcription: repetitive JSON object shapes
    and null-valued fields are legitimate and must not trigger this heuristic.
    """
    words = [word for token in text[-6000:].split()
             if (word := token.strip('.,;:!?…।॥，、"\'()[]{}'))]
    tail = words[-96:]
    for width in range(1, 7):
        unit = tail[-width:]
        copies = 1
        offset = len(tail) - width
        while offset >= width and tail[offset-width:offset] == unit:
            copies += 1
            offset -= width
        if copies >= 12 and copies * width >= 32:
            return True
    # Also catch scripts or corrupted decoding that produce no spaces.
    compact = re.sub(r"\s+", "", text[-512:])
    for width in range(1, 9):
        unit = compact[-width:]
        if unit and len(compact) >= max(64, width * 16) and compact.endswith(unit * max(16, 64 // width)):
            return True
    return False


def _stream(request: dict, started: float, timeout: float) -> dict:
    remaining = timeout - (time.monotonic() - started)
    if remaining <= 0:
        raise requests.Timeout("MedGemma's inference time allowance was exhausted.")
    response = None
    try:
        response = requests.post(OLLAMA_URL, json=request, stream=True, timeout=(5.0, min(remaining, 300.0)))
        if getattr(response, "status_code", 200) >= 400:
            try:
                message = response.json().get("error", "")
            except (ValueError, AttributeError):
                message = ""
            if message:
                _raise_model_error(message)
        response.raise_for_status()
        parts: list[str] = []
        received = 0
        last_progress = 0.0
        final = None
        for line in response.iter_lines():
            now = time.monotonic()
            if now - started > timeout:
                raise requests.Timeout("MedGemma's inference time allowance was exhausted.")
            if not line:
                continue
            item = json.loads(line)
            if item.get("error"):
                _raise_model_error(item["error"], "".join(parts))
            text = item.get("message", {}).get("content", "")
            parts.append(text)
            received += len(text)
            if not request.get("format") and repetitive_tail("".join(parts)):
                raise RepetitionError(
                    "The transcription entered a repeated word/phrase loop; generation was stopped early.",
                    "".join(parts),
                )
            if now - last_progress >= 0.75:
                _notify(f"MedGemma is generating · {received:,} characters received")
                last_progress = now
            if item.get("done"):
                final = item
                break
        if final is None:
            raise IncompleteReadingError("MedGemma's response ended before completion. This reading is unavailable.", "".join(parts))
        if final.get("done_reason") == "length":
            raise IncompleteReadingError(
                "MedGemma reached its output limit before finishing. This reading is unavailable. "
                "Try a smaller crop or a shorter output template.", "".join(parts),
            )
        return {**final, "message": {"role": "assistant", "content": "".join(parts)}}
    except requests.ConnectionError as exc:
        if response is not None:
            raise requests.ConnectionError(
                "The connection to Ollama stopped while waiting for a response. "
                "The model may be busy or stalled; try a smaller crop or retry after other runs finish."
            ) from exc
        raise requests.ConnectionError("Could not connect to local Ollama at localhost:11434. Start Ollama, then retry.") from exc
    finally:
        if response is not None:
            response.close()


def chat(payload: dict, timeout: float = DEFAULT_TIMEOUT) -> dict:
    """One ordinary attempt, then at most one repetition-specific recovery.

    Both attempts share a generation time budget. Transport errors and output
    truncation are not retried. The repetition guard remains enabled, and
    aborted partial output is excluded from every accepted result.
    """
    if timeout <= 0:
        raise ValueError("Inference timeout must be positive.")
    _notify("Waiting for the local MedGemma slot…")
    if not _MODEL_SLOT.acquire(timeout=_QUEUE_TIMEOUT):
        raise requests.Timeout("MedGemma stayed busy for 10 minutes. Wait for other runs to finish, then retry.")
    attempts: list[dict] = []
    try:
        started = time.monotonic()
        image = any(message.get("images") for message in payload.get("messages", []))
        for attempt in range(2):
            options = {**payload.get("options", {}), "num_predict": MAX_OUTPUT_TOKENS, "temperature": 0}
            if attempt:
                options.update(temperature=0.2, repeat_penalty=1.15, repeat_last_n=128, seed=42)
                _notify("Repetition detected; retrying once with different sampling and repetition controls…")
            else:
                _notify("MedGemma is reading the page image…" if image else "MedGemma is processing text…")
            record = {"model": payload.get("model", MODEL), "attempt": attempt + 1,
                      "sampling": dict(options), "outcome": "running"}
            attempts.append(record)
            trace = getattr(_PROGRESS, "trace", None)
            if trace is not None:
                trace.append(record)
            request = {**payload, "stream": True, "keep_alive": "10m", "options": options}
            try:
                result = _stream(request, started, timeout)
                record["outcome"] = "complete"
                _notify("MedGemma response received; validating output…")
                return {**result, "inference": attempts}
            except IncompleteReadingError as exc:
                record["outcome"] = "incomplete"
                exc.inference = attempts
                raise
            except RepetitionError as exc:
                record["outcome"] = "repetition_abort"
                if attempt == 0:
                    continue
                failure = RepetitionError(
                    "MedGemma got stuck repeating tokens again after one recovery attempt. "
                    "This reading is unavailable. Use an OCR branch or crop a smaller, clearer region.",
                    exc.partial_output,
                )
                failure.inference = attempts
                raise failure from exc
            except Exception:
                record["outcome"] = "error"
                raise
    except requests.Timeout as exc:
        raise requests.Timeout(
            f"MedGemma did not complete within its time allowance (up to {timeout:g}s; "
            "socket inactivity up to 300s). Try a smaller crop or disable the direct-image branch."
        ) from exc
    finally:
        _MODEL_SLOT.release()

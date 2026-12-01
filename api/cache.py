"""On-disk cache of per-block raw results, keyed by input-image hash.

Lets a demo replay the CPU-heavy blocks (OCR, MedGemma) instantly for
images that were already run once -- either pre-warmed sample pages
(scripts/prewarm_demo_cache.py) or an upload repeated during the demo.
Raw results (including numpy arrays) are pickled, since downstream
blocks need them, not just the JSON-safe public form.

Output variants (mode and template) have separate extraction/translation
namespaces while conditioning and OCR are shared. Entries live under
v<CACHE_VERSION>/; bump CACHE_VERSION when a code or prompt change makes
earlier results wrong. For smaller changes, re-run with the cache's read disabled (the UI's "Use cached results"
toggle, or the prewarm script's --refresh) to overwrite stale entries.
Only local, self-written files are ever unpickled.
"""

from __future__ import annotations

import hashlib
import pickle
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CACHE_DIR = Path(__file__).resolve().parent.parent / "samples" / ".cache"

# Small pause before emitting a replayed result, so the graph still
# visibly flows block-by-block during a cached demo run.
DEFAULT_REPLAY_DELAY = 0.35

# Bump when a change makes earlier cached results wrong (conditioning,
# OCR, prompts, translation). Old entries are then ignored, not replayed.
#   2: deskew no longer turns pages sideways (OpenCV 4.5 minAreaRect change);
#      drug lexicon synonyms and suggestion-only weak matches.
#   3: clinical glossary (Devanagari digits, sig phrases) before and after
#      translation; frequency-vs-quantity rule in the extraction prompt.
CACHE_VERSION = 3


def image_key(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


@dataclass
class BlockCache:
    root: Path
    key: str
    read: bool = True
    replay_delay: float = DEFAULT_REPLAY_DELAY
    variant: str = ""

    @staticmethod
    def _shared(block_id: str) -> bool:
        """Conditioning and OCR do not depend on the output template."""
        return block_id == "condition" or block_id.startswith("ocr_")

    def _dir(self) -> Path:
        return Path(self.root) / f"v{CACHE_VERSION}" / self.key

    def _path(self, block_id: str) -> Path:
        directory = self._dir()
        if self.variant and not self._shared(block_id):
            directory /= f"output-{self.variant}"
        return directory / f"{block_id}.pkl"

    def load(self, block_id: str) -> dict | None:
        if not self.read:
            return None
        path = self._path(block_id)
        if not path.exists():
            return None
        with path.open("rb") as f:
            return pickle.load(f)

    def save(self, block_id: str, result: dict) -> None:
        path = self._path(block_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with tmp.open("wb") as f:
            pickle.dump(result, f)
        tmp.replace(path)

    def cached_blocks(self) -> list[str]:
        directory = self._dir()
        if not directory.exists():
            return []
        paths = list(directory.glob("*.pkl"))
        if self.variant:
            paths = [p for p in paths if self._shared(p.stem)]
            paths.extend((directory / f"output-{self.variant}").glob("*.pkl"))
        return sorted(p.stem for p in paths)

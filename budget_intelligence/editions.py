"""Load an immutable, opt-in snapshot of the budget corpus plus dated publications."""
import json
from pathlib import Path

from .retrieval import LexicalIndex, verified_text

ROOT = Path("data/validated/narrative-editions")
SNAPSHOT = "987a4af0da7f0b6e187c938612c07f1d0ea8fbf3daed81fd9a4e3f75c548084e"
VECTOR_STORE = Path("data/vector_store/publication-editions")


def snapshot_path(digest):
    return ROOT / digest / "corpus.json"


def load():
    data = json.loads(verified_text(snapshot_path(SNAPSHOT), SNAPSHOT))
    return LexicalIndex(data["entries"], data["passages"])

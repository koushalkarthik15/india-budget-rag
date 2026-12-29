"""Shared BGE encoding, exact FAISS baseline and reciprocal rank fusion."""
from pathlib import Path

import numpy as np

MODEL = "BAAI/bge-small-en-v1.5"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


def local_encoder(revision=None):
    from huggingface_hub import snapshot_download
    from sentence_transformers import SentenceTransformer

    path = Path(snapshot_download(MODEL, revision=revision, local_files_only=True))
    for name in ("model.safetensors", "modules.json", "1_Pooling/config.json", "config.json"):
        if not (path / name).is_file():
            raise FileNotFoundError(f"Incomplete local model snapshot: {name}")
    model = SentenceTransformer(str(path), device="cpu", local_files_only=True,
                                trust_remote_code=False, model_kwargs={"use_safetensors": True})
    return model, path.name


def unit_vectors(values, count):
    vectors = np.asarray(values, dtype=np.float32)
    if vectors.ndim != 2 or len(vectors) != count or not np.isfinite(vectors).all():
        raise ValueError("Invalid embedding batch")
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    if not np.isfinite(norms).all() or np.any(norms == 0):
        raise ValueError("Invalid embedding norm")
    return np.ascontiguousarray(vectors / norms)


def encode(encoder, inputs):
    return unit_vectors(encoder.encode(inputs, convert_to_numpy=True,
                                       show_progress_bar=False), len(inputs))


class SemanticIndex:
    def __init__(self, corpus, encoder):
        from faiss import IndexFlatIP

        self.keys = tuple(corpus.keys)
        self.encoder = encoder
        self.documents = encode(encoder, list(corpus.texts))
        self.index = IndexFlatIP(self.documents.shape[1])
        self.index.add(self.documents)

    def scores(self, question):
        return self.search(encode(self.encoder, [QUERY_PREFIX + question]))

    def search(self, query):
        distances, positions = self.index.search(query, len(self.keys))
        return {self.keys[i]: float(score)
                for i, score in zip(positions[0], distances[0], strict=True)}


def fuse(lexical, semantic, depth=5, k=60):
    """Equal-weight RRF of positive global hits. Missing ranks contribute zero."""
    if lexical.keys() != semantic.keys():
        raise ValueError("Rankings refer to different corpora")
    result = dict.fromkeys(lexical, 0.0)
    for scores in (lexical, semantic):
        ranked = sorted((key for key in scores if scores[key] > 0),
                        key=lambda key: (-scores[key], key))
        for position, key in enumerate(ranked[:depth], 1):
            result[key] += 1 / (k + position)
    return result

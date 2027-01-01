"""Optional persistent local index. Frozen passage records remain the citation authority."""
import hashlib
import json
from pathlib import Path

import numpy as np

from .semantic import MODEL, QUERY_PREFIX, encode

STORE = Path("data/vector_store/chroma")


def metadata(corpus):
    records = {}
    for row in corpus.rows.values():
        kind = ("listing" if row["listing_only"] else
                "audit" if row["role"] == "audit" else "description")
        common = dict(state=row["state"], sector=row["sector"], kind=kind, role=row["role"])
        record = records.setdefault(row["canonical_alias"], common.copy())
        if any(record[key] != value for key, value in common.items()):
            raise ValueError("Conflicting metadata across citation aliases")
        period = (row["family"] + "_" + row["edition"] if row.get("edition")
                  else "fy_" + row["document_fy"])
        record[period] = True
    return [records[key] for key in corpus.keys]


def scope_filter(scope):
    if scope.route != "retrieve":
        raise ValueError("Only narrative queries may enter Chroma")
    filters = [{"state": scope.state}, {"sector": scope.sector}, {"kind": scope.kind}]
    if scope.basis != "discovery":
        filters.append({scope.basis + "_" + scope.year: True})
    return {"$and": filters}


def persistent_client(path):
    try:
        import chromadb
    except ModuleNotFoundError as exc:
        if exc.name != "chromadb":
            raise
        raise RuntimeError("Install chromadb>=1.3,<2 or choose --method semantic") from exc
    from chromadb.config import Settings

    return chromadb.PersistentClient(path=str(path.resolve()),
                                     settings=Settings(anonymized_telemetry=False))


class ChromaIndex:
    def __init__(self, corpus, encoder, revision, *, path=STORE, documents=None):
        self.encoder = encoder
        self.keys = tuple(corpus.keys)
        attributes = metadata(corpus)
        manifest = [MODEL, revision, "cosine", self.keys, corpus.texts, attributes]
        digest = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
        self.client = persistent_client(path)
        self.collection = self.client.get_or_create_collection(
            name="budget_" + digest[:32], embedding_function=None,
            configuration={"hnsw": {"space": "cosine"}},
            metadata={"manifest": digest})
        if self.collection.metadata != {"manifest": digest}:
            raise ValueError("Unexpected Chroma collection manifest")
        self.created = self.collection.count() == 0
        if self.created:
            if documents is None:
                documents = encode(encoder, list(corpus.texts))
            self.collection.add(ids=list(self.keys), documents=list(corpus.texts),
                                embeddings=documents.tolist(), metadatas=attributes)
        # Check stored records before reuse. Never repair drift by overwriting evidence.
        saved = self.collection.get(include=["documents", "metadatas", "embeddings"])
        positions = {key: i for i, key in enumerate(saved["ids"])}
        if set(positions) != set(self.keys):
            raise ValueError("Unexpected Chroma document identifiers")
        for key, text, attrs in zip(self.keys, corpus.texts, attributes, strict=True):
            i = positions[key]
            if saved["documents"][i] != text or saved["metadatas"][i] != attrs:
                raise ValueError(f"Stored evidence mismatch for {key}")
        vectors = np.asarray([saved["embeddings"][positions[key]] for key in self.keys])
        if (not np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-5)
                or (documents is not None and not np.allclose(vectors, documents, atol=1e-6))):
            raise ValueError("Stored embeddings failed verification")

    def scores(self, question, scope=None):
        return self.search(encode(self.encoder, [QUERY_PREFIX + question]), scope)

    def search(self, query, scope=None):
        matches = self.collection.query(
            query_embeddings=query.tolist(), n_results=len(self.keys),
            where=scope_filter(scope) if scope else None, include=["distances"])
        return {key: 1.0 - distance for key, distance in
                zip(matches["ids"][0], matches["distances"][0], strict=True)}

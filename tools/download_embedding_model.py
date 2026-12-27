"""Download the BGE model into the standard Hugging Face cache."""
import os

os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "120")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

from huggingface_hub import snapshot_download


if __name__ == "__main__":
    print("Downloading BGE-small-en-v1.5. Rerun this script if interrupted.")
    path = snapshot_download(
        repo_id="BAAI/bge-small-en-v1.5",
        allow_patterns=["*.json", "*.txt", "model.safetensors"],
        max_workers=1,
    )
    print("Model cached at", path)

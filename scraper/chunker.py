"""Semantic chunking of parsed budget documents."""

from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
from typing import Any

import tiktoken

from scraper.utils import ensure_directory


class DocumentChunker:
    """Chunks structured document blocks into token-limited, metadata-rich payloads."""

    def __init__(
        self,
        max_tokens: int = 1000,
        overlap_tokens: int = 150,
        encoding_name: str = "cl100k_base",
        logger: logging.Logger | None = None,
    ) -> None:
        self.max_tokens = max_tokens
        if max_tokens < 1 or overlap_tokens < 0:
            raise ValueError("Invalid token limits")
        self.overlap_tokens = min(overlap_tokens, max_tokens - 1)
        os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(Path(".tokenizer").resolve()))
        self.encoding = tiktoken.get_encoding(encoding_name)
        self.logger = logger or logging.getLogger(__name__)

    def chunk_document(self, parsed_data: dict[str, Any]) -> list[dict[str, Any]]:
        """Convert a parsed document's blocks into overlapping chunks."""
        blocks = parsed_data.get("blocks", [])
        metadata = parsed_data.get("metadata", {})
        document_id = parsed_data.get("document_id", "unknown")

        chunks = []
        current_heading = ""
        current_chunk_blocks: list[dict[str, str]] = []
        current_chunk_tokens = 0

        def flush(overlap: int = 0) -> None:
            nonlocal current_chunk_blocks, current_chunk_tokens
            if not current_chunk_blocks:
                return

            content = "\n\n".join(b["content"] for b in current_chunk_blocks)
            chunks.append(
                {
                    "document_id": document_id,
                    "metadata": metadata,
                    "heading": current_heading,
                    "content": content,
                    "tokens": current_chunk_tokens,
                }
            )

            if overlap > 0:
                encoded = self.encoding.encode(content)
                if len(encoded) > overlap:
                    overlap_encoded = encoded[-overlap:]
                    overlap_text = self.encoding.decode(overlap_encoded)
                else:
                    overlap_text = content

                current_chunk_blocks = [{"type": "paragraph", "content": overlap_text}]
                current_chunk_tokens = len(self.encoding.encode(overlap_text))
            else:
                current_chunk_blocks = []
                current_chunk_tokens = 0

        for block in blocks:
            b_type = block.get("type", "paragraph")
            b_content = block.get("content", "")

            if not b_content.strip():
                continue

            if b_type == "heading":
                flush(overlap=0)  # Hard boundary on heading change
                current_heading = b_content
                continue

            b_tokens = len(self.encoding.encode(b_content))

            if b_type == "table":
                # Never split tables
                if current_chunk_tokens + b_tokens > self.max_tokens:
                    flush(overlap=0)  # Don't carry text overlap into a new table chunk
                    current_chunk_blocks.append(block)
                    current_chunk_tokens = b_tokens
                    # If the table itself is huge, we just flush it immediately
                    if b_tokens >= self.max_tokens:
                        flush(overlap=0)
                else:
                    current_chunk_blocks.append(block)
                    current_chunk_tokens += b_tokens

            elif b_type == "paragraph":
                if current_chunk_tokens + b_tokens <= self.max_tokens:
                    current_chunk_blocks.append(block)
                    current_chunk_tokens += b_tokens
                else:
                    if b_tokens > self.max_tokens:
                        # Paragraph is massive; split it directly
                        flush(overlap=self.overlap_tokens)
                        encoded_p = self.encoding.encode(b_content)
                        start = 0

                        while start < len(encoded_p):
                            allowed_new_tokens = self.max_tokens - current_chunk_tokens
                            if allowed_new_tokens <= 0:
                                flush(overlap=self.overlap_tokens)
                                allowed_new_tokens = self.max_tokens - current_chunk_tokens

                            end = start + allowed_new_tokens
                            chunk_slice = encoded_p[start:end]
                            slice_text = self.encoding.decode(chunk_slice)

                            current_chunk_blocks.append({"type": "paragraph", "content": slice_text})
                            current_chunk_tokens += len(chunk_slice)

                            start = end
                            if start < len(encoded_p):
                                flush(overlap=self.overlap_tokens)
                    else:
                        # Fits in a single chunk, just not the current one
                        flush(overlap=self.overlap_tokens)
                        current_chunk_blocks.append(block)
                        current_chunk_tokens += b_tokens

        flush(overlap=0)
        return chunks


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    parser = argparse.ArgumentParser(description="Chunk parsed JSON documents for RAG.")
    parser.add_argument("--input-dir", required=True, help="Directory containing parsed JSONs")
    parser.add_argument("--output-dir", required=True, help="Directory to save chunked JSONs")
    parser.add_argument("--max-tokens", type=int, default=1000, help="Maximum tokens per chunk")
    parser.add_argument("--overlap-tokens", type=int, default=150, help="Token overlap between chunks")
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)
    ensure_directory(output_dir)

    if not input_dir.exists():
        logging.error("Input directory not found: %s", input_dir)
        return

    chunker = DocumentChunker(max_tokens=args.max_tokens, overlap_tokens=args.overlap_tokens)
    json_files = list(input_dir.rglob("*.json"))
    logging.info("Found %d JSON files to chunk in %s", len(json_files), input_dir)

    for json_file in json_files:
        try:
            with json_file.open("r", encoding="utf-8") as f:
                parsed_data = json.load(f)

            chunks = chunker.chunk_document(parsed_data)

            rel_path = json_file.relative_to(input_dir)
            out_file = output_dir / rel_path
            ensure_directory(out_file.parent)

            with out_file.open("w", encoding="utf-8") as f:
                json.dump(chunks, f, ensure_ascii=False, indent=2)

            logging.info("Saved %d chunks to %s", len(chunks), out_file)
        except Exception as exc:
            logging.exception("Failed to chunk %s: %s", json_file, exc)


if __name__ == "__main__":
    main()

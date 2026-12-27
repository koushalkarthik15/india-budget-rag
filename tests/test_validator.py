import pytest
from pathlib import Path
from scraper.validator import FileValidator


def test_validator_missing_file(tmp_path):
    validator = FileValidator()
    result = validator.validate(tmp_path / "does_not_exist.pdf")
    assert result["is_valid"] is False
    assert "does not exist" in result["reason"]

def test_validator_empty_file(tmp_path):
    empty_file = tmp_path / "empty.pdf"
    empty_file.touch()

    validator = FileValidator()
    result = validator.validate(empty_file)
    assert result["is_valid"] is False
    assert "empty" in result["reason"]

def test_validator_duplicate_hash(tmp_path):
    valid_file = tmp_path / "dummy.pdf"
    valid_file.write_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF")

    validator = FileValidator()
    # First time should pass duplicate check (but might fail structural check if strictly parsed, so we mock or rely on hash)
    # Actually, let's just check the duplicate hash logic directly
    result1 = validator.validate(valid_file, file_hash="hash123")
    # We don't assert is_valid here because structural check might fail, we just care that hash is registered

    result2 = validator.validate(valid_file, file_hash="hash123")
    assert result2["is_valid"] is False
    assert "Duplicate file hash" in result2["reason"]

"""Page-level extraction triage. Only review leads leave this module."""
import re
import unicodedata

import pymupdf


def classify(text):
    """Inspect raw characters before whitespace cleanup hides control codes."""
    chars = [c for c in text if c not in " \r\n\t"]
    if not chars:
        return "empty"
    for reason, count in (
        ("missing_unicode", text.count("\ufffd")),
        ("private_use", sum(unicodedata.category(c) == "Co" for c in chars)),
        ("control_codes", sum(unicodedata.category(c) == "Cc" for c in chars)),
    ):
        if count >= 2 and count * 100 >= len(chars):
            return reason
    if len(re.findall(r"\(cid:\d+\)", text, re.I)) >= 2:
        return "cid_placeholders"
    if len(re.findall(r"Ã[\x80-\xbf]|Â[\x80-\xbf]|â€|ï¿½", text)) >= 3:
        return "mojibake"
    if re.search(r"([^\W\d_])\1{11,}", text):
        return "repeated_glyphs"
    words = re.findall(r"[A-Za-z]+", text)
    if len(words) >= 25 and sum(len(w) == 1 for w in words) > len(words) * .8:
        return "fragmented_words"
    if len(chars) < 80:
        return "sparse"
    return "native"


def review_text(page, tessdata=None):
    # Disable PyMuPDF's fallback that silently treats unmapped glyph IDs as text.
    flags = pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_USE_CID_FOR_UNKNOWN_UNICODE
    text = page.get_text("text", flags=flags)
    reason = classify(text)
    if reason == "empty":
        preview = page.get_pixmap(matrix=pymupdf.Matrix(.25, .25), colorspace=pymupdf.csGRAY)
        reason = "image_or_vector" if min(preview.samples, default=255) < 220 else "blank_candidate"
    if reason == "native":
        return " ".join(text.split()), "native", reason
    if reason == "blank_candidate":
        return "", "skipped", reason
    if tessdata is not None:
        try:
            layer = page.get_textpage_ocr(language="eng", dpi=180, full=True, tessdata=str(tessdata))
            # OCR sometimes reads horizontal rules as long strings of one letter.
            # Drop those lines, then check the remaining text independently.
            hint = "\n".join(line for line in layer.extractText().splitlines()
                             if not re.search(r"([^\W\d_])\1{11,}", line))
            if classify(hint) in {"native", "sparse"}:
                return " ".join(hint.split()), "ocr_visual_review_required", reason
        except (RuntimeError, ValueError, OSError):
            pass
        if reason != "sparse":
            return "", "ocr_failed", reason
    if reason == "sparse":
        return " ".join(text.split()), "sparse_visual_review_required", reason
    return "", "manual_review_required", reason

from __future__ import annotations

import io
import re
from typing import Callable, Literal, Optional, Set, Tuple, List

import fitz  # PyMuPDF

from .pii import detect_pii


ProgressCB = Callable[[int, int, str], None]


def _variants(value: str) -> List[str]:
    v = value.strip()
    if not v:
        return []
    v_norm = re.sub(r"\s+", " ", v)
    out = [v, v_norm, v.replace("\n", " "), v_norm.replace("- ", "-")]
    seen = set()
    uniq = []
    for s in out:
        s2 = s.strip()
        if s2 and s2 not in seen:
            seen.add(s2)
            uniq.append(s2)
    return uniq


def _strip_metadata(doc: fitz.Document) -> None:
    """Remove metadata from a PyMuPDF document."""
    # Clear standard metadata fields
    doc.set_metadata({})

    # Remove any embedded files
    for i in range(len(doc.embfile_names())):
        try:
            doc.embfile_del(doc.embfile_names()[0])
        except Exception:
            pass

    # Remove any custom metadata
    for key in list(doc.metadata.keys()):
        if key not in ["format", "encryption"]:
            try:
                del doc.metadata[key]
            except Exception:
                pass


def redact_pdf_bytes(
    pdf_bytes: bytes,
    mode: Literal["black", "label"] = "black",
    strip_metadata: bool = True,
    progress_cb: Optional[ProgressCB] = None,
    cancel_flag: Optional[Callable[[], bool]] = None,
) -> bytes:
    """
    Redact PII in a PDF using PyMuPDF redaction annotations.

    progress_cb(current_page, total_pages, message)
    cancel_flag() -> True if cancellation requested
    strip_metadata: If True, remove document metadata (author, creator, etc.)
    """
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    total = doc.page_count

    for idx, page in enumerate(doc, start=1):
        if cancel_flag and cancel_flag():
            doc.close()
            raise RuntimeError("Cancelled")

        if progress_cb:
            progress_cb(idx, total, f"Processing page {idx}/{total} ...")

        page_text = page.get_text("text") or ""
        if not page_text.strip():
            continue

        entities = detect_pii(page_text)
        seen_rects: Set[Tuple[float, float, float, float]] = set()

        for ent in entities:
            value = ent["value"]
            label = ent["label"]

            for needle in _variants(value):
                try:
                    rects = page.search_for(needle)
                except Exception:
                    rects = []

                for rect in rects:
                    key = (
                        round(rect.x0, 2),
                        round(rect.y0, 2),
                        round(rect.x1, 2),
                        round(rect.y1, 2),
                    )
                    if key in seen_rects:
                        continue
                    seen_rects.add(key)

                    if mode == "label":
                        page.add_redact_annot(
                            rect,
                            text=f"[{label}]",
                            fill=(1, 1, 1),
                            text_color=(0, 0, 0),
                            cross_out=False,
                        )
                    else:
                        page.add_redact_annot(rect, fill=(0, 0, 0), cross_out=False)

        page.apply_redactions()

    if strip_metadata:
        _strip_metadata(doc)

    buf = io.BytesIO()
    doc.save(buf, garbage=4, deflate=True)
    doc.close()
    if progress_cb:
        progress_cb(total, total, "Done.")
    return buf.getvalue()

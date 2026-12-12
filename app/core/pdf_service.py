"""PyMuPDF-backed document access, text detection, and page rendering."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, List, Optional, Tuple

import pymupdf
from PIL import Image

from ..models.document_model import SOURCE_DIGITAL, TextBlock
from ..utils import text_helper


class PdfServiceError(RuntimeError):
    """Raised when a PDF cannot be opened or a page is unavailable."""


class PdfService:
    """Owns one PyMuPDF document and provides extraction and render helpers."""

    def __init__(self) -> None:
        self._doc: Optional[pymupdf.Document] = None
        self._path: Optional[str] = None

    @property
    def is_open(self) -> bool:
        return self._doc is not None

    @property
    def path(self) -> Optional[str]:
        return self._path

    @property
    def title(self) -> str:
        if self._doc is None:
            return ""
        metadata = self._doc.metadata or {}
        title = (metadata.get("title") or "").strip()
        return title or Path(self._path or "").stem

    def open(self, path: str) -> int:
        """Open a PDF file and return its page count."""
        target = str(Path(path).expanduser().resolve())
        try:
            doc = pymupdf.open(target)
        except Exception as exc:
            raise PdfServiceError(f"Could not open this PDF: {exc}") from exc
        if doc.needs_pass:
            doc.close()
            raise PdfServiceError("This PDF is password protected and cannot be opened.")
        if doc.page_count == 0:
            doc.close()
            raise PdfServiceError("This PDF does not contain any pages.")
        self.close()
        self._doc = doc
        self._path = target
        return doc.page_count

    def close(self) -> None:
        if self._doc is not None:
            try:
                self._doc.close()
            except Exception:
                pass
        self._doc = None
        self._path = None

    def _require(self) -> pymupdf.Document:
        if self._doc is None:
            raise PdfServiceError("No PDF document is open.")
        return self._doc

    def _check_index(self, index: int) -> int:
        doc = self._require()
        if not 0 <= index < doc.page_count:
            raise PdfServiceError(f"Page {index + 1} is outside the document.")
        return index

    @property
    def page_count(self) -> int:
        return self._require().page_count

    def page_rect(self, index: int) -> Tuple[float, float, float, float]:
        """Return the page rectangle as ``(x0, y0, width, height)`` in points."""
        rect = self._require()[self._check_index(index)].rect
        return (rect.x0, rect.y0, rect.width, rect.height)

    def has_digital_text(self, index: int, min_chars: int = 20) -> bool:
        """Return whether a page carries enough non-whitespace digital characters."""
        page = self._require()[self._check_index(index)]
        text = page.get_text("text")
        return len("".join(text.split())) >= int(min_chars)

    def extract_digital_blocks(self, index: int) -> List[TextBlock]:
        """Extract direct text blocks with page-local point rectangles."""
        page = self._require()[self._check_index(index)]
        origin_x = page.rect.x0
        origin_y = page.rect.y0
        blocks: List[TextBlock] = []
        for raw in page.get_text("blocks", sort=True):
            if len(raw) < 7 or raw[6] != 0:
                continue
            text = text_helper.clean_text(str(raw[4]))
            if not text:
                continue
            block_rect = pymupdf.Rect(
                float(raw[0]), float(raw[1]), float(raw[2]), float(raw[3])
            )
            if page.rotation:
                block_rect = block_rect * page.rotation_matrix
            rect = (
                round(block_rect.x0 - origin_x, 2),
                round(block_rect.y0 - origin_y, 2),
                round(block_rect.x1 - origin_x, 2),
                round(block_rect.y1 - origin_y, 2),
            )
            blocks.append(
                TextBlock(
                    index=len(blocks),
                    text=text,
                    rect=rect,
                    source=SOURCE_DIGITAL,
                )
            )
        return blocks

    def normalize_image_blocks(
        self,
        index: int,
        blocks: Iterable[TextBlock],
        image_width: int,
        image_height: int,
    ) -> None:
        """Convert OCR pixel rectangles into page-local PDF point rectangles."""
        if image_width <= 0 or image_height <= 0:
            return
        _x0, _y0, page_width, page_height = self.page_rect(index)
        scale_x = page_width / float(image_width)
        scale_y = page_height / float(image_height)
        for block in blocks:
            x0, y0, x1, y1 = block.rect
            block.rect = (
                round(x0 * scale_x, 2),
                round(y0 * scale_y, 2),
                round(x1 * scale_x, 2),
                round(y1 * scale_y, 2),
            )

    def render_page(self, index: int, dpi: int = 200, max_side: int = 5200) -> Image.Image:
        """Render a page to a Pillow RGB image, clamped to a safe pixel size."""
        page = self._require()[self._check_index(index)]
        rect = page.rect
        zoom = max(int(dpi), 36) / 72.0
        longest = max(rect.width, rect.height) * zoom
        if longest > max_side and rect.width > 0 and rect.height > 0:
            zoom = max_side / max(rect.width, rect.height)
        matrix = pymupdf.Matrix(zoom, zoom)
        pixmap = page.get_pixmap(matrix=matrix, alpha=False, colorspace=pymupdf.csRGB)
        return Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)


PdfDocumentService = PdfService

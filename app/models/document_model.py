"""Dataclasses that describe extracted PDF pages and saved sessions."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

FORMAT_VERSION = 1

STATUS_NOT_READ = "not_read"
STATUS_READING = "reading"
STATUS_DONE = "done"
STATUS_SKIPPED = "skipped"
STATUS_ERROR = "error"

STATUS_LABELS = {
    STATUS_NOT_READ: "Not read yet",
    STATUS_READING: "Reading…",
    STATUS_DONE: "Done",
    STATUS_SKIPPED: "Skipped",
    STATUS_ERROR: "Error",
}

SOURCE_DIGITAL = "digital"
SOURCE_OCR = "ocr"
SOURCE_MANUAL = "manual"
SOURCE_NONE = "none"

SOURCE_MODES = ("Direct", "OCR", "")

SOURCE_MODE_LABELS = {
    "Direct": "Direct",
    "OCR": "OCR",
    "": "",
}

SOURCE_LABELS = {
    SOURCE_DIGITAL: "Direct text",
    SOURCE_OCR: "OCR",
    SOURCE_MANUAL: "Manual edit",
    SOURCE_NONE: "No text",
}

_SOURCE_TO_MODE = {
    SOURCE_DIGITAL: "Direct",
    SOURCE_OCR: "OCR",
    SOURCE_MANUAL: "",
    SOURCE_NONE: "",
}
_MODE_TO_SOURCE = {
    "Direct": SOURCE_DIGITAL,
    "OCR": SOURCE_OCR,
    "": SOURCE_NONE,
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _rect_from(value: Any) -> Tuple[float, float, float, float]:
    if isinstance(value, (list, tuple)) and len(value) == 4:
        try:
            x0, y0, x1, y1 = (float(item) for item in value)
            return (round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2))
        except (TypeError, ValueError):
            pass
    return (0.0, 0.0, 0.0, 0.0)


@dataclass
class TextBlock:
    """One extracted text block with a page-local rectangle in PDF points."""

    index: int
    text: str
    rect: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    skipped: bool = False
    source: str = SOURCE_DIGITAL
    confidence: Optional[float] = None

    @property
    def bbox(self) -> Tuple[float, float, float, float]:
        """Backwards-compatible alias for the block rectangle."""
        return self.rect

    @bbox.setter
    def bbox(self, value: Tuple[float, float, float, float]) -> None:
        self.rect = value

    @property
    def width(self) -> float:
        return max(self.rect[2] - self.rect[0], 0.0)

    @property
    def height(self) -> float:
        return max(self.rect[3] - self.rect[1], 0.0)

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "index": int(self.index),
            "text": self.text,
            "rect": [round(float(value), 2) for value in self.rect],
            "skipped": bool(self.skipped),
            "source": self.source,
        }
        if self.confidence is not None:
            payload["confidence"] = round(float(self.confidence), 2)
        return payload

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TextBlock":
        confidence = data.get("confidence")
        rect = data.get("rect", data.get("bbox"))
        return cls(
            index=int(data.get("index", 0)),
            text=str(data.get("text", "")),
            rect=_rect_from(rect),
            skipped=bool(data.get("skipped", False)),
            source=str(data.get("source", SOURCE_DIGITAL)),
            confidence=None if confidence is None else float(confidence),
        )


@dataclass
class PageRecord:
    """Extraction state for a single PDF page."""

    page_index: int
    status: str = STATUS_NOT_READ
    source_mode: str = ""
    blocks: List[TextBlock] = field(default_factory=list)
    text: Optional[str] = None
    confidence: Optional[float] = None
    error: Optional[str] = None
    processed_at: Optional[float] = None

    @property
    def source(self) -> str:
        return _MODE_TO_SOURCE.get(self.source_mode, SOURCE_NONE)

    @source.setter
    def source(self, value: str) -> None:
        self.source_mode = _SOURCE_TO_MODE.get(value, "")

    @property
    def edited_text(self) -> Optional[str]:
        return self.text

    @edited_text.setter
    def edited_text(self, value: Optional[str]) -> None:
        self.text = value

    @property
    def block_count(self) -> int:
        return len(self.blocks)

    @property
    def skipped_count(self) -> int:
        return sum(1 for block in self.blocks if block.skipped)

    @property
    def is_processed(self) -> bool:
        return self.status in (STATUS_DONE, STATUS_SKIPPED, STATUS_ERROR)

    @property
    def has_text(self) -> bool:
        return bool(self.effective_text().strip())

    def effective_text(self, separator: str = "\n\n") -> str:
        """Return manual text when present, otherwise non-skipped block text."""
        if self.status == STATUS_SKIPPED:
            return ""
        if self.text is not None:
            return self.text
        return separator.join(
            block.text for block in self.blocks if block.text and block.text.strip() and not block.skipped
        )

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "page_index": int(self.page_index),
            "status": self.status,
            "source_mode": self.source_mode,
            "blocks": [block.to_dict() for block in self.blocks],
        }
        if self.text is not None:
            payload["text"] = self.text
        if self.confidence is not None:
            payload["confidence"] = round(float(self.confidence), 2)
        if self.error:
            payload["error"] = self.error
        if self.processed_at is not None:
            payload["processed_at"] = round(float(self.processed_at), 3)
        return payload

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PageRecord":
        confidence = data.get("confidence")
        source_mode = data.get("source_mode")
        if source_mode is None:
            source_mode = _SOURCE_TO_MODE.get(str(data.get("source", "")), "")
        return cls(
            page_index=int(data.get("page_index", 0)),
            status=str(data.get("status", STATUS_NOT_READ)),
            source_mode=str(source_mode),
            blocks=[TextBlock.from_dict(item) for item in data.get("blocks", [])],
            text=data.get("text", data.get("edited_text")),
            confidence=None if confidence is None else float(confidence),
            error=data.get("error"),
            processed_at=data.get("processed_at"),
        )


@dataclass
class ProjectSession:
    """A document plus all per-page extraction and editing state."""

    pdf_path: str
    pages: List[PageRecord] = field(default_factory=list)
    name: str = ""
    language: str = "mya"
    dpi: int = 300
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    @classmethod
    def create(cls, pdf_path: str, page_count: int) -> "ProjectSession":
        pdf_path = str(Path(pdf_path).resolve())
        return cls(
            pdf_path=pdf_path,
            pages=[PageRecord(page_index=index) for index in range(int(page_count))],
            name=Path(pdf_path).stem,
        )

    @property
    def page_count(self) -> int:
        return len(self.pages)

    def page(self, index: int) -> PageRecord:
        return self.pages[index]

    def stats(self) -> Dict[str, int]:
        counts = {
            "total": len(self.pages),
            STATUS_NOT_READ: 0,
            STATUS_READING: 0,
            STATUS_DONE: 0,
            STATUS_SKIPPED: 0,
            STATUS_ERROR: 0,
            "blocks": 0,
            "skipped_blocks": 0,
            "edited": 0,
        }
        for page in self.pages:
            counts[page.status] = counts.get(page.status, 0) + 1
            counts["blocks"] += page.block_count
            counts["skipped_blocks"] += page.skipped_count
            if page.text is not None:
                counts["edited"] += 1
        return counts

    def touch(self) -> None:
        self.updated_at = utc_now()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "format_version": FORMAT_VERSION,
            "name": self.name,
            "pdf_path": self.pdf_path,
            "language": self.language,
            "dpi": int(self.dpi),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "pages": [page.to_dict() for page in self.pages],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ProjectSession":
        pdf_path = data.get("pdf_path")
        if not pdf_path:
            raise ValueError("Project file does not reference a PDF.")
        version = int(data.get("format_version", 1))
        if version > FORMAT_VERSION:
            raise ValueError(f"Project format version {version} is not supported.")
        return cls(
            pdf_path=str(pdf_path),
            pages=[PageRecord.from_dict(item) for item in data.get("pages", [])],
            name=str(data.get("name", "")),
            language=str(data.get("language", "mya")) or "mya",
            dpi=int(data.get("dpi", 300)),
            created_at=str(data.get("created_at", utc_now())),
            updated_at=str(data.get("updated_at", utc_now())),
        )

    def save(self, path: str | Path) -> Path:
        target = Path(path)
        if target.parent and not target.parent.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
        self.touch()
        target.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return target

    @classmethod
    def load(cls, path: str | Path) -> "ProjectSession":
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Project file is not valid.")
        return cls.from_dict(payload)

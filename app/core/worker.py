"""Hybrid digital/OCR batch worker running off the Qt GUI thread."""

from __future__ import annotations

import threading
import time
from typing import List, Optional, Sequence

from PySide6.QtCore import QThread, Signal

from ..models.document_model import (
    PageRecord,
    STATUS_DONE,
    STATUS_ERROR,
    STATUS_SKIPPED,
)
from .ocr_engine import OcrEngine, OcrError, OcrUnavailableError
from .pdf_service import PdfService


class HybridPdfWorker(QThread):
    """Processes pages digital-first and drops to OCR for image-only pages.

    Pause, resume, and stop are applied between pages because Tesseract calls are
    not interruptible. A single page can be forced through OCR with
    ``force_ocr_page_index`` for the per-page re-OCR action.
    """

    page_started = Signal(int)
    page_done = Signal(int, object)
    progress_updated = Signal(int, int)
    message = Signal(str)
    failed = Signal(str)
    all_done = Signal()

    def __init__(
        self,
        pdf_path: str,
        page_indices: Optional[Sequence[int]] = None,
        dpi: int = 300,
        language: str = "mya",
        force_ocr: bool = False,
        force_ocr_page_index: Optional[int] = None,
        min_direct_chars: int = 20,
        preprocessing: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.pdf_path = pdf_path
        self.force_ocr_page_index = (
            int(force_ocr_page_index) if force_ocr_page_index is not None else None
        )
        if self.force_ocr_page_index is not None:
            self.page_indices: Optional[List[int]] = [self.force_ocr_page_index]
            self.force_ocr = True
        else:
            self.page_indices = (
                None if page_indices is None else [int(index) for index in page_indices]
            )
            self.force_ocr = bool(force_ocr)
        self.dpi = int(dpi)
        self.language = language or "mya"
        self.min_direct_chars = max(int(min_direct_chars), 1)
        self.preprocessing = bool(preprocessing)
        self._lock = threading.Lock()
        self._paused = False
        self._stopped = False

    def pause(self) -> None:
        with self._lock:
            self._paused = True

    def resume(self) -> None:
        with self._lock:
            self._paused = False

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            self._paused = False

    request_pause = pause
    request_resume = resume
    request_stop = stop

    @property
    def is_paused(self) -> bool:
        with self._lock:
            return self._paused

    @property
    def is_stopped(self) -> bool:
        with self._lock:
            return self._stopped

    def _pause_gate(self) -> None:
        while not self.is_stopped and self.is_paused:
            self.msleep(60)

    def run(self) -> None:
        """Entry point executed on the worker thread."""
        service = PdfService()
        try:
            service.open(self.pdf_path)
        except Exception as exc:
            self.failed.emit(str(exc))
            self.all_done.emit()
            return

        indices = (
            list(range(service.page_count))
            if self.page_indices is None
            else list(self.page_indices)
        )
        engine = OcrEngine(lang=self.language, dpi=self.dpi, preprocessing=self.preprocessing)
        ocr_ok, ocr_message = engine.available()
        if not ocr_ok:
            self.message.emit(ocr_message)

        total = len(indices)
        done = 0
        try:
            for index in indices:
                if self.is_stopped:
                    break
                self._pause_gate()
                if self.is_stopped:
                    break
                self.page_started.emit(index)
                record = self._process_page(service, engine, index, ocr_ok, ocr_message)
                self.page_done.emit(index, record)
                done += 1
                self.progress_updated.emit(done, total)
        finally:
            service.close()
            self.all_done.emit()

    def _process_page(
        self,
        service: PdfService,
        engine: OcrEngine,
        index: int,
        ocr_ok: bool,
        ocr_message: str,
    ) -> PageRecord:
        """Build one PageRecord using digital text first and OCR as fallback."""
        record = PageRecord(page_index=index)
        force_this_page = (
            self.force_ocr or self.force_ocr_page_index == index
        )
        try:
            if not force_this_page and service.has_digital_text(index, self.min_direct_chars):
                blocks = service.extract_digital_blocks(index)
                if blocks:
                    record.blocks = blocks
                    record.source_mode = "Direct"
                    record.status = STATUS_DONE
                    record.processed_at = time.time()
                    return record

            if not ocr_ok:
                record.status = STATUS_SKIPPED
                record.error = ocr_message or "OCR engine is unavailable."
                record.processed_at = time.time()
                return record

            image = service.render_page(index, self.dpi)
            _text, blocks, confidence = engine.recognize(image)
            service.normalize_image_blocks(index, blocks, image.width, image.height)
            record.blocks = blocks
            record.confidence = confidence
            record.source_mode = "OCR"
            record.processed_at = time.time()
            if blocks:
                record.status = STATUS_DONE
            else:
                record.status = STATUS_SKIPPED
                record.error = "No text was detected on this page."
            return record
        except OcrUnavailableError as exc:
            record.status = STATUS_SKIPPED
            record.error = str(exc)
        except OcrError as exc:
            record.status = STATUS_ERROR
            record.error = str(exc)
        except Exception as exc:
            record.status = STATUS_ERROR
            record.error = f"{type(exc).__name__}: {exc}"
        record.processed_at = time.time()
        return record


HybridWorker = HybridPdfWorker

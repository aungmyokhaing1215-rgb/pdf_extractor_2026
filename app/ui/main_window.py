from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core import exporter
from ..core.ocr_engine import OcrEngine, clear_cache
from ..core.pdf_service import PdfService
from ..core.worker import HybridPdfWorker
from ..models.document_model import (
    ProjectSession,
    STATUS_DONE,
    STATUS_ERROR,
    STATUS_NOT_READ,
    STATUS_READING,
    STATUS_SKIPPED,
)
from .page_list_widget import PageListWidget
from .pdf_canvas_widget import PdfCanvasWidget
from .result_panel import ResultPanel

PROJECT_ROOT = exporter.project_root()
SESSIONS_DIR = exporter.sessions_dir()
EXPORTS_DIR = exporter.exports_dir()


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


class MainWindow(QMainWindow):
    """Main application window: controls, panes, session state, and worker lifecycle."""

    def __init__(self) -> None:
        super().__init__()
        self.pdf = PdfService()
        self.session: Optional[ProjectSession] = None
        self.worker: Optional[HybridPdfWorker] = None
        self.current_index: Optional[int] = None
        self.session_path: Optional[Path] = None
        self.dirty = False
        self._ocr_status = (False, "Checking OCR engine…")

        self.setWindowTitle("Myanmar PDF Reader")
        self.resize(1440, 900)
        self.setMinimumSize(1080, 680)
        self._build_ui()
        self._build_menus()
        self._wire_signals()
        self._update_actions()
        self._update_summary()
        self._update_title()
        QTimer.singleShot(120, lambda: self._check_ocr(True))

    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        top = QWidget()
        top.setObjectName("TopBar")
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(14, 9, 14, 9)
        top_layout.setSpacing(8)

        titles = QVBoxLayout()
        titles.setContentsMargins(0, 0, 0, 0)
        titles.setSpacing(0)
        app_title = QLabel("Myanmar PDF Reader")
        app_title.setObjectName("AppTitle")
        self.doc_label = QLabel("No document loaded")
        self.doc_label.setObjectName("DocLabel")
        titles.addWidget(app_title)
        titles.addWidget(self.doc_label)
        top_layout.addLayout(titles)
        top_layout.addSpacing(14)

        self.btn_open = QPushButton("Open PDF")
        self.btn_read = QPushButton("Read All")
        self.btn_read.setObjectName("Primary")
        self.btn_pause = QPushButton("Pause")
        self.btn_stop = QPushButton("Stop")
        self.btn_stop.setObjectName("Danger")
        self.btn_reocr = QPushButton("Re-OCR Page")
        for button in (self.btn_open, self.btn_read, self.btn_pause, self.btn_stop, self.btn_reocr):
            top_layout.addWidget(button)

        top_layout.addSpacing(8)
        dpi_label = QLabel("DPI")
        dpi_label.setObjectName("Muted")
        self.dpi_combo = QComboBox()
        self.dpi_combo.addItems(["150", "200", "300", "400"])
        self.dpi_combo.setCurrentText("300")
        self.dpi_combo.setFixedWidth(78)
        top_layout.addWidget(dpi_label)
        top_layout.addWidget(self.dpi_combo)

        top_layout.addStretch(1)

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedWidth(170)
        self.progress_bar.setAlignment(Qt.AlignCenter)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFormat("%v / %m")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(False)
        top_layout.addWidget(self.progress_bar)

        self.btn_export = QToolButton()
        self.btn_export.setText("Export ▾")
        self.btn_export.setPopupMode(QToolButton.InstantPopup)
        self.export_menu = QMenu(self.btn_export)
        self.export_actions = []
        for filter_text, suffix, _func in exporter.export_variants():
            action = self.export_menu.addAction(filter_text)
            action.setData(suffix)
            action.triggered.connect(lambda _checked=False, key=suffix: self.export_document(key))
            self.export_actions.append(action)
        self.btn_export.setMenu(self.export_menu)
        top_layout.addWidget(self.btn_export)

        self.btn_save = QPushButton("Save")
        top_layout.addWidget(self.btn_save)

        root.addWidget(top)

        self.page_list = PageListWidget()
        self.canvas = PdfCanvasWidget()
        self.result_panel = ResultPanel()

        splitter = QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(4)
        splitter.addWidget(self.page_list)
        splitter.addWidget(self.canvas)
        splitter.addWidget(self.result_panel)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)
        splitter.setSizes([280, 760, 420])
        root.addWidget(splitter, 1)

        self.setCentralWidget(central)

        self.summary_label = QLabel("No document loaded")
        self.summary_label.setObjectName("SummaryLabel")
        self.ocr_label = QLabel("OCR: checking…")
        self.ocr_label.setObjectName("OcrLabel")
        self.statusBar().addPermanentWidget(self.summary_label)
        self.statusBar().addPermanentWidget(self.ocr_label)
        self.statusBar().showMessage("Open a PDF to begin.")

    def _build_menus(self) -> None:
        menubar = self.menuBar()

        file_menu = menubar.addMenu("&File")
        self.act_open_pdf = QAction("Open &PDF…", self)
        self.act_open_pdf.setShortcut(QKeySequence("Ctrl+O"))
        self.act_open_project = QAction("Open &Project…", self)
        self.act_open_project.setShortcut(QKeySequence("Ctrl+Shift+O"))
        self.act_save = QAction("&Save Project", self)
        self.act_save.setShortcut(QKeySequence("Ctrl+S"))
        self.act_save_as = QAction("Save Project &As…", self)
        self.act_save_as.setShortcut(QKeySequence("Ctrl+Shift+S"))
        file_menu.addAction(self.act_open_pdf)
        file_menu.addAction(self.act_open_project)
        file_menu.addSeparator()
        file_menu.addAction(self.act_save)
        file_menu.addAction(self.act_save_as)
        file_menu.addSeparator()
        export_parent = file_menu.addMenu("Export")
        for filter_text, suffix, _func in exporter.export_variants():
            action = export_parent.addAction(filter_text)
            action.triggered.connect(lambda _checked=False, key=suffix: self.export_document(key))
            self.export_actions.append(action)
        file_menu.addSeparator()
        act_exit = QAction("E&xit", self)
        act_exit.setShortcut(QKeySequence("Alt+F4"))
        act_exit.triggered.connect(self.close)
        file_menu.addAction(act_exit)

        process_menu = menubar.addMenu("&Process")
        self.act_read_all = QAction("Read &All Pages", self)
        self.act_read_all.setShortcut(QKeySequence("Ctrl+R"))
        self.act_read_selected = QAction("Read &Selected Pages", self)
        self.act_pause = QAction("&Pause / Resume", self)
        self.act_pause.setShortcut(QKeySequence("Ctrl+P"))
        self.act_stop = QAction("&Stop Processing", self)
        self.act_stop.setShortcut(QKeySequence("Ctrl+."))
        self.act_reocr = QAction("&Re-OCR Current Page", self)
        self.act_reocr.setShortcut(QKeySequence("Ctrl+Shift+R"))
        process_menu.addAction(self.act_read_all)
        process_menu.addAction(self.act_read_selected)
        process_menu.addSeparator()
        process_menu.addAction(self.act_pause)
        process_menu.addAction(self.act_stop)
        process_menu.addSeparator()
        process_menu.addAction(self.act_reocr)

        view_menu = menubar.addMenu("&View")
        self.act_show_blocks = QAction("Show &Blocks", self)
        self.act_show_blocks.setCheckable(True)
        self.act_show_blocks.setChecked(True)
        self.act_show_blocks.setShortcut(QKeySequence("Ctrl+B"))
        view_menu.addAction(self.act_show_blocks)

        help_menu = menubar.addMenu("&Help")
        act_about = QAction("&About", self)
        act_about.triggered.connect(self._show_about)
        help_menu.addAction(act_about)

    def _wire_signals(self) -> None:
        self.btn_open.clicked.connect(self.open_pdf)
        self.btn_read.clicked.connect(self.read_all)
        self.btn_pause.clicked.connect(self.toggle_pause)
        self.btn_stop.clicked.connect(self.stop_processing)
        self.btn_reocr.clicked.connect(self.reocr_current)
        self.btn_save.clicked.connect(lambda: self._save_project(False))
        self.dpi_combo.currentTextChanged.connect(self._on_dpi_changed)
        self.page_list.page_selected.connect(self._show_page)
        self.page_list.page_status_change.connect(self._on_page_status_change)
        self.canvas.block_clicked.connect(self._on_block_clicked)
        self.result_panel.text_edited.connect(self._on_text_edited)
        self.act_open_pdf.triggered.connect(self.open_pdf)
        self.act_open_project.triggered.connect(self.open_project)
        self.act_save.triggered.connect(lambda: self._save_project(False))
        self.act_save_as.triggered.connect(lambda: self._save_project(True))
        self.act_read_all.triggered.connect(self.read_all)
        self.act_read_selected.triggered.connect(self.read_selected)
        self.act_pause.triggered.connect(self.toggle_pause)
        self.act_stop.triggered.connect(self.stop_processing)
        self.act_reocr.triggered.connect(self.reocr_current)
        self.act_show_blocks.toggled.connect(self.canvas.set_blocks_visible)
        self.canvas.show_blocks.toggled.connect(self._sync_show_blocks_action)

    def _sync_show_blocks_action(self, checked: bool) -> None:
        self.act_show_blocks.blockSignals(True)
        self.act_show_blocks.setChecked(checked)
        self.act_show_blocks.blockSignals(False)

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "About Myanmar PDF Reader",
            "<b>Myanmar PDF Reader</b><br/>"
            "Offline PDF text extraction with digital-first reading and Myanmar OCR fallback.<br/><br/>"
            "Digital pages are extracted with PyMuPDF. Image-only pages are recognized with "
            "Tesseract using the <code>mya</code> language pack.<br/><br/>"
            "No network access is used at any point.",
        )

    def _update_actions(self) -> None:
        has_session = self.session is not None
        running = self.worker is not None
        self.btn_open.setEnabled(not running)
        self.act_open_pdf.setEnabled(not running)
        self.act_open_project.setEnabled(not running)
        self.btn_read.setEnabled(has_session and not running)
        self.act_read_all.setEnabled(has_session and not running)
        self.act_read_selected.setEnabled(has_session and not running)
        self.btn_pause.setEnabled(running)
        self.act_pause.setEnabled(running)
        self.btn_stop.setEnabled(running)
        self.act_stop.setEnabled(running)
        self.dpi_combo.setEnabled(not running)
        self.btn_reocr.setEnabled(has_session and not running and self.current_index is not None)
        self.act_reocr.setEnabled(has_session and not running and self.current_index is not None)
        self.btn_save.setEnabled(has_session)
        self.act_save.setEnabled(has_session)
        self.act_save_as.setEnabled(has_session)
        self.btn_export.setEnabled(has_session)
        for action in getattr(self, "export_actions", []):
            action.setEnabled(has_session)
        if running and self.worker is not None:
            self.btn_pause.setText("Resume" if self.worker.is_paused else "Pause")
        else:
            self.btn_pause.setText("Pause")

    def _update_title(self) -> None:
        if self.session is None:
            title = "Myanmar PDF Reader"
        else:
            title = f"{self.session.name} — Myanmar PDF Reader"
        if self.dirty:
            title = f"* {title}"
        self.setWindowTitle(title)

    def _update_summary(self) -> None:
        if self.session is None:
            self.summary_label.setText("No document loaded")
            return
        stats = self.session.stats()
        parts = [
            f"{stats['total']} pages",
            f"{stats[STATUS_DONE]} done",
            f"{stats[STATUS_NOT_READ]} not read",
        ]
        if stats[STATUS_SKIPPED]:
            parts.append(f"{stats[STATUS_SKIPPED]} skipped")
        if stats[STATUS_ERROR]:
            parts.append(f"{stats[STATUS_ERROR]} errors")
        if stats["blocks"]:
            parts.append(f"{stats['blocks']} blocks")
        if stats["skipped_blocks"]:
            parts.append(f"{stats['skipped_blocks']} skipped blocks")
        self.summary_label.setText("  ·  ".join(parts))

    def _update_ocr_label(self) -> None:
        ok, message = self._ocr_status
        if ok:
            self.ocr_label.setText("OCR: ready (mya)")
            self.ocr_label.setStyleSheet("color: #7fdaa0;")
        else:
            self.ocr_label.setText("OCR: unavailable")
            self.ocr_label.setStyleSheet("color: #ffb0b0;")
        self.ocr_label.setToolTip(message)

    def _check_ocr(self, refresh: bool = False) -> tuple[bool, str]:
        if refresh:
            clear_cache()
        language = self.session.language if self.session is not None else "mya"
        self._ocr_status = OcrEngine(lang=language).available()
        self._update_ocr_label()
        return self._ocr_status

    def _confirm_discard(self) -> bool:
        self.result_panel.flush_pending_edit()
        if not self.dirty or self.session is None:
            return True
        answer = QMessageBox.question(
            self,
            "Unsaved changes",
            "The current project has unsaved changes. Save before continuing?",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
            QMessageBox.Save,
        )
        if answer == QMessageBox.Cancel:
            return False
        if answer == QMessageBox.Save:
            return self._save_project(False)
        return True

    def open_pdf(self) -> None:
        if self.worker is not None or not self._confirm_discard():
            return
        start_dir = str(Path(self.session.pdf_path).parent) if self.session else str(PROJECT_ROOT)
        path, _selected = QFileDialog.getOpenFileName(self, "Open PDF", start_dir, "PDF files (*.pdf)")
        if not path:
            return
        try:
            page_count = self.pdf.open(path)
        except Exception as exc:
            QMessageBox.critical(self, "Could not open PDF", str(exc))
            return
        self.session = ProjectSession.create(path, page_count)
        self.session.dpi = int(self.dpi_combo.currentText())
        self.session_path = None
        self.dirty = False
        self.current_index = None
        self.doc_label.setText(f"{self.session.name} · {page_count} pages")
        self.page_list.set_pages(self.session.pages)
        self.result_panel.clear()
        self.canvas.clear()
        self._update_summary()
        self._update_actions()
        self._update_title()
        self.statusBar().showMessage(f"Opened {Path(path).name} · {page_count} pages", 6000)
        if page_count:
            self.page_list.select_page(0)

    def open_project(self) -> None:
        if self.worker is not None or not self._confirm_discard():
            return
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        path, _selected = QFileDialog.getOpenFileName(
            self, "Open project", str(SESSIONS_DIR), "Project files (*.json)"
        )
        if not path:
            return
        try:
            session = ProjectSession.load(path)
        except Exception as exc:
            QMessageBox.critical(self, "Could not open project", str(exc))
            return
        if not Path(session.pdf_path).is_file():
            QMessageBox.critical(
                self,
                "Missing PDF",
                f"The project references a PDF that was not found:\n{session.pdf_path}",
            )
            return
        try:
            self.pdf.open(session.pdf_path)
        except Exception as exc:
            QMessageBox.critical(self, "Could not open PDF", str(exc))
            return
        for page in session.pages:
            if page.status == STATUS_READING:
                page.status = STATUS_NOT_READ
        self.session = session
        self.session_path = Path(path)
        self.dirty = False
        self.current_index = None
        self.dpi_combo.setCurrentText(str(session.dpi))
        self.doc_label.setText(f"{session.name} · {session.page_count} pages")
        self.page_list.set_pages(session.pages)
        self.result_panel.clear()
        self.canvas.clear()
        self._update_summary()
        self._update_actions()
        self._update_title()
        self.statusBar().showMessage(f"Loaded project {Path(path).name}", 6000)
        if session.pages:
            self.page_list.select_page(0)

    def _save_project(self, save_as: bool) -> bool:
        if self.session is None:
            return False
        self.result_panel.flush_pending_edit()
        if save_as or self.session_path is None:
            SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
            default = SESSIONS_DIR / f"{exporter.safe_stem(self.session.name)}-{_timestamp()}.json"
            path, _selected = QFileDialog.getSaveFileName(
                self, "Save project", str(default), "Project files (*.json)"
            )
            if not path:
                return False
            if not path.lower().endswith(".json"):
                path = f"{path}.json"
            self.session_path = Path(path)
        try:
            self.session.save(self.session_path)
        except Exception as exc:
            QMessageBox.critical(self, "Could not save project", str(exc))
            return False
        self.dirty = False
        self._update_title()
        self.statusBar().showMessage(f"Saved project to {self.session_path}", 6000)
        return True

    def export_document(self, suffix: str) -> None:
        if self.session is None:
            return
        self.result_panel.flush_pending_edit()
        variant = next(
            (item for item in exporter.export_variants() if item[1] == suffix),
            None,
        )
        if variant is None:
            return
        filter_text, extension, function = variant
        EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
        default = EXPORTS_DIR / f"{exporter.safe_stem(self.session.name)}.{extension}"
        path, _selected = QFileDialog.getSaveFileName(
            self, f"Export {extension.upper()}", str(default), filter_text
        )
        if not path:
            return
        if not path.lower().endswith(f".{extension}"):
            path = f"{path}.{extension}"
        try:
            written = function(self.session, path)
        except Exception as exc:
            QMessageBox.critical(self, "Export failed", str(exc))
            return
        self.statusBar().showMessage(f"Exported to {written}", 7000)

    def _show_page(self, index: int) -> None:
        if self.session is None or not 0 <= index < len(self.session.pages):
            return
        self.result_panel.flush_pending_edit()
        self.current_index = index
        self._refresh_page_view(index)
        self._update_actions()

    def _refresh_page_view(self, index: int) -> None:
        if self.session is None or not 0 <= index < len(self.session.pages):
            return
        page = self.session.pages[index]
        total = len(self.session.pages)
        self.canvas.load_page(self.pdf, page, total)
        self.result_panel.set_page(page, index + 1, total)

    def _on_block_clicked(self, index: int) -> None:
        if self.session is None or self.current_index is None:
            return
        page = self.session.pages[self.current_index]
        if not 0 <= index < len(page.blocks):
            return
        block = page.blocks[index]
        block.skipped = not block.skipped
        self.result_panel.flush_pending_edit()
        self.canvas.update_block_styles(page)
        self.canvas.select_block(index)
        self.canvas.update_header(page, len(self.session.pages))
        self.result_panel.refresh(page)
        self.result_panel.highlight_block(index)
        self.page_list.update_page(page)
        self.session.touch()
        self.dirty = True
        self._update_summary()
        self._update_title()

    def _on_page_status_change(self, index: int, status: str) -> None:
        if self.session is None or not 0 <= index < len(self.session.pages):
            return
        page = self.session.pages[index]
        if status == STATUS_SKIPPED:
            page.status = STATUS_SKIPPED
            page.error = "Marked as skipped by the user."
        elif status == STATUS_NOT_READ:
            page.status = STATUS_NOT_READ
            page.source_mode = ""
            page.blocks = []
            page.text = None
            page.confidence = None
            page.error = None
            page.processed_at = None
        else:
            return
        self.page_list.update_page(page)
        self.session.touch()
        self.dirty = True
        self._update_summary()
        self._update_title()
        if self.current_index == index:
            if not self.result_panel.is_editing():
                self._refresh_page_view(index)
            else:
                self.canvas.update_block_styles(page)

    def _on_text_edited(self, _text: str) -> None:
        if self.session is None or self.current_index is None:
            return
        page = self.session.pages[self.current_index]
        self.dirty = True
        self.session.touch()
        self.page_list.update_page(page)
        self.canvas.update_header(page, len(self.session.pages))
        self._update_summary()
        self._update_title()

    def _on_dpi_changed(self, value: str) -> None:
        try:
            dpi = int(value)
        except (TypeError, ValueError):
            return
        if self.session is not None:
            if self.session.dpi != dpi:
                self.session.dpi = dpi
                self.dirty = True
                self._update_title()

    def read_all(self) -> None:
        if self.session is None or self.worker is not None:
            return
        indices = [
            page.page_index for page in self.session.pages if page.status != STATUS_DONE
        ]
        if not indices:
            answer = QMessageBox.question(
                self,
                "Read all pages",
                "Every page already has text. Re-read all pages?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return
            indices = [page.page_index for page in self.session.pages]
        self._start_worker(indices, force_ocr=False)

    def read_selected(self) -> None:
        if self.session is None or self.worker is not None:
            return
        indices = self.page_list.selected_indexes()
        if not indices:
            self.statusBar().showMessage("Select one or more pages in the list first.", 5000)
            return
        self._start_worker(indices, force_ocr=False)

    def reocr_current(self) -> None:
        if self.session is None or self.worker is not None or self.current_index is None:
            return
        ok, message = self._check_ocr(True)
        if not ok:
            QMessageBox.information(
                self,
                "OCR is not available",
                f"{message}\n\nInstall Tesseract-OCR for Windows and place mya.traineddata "
                "inside its tessdata folder, then try again.",
            )
            return
        self._start_worker([self.current_index], force_ocr=True)

    def _start_worker(self, indices: list[int], force_ocr: bool) -> None:
        if self.session is None or self.worker is not None or not indices:
            return
        if not self.pdf.is_open:
            try:
                self.pdf.open(self.session.pdf_path)
            except Exception as exc:
                QMessageBox.critical(self, "Could not open PDF", str(exc))
                return
        dpi = int(self.dpi_combo.currentText())
        self.session.dpi = dpi
        worker = HybridPdfWorker(
            self.pdf.path or self.session.pdf_path,
            indices,
            dpi=dpi,
            language=self.session.language,
            force_ocr=force_ocr,
            min_direct_chars=20,
            parent=self,
        )
        worker.page_started.connect(self._on_page_started)
        worker.page_done.connect(self._on_page_done)
        worker.progress_updated.connect(self._on_progress)
        worker.message.connect(self._on_worker_message)
        worker.failed.connect(self._on_worker_failed)
        worker.finished.connect(self._on_worker_finished)
        self.worker = worker
        self._update_actions()
        self.btn_pause.setText("Pause")
        self.progress_bar.setRange(0, len(indices))
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(True)
        mode = "Re-OCR" if force_ocr else "Reading"
        self.statusBar().showMessage(f"{mode} {len(indices)} page(s)…")
        worker.start()

    def _on_page_started(self, index: int) -> None:
        if self.session is None or not 0 <= index < len(self.session.pages):
            return
        page = self.session.pages[index]
        page.status = STATUS_READING
        self.page_list.update_page(page)
        if self.current_index == index:
            self.canvas.update_header(page, len(self.session.pages))

    def _on_page_done(self, index: int, record) -> None:
        if self.session is None or not 0 <= index < len(self.session.pages):
            return
        previous = self.session.pages[index]
        if previous.text is not None and record.text is None:
            record.text = previous.text
        self.session.pages[index] = record
        self.session.touch()
        self.page_list.update_page(record)
        self.dirty = True
        if self.current_index == index and not self.result_panel.is_editing():
            self._refresh_page_view(index)
        self._update_summary()
        self._update_title()

    def _on_progress(self, done: int, total: int) -> None:
        self.progress_bar.setRange(0, max(total, 1))
        self.progress_bar.setValue(done)

    def _on_worker_message(self, message: str) -> None:
        self.ocr_label.setToolTip(message)
        self.statusBar().showMessage(message, 9000)

    def _on_worker_failed(self, message: str) -> None:
        QMessageBox.critical(self, "Processing failed", message)

    def _on_worker_finished(self) -> None:
        worker = self.worker
        self.worker = None
        if worker is not None:
            worker.deleteLater()
        self.progress_bar.setVisible(False)
        self.progress_bar.setValue(0)
        self.statusBar().showMessage("Processing finished.", 5000)
        self._update_actions()
        self._update_summary()
        if self.session is not None:
            self.session.touch()

    def toggle_pause(self) -> None:
        if self.worker is None:
            return
        if self.worker.is_paused:
            self.worker.resume()
            self.statusBar().showMessage("Resumed processing.", 4000)
        else:
            self.worker.pause()
            self.statusBar().showMessage("Pausing after the current page…", 4000)
        self._update_actions()

    def stop_processing(self) -> None:
        if self.worker is None:
            return
        self.worker.stop()
        self.statusBar().showMessage("Stopping after the current page…", 4000)

    def closeEvent(self, event) -> None:
        if not self._confirm_discard():
            event.ignore()
            return
        if self.worker is not None:
            self.worker.stop()
            if not self.worker.wait(4000):
                self.worker.terminate()
                self.worker.wait(1500)
        self.pdf.close()
        event.accept()

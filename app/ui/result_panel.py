"""Right pane: block-numbered Read view, live Edit text tab, and HTML preview."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..core.exporter import build_page_html
from ..models.document_model import (
    PageRecord,
    STATUS_DONE,
    STATUS_ERROR,
    STATUS_SKIPPED,
)
from ..utils import text_helper

_WRAPPER_OPEN = (
    "<div style=\"font-family:'Myanmar Text','Padauk','Segoe UI';"
    " font-size:11pt; color:#e8e9ec; line-height:1.7;\">"
)
_WRAPPER_CLOSE = "</div>"


class ResultPanel(QWidget):
    """Displays and edits the selected page's extracted text."""

    text_edited = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("Panel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.setContentsMargins(2, 0, 2, 0)
        title = QLabel("PAGE TEXT")
        title.setObjectName("PanelHeader")
        self.page_label = QLabel("")
        self.page_label.setObjectName("Muted")
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.page_label)
        layout.addLayout(header)

        self.tabs = QTabWidget()
        self.read_view = QTextBrowser()
        self.read_view.setObjectName("ReadView")
        self.read_view.setOpenLinks(False)
        self.edit_view = QPlainTextEdit()
        self.edit_view.setPlaceholderText("Select a page to edit its text…")
        self.edit_view.setTabChangesFocus(True)
        self.html_view = QTextBrowser()
        self.html_view.setObjectName("HtmlView")
        self.tabs.addTab(self.read_view, "Read")
        self.tabs.addTab(self.edit_view, "Edit text")
        self.tabs.addTab(self.html_view, "HTML")
        layout.addWidget(self.tabs, 1)

        self.status_label = QLabel("Select a page to view extracted text.")
        self.status_label.setObjectName("Muted")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self._page: Optional[PageRecord] = None
        self._loading = False
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(250)
        self._debounce.timeout.connect(self._emit_edit)
        self.edit_view.textChanged.connect(self._on_text_changed)
        self._set_tabs_enabled(False)

    def _set_tabs_enabled(self, enabled: bool) -> None:
        self.tabs.setEnabled(enabled)
        if not enabled:
            self.read_view.clear()
            self.html_view.clear()
            self.edit_view.blockSignals(True)
            self.edit_view.clear()
            self.edit_view.blockSignals(False)

    def set_page(self, page: PageRecord, page_number: int, total_pages: int) -> None:
        self._page = page
        self.page_label.setText(f"Page {page_number} of {total_pages}")
        self._set_tabs_enabled(True)
        self._populate(page, page_number)

    def clear(self) -> None:
        self._debounce.stop()
        self._page = None
        self.page_label.setText("")
        self.status_label.setText("Select a page to view extracted text.")
        self._set_tabs_enabled(False)

    def refresh(self, page: Optional[PageRecord] = None) -> None:
        if self._page is None:
            return
        target = page or self._page
        self._page = target
        self._populate(target, target.page_index + 1)

    def is_editing(self) -> bool:
        return self.edit_view.hasFocus() or self._debounce.isActive()

    def flush_pending_edit(self) -> None:
        if self._debounce.isActive():
            self._debounce.stop()
            self._emit_edit()

    def _populate(self, page: PageRecord, page_number: int) -> None:
        self._loading = True
        self.read_view.setHtml(self._read_html(page))
        self.edit_view.setPlainText(page.effective_text())
        self.html_view.setHtml(build_page_html(page, page_number))
        self._update_status(page)
        self._loading = False

    def _read_html(self, page: PageRecord) -> str:
        if page.text is not None:
            body = (
                "<p style=\"margin:0 0 10px 0;\">"
                "<span style=\"color:#e2b04a;font-weight:600;font-size:9pt;\">EDITED</span>"
                "</p>"
                f"<p>{text_helper.text_to_html(page.text)}</p>"
            )
            return f"{_WRAPPER_OPEN}{body}{_WRAPPER_CLOSE}"
        if page.status == STATUS_SKIPPED:
            message = "This page was skipped. Right-click the page to restore it."
            return f"{_WRAPPER_OPEN}<p style=\"color:#9da1aa;\">{message}</p>{_WRAPPER_CLOSE}"
        if not page.blocks:
            if page.status == STATUS_ERROR:
                message = "This page could not be read."
            else:
                message = "This page has not been read yet."
            return f"{_WRAPPER_OPEN}<p style=\"color:#9da1aa;\">{message}</p>{_WRAPPER_CLOSE}"

        paragraphs = []
        for block in page.blocks:
            number = f"[{block.index + 1}]"
            content = text_helper.text_to_html(block.text)
            if block.skipped:
                paragraphs.append(
                    "<p style=\"margin:0 0 14px 0;\">"
                    f"<a name=\"block-{block.index}\"></a>"
                    "<span style=\"color:#8d9199;font-weight:600;font-size:9pt;\">"
                    f"{number} SKIPPED</span>"
                    f"<br/><span style=\"color:#8d9199;text-decoration:line-through;\">{content}</span></p>"
                )
            else:
                paragraphs.append(
                    "<p style=\"margin:0 0 14px 0;\">"
                    f"<a name=\"block-{block.index}\"></a>"
                    f"<span style=\"color:#e2b04a;font-weight:600;font-size:9pt;\">{number}</span>"
                    f"<br/>{content}</p>"
                )
        return f"{_WRAPPER_OPEN}{''.join(paragraphs)}{_WRAPPER_CLOSE}"

    def _update_status(self, page: PageRecord) -> None:
        if page.text is not None:
            self.status_label.setText("Edited text · exports will use your changes")
            self.status_label.setToolTip("")
            return
        if page.status == STATUS_DONE:
            source = page.source_mode or "Ready"
            parts = [source, f"{page.block_count} blocks"]
            if page.skipped_count:
                parts.append(f"{page.skipped_count} skipped")
            if page.source_mode == "OCR" and page.confidence is not None:
                parts.append(f"{page.confidence:.1f}% confidence")
            self.status_label.setText(" · ".join(parts))
            self.status_label.setToolTip("")
        elif page.status == STATUS_SKIPPED:
            self.status_label.setText("Skipped · exports omit this page's text")
            self.status_label.setToolTip(page.error or "")
        elif page.status == STATUS_ERROR:
            message = page.error or "Unknown OCR error."
            self.status_label.setText(f"Error · {message[:160]}")
            self.status_label.setToolTip(message)
        else:
            self.status_label.setText("Not read yet · run Read All or Re-OCR this page")
            self.status_label.setToolTip("")

    def _on_text_changed(self) -> None:
        if self._loading or self._page is None:
            return
        self._debounce.start()

    def _emit_edit(self) -> None:
        if self._page is None:
            return
        text = self.edit_view.toPlainText()
        if self._page.text == text:
            return
        self._page.text = text
        if text.strip() and self._page.status != STATUS_DONE:
            self._page.status = STATUS_DONE
            self._page.error = None
        self.read_view.setHtml(self._read_html(self._page))
        self.html_view.setHtml(build_page_html(self._page, self._page.page_index + 1))
        self._update_status(self._page)
        self.text_edited.emit(text)

    def highlight_block(self, index: int) -> None:
        if self._page is None:
            return
        if self._page.text is not None or self._page.status == STATUS_SKIPPED:
            return
        self.tabs.setCurrentWidget(self.read_view)
        self.read_view.scrollToAnchor(f"block-{index}")

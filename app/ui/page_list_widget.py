"""Left pane: page list with status badges, source tags, and block summaries."""

from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..models.document_model import (
    PageRecord,
    STATUS_DONE,
    STATUS_ERROR,
    STATUS_LABELS,
    STATUS_NOT_READ,
    STATUS_READING,
    STATUS_SKIPPED,
)

_BADGE_STYLES = {
    STATUS_NOT_READ: ("#2b2e36", "#9da1aa"),
    STATUS_READING: ("#3d2f12", "#f0bd57"),
    STATUS_DONE: ("#173023", "#7fdaa0"),
    STATUS_SKIPPED: ("#332c1a", "#d8b565"),
    STATUS_ERROR: ("#3a1d21", "#ff9494"),
}

_SOURCE_STYLES = {
    "Direct": ("#1c2b3c", "#9ec7ff"),
    "OCR": ("#382f16", "#e8c266"),
    "Manual": ("#2c2436", "#caa6f5"),
}


def badge_style(status: str) -> str:
    background, foreground = _BADGE_STYLES.get(status, _BADGE_STYLES[STATUS_NOT_READ])
    return (
        f"background-color: {background}; color: {foreground};"
        "border-radius: 8px; padding: 1px 8px; font-size: 11px; font-weight: 600;"
    )


def source_style(mode: str) -> str:
    background, foreground = _SOURCE_STYLES.get(mode, ("#262a31", "#a3a7b0"))
    return (
        f"background-color: {background}; color: {foreground};"
        "border-radius: 7px; padding: 1px 7px; font-size: 10px; font-weight: 600;"
    )


class PageItemWidget(QWidget):
    """One row: page number, status badge, source tag, and block summary."""

    def __init__(self, page: PageRecord) -> None:
        super().__init__()
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 4)
        layout.setSpacing(1)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)
        self.number = QLabel()
        self.number.setObjectName("PageNumber")
        self.badge = QLabel()
        self.badge.setAlignment(Qt.AlignCenter)
        self.badge.setFixedHeight(20)
        self.badge.setMinimumWidth(84)
        self.badge.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.source = QLabel()
        self.source.setAlignment(Qt.AlignCenter)
        self.source.setFixedHeight(20)
        self.source.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.count = QLabel()
        self.count.setObjectName("Muted")
        top.addWidget(self.number, 0, Qt.AlignVCenter)
        top.addWidget(self.badge, 0, Qt.AlignVCenter)
        top.addWidget(self.source, 0, Qt.AlignVCenter)
        top.addStretch(1)
        layout.addLayout(top)
        layout.addWidget(self.count)
        self.update_from(page)

    def _summary(self, page: PageRecord) -> str:
        if page.status in (STATUS_DONE, STATUS_READING):
            if page.text is not None:
                return "edited text"
            if page.status != STATUS_DONE and page.block_count == 0:
                return "reading…"
            summary = f"{page.block_count} blocks" if page.block_count else "0 blocks"
            if page.skipped_count:
                summary += f" • {page.skipped_count} skipped"
            return summary
        if page.status == STATUS_SKIPPED:
            return "skipped"
        if page.status == STATUS_ERROR:
            return "error"
        return "—"

    def update_from(self, page: PageRecord) -> None:
        self.number.setText(f"Page {page.page_index + 1}")
        self.badge.setText(STATUS_LABELS.get(page.status, page.status))
        self.badge.setStyleSheet(badge_style(page.status))
        mode = page.source_mode
        if page.text is not None and not mode:
            mode = "Manual"
        if mode:
            self.source.setText(mode)
            self.source.setStyleSheet(source_style(mode))
            self.source.setVisible(True)
        else:
            self.source.clear()
            self.source.setVisible(False)
        self.count.setText(self._summary(page))
        self.badge.setToolTip(page.error or "")
        self.source.setToolTip(f"Source: {mode}" if mode else "")
        if page.status == STATUS_NOT_READ:
            self.number.setStyleSheet("color: #c7c9d1; font-weight: 600;")
        else:
            self.number.setStyleSheet("color: #f0e6cf; font-weight: 600;")


class PageListWidget(QWidget):
    """Scrollable page sidebar with selection and status context actions."""

    page_selected = Signal(int)
    page_status_change = Signal(int, str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("Panel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.setContentsMargins(2, 0, 2, 0)
        title = QLabel("PAGES")
        title.setObjectName("PanelHeader")
        self.count_label = QLabel("0 pages")
        self.count_label.setObjectName("Muted")
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.count_label)
        layout.addLayout(header)

        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setSpacing(2)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.currentRowChanged.connect(self._on_current_row)
        self.list.customContextMenuRequested.connect(self._on_context_menu)
        layout.addWidget(self.list, 1)

        self._widgets: List[PageItemWidget] = []

    def set_pages(self, pages: List[PageRecord]) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        self._widgets.clear()
        for page in pages:
            item = QListWidgetItem(self.list)
            item.setData(Qt.UserRole, page.page_index)
            item.setSizeHint(QSize(0, 58))
            widget = PageItemWidget(page)
            self.list.setItemWidget(item, widget)
            self._widgets.append(widget)
        self.list.blockSignals(False)
        self.count_label.setText(f"{len(pages)} pages")

    def clear(self) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        self.list.blockSignals(False)
        self._widgets.clear()
        self.count_label.setText("0 pages")

    def update_page(self, page: PageRecord) -> None:
        if 0 <= page.page_index < len(self._widgets):
            self._widgets[page.page_index].update_from(page)

    def current_index(self) -> Optional[int]:
        row = self.list.currentRow()
        return row if row >= 0 else None

    def selected_indexes(self) -> List[int]:
        return sorted({index.row() for index in self.list.selectedIndexes()})

    def select_page(self, index: int) -> None:
        if 0 <= index < self.list.count():
            self.list.setCurrentRow(index)
            item = self.list.item(index)
            if item is not None:
                self.list.scrollToItem(item, QAbstractItemView.PositionAtCenter)

    def _on_current_row(self, row: int) -> None:
        if row >= 0:
            self.page_selected.emit(row)

    def _on_context_menu(self, position) -> None:
        item = self.list.itemAt(position)
        if item is None:
            return
        self.list.setCurrentItem(item)
        index = item.row()
        menu = QMenu(self)
        action_skip = menu.addAction("Mark as Skipped")
        action_not_read = menu.addAction("Mark as Not read yet")
        chosen = menu.exec(self.list.viewport().mapToGlobal(position))
        if chosen is action_skip:
            self.page_status_change.emit(index, STATUS_SKIPPED)
        elif chosen is action_not_read:
            self.page_status_change.emit(index, STATUS_NOT_READ)

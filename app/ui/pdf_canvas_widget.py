"""Center pane: PDF page canvas with clickable, skip-toggleable block overlays."""

from __future__ import annotations

from typing import Dict, Optional

from PIL import Image
from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QGraphicsItemGroup,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from ..core.pdf_service import PdfService
from ..models.document_model import (
    PageRecord,
    STATUS_DONE,
    STATUS_ERROR,
    STATUS_SKIPPED,
)

_NORMAL_PEN = QColor(226, 176, 74, 210)
_NORMAL_BRUSH = QColor(226, 176, 74, 30)
_SELECTED_PEN = QColor(120, 200, 255, 255)
_SELECTED_BRUSH = QColor(120, 200, 255, 60)
_SKIPPED_PEN = QColor(140, 144, 152, 230)
_SKIPPED_BRUSH = QColor(140, 144, 152, 18)
_LABEL_COLOR = QColor(138, 90, 0)
_SKIPPED_LABEL_COLOR = QColor(110, 112, 120)


def pil_to_qimage(image: Image.Image) -> QImage:
    """Convert a Pillow RGB image into an owning QImage."""
    if image.mode != "RGB":
        image = image.convert("RGB")
    data = image.tobytes("raw", "RGB")
    qimage = QImage(data, image.width, image.height, image.width * 3, QImage.Format_RGB888)
    return qimage.copy()


class _CanvasView(QGraphicsView):
    """Graphics view that reports block clicks and resize events."""

    block_clicked = Signal(int)
    resized = Signal()

    def __init__(self, scene: QGraphicsScene, parent: Optional[QWidget] = None) -> None:
        super().__init__(scene, parent)
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setFrameShape(QFrame.NoFrame)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setObjectName("CanvasView")

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            item = self.itemAt(event.pos())
            while item is not None:
                value = item.data(0)
                if isinstance(value, int):
                    self.block_clicked.emit(value)
                    break
                item = item.parentItem()
        super().mousePressEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.resized.emit()


class PdfCanvasWidget(QWidget):
    """Renders the selected page, fitted to width, with block overlays."""

    block_clicked = Signal(int)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("Panel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header.setObjectName("PanelHeaderBar")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(12, 8, 12, 8)
        header_layout.setSpacing(10)
        self.title = QLabel("No page")
        self.title.setObjectName("CanvasTitle")
        self.meta = QLabel("")
        self.meta.setObjectName("Muted")
        self.show_blocks = QCheckBox("Show blocks")
        self.show_blocks.setChecked(True)
        header_layout.addWidget(self.title)
        header_layout.addWidget(self.meta)
        header_layout.addStretch(1)
        header_layout.addWidget(self.show_blocks)
        layout.addWidget(header)

        self.scene = QGraphicsScene(self)
        self.view = _CanvasView(self.scene, self)
        layout.addWidget(self.view, 1)

        self._pixmap_item = None
        self._overlay_group: Optional[QGraphicsItemGroup] = None
        self._rects: Dict[int, QGraphicsRectItem] = {}
        self._labels: Dict[int, QGraphicsSimpleTextItem] = {}
        self._page: Optional[PageRecord] = None
        self._selected: Optional[int] = None
        self._scale = 1.0

        self.show_blocks.toggled.connect(self._apply_visibility)
        self.view.block_clicked.connect(self.block_clicked)
        self.view.resized.connect(self._fit)
        self._show_placeholder("Open a PDF to begin.")

    def _show_placeholder(self, message: str) -> None:
        self.view.resetTransform()
        self.scene.clear()
        self._pixmap_item = None
        self._overlay_group = None
        self._rects.clear()
        self._labels.clear()
        self._page = None
        self._selected = None
        text = self.scene.addSimpleText(message)
        text.setBrush(QColor("#7c7f88"))
        text.setFont(QFont("Segoe UI", 11))
        rect = text.boundingRect()
        text.setPos(-rect.width() / 2, -rect.height() / 2)
        self.scene.setSceneRect(rect.adjusted(-20, -20, 20, 20))
        self.scene.update()

    def clear(self) -> None:
        self.title.setText("No page")
        self.meta.setText("")
        self._show_placeholder("Open a PDF to begin.")

    def load_page(self, service: PdfService, page: PageRecord, total_pages: int) -> None:
        """Render a page image and rebuild its block overlays."""
        if not service.is_open:
            self.title.setText(f"Page {page.page_index + 1}")
            self.meta.setText("")
            self._show_placeholder("The PDF for this session is not available.")
            return
        try:
            image = service.render_page(page.page_index, dpi=144)
            _x0, _y0, rect_w, _rect_h = service.page_rect(page.page_index)
        except Exception as exc:
            self.title.setText(f"Page {page.page_index + 1}")
            self.meta.setText("")
            self._show_placeholder(f"Could not render this page:\n{exc}")
            return

        pixmap = QPixmap.fromImage(pil_to_qimage(image))
        self.scene.clear()
        self._rects.clear()
        self._labels.clear()
        self._selected = None
        self._page = page
        self._pixmap_item = self.scene.addPixmap(pixmap)
        self._pixmap_item.setZValue(0)
        self.scene.setSceneRect(0, 0, pixmap.width(), pixmap.height())
        self._scale = pixmap.width() / rect_w if rect_w else 1.0
        self._build_overlays(page)
        self._apply_visibility()
        self._update_header(page, total_pages)
        QTimer.singleShot(0, self._fit)

    def _build_overlays(self, page: PageRecord) -> None:
        if not page.blocks:
            self._overlay_group = None
            return
        group = QGraphicsItemGroup()
        group.setZValue(5)
        self.scene.addItem(group)
        scale = self._scale
        label_font = QFont("Segoe UI", 7)
        for block in page.blocks:
            x0, y0, x1, y1 = block.rect
            left = x0 * scale
            top = y0 * scale
            width = max((x1 - x0) * scale, 2.0)
            height = max((y1 - y0) * scale, 2.0)
            item = QGraphicsRectItem(left, top, width, height)
            item.setData(0, block.index)
            item.setToolTip(block.text[:240])
            group.addToGroup(item)
            label = QGraphicsSimpleTextItem(str(block.index + 1), item)
            label.setFont(label_font)
            label.setPos(3, 1)
            self._rects[block.index] = item
            self._labels[block.index] = label
            self._style_block(block)
        self._overlay_group = group

    def _style_block(self, block) -> None:
        """Apply normal, skipped, or selected styling to one block overlay."""
        rect = self._rects.get(block.index)
        label = self._labels.get(block.index)
        if rect is None:
            return
        page_skipped = self._page is not None and self._page.status == STATUS_SKIPPED
        skipped = block.skipped or page_skipped
        if self._selected == block.index:
            pen = QPen(_SELECTED_PEN, 2.0)
            pen.setCosmetic(True)
            rect.setPen(pen)
            rect.setBrush(_SELECTED_BRUSH)
            rect.setZValue(6)
        elif skipped:
            pen = QPen(_SKIPPED_PEN, 1.0, Qt.DashLine)
            pen.setCosmetic(True)
            rect.setPen(pen)
            rect.setBrush(_SKIPPED_BRUSH)
            rect.setZValue(4)
        else:
            pen = QPen(_NORMAL_PEN, 1.2)
            pen.setCosmetic(True)
            rect.setPen(pen)
            rect.setBrush(_NORMAL_BRUSH)
            rect.setZValue(5)
        if label is not None:
            label.setBrush(_SKIPPED_LABEL_COLOR if skipped else _LABEL_COLOR)
        rect.setToolTip((block.text[:220] + (" (skipped)" if skipped else "")) if block.text else "")

    def update_block_styles(self, page: Optional[PageRecord] = None) -> None:
        """Re-style overlays after skipped flags or page status changes."""
        target = page or self._page
        if target is None:
            return
        self._page = target
        for block in target.blocks:
            self._style_block(block)

    def _apply_visibility(self) -> None:
        if self._overlay_group is not None:
            self._overlay_group.setVisible(self.show_blocks.isChecked())

    def _update_header(self, page: PageRecord, total_pages: int) -> None:
        self.title.setText(f"Page {page.page_index + 1} of {total_pages}")
        parts = []
        if page.status == STATUS_DONE:
            source = page.source_mode or ("Manual" if page.text is not None else "Ready")
            parts.append(source)
            parts.append(f"{page.block_count} blocks")
            if page.skipped_count:
                parts.append(f"{page.skipped_count} skipped")
            if page.confidence is not None and page.source_mode == "OCR":
                parts.append(f"{page.confidence:.1f}% confidence")
            if page.text is not None:
                parts.append("edited")
        elif page.status == STATUS_SKIPPED:
            parts.append("Skipped")
        elif page.status == STATUS_ERROR:
            parts.append("Error")
        else:
            parts.append("Not read yet")
        self.meta.setText(" · ".join(parts))
        self.meta.setToolTip(page.error or "")

    def update_header(self, page: PageRecord, total_pages: int) -> None:
        if self._page is not None and self._page.page_index == page.page_index:
            self._page = page
            self._update_header(page, total_pages)

    def select_block(self, index: int) -> None:
        """Select and highlight one block, refreshing previous styling."""
        previous = self._selected
        blocks = {item.index: item for item in (self._page.blocks if self._page else [])}
        self._selected = index if index in self._rects else None
        if previous is not None and previous in blocks:
            self._style_block(blocks[previous])
        block = blocks.get(index)
        if block is not None:
            self._style_block(block)
        else:
            self._selected = None

    def set_blocks_visible(self, visible: bool) -> None:
        self.show_blocks.setChecked(visible)

    def _fit(self) -> None:
        if self._pixmap_item is None:
            return
        rect = self.scene.sceneRect()
        if rect.width() <= 0:
            return
        available = max(self.view.viewport().width() - 2, 80)
        scale = available / rect.width()
        self.view.setTransform(QTransform.fromScale(scale, scale))

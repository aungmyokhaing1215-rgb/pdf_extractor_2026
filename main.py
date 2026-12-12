from __future__ import annotations

import sys

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QStyleFactory

from app.ui.main_window import MainWindow

DARK_QSS = """
QMainWindow, QDialog {
    background-color: #18191c;
}
QWidget {
    color: #e8e9ec;
    font-family: "Segoe UI", "Myanmar Text", "Padauk";
    font-size: 13px;
}
QMenuBar {
    background-color: #212328;
    border-bottom: 1px solid #34373f;
    padding: 2px 6px;
}
QMenuBar::item {
    background: transparent;
    padding: 5px 10px;
    border-radius: 4px;
}
QMenuBar::item:selected {
    background-color: #2c2c35;
}
QMenu {
    background-color: #25272d;
    border: 1px solid #3a3e47;
    border-radius: 6px;
    padding: 5px;
}
QMenu::item {
    padding: 6px 26px 6px 14px;
    border-radius: 4px;
}
QMenu::item:selected {
    background-color: #33332a;
    color: #f3d58a;
}
QMenu::separator {
    height: 1px;
    margin: 5px 8px;
    background-color: #3a3e47;
}
QWidget#TopBar {
    background-color: #212328;
    border-bottom: 1px solid #34373f;
}
QLabel#AppTitle {
    color: #f3e9cf;
    font-size: 16px;
    font-weight: 700;
}
QLabel#DocLabel {
    color: #9ca0a9;
    font-size: 11px;
}
QLabel#PanelHeader {
    color: #9ca0a9;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 1px;
}
QLabel#Muted, QLabel#SummaryLabel {
    color: #9ca0a9;
    font-size: 12px;
}
QLabel#OcrLabel {
    color: #9ca0a9;
    font-size: 12px;
    padding-left: 10px;
}
QLabel#CanvasTitle {
    color: #f3e9cf;
    font-size: 13px;
    font-weight: 600;
}
QLabel#PageNumber {
    color: #d8d8df;
    font-size: 12px;
}
QWidget#Panel {
    background-color: #212328;
    border: 1px solid #34373f;
    border-radius: 10px;
}
QWidget#PanelHeaderBar {
    background-color: #25272d;
    border-bottom: 1px solid #34373f;
    border-top-left-radius: 10px;
    border-top-right-radius: 10px;
}
QPushButton {
    background-color: #2b2e36;
    color: #e8e9ec;
    border: 1px solid #3a3e47;
    border-radius: 6px;
    padding: 6px 13px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #2e2e38;
    border-color: #454552;
}
QPushButton:pressed {
    background-color: #222229;
}
QPushButton:disabled {
    color: #66666f;
    background-color: #25272d;
    border-color: #34373f;
}
QPushButton#Primary {
    background-color: #e2b04a;
    color: #1d1707;
    border-color: #e2b04a;
    font-weight: 700;
}
QPushButton#Primary:hover {
    background-color: #ecc068;
    border-color: #ecc068;
}
QPushButton#Primary:disabled {
    background-color: #514528;
    color: #8e846d;
    border-color: #514528;
}
QPushButton#Danger {
    background-color: #3a2024;
    color: #ff9d9d;
    border-color: #573036;
}
QPushButton#Danger:hover {
    background-color: #47262b;
    border-color: #6c3a42;
}
QPushButton#Danger:disabled {
    color: #7c5a5e;
    background-color: #281a1d;
    border-color: #38252a;
}
QToolButton {
    background-color: #2b2e36;
    color: #e8e9ec;
    border: 1px solid #3a3e47;
    border-radius: 6px;
    padding: 6px 12px;
    font-weight: 500;
}
QToolButton:hover {
    background-color: #2e2e38;
}
QToolButton::menu-indicator {
    image: none;
}
QToolButton:disabled {
    color: #66666f;
    background-color: #25272d;
    border-color: #34373f;
}
QComboBox {
    background-color: #2b2e36;
    border: 1px solid #3a3e47;
    border-radius: 6px;
    padding: 5px 8px;
}QComboBox:hover {
    border-color: #4a4a58;
}
QComboBox::drop-down {
    border: none;
    width: 18px;
}
QComboBox QAbstractItemView {
    background-color: #25272d;
    border: 1px solid #3a3e47;
    selection-background-color: #3c3726;
    selection-color: #f3d58a;
    outline: 0;
}
QCheckBox {
    color: #b9b9c2;
    spacing: 6px;
}
QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border-radius: 4px;
    border: 1px solid #4a4a58;
    background-color: #16161b;
}
QCheckBox::indicator:checked {
    background-color: #e2b04a;
    border-color: #e2b04a;
}
QProgressBar {
    background-color: #18191c;
    border: 1px solid #3a3e47;
    border-radius: 6px;
    color: #e8e9ec;
    font-size: 11px;
    text-align: center;
    min-height: 18px;
}
QProgressBar::chunk {
    background-color: #e2b04a;
    border-radius: 5px;
}
QListWidget {
    background-color: #18191c;
    border: 1px solid #34373f;
    border-radius: 8px;
    padding: 4px;
    outline: 0;
}
QListWidget::item {
    border-radius: 6px;
    margin: 1px 0px;
    border: 1px solid transparent;
}
QListWidget::item:hover {
    background-color: #22232a;
}
QListWidget::item:selected {
    background-color: #35301f;
    border: 1px solid #6a5a2a;
}
QTabWidget::pane {
    background-color: #18191c;
    border: 1px solid #34373f;
    border-radius: 8px;
    top: -1px;
}
QTabBar::tab {
    background-color: #25272d;
    color: #9ca0a9;
    border: 1px solid #34373f;
    border-bottom: none;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    padding: 6px 14px;
    margin-right: 3px;
}
QTabBar::tab:selected {
    background-color: #18191c;
    color: #f0dfb3;
    border-color: #3b3b46;
}
QTabBar::tab:hover {
    color: #d7d7de;
}
QPlainTextEdit, QTextBrowser {
    background-color: #18191c;
    color: #e8e9ec;
    border: none;
    border-radius: 6px;
    padding: 8px;
    selection-background-color: #e2b04a;
    selection-color: #18191c;
}
QGraphicsView#CanvasView {
    background-color: #0f0f12;
    border: none;
}
QStatusBar {
    background-color: #212328;
    border-top: 1px solid #34373f;
    color: #9ca0a9;
}
QStatusBar QLabel {
    color: #9ca0a9;
}
QSplitter::handle {
    background-color: #24242b;
}
QSplitter::handle:hover {
    background-color: #3a3a45;
}
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #35353f;
    border-radius: 4px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: #474755;
}
QScrollBar:horizontal {
    background: transparent;
    height: 10px;
    margin: 2px;
}
QScrollBar::handle:horizontal {
    background: #35353f;
    border-radius: 4px;
    min-width: 28px;
}
QScrollBar::handle:horizontal:hover {
    background: #474755;
}
QScrollBar::add-line, QScrollBar::sub-line {
    width: 0px;
    height: 0px;
}
QScrollBar::add-page, QScrollBar::sub-page {
    background: transparent;
}
QToolTip {
    background-color: #25272d;
    color: #e8e9ec;
    border: 1px solid #3b3b46;
    padding: 5px;
}
"""


def _configure_font(app: QApplication) -> None:
    font = QFont("Segoe UI", 10)
    font.setFamilies(["Segoe UI", "Myanmar Text", "Padauk", "Noto Sans Myanmar"])
    app.setFont(font)


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Myanmar PDF Reader")
    app.setApplicationDisplayName("Myanmar PDF Reader")
    app.setOrganizationName("Offline Myanmar OCR")
    style = QStyleFactory.create("Fusion")
    if style is not None:
        app.setStyle(style)
    _configure_font(app)
    app.setStyleSheet(DARK_QSS)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

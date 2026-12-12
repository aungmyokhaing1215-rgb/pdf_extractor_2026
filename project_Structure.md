# Project Structure & Architecture

Offline Windows 10 desktop application for reading Myanmar PDFs. Digital PDFs are extracted
directly with PyMuPDF (`fitz` API), scanned or image-based pages are rendered with PyMuPDF and
recognized offline with Tesseract (`mya`) through `pytesseract`. The UI follows a 3-pane document
OCR reader/editor layout built with PySide6.

## Directory Layout

```text
myanmar_pdf_ocr/
├── main.py                        # Application entry point, QApplication & dark theme setup
├── requirements.txt               # Python dependencies (PySide6, pymupdf, pillow, pytesseract, pyinstaller)
├── README.md                      # Setup instructions (Tesseract mya.traineddata, .venv, running & building .exe)
├── project_Structure.md           # Architecture & module specification
├── app/
│   ├── __init__.py
│   ├── models/
│   │   ├── __init__.py
│   │   └── document_model.py      # Dataclasses for PageRecord, TextBlock, and ProjectSession
│   ├── core/
│   │   ├── __init__.py
│   │   ├── pdf_service.py         # PyMuPDF document loader, digital text detector, direct block extractor & pixmap renderer
│   │   ├── ocr_engine.py          # Offline Tesseract wrapper (mya), DPI scaling, optional preprocessing & block builder
│   │   ├── worker.py              # QThread hybrid batch processor supporting Pause, Resume, Stop & per-page Re-OCR
│   │   └── exporter.py            # Export session to TXT, Markdown, HTML, and JSON project state
│   ├── ui/
│   │   ├── __init__.py
│   │   ├── main_window.py         # Top control bar, 3-pane QSplitter, status summary & signals wiring
│   │   ├── page_list_widget.py    # Left sidebar: page list, status badges (Not read yet / Reading... / Done / Skipped) & block counts
│   │   ├── pdf_canvas_widget.py   # Center pane: PDF page canvas, Show blocks toggle & clickable block bounding boxes
│   │   └── result_panel.py        # Right pane: Read / Edit text / HTML tabs, block-numbered view & live text sync
│   └── utils/
│       ├── __init__.py
│       └── text_helper.py         # Whitespace cleanup, line joining & safe Myanmar Unicode normalization helpers
├── tessdata/
│   ├── mya.traineddata            # Local Tesseract language data (auto-detected)
│   └── LICENSE                    # tessdata_fast license
├── tests/
│   └── test_core.py               # unittest coverage for models, PDF/OCR parsing, and exports
└── data/
    └── sessions/                  # Saved JSON project/session files
```

## Module Specification

### `main.py`

Creates the `QApplication`, applies the Fusion style, installs the dark stylesheet, sets a font
family stack with Myanmar fallbacks (`Segoe UI`, `Myanmar Text`, `Padauk`), and shows
`MainWindow`.

### `app/models/document_model.py`

- `TextBlock`: `index`, `text`, `rect` (page-local PDF points as `x0, y0, x1, y1`), `skipped`,
  `source` (`digital`/`ocr`), optional `confidence`.
- `PageRecord`: `page_index`, `status`, `source_mode` (`"Direct"`/`"OCR"`/`""`), `blocks`,
  optional `text` (manual edit), `confidence`, `error`, `processed_at`. `effective_text()` returns
  manual text when present, otherwise non-skipped block text joined by blank lines; skipped pages
  and skipped blocks contribute no exported text.
- `ProjectSession`: PDF path, page records, language, DPI, created/updated timestamps.
  `save()`/`load()` persist the full session as JSON (`format_version` 1) and `stats()` powers the
  status summary including skipped-block counts.

Statuses: `not_read` (Not read yet), `reading` (Reading…), `done`, `skipped`, `error`.
Source modes: `Direct`, `OCR`, `""`. Status/source badges in the sidebar show both.

### `app/core/pdf_service.py`

`PdfService` (alias `PdfDocumentService`) owns a PyMuPDF document: open/close, page count, page
rectangle, `has_digital_text(min_chars=20, ...)` (non-whitespace character threshold),
`extract_digital_blocks()` (text blocks with page-local rectangles in reading order),
`normalize_image_blocks()` (OCR pixel rectangles → PDF points), and `render_page(dpi)` (Pillow RGB
image, DPI clamped so very large pages stay within a safe pixel size). Password-protected and
malformed PDFs are rejected with a clear `PdfServiceError`.

### `app/core/ocr_engine.py`

`OcrEngine` resolves the Tesseract executable (`TESSERACT_CMD`, `PATH`, standard install paths) and
looks for local language data in `tessdata/` (project root, PyInstaller bundle, executable
directory, and working directory). When `mya.traineddata` is found locally, `TESSDATA_PREFIX` is
set for the process so no administrator-level install step is needed. It probes `--list-langs`
once and caches the result, and validates the requested language (`mya` by default).
`recognize(image)` optionally converts to grayscale with autocontrast, runs `image_to_data`
(`--oem 1`, configurable PSM), and groups words into paragraph blocks with bounding boxes,
per-block confidence, and overall confidence. Missing language data raises
`OcrUnavailableError` so pages can be marked `Skipped` with guidance instead of failing silently.

### `app/core/worker.py`

`HybridPdfWorker(QThread)` (alias `HybridWorker`) processes a page list without blocking the UI:

1. Digital text present and not forced → extract blocks, mark `Done` (`source_mode="Direct"`).
2. Otherwise render at the requested DPI and OCR → pixel rectangles normalized to page points,
   mark `Done` (`source_mode="OCR"`) or `Skipped` when empty.
3. Missing OCR → `Skipped`; unexpected failures → `Error` with a message.

The worker opens its own PyMuPDF document (thread safety). `page_indices=None` processes the whole
document; `force_ocr_page_index` performs single-page re-OCR; `min_direct_chars` defaults to 20.
`pause()`, `resume()`, and `stop()` are applied between pages. Signals: `page_started`,
`page_done(index, PageRecord)`, `progress_updated(done, total)`, `message`, `failed`, `all_done`.

### `app/core/exporter.py`

`SessionExporter` saves/loads JSON sessions (default under `data/sessions/`) and exports the
session to TXT, Markdown, a standalone styled HTML document (Myanmar/Myanmar Text font stack, page
sections), plus JSON state. Manual `PageRecord.text` always takes precedence; skipped pages and
skipped blocks are excluded. `build_page_html()` is reused by the HTML preview tab.

### `app/ui/main_window.py`

Builds the top control bar (Open PDF, document title/pages, Read All, Pause, Stop, Re-OCR Page,
DPI, progress bar, Export, Save), menus (File/Process/View/Help), the 3-pane `QSplitter`, and the
status summary. Owns the session, current page selection, worker lifecycle, open/save/export
dialogs, dirty-state tracking, context-menu page resets, and OCR status reporting. Defaults:
sessions → `data/sessions/`, exports → `text_file_output/`; in a frozen build both live next to
the executable.

### `app/ui/page_list_widget.py`

Left sidebar backed by `QListWidget` with custom rows: page number, colored status badge
(Not read yet / Reading… / Done / Skipped / Error), extraction source tag (`Direct`/`OCR`), and a
block summary such as `6 blocks · 1 skipped`. Supports extended selection (`Read Selected Pages`),
right-click actions (`Mark as Skipped`, `Mark as Not read yet`), and in-place row updates.

### `app/ui/pdf_canvas_widget.py`

Center pane rendered with `QGraphicsView`/`QGraphicsScene`: page pixmap at 144 DPI scaled to fit
width, a `Show blocks` toggle, numbered clickable block rectangles (amber), dimmed dashed styling
for skipped blocks, selected-block highlight, and status/source text in the pane header. Clicking a
block toggles its skipped state and refreshes the right pane.

### `app/ui/result_panel.py`

Right pane with three tabs:

- **Read** – block-numbered view (`[1]`, `[2]`, …) with anchors, source/confidence status, and
  grey strike-through styling for skipped blocks; edited pages show the edited text.
- **Edit text** – editable plain text for the page; changes are debounced and written to
  `PageRecord.text`, then mirrored live into Read and HTML.
- **HTML** – rendered preview built by `exporter.build_page_html()`.

### `app/utils/text_helper.py`

Unicode NFC normalization with zero-width cleanup, whitespace collapsing, paragraph trimming,
line joining, HTML escaping, and word counting. The normalization intentionally avoids
decomposing Myanmar vowel signs, medial consonants, or stacked/virama sequences. Shared by
extraction, OCR, and export paths.

### `tests/test_core.py`

`unittest` coverage for text cleanup, model serialization and skipped-block behavior, OCR word
grouping, PDF open/digital detection/render/coordinate normalization, corrupt-file handling, and
TXT/Markdown/HTML/JSON exports. Run with `python -m unittest discover -s tests -v`.

## Data Flow

1. `MainWindow` opens the PDF through `PdfService` and creates a `ProjectSession`.
2. `Read All`/`Read Selected`/`Re-OCR` launch `HybridPdfWorker` with the target page indices.
3. Worker emits a `PageRecord` per page; the main thread stores it, updates the sidebar, summary,
   progress bar, and the visible panes.
4. Edits in `ResultPanel` set `PageRecord.text` immediately (debounced); exports prefer it.
   Clicking canvas blocks toggles `TextBlock.skipped`, and page context actions change page status.
5. `ProjectSession.save()` writes JSON to `data/sessions/`; loading restores statuses, blocks,
   skipped flags, source modes, confidence, and edits.

## Session JSON Shape

```json
{
  "format_version": 1,
  "name": "document",
  "pdf_path": "C:\\path\\document.pdf",
  "language": "mya",
  "dpi": 300,
  "created_at": "2026-01-01T00:00:00+00:00",
  "updated_at": "2026-01-01T00:05:00+00:00",
  "pages": [
    {
      "page_index": 0,
      "status": "done",
      "source_mode": "OCR",
      "confidence": 84.2,
      "text": "optional manual edit",
      "blocks": [
        {
          "index": 0,
          "text": "...",
          "rect": [72.0, 90.0, 480.0, 160.0],
          "skipped": false,
          "source": "ocr",
          "confidence": 85.0
        }
      ]
    }
  ]
}
```

## Offline Behavior

No network access is performed at runtime. Digital extraction, OCR, rendering, persistence, and
export all run locally. Tesseract is an external native dependency; the app detects it at startup
and reports precise status in the status bar.

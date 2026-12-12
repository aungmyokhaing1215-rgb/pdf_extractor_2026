# Myanmar PDF Reader & OCR

Offline Windows desktop reader for digital and scanned Myanmar PDFs. Digital pages are extracted
directly with PyMuPDF. Image-only pages are rendered and recognized locally with Tesseract
(`mya` language). Nothing is sent over the network.

## Features

- 3-pane reader: page list with status/source badges, PDF page canvas with clickable block
  overlays, and a Read / Edit text / HTML result panel.
- Hybrid processing: digital text is used when present, OCR only for image-only pages.
- Batch processing with a progress bar, Pause, Resume, Stop, and per-page Re-OCR.
- Click any block on the canvas to mark it skipped or restore it; skipped blocks are dimmed,
  omitted from composed text, and excluded from exports.
- Right-click a page to mark it `Skipped` or reset it to `Not read yet`.
- Live text editing that feeds every export format.
- Export to TXT, Markdown, HTML, and JSON project state.
- Session save/load for long documents (statuses, blocks, skipped flags, and edits persist).

## Requirements

- Windows 10 (64-bit)
- Python 3.10 or newer (developed and tested with Python 3.15)
- Tesseract-OCR with `mya.traineddata` for scanned pages

Digital text extraction works even without Tesseract; image-only pages are then marked
`Skipped` with an explanatory tooltip.

## Setup

```powershell
cd pdf_extractor
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### Tesseract (Myanmar OCR)

1. Install Tesseract for Windows, for example the UB-Mannheim build:
   `https://github.com/UB-Mannheim/tesseract/wiki`
   Default install location: `C:\Program Files\Tesseract-OCR`.
2. Provide the `mya` language data. The easiest option is the project-local folder that ships with
   this app: `tessdata\mya.traineddata`. The app automatically sets `TESSDATA_PREFIX` to that folder
   when it finds the required language file. Alternatively copy `mya.traineddata` into
   `C:\Program Files\Tesseract-OCR\tessdata`.
3. The language file comes from the official tessdata repository
   (`https://github.com/tesseract-ocr/tessdata_fast`); see `tessdata/LICENSE`.
4. Verify:

   ```powershell
   "C:\Program Files\Tesseract-OCR\tesseract.exe" --list-langs
   ```

   `mya` must appear in the list, or the local `tessdata` folder must contain `mya.traineddata`.

The app looks for Tesseract in `TESSERACT_CMD`, on `PATH`, and in the standard Program Files and
per-user install directories. To force a location:

```powershell
$env:TESSERACT_CMD = "D:\Tools\Tesseract-OCR\tesseract.exe"
```

The OCR status is shown in the bottom-right status bar. Hover it for the exact diagnostic message.

## Run

```powershell
python main.py
```

Workflow:

1. `Open PDF` and pick a document.
2. `Read All` extracts every page: digital text when a page has at least 20 non-whitespace
   characters, otherwise OCR. Use the page list multi-selection with
   `Process > Read Selected Pages` for spot checks.
3. Click a page to inspect it. Amber overlays are text blocks; click one to toggle it as
   `Skipped` (grey dashed) and refresh the Read tab. Toggle `Show blocks` (`Ctrl+B`) to hide
   overlays. Right-click a page for `Mark as Skipped` / `Mark as Not read yet`.
4. Edit anything in `Edit text`; the `Read` and `HTML` tabs and all exports update live.
5. Export from the top-right `Export` menu or save the session with the `Save` button (`Ctrl+S`).

Batch controls: `Pause`/`Resume` take effect between pages, `Stop` ends after the current page.
`Re-OCR Page` re-renders the current page at the selected DPI and runs OCR even if the page has a
digital text layer. Higher DPI improves OCR for small Myanmar glyphs but is slower.

Sessions are stored under `data/sessions/`, default exports under `text_file_output/`.

## Build a Windows executable

```powershell
python -m PyInstaller --noconfirm --clean --windowed --name MyanmarPDFReader --add-data "tessdata;tessdata" --add-data "data;data" main.py
```

The result is `dist\MyanmarPDFReader\MyanmarPDFReader.exe` with the bundled `mya` data under
`_internal\tessdata`. Tesseract itself is a separate native program and is not bundled
automatically. Either install it on the target machine (`TESSDATA_PREFIX` then points at the
bundled folder automatically), or ship the Tesseract folder alongside the app and set
`TESSERACT_CMD` to its executable. In a frozen build, saved sessions and default exports are
created next to the executable (`data\sessions\`, `text_file_output\`).

## Verify the build

```powershell
python -m compileall -q main.py app tests
python -m unittest discover -s tests -v
python main.py
```

The unit tests cover model serialization, skipped-block handling, Myanmar text cleanup, OCR word
grouping, PDF text detection/rendering/coordinate normalization, and all export formats. A manual
GUI check should open the sample PDF, run `Read All` (pages with fewer than 20 digital characters
fall back to OCR, and truly blank pages are marked `Skipped`), edit a page, export, and reload the
saved session.

## Troubleshooting

- **OCR: unavailable** – Tesseract is not installed, not on `PATH`, or `mya.traineddata` is
  missing. Hover the status label for the exact message.
- **Pages are Skipped** – the page has too little digital text, OCR is unavailable, or OCR found
  nothing (blank/divider pages). Hover the page badge for the exact reason.
- **Garbled Myanmar text** – confirm `mya.traineddata` (not just `eng`) is installed, then try
  `Re-OCR Page` at 300 or 400 DPI.
- **Password-protected PDFs** – not supported; open them in a PDF tool and save an unlocked copy.

## Offline guarantee

The app performs no network calls. All libraries (`PyMuPDF`, `pytesseract`, Tesseract itself,
PySide6) run locally. Install dependencies once, and the application works without a connection.

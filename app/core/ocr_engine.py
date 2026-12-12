from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pytesseract
from PIL import Image, ImageOps

from ..models.document_model import SOURCE_OCR, TextBlock
from ..utils import text_helper

_CACHE: Dict[str, Tuple[bool, List[str], str]] = {}


def _language_parts(lang: str) -> List[str]:
    return [part for part in (lang or "mya").split("+") if part and part != "osd"]


def _local_tessdata_candidates() -> List[Path]:
    candidates: List[Path] = []
    candidates.append(Path(__file__).resolve().parents[2] / "tessdata")
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        candidates.append(Path(bundle) / "tessdata")
    candidates.append(Path(sys.executable).resolve().parent / "tessdata")
    candidates.append(Path.cwd() / "tessdata")
    unique: List[Path] = []
    seen = set()
    for item in candidates:
        key = os.path.normcase(str(item))
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def configure_local_tessdata(lang: str) -> Optional[Path]:
    required = _language_parts(lang)
    if not required:
        return None
    current = os.environ.get("TESSDATA_PREFIX")
    if current:
        current_dir = Path(current)
        if all((current_dir / f"{part}.traineddata").is_file() for part in required):
            return current_dir
    for directory in _local_tessdata_candidates():
        if all((directory / f"{part}.traineddata").is_file() for part in required):
            os.environ["TESSDATA_PREFIX"] = str(directory)
            return directory
    return None


class OcrError(RuntimeError):
    pass


class OcrUnavailableError(OcrError):
    pass


def clear_cache() -> None:
    _CACHE.clear()


def _subprocess_flags() -> int:
    if sys.platform == "win32":
        return int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return 0


def _candidate_paths() -> List[str]:
    candidates: List[str] = []
    env_cmd = os.environ.get("TESSERACT_CMD", "")
    if env_cmd:
        candidates.append(env_cmd)
    configured = getattr(pytesseract.pytesseract, "tesseract_cmd", "") or ""
    if configured and configured.lower() != "tesseract":
        candidates.append(configured)
    found = shutil.which("tesseract")
    if found:
        candidates.append(found)
    roots = [
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        os.environ.get("ProgramW6432", r"C:\Program Files"),
        os.environ.get("LOCALAPPDATA", ""),
    ]
    for root in roots:
        if not root:
            continue
        base = Path(root)
        for relative in (
            Path("Tesseract-OCR") / "tesseract.exe",
            Path("Programs") / "Tesseract-OCR" / "tesseract.exe",
        ):
            candidates.append(str(base / relative))
    return candidates


def find_tesseract() -> Optional[str]:
    for candidate in _candidate_paths():
        if candidate and Path(candidate).is_file():
            return str(Path(candidate))
    return None


def _probe_languages(command: str) -> Tuple[bool, List[str], str]:
    try:
        result = subprocess.run(
            [command, "--list-langs"],
            capture_output=True,
            text=True,
            timeout=30,
            creationflags=_subprocess_flags(),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, [], f"Could not run Tesseract: {exc}"
    output = f"{result.stdout or ''}\n{result.stderr or ''}"
    languages: List[str] = []
    for line in output.splitlines():
        entry = line.strip()
        if not entry:
            continue
        lowered = entry.lower()
        if "list of available languages" in lowered:
            continue
        if lowered.startswith("error") or "failed" in lowered or lowered.endswith(":"):
            continue
        languages.append(entry)
    languages = sorted({entry for entry in languages if " " not in entry})
    if result.returncode != 0 and not languages:
        return False, [], "Tesseract could not be started. Check the installation path."
    return True, languages, ""


class OcrEngine:
    """Offline Tesseract wrapper with language validation and block building."""

    def __init__(
        self,
        lang: str = "mya",
        dpi: int = 300,
        preprocessing: bool = True,
        tesseract_cmd: Optional[str] = None,
        psm: int = 3,
        timeout: int = 180,
    ) -> None:
        self.lang = lang or "mya"
        self.dpi = int(dpi)
        self.preprocessing = bool(preprocessing)
        self.tesseract_cmd = tesseract_cmd
        self.psm = int(psm)
        self.timeout = int(timeout)
        self._command: Optional[str] = None
        self._status: Optional[Tuple[bool, str]] = None
        self._languages: List[str] = []

    def _resolve(self) -> Optional[str]:
        command = self.tesseract_cmd or find_tesseract()
        if not command:
            return None
        self._command = command
        try:
            pytesseract.pytesseract.tesseract_cmd = command
        except Exception:
            pass
        return command

    def available(self) -> Tuple[bool, str]:
        """Return cached engine availability and a human-readable message."""
        if self._status is not None:
            return self._status
        configure_local_tessdata(self.lang)
        command = self._resolve()
        if not command:
            self._status = (
                False,
                "Tesseract-OCR was not found. Install Tesseract and add the 'mya' language pack.",
            )
            return self._status
        key = "|".join(
            (
                os.path.normcase(os.path.abspath(command)),
                os.path.normcase(os.environ.get("TESSDATA_PREFIX", "")),
            )
        )
        cached = _CACHE.get(key)
        if cached is None:
            ok, languages, error = _probe_languages(command)
            cached = (ok, languages, error)
            _CACHE[key] = cached
        ok, languages, error = cached
        self._languages = list(languages)
        if not ok:
            self._status = (False, error or "Tesseract could not be started.")
            return self._status
        required = [part for part in self.lang.split("+") if part and part != "osd"]
        missing = [part for part in required if part not in languages]
        if missing:
            names = ", ".join(f"{part}.traineddata" for part in missing)
            self._status = (
                False,
                f"Tesseract is installed but the language data is missing: {names}. "
                "Add it to the tessdata folder.",
            )
            return self._status
        self._status = (True, f"Tesseract ready ({self.lang}).")
        return self._status

    def languages(self) -> List[str]:
        self.available()
        return list(self._languages)

    def _prepare(self, image: Image.Image) -> Image.Image:
        prepared = image
        if prepared.mode not in ("L", "RGB"):
            prepared = prepared.convert("RGB")
        if self.preprocessing:
            prepared = ImageOps.autocontrast(prepared.convert("L"), cutoff=1)
        return prepared

    def recognize(self, image: Image.Image) -> Tuple[str, List[TextBlock], Optional[float]]:
        """OCR an image and return text, pixel-coordinate blocks, and confidence."""
        ok, message = self.available()
        if not ok:
            raise OcrUnavailableError(message)
        prepared = self._prepare(image)
        config = f"--oem 1 --psm {self.psm}"
        try:
            data = pytesseract.image_to_data(
                prepared,
                lang=self.lang,
                config=config,
                output_type=pytesseract.Output.DICT,
                timeout=self.timeout,
            )
        except pytesseract.TesseractNotFoundError as exc:
            self._status = (False, "Tesseract-OCR was not found.")
            raise OcrUnavailableError(str(exc) or "Tesseract-OCR was not found.") from exc
        except RuntimeError as exc:
            raise OcrError(f"Tesseract failed to process the page: {exc}") from exc
        except Exception as exc:
            raise OcrError(f"OCR failed for this page: {exc}") from exc
        return self._build_blocks(data)

    @staticmethod
    def _build_blocks(data: Dict[str, List]) -> Tuple[str, List[TextBlock], Optional[float]]:
        """Group Tesseract word records into paragraph blocks."""
        texts = data.get("text") or []
        paragraphs: Dict[Tuple[int, int], Dict] = {}
        order: List[Tuple[int, int]] = []
        for index in range(len(texts)):
            word = (texts[index] or "").strip()
            if not word:
                continue
            try:
                confidence = float(data["conf"][index])
            except (KeyError, IndexError, TypeError, ValueError):
                confidence = -1.0
            if confidence < 0:
                continue
            try:
                key = (int(data["block_num"][index]), int(data["par_num"][index]))
                line_number = int(data["line_num"][index])
                left = int(data["left"][index])
                top = int(data["top"][index])
                width = int(data["width"][index])
                height = int(data["height"][index])
            except (KeyError, IndexError, TypeError, ValueError):
                continue
            bucket = paragraphs.get(key)
            if bucket is None:
                bucket = {
                    "lines": {},
                    "left": left,
                    "top": top,
                    "right": left + width,
                    "bottom": top + height,
                    "confidences": [],
                }
                paragraphs[key] = bucket
                order.append(key)
            bucket["lines"].setdefault(line_number, []).append(word)
            bucket["left"] = min(bucket["left"], left)
            bucket["top"] = min(bucket["top"], top)
            bucket["right"] = max(bucket["right"], left + width)
            bucket["bottom"] = max(bucket["bottom"], top + height)
            bucket["confidences"].append(confidence)

        blocks: List[TextBlock] = []
        for key in order:
            bucket = paragraphs[key]
            lines = [" ".join(words) for words in bucket["lines"].values()]
            text = text_helper.clean_text("\n".join(lines))
            if not text:
                continue
            confidences = bucket["confidences"]
            confidence = sum(confidences) / len(confidences) if confidences else None
            blocks.append(
                TextBlock(
                    index=len(blocks),
                    text=text,
                    rect=(
                        float(bucket["left"]),
                        float(bucket["top"]),
                        float(bucket["right"]),
                        float(bucket["bottom"]),
                    ),
                    source=SOURCE_OCR,
                    confidence=None if confidence is None else round(confidence, 1),
                )
            )

        if not blocks:
            return "", [], None
        full_text = "\n\n".join(block.text for block in blocks)
        values = [block.confidence for block in blocks if block.confidence is not None]
        overall = round(sum(values) / len(values), 1) if values else None
        return full_text, blocks, overall

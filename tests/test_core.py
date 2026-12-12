"""Core unit tests for models, PDF access, OCR parsing, and exports."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import pymupdf
from PIL import Image

from app.core import exporter
from app.core.ocr_engine import OcrEngine
from app.core.pdf_service import PdfService, PdfServiceError
from app.models.document_model import (
    PageRecord,
    ProjectSession,
    STATUS_DONE,
    STATUS_SKIPPED,
    TextBlock,
)
from app.utils import text_helper


class TextHelperTests(unittest.TestCase):
    def test_clean_text_keeps_myanmar_and_collapses_blank_lines(self) -> None:
        raw = "  \u1019\u103c\u1014\u103a\u1019\u102c  \r\n\r\n\r\n\u1005\u102c "
        cleaned = text_helper.clean_text(raw)
        self.assertIn("\u1019\u103c\u1014\u103a\u1019\u102c", cleaned)
        self.assertNotIn("\n\n\n", cleaned)
        self.assertFalse(cleaned.startswith(" "))

    def test_zero_width_removed(self) -> None:
        self.assertEqual(text_helper.normalize_myanmar("a\u200bb\ufeffc"), "abc")

    def test_html_escape(self) -> None:
        self.assertEqual(text_helper.text_to_html("<b>\u1019</b>\nnext"), "&lt;b&gt;\u1019&lt;/b&gt;<br/>next")


class ModelTests(unittest.TestCase):
    def build_page(self) -> PageRecord:
        blocks = [
            TextBlock(index=0, text="first", rect=(1, 2, 30, 40), source="digital"),
            TextBlock(index=1, text="second", rect=(1, 50, 30, 90), skipped=True, source="digital"),
        ]
        return PageRecord(
            page_index=3,
            status=STATUS_DONE,
            source_mode="Direct",
            blocks=blocks,
            confidence=88.5,
        )

    def test_effective_text_excludes_skipped_blocks(self) -> None:
        page = self.build_page()
        self.assertEqual(page.effective_text(), "first")
        self.assertEqual(page.skipped_count, 1)

    def test_manual_text_overrides_blocks(self) -> None:
        page = self.build_page()
        page.text = "manual"
        self.assertEqual(page.effective_text(), "manual")

    def test_skipped_page_has_no_text(self) -> None:
        page = self.build_page()
        page.status = STATUS_SKIPPED
        page.text = "manual"
        self.assertEqual(page.effective_text(), "")

    def test_page_roundtrip(self) -> None:
        page = self.build_page()
        page.text = "edited"
        restored = PageRecord.from_dict(page.to_dict())
        self.assertEqual(restored.source_mode, "Direct")
        self.assertEqual(restored.text, "edited")
        self.assertEqual(restored.blocks[1].rect, (1.0, 50.0, 30.0, 90.0))
        self.assertTrue(restored.blocks[1].skipped)
        self.assertEqual(restored.confidence, 88.5)

    def test_session_roundtrip(self) -> None:
        session = ProjectSession(pdf_path=str(Path("sample.pdf").resolve()), name="sample")
        session.pages = [self.build_page()]
        restored = ProjectSession.from_dict(session.to_dict())
        self.assertEqual(restored.page_count, 1)
        self.assertEqual(restored.pages[0].effective_text(), "first")
        self.assertEqual(restored.stats()["skipped_blocks"], 1)


class OcrParsingTests(unittest.TestCase):
    def test_unavailable_engine_reports_error(self) -> None:
        engine = OcrEngine(tesseract_cmd=str(Path("missing-tesseract-executable.exe")))
        ok, message = engine.available()
        self.assertFalse(ok)
        self.assertTrue(message)

    def test_build_blocks_from_word_data(self) -> None:
        data = {
            "text": ["", "Myanmar", "text", "second", "line", "Next", "paragraph"],
            "conf": ["-1", "90.5", "80", "70", "60", "50", "55"],
            "block_num": [0, 0, 0, 0, 0, 1, 1],
            "par_num": [0, 0, 0, 0, 0, 1, 1],
            "line_num": [0, 0, 0, 1, 1, 1, 1],
            "left": [0, 10, 50, 10, 60, 10, 10],
            "top": [0, 10, 10, 30, 30, 60, 60],
            "width": [0, 35, 30, 45, 25, 30, 30],
            "height": [0, 12, 12, 12, 12, 12, 12],
        }
        _text, blocks, confidence = OcrEngine._build_blocks(data)
        self.assertEqual(len(blocks), 2)
        self.assertEqual(blocks[0].text, "Myanmar text\nsecond line")
        self.assertEqual(blocks[1].text, "Next paragraph")
        self.assertEqual(blocks[0].rect, (10.0, 10.0, 85.0, 42.0))
        self.assertIsNotNone(confidence)


class PdfServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        image_path = self.root / "scan.png"
        Image.new("RGB", (200, 200), "white").save(image_path)
        doc = pymupdf.open()
        digital = doc.new_page(width=200, height=200)
        digital.insert_text((20, 40), "Digital page with enough detectable text.")
        scanned = doc.new_page(width=200, height=200)
        scanned.insert_image(scanned.rect, filename=str(image_path))
        rotated = doc.new_page(width=200, height=300)
        rotated.insert_text((20, 260), "Rotated digital page with detectable text.")
        rotated.set_rotation(90)
        self.pdf_path = self.root / "sample.pdf"
        doc.save(self.pdf_path)
        doc.close()
        self.service = PdfService()
        self.service.open(str(self.pdf_path))

    def tearDown(self) -> None:
        self.service.close()
        self.temp.cleanup()

    def test_digital_detection(self) -> None:
        self.assertTrue(self.service.has_digital_text(0, 20))
        self.assertFalse(self.service.has_digital_text(1, 20))

    def test_extract_blocks_and_render(self) -> None:
        blocks = self.service.extract_digital_blocks(0)
        self.assertTrue(blocks)
        x0, y0, x1, y1 = blocks[0].rect
        self.assertGreater(x1, x0)
        self.assertGreater(y1, y0)
        image = self.service.render_page(0, 72)
        self.assertEqual(image.mode, "RGB")
        self.assertGreater(image.width, 0)

    def test_normalize_image_blocks(self) -> None:
        blocks = [TextBlock(index=0, text="x", rect=(0, 0, 100, 50), source="ocr")]
        self.service.normalize_image_blocks(1, blocks, image_width=200, image_height=200)
        self.assertEqual(blocks[0].rect, (0.0, 0.0, 100.0, 50.0))

    def test_rotated_page_blocks_fit_rendered_rect(self) -> None:
        _x0, _y0, width, height = self.service.page_rect(2)
        blocks = self.service.extract_digital_blocks(2)
        self.assertTrue(blocks)
        for block in blocks:
            self.assertGreaterEqual(block.rect[0], 0)
            self.assertGreaterEqual(block.rect[1], 0)
            self.assertLessEqual(block.rect[2], width + 0.5)
            self.assertLessEqual(block.rect[3], height + 0.5)
        image = self.service.render_page(2, 72)
        self.assertEqual((image.width, image.height), (300, 200))

    def test_corrupt_pdf_raises(self) -> None:
        bad = self.root / "bad.pdf"
        bad.write_text("not a pdf", encoding="utf-8")
        service = PdfService()
        with self.assertRaises(PdfServiceError):
            service.open(str(bad))


class ExporterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        session = ProjectSession(pdf_path=str(self.root / "doc.pdf"), name="doc")
        page = PageRecord(
            page_index=0,
            status=STATUS_DONE,
            source_mode="Direct",
            blocks=[
                TextBlock(index=0, text="keep this", rect=(0, 0, 10, 10)),
                TextBlock(index=1, text="drop this", rect=(0, 10, 10, 20), skipped=True),
            ],
        )
        page2 = PageRecord(page_index=1, status=STATUS_SKIPPED)
        self.session = session
        self.session.pages = [page, page2]

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_txt_md_html_json_exports(self) -> None:
        txt = exporter.export_txt(self.session, self.root / "out.txt")
        content = txt.read_text(encoding="utf-8")
        self.assertIn("keep this", content)
        self.assertNotIn("drop this", content)
        self.assertIn("[Skipped]", content)

        md = exporter.export_markdown(self.session, self.root / "out.md")
        self.assertIn("keep this", md.read_text(encoding="utf-8"))

        html_path = exporter.export_html(self.session, self.root / "out.html")
        html_content = html_path.read_text(encoding="utf-8")
        self.assertIn("keep this", html_content)
        self.assertNotIn("drop this", html_content)

        json_path = exporter.export_json(self.session, self.root / "out.json")
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        self.assertEqual(payload["format_version"], 1)
        self.assertTrue(payload["pages"][0]["blocks"][1]["skipped"])

    def test_session_facade_roundtrip(self) -> None:
        facade = exporter.SessionExporter(self.root / "sessions", self.root / "exports")
        saved = facade.save(self.session)
        restored = facade.load(saved)
        self.assertEqual(restored.page_count, 2)
        self.assertEqual(restored.pages[0].effective_text(), "keep this")
        target = facade.export_default(restored, "txt")
        self.assertTrue(target.exists())


if __name__ == "__main__":
    unittest.main()

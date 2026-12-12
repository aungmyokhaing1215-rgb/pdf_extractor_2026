"""Session persistence plus TXT, Markdown, HTML, and JSON export."""

from __future__ import annotations

import html
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, List, Optional

from ..models.document_model import (
    PageRecord,
    ProjectSession,
    STATUS_SKIPPED,
)

_PAGE_STYLE = """
body {
  margin: 0;
  padding: 32px;
  background: #f7f4ec;
  color: #241f18;
  font-family: "Myanmar Text", "Padauk", "Noto Sans Myanmar", Georgia, serif;
  font-size: 12pt;
  line-height: 1.85;
}
.page {
  max-width: 820px;
  margin: 0 auto 36px auto;
  padding: 28px 32px;
  background: #fffdf8;
  border: 1px solid #e2dbc9;
  border-radius: 10px;
}
h1 { font-size: 18pt; margin: 0 0 4px 0; color: #6b4d0f; }
.meta { color: #7a7264; font-size: 9.5pt; margin-bottom: 24px; }
h2 { font-size: 13pt; margin: 26px 0 10px 0; color: #5c4512; border-bottom: 1px solid #e8e0cd; padding-bottom: 4px; }
p { margin: 0 0 14px 0; }
.empty { color: #a49a88; font-style: italic; }
"""


def project_root() -> Path:
    """Return the writable application root for session and export files."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def sessions_dir() -> Path:
    return project_root() / "data" / "sessions"


def exports_dir() -> Path:
    return project_root() / "text_file_output"


def safe_stem(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-._")
    return cleaned or "session"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def session_title(session: ProjectSession) -> str:
    return session.name or Path(session.pdf_path).stem


def _paragraphs(text: str) -> List[str]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return [chunk.strip() for chunk in normalized.split("\n\n") if chunk.strip()]


def _paragraph_html(text: str) -> str:
    paragraphs = _paragraphs(text)
    if not paragraphs:
        return '<p class="empty">No text on this page.</p>'
    return "".join(
        f"<p>{html.escape(chunk, quote=False).replace(chr(10), '<br/>')}</p>"
        for chunk in paragraphs
    )


def build_page_html(page: PageRecord, page_number: int | None = None) -> str:
    """Render one page as a standalone light-theme HTML document."""
    number = page.page_index + 1 if page_number is None else page_number
    if page.status == STATUS_SKIPPED and page.text is None:
        body = '<p class="empty">This page was skipped.</p>'
    else:
        body = _paragraph_html(page.effective_text())
    skipped = page.skipped_count
    meta = f"{page.block_count} blocks"
    if skipped:
        meta += f" · {skipped} skipped"
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8"/>'
        f"<style>{_PAGE_STYLE}</style></head><body>"
        f'<div class="page"><h1>Page {number}</h1>'
        f'<p class="meta">{meta}</p>'
        f"{body}</div></body></html>"
    )


def build_html_document(session: ProjectSession) -> str:
    pages = []
    for page in session.pages:
        if page.status == STATUS_SKIPPED and page.text is None:
            body = '<p class="empty">Skipped.</p>'
        else:
            body = _paragraph_html(page.effective_text())
        pages.append(
            f'<div class="page"><h2>Page {page.page_index + 1}</h2>{body}</div>'
        )
    title = html.escape(session_title(session), quote=False)
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8"/>'
        f"<title>{title}</title><style>{_PAGE_STYLE}</style></head><body>"
        f"<h1>{title}</h1>"
        f'<p class="meta">Exported {html.escape(now_iso())}'
        f" · {len(session.pages)} pages · offline Myanmar PDF Reader</p>"
        f"{''.join(pages)}</body></html>"
    )


def _write(target: str | Path, content: str) -> Path:
    path = Path(target)
    if path.parent and not path.parent.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def export_txt(session: ProjectSession, target: str | Path) -> Path:
    title = session_title(session)
    lines = [
        title,
        "=" * max(len(title), 12),
        f"Source: {session.pdf_path}",
        f"Exported: {now_iso()}",
        "",
    ]
    for page in session.pages:
        lines.append(f"--- Page {page.page_index + 1} ---")
        if page.status == STATUS_SKIPPED and page.text is None:
            lines.append("[Skipped]")
        else:
            text = page.effective_text().strip()
            lines.append(text if text else "[No text]")
        lines.append("")
    return _write(target, "\n".join(lines))


def export_markdown(session: ProjectSession, target: str | Path) -> Path:
    title = session_title(session)
    lines = [
        f"# {title}",
        "",
        f"> Source: `{session.pdf_path}`  ",
        f"> Exported: {now_iso()}  ",
        f"> Pages: {len(session.pages)}  ",
        "",
    ]
    for page in session.pages:
        lines.append(f"## Page {page.page_index + 1}")
        lines.append("")
        if page.status == STATUS_SKIPPED and page.text is None:
            lines.append("_Skipped._")
        else:
            text = page.effective_text().strip()
            lines.append(text if text else "_No text on this page._")
        lines.append("")
    return _write(target, "\n".join(lines))


def export_html(session: ProjectSession, target: str | Path) -> Path:
    return _write(target, build_html_document(session))


def export_json(session: ProjectSession, target: str | Path) -> Path:
    payload: dict[str, Any] = session.to_dict()
    payload["exported_at"] = now_iso()
    return _write(target, json.dumps(payload, ensure_ascii=False, indent=2))


def export_variants() -> list[tuple[str, str, Callable[[ProjectSession, str | Path], Path]]]:
    return [
        ("Plain text (*.txt)", "txt", export_txt),
        ("Markdown (*.md)", "md", export_markdown),
        ("HTML document (*.html)", "html", export_html),
        ("Project state (*.json)", "json", export_json),
    ]


class SessionExporter:
    """Facade for saving/loading sessions and writing text exports."""

    def __init__(
        self,
        session_dir: Optional[str | Path] = None,
        export_dir: Optional[str | Path] = None,
    ) -> None:
        self.session_dir = Path(session_dir) if session_dir else sessions_dir()
        self.export_dir = Path(export_dir) if export_dir else exports_dir()

    def save(self, session: ProjectSession, target: Optional[str | Path] = None) -> Path:
        if target is None:
            self.session_dir.mkdir(parents=True, exist_ok=True)
            timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            target = self.session_dir / f"{safe_stem(session_title(session))}-{timestamp}.json"
        return session.save(target)

    def load(self, path: str | Path) -> ProjectSession:
        return ProjectSession.load(path)

    def export(self, session: ProjectSession, target: str | Path, fmt: str) -> Path:
        key = fmt.lower().lstrip(".")
        variants = {suffix: function for _label, suffix, function in export_variants()}
        if key not in variants:
            raise ValueError(f"Unsupported export format: {fmt}")
        return variants[key](session, target)

    def export_default(self, session: ProjectSession, fmt: str) -> Path:
        key = fmt.lower().lstrip(".")
        self.export_dir.mkdir(parents=True, exist_ok=True)
        target = self.export_dir / f"{safe_stem(session_title(session))}.{key}"
        return self.export(session, target, key)

    def export_txt(self, session: ProjectSession, target: str | Path) -> Path:
        return export_txt(session, target)

    def export_markdown(self, session: ProjectSession, target: str | Path) -> Path:
        return export_markdown(session, target)

    def export_html(self, session: ProjectSession, target: str | Path) -> Path:
        return export_html(session, target)

    def export_json(self, session: ProjectSession, target: str | Path) -> Path:
        return export_json(session, target)

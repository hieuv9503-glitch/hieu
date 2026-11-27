import csv
import ipaddress
import re
import socket
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx


def clean_text(t: str) -> str:
    t = t.replace("\x00", " ")
    t = re.sub(r"[ \t\u00a0]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def _pdf(p: Path) -> str:
    import fitz  # PyMuPDF

    with fitz.open(p) as doc:
        return "\n\n".join(page.get_text() for page in doc)


def _docx(p: Path) -> str:
    import docx

    d = docx.Document(str(p))
    parts = [para.text for para in d.paragraphs]
    for table in d.tables:
        for row in table.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n\n".join(parts)


def _xlsx(p: Path) -> str:
    import openpyxl

    wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        out.append(f"## Sheet: {ws.title}")
        for row in ws.iter_rows(values_only=True):
            cells = ["" if c is None else str(c) for c in row]
            if any(cells):
                out.append(" | ".join(cells))
    return "\n".join(out)


def _csv(p: Path) -> str:
    with open(p, newline="", encoding="utf-8-sig", errors="replace") as f:
        return "\n".join(" | ".join(r) for r in csv.reader(f))


def _image(p: Path) -> str:
    try:
        import pytesseract
        from PIL import Image
    except ImportError as e:
        raise RuntimeError("OCR chưa được cài: pip install pytesseract pillow và cài tesseract-ocr (gói 'vie').") from e
    return pytesseract.image_to_string(Image.open(p), lang="vie+eng")


def extract_file(path: Path, ext: str) -> str:
    ext = ext.lower()
    if ext == ".pdf":
        return clean_text(_pdf(path))
    if ext == ".docx":
        return clean_text(_docx(path))
    if ext == ".xlsx":
        return clean_text(_xlsx(path))
    if ext == ".csv":
        return clean_text(_csv(path))
    if ext in (".txt", ".md"):
        return clean_text(path.read_text(encoding="utf-8", errors="replace"))
    if ext in (".png", ".jpg", ".jpeg", ".webp"):
        return clean_text(_image(path))
    raise ValueError(f"Định dạng {ext} chưa được hỗ trợ")


def _assert_public(url: str):
    """Chặn SSRF: chỉ cho phép http(s) tới địa chỉ IP công khai."""
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("URL không hợp lệ")
    for info in socket.getaddrinfo(u.hostname, None):
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise ValueError("URL trỏ tới địa chỉ nội bộ, bị chặn vì lý do bảo mật")


def extract_url(url: str) -> str:
    import trafilatura

    current = url
    with httpx.Client(timeout=20, follow_redirects=False,
                      headers={"User-Agent": "VoiceAI-Bot/1.0"}) as c:
        for _ in range(4):
            _assert_public(current)
            r = c.get(current)
            if r.is_redirect:
                current = urljoin(current, r.headers["location"])
                continue
            r.raise_for_status()
            if len(r.content) > 5_000_000:
                raise ValueError("Trang quá lớn")
            text = trafilatura.extract(r.text, include_tables=True) or ""
            return clean_text(text)
    raise ValueError("Quá nhiều lần chuyển hướng")

from __future__ import annotations

import shutil
from pathlib import Path

import pdfplumber


class PdfPasswordRequired(Exception):
    def __init__(self, pdf_path: Path, message: str = "PDF is password protected") -> None:
        self.pdf_path = pdf_path
        super().__init__(message)


def _password_candidates(
    path: Path,
    passwords: dict[str, str] | None,
) -> list[str]:
    if not passwords:
        return []
    keys = [
        path.name,
        path.stem,
        str(path),
        str(path.resolve()),
    ]
    found: list[str] = []
    for key in keys:
        pwd = passwords.get(key)
        if pwd and pwd not in found:
            found.append(pwd)
    return found


def _try_open(path: Path, password: str | None = None) -> bool:
    try:
        kwargs: dict[str, str] = {}
        if password:
            kwargs["password"] = password
        with pdfplumber.open(path, **kwargs) as pdf:
            if len(pdf.pages) == 0:
                return True
            _ = pdf.pages[0].extract_text() or ""
        return True
    except Exception:
        return False


def is_pdf_encrypted(path: Path) -> bool:
    if _try_open(path, None):
        return False
    return True


def _decrypt_with_pypdf(source: Path, dest: Path, password: str) -> bool:
    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError:
        return False
    reader = PdfReader(str(source))
    if reader.is_encrypted and reader.decrypt(password) == 0:
        return False
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    with dest.open("wb") as out:
        writer.write(out)
    return True


def unlock_pdf_to(
    source: Path,
    dest: Path,
    passwords: dict[str, str] | None = None,
    extra_passwords: list[str] | None = None,
) -> Path:
    """Copy or decrypt PDF to dest. Raises PdfPasswordRequired if encryption cannot be opened."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    candidates = _password_candidates(source, passwords)
    if extra_passwords:
        for pwd in extra_passwords:
            if pwd and pwd not in candidates:
                candidates.append(pwd)

    if not is_pdf_encrypted(source):
        shutil.copy2(source, dest)
        return dest

    for pwd in candidates:
        if not _try_open(source, pwd):
            continue
        if _decrypt_with_pypdf(source, dest, pwd):
            return dest
        shutil.copy2(source, dest)
        return dest

    raise PdfPasswordRequired(
        source,
        f"Password required for {source.name}. Provide it in pdf_passwords keyed by filename.",
    )


def prepare_pdf_for_reading(
    source: Path,
    cache_dir: Path,
    passwords: dict[str, str] | None = None,
) -> tuple[Path, str | None]:
    """Return path ready for pdfplumber and optional password for reading."""
    if not is_pdf_encrypted(source):
        return source, None

    candidates = _password_candidates(source, passwords)
    for pwd in candidates:
        if _try_open(source, pwd):
            dest = cache_dir / f"unlocked_{source.name}"
            if _decrypt_with_pypdf(source, dest, pwd):
                return dest, None
            return source, pwd

    raise PdfPasswordRequired(source)
"""plain-text extraction (PDF, Office/EPUB, text)."""
import logging
import os
import zipfile

from src.constants import OFFICE_MARKUP_MAX_BYTES

logger = logging.getLogger(__name__)

_MARKUP = (".xml", ".rels", ".html", ".xhtml", ".htm")


def pdf_page_text(page) -> str | None:
    """One pypdf page's text; None when the page is refused or broken (the rest still reads)."""
    try:
        return page.extract_text() or ""
    except Exception as e:
        logger.warning("PDF page not read: %s: %s", type(e).__name__, e)
        return None


def office_too_large(source) -> bool:
    """Office / EPUB file whose markup unpacks past the limit (parsers load it whole)."""
    try:
        with zipfile.ZipFile(source) as z:
            size = sum(i.file_size for i in z.infolist() if i.filename.lower().endswith(_MARKUP))
    except (zipfile.BadZipFile, OSError):
        return False
    return size > OFFICE_MARKUP_MAX_BYTES


def extract_pdf_text(file_path: str) -> str:
    """PDF text via pypdf."""
    try:
        from pypdf import PdfReader
        reader = PdfReader(file_path)
        return "".join(pdf_page_text(page) or "" for page in reader.pages)
    except ImportError:
        logger.warning("pypdf not installed, cannot extract PDF text")
        return ""
    except Exception as e:
        logger.error(f"Failed to extract PDF text from {file_path}: {e}")
        return ""


def extract_office_text(file_path: str) -> str:
    """Office/EPUB text via optional markitdown; "" if missing or failing."""
    if file_path.lower().endswith(".doc"):
        from src.documents.processor import _process_legacy_word_document
        return _process_legacy_word_document(file_path, os.path.basename(file_path))

    from src.documents.markitdown_runtime import convert_to_markdown
    return convert_to_markdown(file_path) or ""


def read_text_file(path: str) -> str:
    """Text file contents; "" if unreadable."""
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()
    except Exception:
        return ""

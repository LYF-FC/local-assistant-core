"""Spec 121 note import: read the text of a synthetic ``.docx`` file, bounded and without trust.

A ``.docx`` is a ZIP archive. Only ``word/document.xml`` is read; nothing is extracted to disk, nothing
is executed and no external reference is followed. Any ``<!DOCTYPE`` or ``<!ENTITY`` is refused
before parsing, and the XML is then parsed by ``defusedxml`` (a locked dependency) with DTDs, entities and
external references forbidden, a second layer that also catches encodings the byte check cannot see. Every
failure is one of a closed set of codes and carries no text from the file.
"""

import io
import re
import zipfile

from defusedxml import DefusedXmlException, ElementTree

# Sized for a shared note with a few images (a typical one is about 200 KiB). The file is sent as base64
# twice (preview and confirmation), so the proxy bound for these two routes is 1 MiB; see
# ``infra/core/Caddyfile`` and ``frontend/src/care-api.ts``, which must stay consistent with this.
MAX_FILE_BYTES = 512 * 1024
MAX_XML_BYTES = 8 * 1024 * 1024
MAX_MEMBERS = 500
MAX_PARAGRAPHS = 5000
DOCUMENT = "word/document.xml"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
FORBIDDEN = re.compile(rb"<!\s*(?:DOCTYPE|ENTITY)", re.IGNORECASE)


class DocxError(Exception):
    """``code`` is one of ``too_large``, ``not_docx``, ``unsafe_document``, ``no_text``."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _text(paragraph) -> str:
    parts: list[str] = []
    for node in paragraph.iter():
        if node.tag == W + "t":
            parts.append(node.text or "")
        elif node.tag in (W + "tab", W + "br", W + "cr"):
            parts.append(" ")
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def paragraphs(data: bytes) -> list[str]:
    """Return the non-empty paragraph texts in document order (table cells included)."""
    if len(data) > MAX_FILE_BYTES:
        raise DocxError("too_large")
    if not data or not zipfile.is_zipfile(io.BytesIO(data)):
        raise DocxError("not_docx")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = archive.infolist()
            if len(members) > MAX_MEMBERS:
                raise DocxError("unsafe_document")
            info = next((m for m in members if m.filename == DOCUMENT), None)
            if info is None:
                raise DocxError("not_docx")
            if info.flag_bits & 0x1:
                raise DocxError("unsafe_document")  # encrypted member
            if info.file_size > MAX_XML_BYTES:
                raise DocxError("unsafe_document")
            with archive.open(info) as handle:
                xml = handle.read(MAX_XML_BYTES + 1)
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError, EOFError):
        raise DocxError("not_docx") from None
    if len(xml) > MAX_XML_BYTES or FORBIDDEN.search(xml):
        raise DocxError("unsafe_document")
    try:
        root = ElementTree.fromstring(
            xml, forbid_dtd=True, forbid_entities=True, forbid_external=True
        )
    except DefusedXmlException:
        raise DocxError("unsafe_document") from None
    except (ElementTree.ParseError, ValueError):
        raise DocxError("not_docx") from None
    if root.tag != W + "document":
        raise DocxError("not_docx")
    result: list[str] = []
    for paragraph in root.iter(W + "p"):
        line = _text(paragraph)
        if line:
            result.append(line)
            if len(result) > MAX_PARAGRAPHS:
                raise DocxError("unsafe_document")
    if not result:
        raise DocxError("no_text")
    return result

"""Synthetic ``.docx`` builders for the Spec 121 note import tests. No real note, no real names."""

import base64
import io
import random
import zipfile
from xml.sax.saxutils import escape

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="xml" ContentType="application/xml"/></Types>'
)
RELS = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>'
)


def document_xml(paragraphs, *, table=False) -> str:
    body = "".join(f"<w:p><w:r><w:t>{escape(text)}</w:t></w:r></w:p>" for text in paragraphs)
    if table:
        cells = "".join(
            f"<w:tc><w:p><w:r><w:t>{escape(text)}</w:t></w:r></w:p></w:tc>" for text in table
        )
        body += f"<w:tbl><w:tr>{cells}</w:tr></w:tbl>"
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<w:document xmlns:w="{W_NS}"><w:body>{body}</w:body></w:document>'
    )


def part(name: str) -> zipfile.ZipInfo:
    """An archive part with a fixed date. Without it zipfile writes the clock, in steps of two seconds, and the same
    note built twice across such a step is another file."""
    info = zipfile.ZipInfo(name)
    info.compress_type = zipfile.ZIP_DEFLATED
    return info


def docx(paragraphs, *, xml=None, table=False, members=None, encrypted=False) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(part("[Content_Types].xml"), CONTENT_TYPES)
        archive.writestr(part("_rels/.rels"), RELS)
        text = xml if xml is not None else document_xml(paragraphs, table=table)
        archive.writestr(part("word/document.xml"), text)
        for name, data in (members or {}).items():
            archive.writestr(part(name), data)
    data = buffer.getvalue()
    return mark_encrypted(data) if encrypted else data


def large_docx(paragraphs, *, media_bytes: int, seed: int = 121) -> bytes:
    """A real deflate-compressed archive made large by a seeded pseudo-random (incompressible) image part.

    The size is what an actual shared note with a few pictures weighs on disk, not a padded request.
    """
    media = random.Random(seed).randbytes(media_bytes)
    return docx(paragraphs, members={"word/media/synthetic-image1.bin": media})


def mark_encrypted(data: bytes) -> bytes:
    """Set the "encrypted" bit in the central directory entry of the document part."""
    out, at = bytearray(data), data.find(b"PK\x01\x02")
    while at != -1:
        name_length = int.from_bytes(data[at + 28 : at + 30], "little")
        if data[at + 46 : at + 46 + name_length] == b"word/document.xml":
            out[at + 8] |= 0x1
        at = data.find(b"PK\x01\x02", at + 4)
    return bytes(out)


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


# A synthetic two-day note. Dates are in the past of the test clock (22 December 2026).
NOTE_V1 = [
    "2026-03-14",
    "08:30 bottle 120 ml",
    "09:10 wet diaper",
    "12:15 ate carrot and chicken",
    "2026-03-15",
    "07:45 vitamin D 2 drops",
    "10:00 fever 38.2 C",
]

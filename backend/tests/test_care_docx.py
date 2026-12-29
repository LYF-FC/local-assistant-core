"""Spec 121 note import: the bounded, hardened reader of synthetic ``.docx`` bytes."""

import io
import zipfile

import pytest
from care_note_fixtures import document_xml, docx, large_docx

from app import care_docx


def code(data: bytes) -> str:
    with pytest.raises(care_docx.DocxError) as raised:
        care_docx.paragraphs(data)
    return raised.value.code


def test_paragraphs_come_back_in_document_order_with_table_cells():
    data = docx(["First  line", "Second"], table=["Cell one", "Cell two"])
    assert care_docx.paragraphs(data) == ["First line", "Second", "Cell one", "Cell two"]


def test_empty_paragraphs_are_dropped_and_a_document_without_text_is_refused():
    assert care_docx.paragraphs(docx(["", "kept", "  "])) == ["kept"]
    assert code(docx(["", " "])) == "no_text"


@pytest.mark.parametrize("data", [b"", b"plain text, not a zip", b"PK\x03\x04broken"])
def test_something_that_is_not_a_zip_is_not_a_docx(data):
    assert code(data) == "not_docx"


def test_a_zip_without_the_document_part_or_with_a_foreign_root_is_not_a_docx():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("readme.txt", "x")
    assert code(buffer.getvalue()) == "not_docx"
    assert code(docx([], xml="<other/>")) == "not_docx"
    assert code(docx([], xml="<w:document")) == "not_docx"


@pytest.mark.parametrize(
    "xml",
    [
        '<?xml version="1.0"?><!DOCTYPE w:document [<!ENTITY a "x">]><w:document/>',
        "<!doctype html><w:document/>",
        '<w:document xmlns:w="x"><!ENTITY b "y"></w:document>',
    ],
)
def test_a_dtd_or_entity_declaration_is_refused_before_parsing(xml):
    assert code(docx([], xml=xml)) == "unsafe_document"


def test_an_entity_expansion_bomb_is_refused():
    bomb = (
        '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">'
        '<!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">]>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body><w:p><w:r><w:t>&lol2;</w:t></w:r></w:p></w:body></w:document>"
    )
    assert code(docx([], xml=bomb)) == "unsafe_document"


def test_an_oversize_file_or_expanded_document_is_refused_without_inflating_it():
    assert code(b"x" * (care_docx.MAX_FILE_BYTES + 1)) == "too_large"
    huge = document_xml(["a"]) + " " * (care_docx.MAX_XML_BYTES + 10)
    data = docx([], xml=huge)
    assert len(data) < care_docx.MAX_FILE_BYTES  # a few kilobytes that would inflate to megabytes
    assert code(data) == "unsafe_document"


def test_a_compressed_file_over_200_kib_is_read_and_its_expansion_stays_capped():
    big = large_docx(["kept"], media_bytes=210 * 1024)
    assert 200 * 1024 < len(big) < care_docx.MAX_FILE_BYTES
    assert care_docx.paragraphs(big) == ["kept"]
    # Inside the byte cap but inflating past the expansion cap is still refused, with the image part present.
    xml = document_xml(["a"]) + " " * (care_docx.MAX_XML_BYTES + 10)
    inflating = docx([], xml=xml, members={"word/media/synthetic-image1.bin": big[:150_000]})
    assert len(inflating) < care_docx.MAX_FILE_BYTES
    assert code(inflating) == "unsafe_document"


def test_an_encrypted_member_and_too_many_members_or_paragraphs_are_refused():
    assert code(docx(["x"], encrypted=True)) == "unsafe_document"
    many = {f"extra/{i}.txt": "x" for i in range(care_docx.MAX_MEMBERS + 1)}
    assert code(docx(["x"], members=many)) == "unsafe_document"
    assert code(docx(["p"] * (care_docx.MAX_PARAGRAPHS + 1))) == "unsafe_document"


def test_only_the_document_part_is_read_and_nothing_else_is_followed():
    data = docx(["kept"], members={"word/media/other.xml": "<w:t>never read</w:t>"})
    assert care_docx.paragraphs(data) == ["kept"]


def test_a_doctype_hidden_in_another_encoding_is_refused_by_the_parser_layer():
    # The byte check cannot see a UTF-16 declaration; the hardened parser must still refuse it.
    xml = (
        '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE w:document [<!ENTITY a "x">]>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body><w:p><w:r><w:t>&a;</w:t></w:r></w:p></w:body></w:document>"
    ).encode("utf-16")
    assert care_docx.FORBIDDEN.search(xml) is None
    assert code(docx([], xml=xml)) == "unsafe_document"


@pytest.mark.parametrize("xml", ["<w:document xmlns:w='x'><w:p></w:document>", "\x00\x01 not xml"])
def test_malformed_xml_is_not_a_docx_and_leaks_no_text(xml):
    assert code(docx([], xml=xml)) == "not_docx"

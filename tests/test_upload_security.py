import pytest

from invoice_intelligence.ingestion.upload import (
    UploadRejected, safe_archive_member, validate_upload,
)


def test_xml_upload_returns_hash_and_safe_name():
    payload = b'<?xml version="1.0"?><Invoice />'
    result = validate_upload("incoming/../invoice.xml", payload)
    assert result.safe_filename == "invoice.xml"
    assert result.suffix == ".xml"
    assert len(result.sha256) == 64
    assert result.content == payload


def test_pdf_header_is_verified():
    result = validate_upload("bill.pdf", b"%PDF-1.7\n...synthetic fixture")
    assert result.suffix == ".pdf"


def test_extension_content_mismatch_is_rejected():
    with pytest.raises(UploadRejected, match="PDF header"):
        validate_upload("bill.pdf", b"<Invoice />")


def test_upload_size_limit_is_enforced():
    with pytest.raises(UploadRejected, match="exceeds"):
        validate_upload("invoice.xml", b"<x />", max_bytes=2)


def test_zip_member_cannot_contain_path_segments():
    assert safe_archive_member("../../folder\\evil.xml") == "evil.xml"
    assert "/" not in safe_archive_member("C:\\temp\\invoice.xml")


def test_empty_safe_filename_is_rejected():
    with pytest.raises(UploadRejected):
        safe_archive_member("../../")


def test_invalid_upload_suffix_is_rejected():
    with pytest.raises(UploadRejected, match="Only XML and PDF"):
        validate_upload("invoice.docx", b"not a supported format")


def test_invalid_xml_content_is_rejected():
    with pytest.raises(UploadRejected, match="does not look like XML"):
        validate_upload("invoice.xml", b"not XML")


def test_pdf_without_header_is_rejected():
    with pytest.raises(UploadRejected, match="PDF header"):
        validate_upload("invoice.pdf", b"plain text")


def test_invalid_max_bytes_is_rejected():
    with pytest.raises(ValueError, match="positive"):
        validate_upload("invoice.xml", b"<x/>", max_bytes=0)


def test_utf8_bom_xml_is_accepted():
    result = validate_upload("invoice.xml", b"\xef\xbb\xbf  <Invoice />")
    assert result.suffix == ".xml"

from __future__ import annotations

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

pytest.importorskip('fastapi')
pytest.importorskip('pypdf')
pytest.importorskip('PIL')

from fastapi import HTTPException
from pypdf import PdfWriter
from pypdf.generic import NameObject, TextStringObject

from app.services import file_validation
from app.services.file_validation import MAX_PDF_PAGES, validate_upload, validate_stored_upload


def test_rejects_docx_with_path_traversal():
    data = BytesIO()
    with ZipFile(data, 'w', ZIP_DEFLATED) as archive:
        archive.writestr('[Content_Types].xml', '<Types/>')
        archive.writestr('word/document.xml', '<document/>')
        archive.writestr('../outside.txt', 'unsafe')
    with pytest.raises(HTTPException, match='damaged or uses an unsupported format'):
        validate_upload('unsafe.docx', data.getvalue(), 10)


def test_rejects_docx_with_suspicious_expansion_ratio():
    data = BytesIO()
    with ZipFile(data, 'w', ZIP_DEFLATED) as archive:
        archive.writestr('[Content_Types].xml', '<Types/>')
        archive.writestr('word/document.xml', 'A' * 300_000)
    with pytest.raises(HTTPException, match='damaged or uses an unsupported format'):
        validate_upload('bomb.docx', data.getvalue(), 10)


def test_rejects_pdf_with_open_action():
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.root_object.update({NameObject('/OpenAction'): TextStringObject('https://example.invalid')})
    data = BytesIO()
    writer.write(data)
    with pytest.raises(HTTPException, match='active content or embedded files'):
        validate_upload('active.pdf', data.getvalue(), 10)


def test_reports_password_protection_for_pdf_instead_of_generic_damage_message():
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.encrypt('secret')
    data = BytesIO()
    writer.write(data)
    with pytest.raises(HTTPException, match='Password-protected PDFs are not supported'):
        validate_upload('protected.pdf', data.getvalue(), 10)


def test_accepts_a_standard_c2pa_content_credentials_manifest():
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.add_attachment('Content Credentials', b'\x00\x00\x00\x04jumb')
    spec = writer.root_object['/Names']['/EmbeddedFiles']['/Names'][1].get_object()
    spec[NameObject('/AFRelationship')] = NameObject('/C2PA_Manifest')
    spec[NameObject('/Subtype')] = TextStringObject('application/c2pa')
    stream = spec['/EF']['/F'].get_object()
    stream[NameObject('/Type')] = NameObject('/EmbeddedFile')
    stream[NameObject('/Subtype')] = TextStringObject('application/c2pa')
    data = BytesIO()
    writer.write(data)

    name, mime = validate_upload('content-credentials.pdf', data.getvalue(), 10)

    assert name == 'content-credentials.pdf'
    assert mime == 'application/pdf'


def test_still_rejects_non_c2pa_embedded_pdf_files():
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.add_attachment('evidence.exe', b'not executable, still an attachment')
    data = BytesIO()
    writer.write(data)

    with pytest.raises(HTTPException, match='embedded file other than Content Credentials'):
        validate_upload('attached-file.pdf', data.getvalue(), 10)


def test_accepts_a_two_thousand_page_pdf_for_background_processing():
    writer = PdfWriter()
    for _ in range(2_000):
        writer.add_blank_page(width=72, height=72)
    data = BytesIO()
    writer.write(data)

    name, mime = validate_upload('legal-bundle.pdf', data.getvalue(), 20)

    assert name == 'legal-bundle.pdf'
    assert mime == 'application/pdf'
    assert MAX_PDF_PAGES >= 2_000


def test_stored_pdf_validation_skips_repeating_deep_safety_scan(monkeypatch):
    monkeypatch.setattr(file_validation, '_check_pdf_safety', lambda *_: pytest.fail('deep PDF scan repeated'))

    name, mime = validate_stored_upload('already-checked.pdf', b'%PDF-1.7 stored original', 20)

    assert name == 'already-checked.pdf'
    assert mime == 'application/pdf'

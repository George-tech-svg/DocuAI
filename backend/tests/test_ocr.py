from pathlib import Path
import sys
from types import SimpleNamespace
import pytest

from app.services import ocr


def test_scanned_pdf_page_uses_ocr_fallback(monkeypatch):
    pytest.importorskip('fitz')
    fixture = Path(__file__).parent / 'fixtures' / 'scanned_sample.pdf'
    content = fixture.read_bytes()
    called = []
    monkeypatch.setattr(ocr, '_ocr_image', lambda image: ('Sample scanned page text', 87.5))

    result = ocr.extract_document('scanned_sample.pdf', content, on_ocr=lambda: called.append(True))

    assert result['ocr_used'] is True
    assert result['ocr_confidence'] == 87.5
    assert result['pages'] == [(1, 'Sample scanned page text'), (2, 'Sample scanned page text')]
    assert called == [True, True]


def test_bad_scanned_page_is_recorded_without_raising(monkeypatch):
    pytest.importorskip('fitz')
    fixture = Path(__file__).parent / 'fixtures' / 'scanned_sample.pdf'
    calls = iter([
        lambda image: (_ for _ in ()).throw(RuntimeError('tesseract failed')),
        lambda image: ('Second page text', 91.0),
    ])
    monkeypatch.setattr(ocr, '_ocr_image', lambda image: next(calls)(image))

    result = ocr.extract_document('scanned_sample.pdf', fixture.read_bytes())

    assert result['ocr_used'] is True
    assert result['ocr_failures'] == 1
    assert result['pages'] == [(1, ''), (2, 'Second page text')]


def test_image_ocr_retries_low_contrast_photo_with_enhancement(monkeypatch):
    from PIL import Image

    calls = []

    def image_to_data(image, **kwargs):
        calls.append((image.mode, kwargs.get('config', '')))
        if len(calls) == 1:
            return {'text': [''], 'conf': ['-1']}
        return {'text': ['Visible', 'text'], 'conf': ['86', '92']}

    monkeypatch.setitem(sys.modules, 'pytesseract', SimpleNamespace(
        Output=SimpleNamespace(DICT='dict'), image_to_data=image_to_data,
    ))
    text, confidence = ocr._ocr_image(Image.new('RGB', (80, 60), 'white'))

    assert text == 'Visible text'
    assert confidence == 89
    assert calls == [('RGB', ''), ('L', '--psm 6')]


def test_extracts_all_pages_from_a_two_thousand_page_text_pdf(monkeypatch):
    import pypdf

    class TextPage:
        def extract_text(self):
            return 'This is searchable legal text from this page.'

    class Reader:
        pages = [TextPage() for _ in range(2_000)]

    monkeypatch.setattr(pypdf, 'PdfReader', lambda *_args, **_kwargs: Reader())
    monkeypatch.setitem(sys.modules, 'fitz', SimpleNamespace(open=lambda **_kwargs: pytest.fail('text PDF should not need OCR')))

    result = ocr.extract_document('legal-bundle.pdf', b'%PDF-test')

    assert len(result['pages']) == 2_000
    assert result['pages'][0][0] == 1
    assert result['pages'][-1][0] == 2_000
    assert result['ocr_used'] is False


def test_extracts_a_two_thousand_page_scanned_pdf_page_by_page(monkeypatch):
    import pypdf

    class ScannedPage:
        def extract_text(self):
            return ''

    class Reader:
        pages = [ScannedPage() for _ in range(2_000)]

    class RenderedPdf:
        def load_page(self, index):
            return index

        def close(self):
            pass

    ocr_calls = []
    monkeypatch.setattr(pypdf, 'PdfReader', lambda *_args, **_kwargs: Reader())
    monkeypatch.setitem(sys.modules, 'fitz', SimpleNamespace(open=lambda **_kwargs: RenderedPdf()))
    monkeypatch.setattr(ocr, '_ocr_pdf_page', lambda page: page)
    monkeypatch.setattr(ocr, '_ocr_image', lambda page: (ocr_calls.append(page) or 'Scanned legal text', 90.0))

    result = ocr.extract_document('scanned-legal-bundle.pdf', b'%PDF-test')

    assert len(result['pages']) == len(ocr_calls) == 2_000
    assert result['pages'][0] == (1, 'Scanned legal text')
    assert result['pages'][-1] == (2_000, 'Scanned legal text')
    assert result['ocr_used'] is True

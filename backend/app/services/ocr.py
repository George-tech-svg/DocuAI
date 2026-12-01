"""Per-page OCR helpers; native dependencies are installed on the worker only."""

from __future__ import annotations

from io import BytesIO
from statistics import mean
from zipfile import ZipFile, BadZipFile

OCR_LANGUAGE = 'eng+swa'
LOW_CONFIDENCE_THRESHOLD = 60.0
MIN_PAGE_TEXT_CHARS = 30


def _ocr_image(image) -> tuple[str, float | None]:
    import pytesseract
    from pytesseract import Output
    from PIL import ImageOps, ImageEnhance

    def recognize(candidate, config=''):
        result = pytesseract.image_to_data(
            candidate, lang=OCR_LANGUAGE, config=config, output_type=Output.DICT,
        )
        words: list[str] = []
        confidences: list[float] = []
        for word, raw_confidence in zip(result.get('text', []), result.get('conf', [])):
            word = word.strip()
            try:
                confidence = float(raw_confidence)
            except (TypeError, ValueError):
                continue
            if word and confidence >= 0:
                words.append(word)
                confidences.append(confidence)
        return ' '.join(words), mean(confidences) if confidences else None

    text, confidence = recognize(image)
    if text:
        return text, confidence

    # Phone photos and chat-app images are often compressed or low contrast.
    # Retry once with a clearer grayscale rendering and a text-block layout.
    enhanced = ImageOps.autocontrast(image.convert('L'))
    enhanced = ImageEnhance.Sharpness(enhanced).enhance(1.5)
    if max(enhanced.size) < 2400:
        scale = min(2.0, 2400 / max(enhanced.size))
        enhanced = enhanced.resize(
            (max(1, round(enhanced.width * scale)), max(1, round(enhanced.height * scale))),
        )
    return recognize(enhanced, config='--psm 6')


def _open_image(content: bytes, suffix: str):
    from PIL import Image
    if suffix == '.heic':
        import pillow_heif
        pillow_heif.register_heif_opener()
    image = Image.open(BytesIO(content))
    if image.width <= 0 or image.height <= 0 or image.width * image.height > 16_000_000:
        raise ValueError('This image is too large to process safely. Please resize it and try again.')
    image = image.convert('RGB')
    if suffix == '.heic':
        converted = BytesIO()
        image.save(converted, format='JPEG', quality=92)
        converted.seek(0)
        image = Image.open(converted).convert('RGB')
    return image


def _ocr_pdf_page(pdf_page):
    import fitz
    from PIL import Image
    rect = pdf_page.rect
    if rect.width <= 0 or rect.height <= 0:
        raise ValueError('This PDF page has invalid dimensions.')
    scale = min(2.0, 6000 / max(rect.width, rect.height), (16_000_000 / (rect.width * rect.height)) ** 0.5)
    pixmap = pdf_page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
    return Image.open(BytesIO(pixmap.tobytes('png'))).convert('RGB')


def extract_document(name: str, content: bytes, on_ocr=None) -> dict:
    """Extract common file formats and OCR sparse PDF pages or photos.

    Individual OCR failures are recorded and skipped; another page can still
    produce a useful, ready document. The caller can surface a safe failure if
    no text was recovered from any page.
    """
    suffix = name.lower().rsplit('.', 1)[-1] if '.' in name else ''
    pages: list[tuple[int, str]] = []
    confidences: list[float] = []
    ocr_used = False
    ocr_failures = 0
    ocr_error = None

    def note_ocr_error(exc: Exception):
        nonlocal ocr_error
        message = str(exc)
        if isinstance(exc, ValueError) and (message.startswith('This image is too large') or message.startswith('This PDF page')):
            ocr_error = message
        elif ocr_error is None:
            ocr_error = 'We could not read text from a scanned page. Try a clearer scan or photo.'

    if suffix == 'txt':
        return {'pages': [(1, content.decode('utf-8-sig', errors='replace'))], 'ocr_used': False, 'ocr_confidence': None, 'ocr_failures': 0}
    if suffix == 'docx':
        from docx import Document as WordDocument
        try:
            with ZipFile(BytesIO(content)) as archive:
                members = archive.infolist()
                expanded_bytes = sum(member.file_size for member in members)
                if len(members) > 5000 or expanded_bytes > 50_000_000:
                    raise ValueError('This Word document expands beyond the safe processing limit.')
        except BadZipFile as exc:
            raise ValueError('This Word document is damaged or invalid.') from exc
        document = WordDocument(BytesIO(content))
        text = '\n'.join(p.text for p in document.paragraphs)
        for table in document.tables:
            text += '\n' + '\n'.join(' | '.join(cell.text for cell in row.cells) for row in table.rows)
        return {'pages': [(1, text)], 'ocr_used': False, 'ocr_confidence': None, 'ocr_failures': 0}

    if suffix == 'xlsx':
        from openpyxl import load_workbook
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
        pages = []
        total_chars = 0
        try:
            for sheet_number, sheet in enumerate(workbook.worksheets, 1):
                lines = [f'Sheet: {sheet.title}']
                for row in sheet.iter_rows(values_only=True):
                    values = [str(value) for value in row if value is not None]
                    if values:
                        line = ' | '.join(values)
                        total_chars += len(line)
                        if total_chars > 5_000_000:
                            raise ValueError('The spreadsheet contains too much text to index safely.')
                        lines.append(line)
                pages.append((sheet_number, '\n'.join(lines)))
        finally:
            workbook.close()
        return {'pages': pages, 'ocr_used': False, 'ocr_confidence': None, 'ocr_failures': 0}

    if suffix == 'pptx':
        from pptx import Presentation
        presentation = Presentation(BytesIO(content))
        pages = []
        total_chars = 0
        for slide_number, slide in enumerate(presentation.slides, 1):
            lines = []
            for shape in slide.shapes:
                if getattr(shape, 'has_text_frame', False):
                    text = shape.text.strip()
                    if text: lines.append(text)
                if getattr(shape, 'has_table', False):
                    lines.extend(' | '.join(cell.text for cell in row.cells) for row in shape.table.rows)
            page_text = '\n'.join(lines)
            total_chars += len(page_text)
            if total_chars > 5_000_000:
                raise ValueError('The presentation contains too much text to index safely.')
            pages.append((slide_number, page_text))
        return {'pages': pages, 'ocr_used': False, 'ocr_confidence': None, 'ocr_failures': 0}

    if suffix in {'jpg', 'jpeg', 'png', 'heic'}:
        try:
            image = _open_image(content, f'.{suffix}')
            if on_ocr: on_ocr()
            text, confidence = _ocr_image(image)
            ocr_used = True
            confidences.append(confidence if confidence is not None else 0.0)
            pages.append((1, text))
        except Exception as exc:
            ocr_used = True
            ocr_failures += 1
            confidences.append(0.0)
            note_ocr_error(exc)
            pages.append((1, ''))
        return {'pages': pages, 'ocr_used': ocr_used, 'ocr_confidence': mean(confidences) if confidences else None, 'ocr_failures': ocr_failures, 'ocr_error': ocr_error}

    if suffix in {'csv', 'md', 'json'}:
        return {'pages': [(1, content.decode('utf-8-sig', errors='replace'))], 'ocr_used': False, 'ocr_confidence': None, 'ocr_failures': 0}

    if suffix == 'html':
        from html.parser import HTMLParser

        class PlainText(HTMLParser):
            def __init__(self):
                super().__init__()
                self.parts = []
                self.hidden_depth = 0

            def handle_starttag(self, tag, attrs):
                if tag in {'script', 'style', 'noscript'}: self.hidden_depth += 1

            def handle_endtag(self, tag):
                if tag in {'script', 'style', 'noscript'} and self.hidden_depth: self.hidden_depth -= 1

            def handle_data(self, data):
                if not self.hidden_depth and data.strip(): self.parts.append(data.strip())

        parser = PlainText()
        parser.feed(content.decode('utf-8-sig', errors='replace'))
        return {'pages': [(1, '\n'.join(parser.parts))], 'ocr_used': False, 'ocr_confidence': None, 'ocr_failures': 0}

    if suffix != 'pdf':
        raise ValueError('This file type is not supported. Use PDF, DOCX, PPTX, XLSX, TXT, CSV, Markdown, JSON, HTML, JPG, PNG, or HEIC.')

    import pypdf

    reader = pypdf.PdfReader(BytesIO(content))
    if getattr(reader, 'is_encrypted', False):
        raise ValueError('Password-protected PDFs are not supported.')
    total_pages = len(reader.pages)
    for index, page in enumerate(reader.pages):
        page_number = index + 1
        text = page.extract_text() or ''
        pages.append((page_number, text))

    sparse_indexes = [
        index for index, (_, text) in enumerate(pages)
        if len(text.strip()) < MIN_PAGE_TEXT_CHARS
    ]
    if not sparse_indexes:
        return {'pages': pages, 'ocr_used': False, 'ocr_confidence': None, 'ocr_failures': 0, 'ocr_error': None}

    from fitz import open as open_pdf
    pdf = open_pdf(stream=content, filetype='pdf')
    try:
        if hasattr(pdf, '__len__'):
            rendered_page_count = len(pdf)
        else:
            rendered_page_count = total_pages
        for index in sparse_indexes:
            if index >= rendered_page_count:
                continue
            page = pdf.load_page(index)
            ocr_used = True
            try:
                if on_ocr:
                    on_ocr()
                image = _ocr_pdf_page(page)
                ocr_text, confidence = _ocr_image(image)
                if ocr_text.strip():
                    pages[index] = (index + 1, ocr_text)
                confidences.append(confidence if confidence is not None else 0.0)
            except Exception as exc:
                ocr_failures += 1
                confidences.append(0.0)
                note_ocr_error(exc)
    finally:
        pdf.close()
    return {'pages': pages, 'ocr_used': ocr_used, 'ocr_confidence': mean(confidences) if confidences else None, 'ocr_failures': ocr_failures, 'ocr_error': ocr_error}

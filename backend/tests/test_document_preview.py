from io import BytesIO

import pytest

pytest.importorskip('PIL')
pytest.importorskip('pillow_heif')

from PIL import Image
import pillow_heif

from app.api.v1.endpoints.collaboration import _browser_image


def test_heic_reader_preview_is_converted_to_browser_supported_jpeg():
    encoded = BytesIO()
    pillow_heif.from_pillow(Image.new('RGB', (12, 8), 'red')).save(encoded)
    original = encoded.getvalue()

    filename, preview = _browser_image('evidence.heic', original)

    assert filename == 'evidence.jpg'
    with Image.open(BytesIO(preview)) as image:
        assert image.format == 'JPEG'
        assert image.size == (12, 8)


def test_non_heic_reader_preview_keeps_original_bytes():
    original = b'unchanged image bytes'

    filename, preview = _browser_image('evidence.jpg', original)

    assert filename == 'evidence.jpg'
    assert preview is original

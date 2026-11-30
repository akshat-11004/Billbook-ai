import io

import pytest
from PIL import Image

from src.document_processing import MAX_PDF_PAGES, DocumentError, load_pages


def image_bytes(file_format, count=1):
    with io.BytesIO() as buffer:
        image = Image.new("RGB", (40, 60), "white")
        if file_format == "PDF":
            image.save(
                buffer,
                format=file_format,
                save_all=True,
                append_images=[image] * (count - 1),
            )
        else:
            image.save(buffer, format=file_format)
        return buffer.getvalue()


@pytest.mark.parametrize(
    ("filename", "file_format"),
    [("bill.JPG", "JPEG"), ("bill.jpeg", "JPEG"), ("bill.png", "PNG")],
)
def test_image_preview(filename, file_format):
    (page,) = load_pages(filename, image_bytes(file_format))
    assert page.label == filename
    with Image.open(io.BytesIO(page.image)) as preview:
        assert preview.format == "JPEG"
        assert preview.size == (40, 60)


def test_pdf_page_labels_and_limits():
    content = image_bytes("PDF", 2)
    pages = load_pages("invoice.pdf", content)
    assert [page.label for page in pages] == [
        "invoice.pdf (page 1 of 2)",
        "invoice.pdf (page 2 of 2)",
    ]
    with pytest.raises(DocumentError, match="Only 1 page"):
        load_pages("invoice.pdf", content, remaining_pages=1)
    with pytest.raises(DocumentError, match="A PDF must contain"):
        load_pages("invoice.pdf", image_bytes("PDF", MAX_PDF_PAGES + 1))


@pytest.mark.parametrize("name", ["broken.png", "broken.pdf", "wrong.txt"])
def test_unreadable_or_unsupported_file(name):
    with pytest.raises(DocumentError):
        load_pages(name, b"invalid content")

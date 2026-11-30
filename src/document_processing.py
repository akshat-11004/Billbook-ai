"""Turn uploads into in-memory page images for preview and extraction."""

import io
import math
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

import pypdfium2 as pdfium
from PIL import Image, ImageOps

MAX_FILE_MB = 10
MAX_FILES_PER_UPLOAD = 10
MAX_PDF_PAGES = 24
MAX_SESSION_PAGES = 24
MAX_IMAGE_PIXELS = 30_000_000
PREVIEW_EDGE = 2400
PDF_LOCK = Lock()  # PDFium calls must not overlap across Streamlit sessions.
FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG"}


class DocumentError(ValueError):
    pass


@dataclass(frozen=True)
class DocumentPage:
    filename: str
    image: bytes
    number: int | None = None
    total: int | None = None

    @property
    def label(self):
        if self.number is None:
            return self.filename
        return f"{self.filename} (page {self.number} of {self.total})"


def to_jpeg(image):
    image.thumbnail((PREVIEW_EDGE, PREVIEW_EDGE))
    # Render transparent receipt backgrounds on white and drop source metadata.
    if "A" in image.getbands() or "transparency" in image.info:
        rgba = image.convert("RGBA")
        image = Image.new("RGB", rgba.size, "white")
        image.paste(rgba, mask=rgba.getchannel("A"))
    with io.BytesIO() as output:
        image.convert("RGB").save(output, format="JPEG", quality=90)
        return output.getvalue()


def load_pages(filename, content, remaining_pages=MAX_SESSION_PAGES):
    if not content:
        raise DocumentError("This file is empty.")
    if len(content) > MAX_FILE_MB * 1024 * 1024:
        raise DocumentError(f"Files must be {MAX_FILE_MB} MB or smaller.")
    extension = Path(filename).suffix.lower()
    if extension not in {*FORMATS, ".pdf"}:
        raise DocumentError("Choose a JPG, JPEG, PNG, or PDF file.")
    if remaining_pages < 1:
        raise DocumentError(
            f"This session has reached its {MAX_SESSION_PAGES}-page limit."
        )

    try:
        if extension == ".pdf":
            return render_pdf(filename, content, remaining_pages)
        with Image.open(io.BytesIO(content), formats=[FORMATS[extension]]) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise DocumentError(
                    "The image is too large to decode. Resize it and upload again."
                )
            return [DocumentPage(filename, to_jpeg(ImageOps.exif_transpose(image)))]
    except (
        OSError,
        ValueError,
        SyntaxError,
        OverflowError,
        Image.DecompressionBombError,
        pdfium.PdfiumError,
    ) as error:
        if isinstance(error, DocumentError):
            raise
        raise DocumentError(
            "This file could not be opened. It may be damaged, locked, or the wrong format."
        ) from None


def render_pdf(filename, content, remaining_pages):
    pages = []
    with PDF_LOCK, pdfium.PdfDocument(content) as document:
        total = len(document)
        if not 1 <= total <= MAX_PDF_PAGES:
            raise DocumentError(
                f"A PDF must contain between 1 and {MAX_PDF_PAGES} pages."
            )
        if total > remaining_pages:
            raise DocumentError(
                f"Only {remaining_pages} page(s) fit in this session. Try a smaller PDF."
            )
        for index in range(total):
            # The bitmap must stay open until Pillow finishes reading its pixels.
            page = document[index]
            try:
                longest = max(page.get_size())
                if not math.isfinite(longest) or longest <= 0:
                    raise DocumentError("This PDF has an invalid page size.")
                scale = min(2.5, PREVIEW_EDGE / longest)
                bitmap = page.render(scale=scale)
                try:
                    image = to_jpeg(bitmap.to_pil())
                finally:
                    bitmap.close()
                pages.append(DocumentPage(filename, image, index + 1, total))
            finally:
                page.close()
    return pages

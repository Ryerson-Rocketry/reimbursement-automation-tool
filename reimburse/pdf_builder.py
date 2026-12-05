"""Combine receipts (PDFs and images) into one PDF, in the order given."""

import io
import logging
from pathlib import Path

import img2pdf
from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter

PDF_EXT = {".pdf"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp"}
SUPPORTED_EXT = PDF_EXT | IMAGE_EXT

# pypdf warns about harmless quirks in store-generated PDFs
# ("Ignoring wrong pointing object ..."); real failures still raise.
logging.getLogger("pypdf").setLevel(logging.ERROR)
logging.getLogger("img2pdf").setLevel(logging.ERROR)

# Images are scaled to fit inside a Letter page (8.5x11 in) with a small margin.
_LETTER = (img2pdf.in_to_pt(8.5), img2pdf.in_to_pt(11))
_LAYOUT = img2pdf.get_layout_fun(_LETTER, fit=img2pdf.FitMode.into)


class PdfBuildError(Exception):
    pass


def _image_to_pdf_bytes(path: Path) -> bytes:
    """Lossless where possible (img2pdf); falls back to Pillow re-encode for
    formats img2pdf rejects (e.g. PNG with transparency, WebP)."""
    try:
        return img2pdf.convert(str(path), layout_fun=_LAYOUT,
                               rotation=img2pdf.Rotation.ifvalid)
    except Exception:
        pass
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, "white")
            bg.paste(im, mask=im.split()[-1])
            im = bg
        else:
            im = im.convert("RGB")
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=92)
    return img2pdf.convert(buf.getvalue(), layout_fun=_LAYOUT)


def combine(inputs: list[Path], output: Path) -> Path:
    """Write all inputs into `output`. Raises PdfBuildError naming the bad file."""
    if not inputs:
        raise PdfBuildError("No files selected.")
    writer = PdfWriter()
    try:
        for path in map(Path, inputs):
            ext = path.suffix.lower()
            try:
                if ext in PDF_EXT:
                    reader = PdfReader(path)
                    if reader.is_encrypted and not reader.decrypt(""):
                        raise PdfBuildError(f"{path.name} is password-protected.")
                    writer.append(reader)
                elif ext in IMAGE_EXT:
                    writer.append(PdfReader(io.BytesIO(_image_to_pdf_bytes(path))))
                else:
                    raise PdfBuildError(f"{path.name}: unsupported file type '{ext}'.")
            except PdfBuildError:
                raise
            except Exception as e:
                raise PdfBuildError(f"Could not read {path.name}: {e}") from e
        output.parent.mkdir(parents=True, exist_ok=True)
        with open(output, "wb") as f:
            writer.write(f)
    finally:
        writer.close()
    return output


def text_page(title: str, lines: list[str], output: Path) -> Path:
    """A Letter-size PDF page with a title and wrapped text (e.g. a note).
    Drawn with Pillow's built-in font, so no extra fonts or libraries are needed."""
    import textwrap

    from PIL import ImageDraw, ImageFont

    dpi, margin = 150, 120
    page = Image.new("RGB", (int(8.5 * dpi), 11 * dpi), "white")
    draw = ImageDraw.Draw(page)
    title_font = ImageFont.load_default(size=40)
    body_font = ImageFont.load_default(size=28)
    y = margin
    draw.text((margin, y), title, fill="black", font=title_font)
    y += 90
    width_chars = 70
    for line in lines:
        for part in textwrap.wrap(line, width_chars) or [""]:
            draw.text((margin, y), part, fill="black", font=body_font)
            y += 42
        y += 14
    buf = io.BytesIO()
    page.save(buf, format="JPEG", quality=90)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(img2pdf.convert(buf.getvalue(), layout_fun=_LAYOUT))
    return output

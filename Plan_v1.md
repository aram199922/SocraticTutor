PDF
 │
 ├── Native Armenian text ─────────► extract directly from PDF
 │
 └── Render page to image
            │
            ▼
      PP-StructureV3
            │
      ┌─────┼───────────┐
      ▼     ▼           ▼
   formula figure      table
      │     │
      ▼     ▼
   LaTeX   PNG crop
      │     │
      └─────┴──────────────┐
                           ▼
                    Unified JSON
                           │
                           ▼
                       Markdown

You do not need OCArm at this stage. If native Armenian extraction works, using OCR on it would add recognition errors for no benefit. The pypdf documentation itself recommends preserving text from digitally born PDFs instead of rendering everything and OCRing it.

For the implementation, I would use PyMuPDF in addition to pypdf, because PyMuPDF gives you the native text together with precise page coordinates and can render/crop pages. Its get_text() modes expose blocks/words with bounding boxes.

PP-StructureV3 then gives you ordered layout blocks such as text, formula, image, figure and table. Its result contains block_bbox, block_label, reading order, formula results and recognized LaTeX.

1. Create an environment

I recommend Python 3.10 or 3.11.

python -m venv .venv

Linux/macOS:

source .venv/bin/activate

Windows:

.venv\Scripts\activate

Then:

python -m pip install --upgrade pip
python -m pip install pymupdf pillow numpy
python -m pip install "paddleocr[doc-parser]"

doc-parser is the current PaddleOCR dependency group containing PP-StructureV3 and its document-parsing/formula capabilities.

For a normal x86 CPU installation, Paddle currently documents:

python -m pip install paddlepaddle==3.3.0 -i https://www.paddlepaddle.org.cn/packages/stable/cpu/

If you have an NVIDIA GPU, use the Paddle package matching your CUDA version instead.

2. Project structure

Make:

textbook-parser/
│
├── book.pdf
├── parse_book.py
│
└── output/
3. Use this first working pipeline

Save this as parse_book.py.

from pathlib import Path
import json

import numpy as np
import pymupdf
from PIL import Image
from paddleocr import PPStructureV3


# =========================================================
# CONFIG
# =========================================================

PDF_PATH = Path("book.pdf")
OUTPUT_DIR = Path("output")

PAGE_IMAGES_DIR = OUTPUT_DIR / "pages"
FIGURES_DIR = OUTPUT_DIR / "figures"
FORMULAS_DIR = OUTPUT_DIR / "formulas"
TABLES_DIR = OUTPUT_DIR / "tables"

# 200 DPI is a good starting point.
# Increase to 250-300 if small formulas are being missed.
DPI = 200

# TEST FIRST.
# Set to None when ready for the whole book.
MAX_PAGES = 10


# =========================================================
# LABEL GROUPS
# =========================================================

FIGURE_LABELS = {
    "image",
    "figure",
    "chart",
    "header_image",
    "footer_image",
}

FORMULA_LABELS = {
    "formula",
}

TABLE_LABELS = {
    "table",
}

HEADING_LABELS = {
    "doc_title",
    "paragraph_title",
}

# Everything else that contains normal text will
# generally be read from the native PDF text layer.


# =========================================================
# HELPERS
# =========================================================

def ensure_dirs():
    for p in [
        OUTPUT_DIR,
        PAGE_IMAGES_DIR,
        FIGURES_DIR,
        FORMULAS_DIR,
        TABLES_DIR,
    ]:
        p.mkdir(parents=True, exist_ok=True)


def render_page(page, dpi=DPI):
    """
    Render a PDF page to a high-resolution RGB PIL image.
    """
    pix = page.get_pixmap(
        dpi=dpi,
        colorspace=pymupdf.csRGB,
        alpha=False,
    )

    img = Image.frombytes(
        "RGB",
        [pix.width, pix.height],
        pix.samples,
    )

    return img


def normalize_bbox(bbox):
    """
    Convert bbox values to normal Python floats:
    [x1, y1, x2, y2]
    """
    return [float(x) for x in bbox]


def polygon_to_bbox(poly):
    """
    Convert a quadrilateral/polygon into [x1, y1, x2, y2].
    """
    pts = np.asarray(poly)

    xs = pts[:, 0]
    ys = pts[:, 1]

    return [
        float(xs.min()),
        float(ys.min()),
        float(xs.max()),
        float(ys.max()),
    ]


def image_bbox_to_pdf_bbox(image_bbox, page, image):
    """
    Paddle sees image pixels.
    PyMuPDF sees PDF page coordinates.

    Convert:
        image pixels -> PDF points
    """

    sx = page.rect.width / image.width
    sy = page.rect.height / image.height

    x1, y1, x2, y2 = image_bbox

    return [
        x1 * sx,
        y1 * sy,
        x2 * sx,
        y2 * sy,
    ]


def extract_native_text(page, image_bbox, image):
    """
    Extract ONLY the native PDF text inside a detected layout rectangle.
    """

    pdf_bbox = image_bbox_to_pdf_bbox(
        image_bbox,
        page,
        image,
    )

    rect = pymupdf.Rect(*pdf_bbox)

    text = page.get_text(
        "text",
        clip=rect,
        sort=True,
    )

    return text.strip()


def save_crop(image, bbox, path, padding=4):
    """
    Save a cropped region from the rendered page.
    """

    x1, y1, x2, y2 = bbox

    x1 = max(0, int(x1) - padding)
    y1 = max(0, int(y1) - padding)

    x2 = min(image.width, int(x2) + padding)
    y2 = min(image.height, int(y2) + padding)

    crop = image.crop((x1, y1, x2, y2))
    crop.save(path)

    return str(path)


def bbox_iou(a, b):
    """
    Intersection-over-Union between two rectangles.
    """

    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b

    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)

    iw = max(0, ix2 - ix1)
    ih = max(0, iy2 - iy1)

    intersection = iw * ih

    area_a = max(0, ax2 - ax1) * max(0, ay2 - ay1)
    area_b = max(0, bx2 - bx1) * max(0, by2 - by1)

    union = area_a + area_b - intersection

    if union == 0:
        return 0.0

    return intersection / union


def find_matching_formula(block_bbox, formula_results):
    """
    Find the formula recognition result whose polygon
    overlaps this layout formula block the most.
    """

    best = None
    best_score = 0

    for formula in formula_results:

        poly = formula.get("rec_polys")

        if poly is None:
            continue

        formula_bbox = polygon_to_bbox(poly)

        score = bbox_iou(
            block_bbox,
            formula_bbox,
        )

        if score > best_score:
            best_score = score
            best = formula

    return best, best_score


# =========================================================
# MARKDOWN
# =========================================================

def page_to_markdown(page_data):

    md = []

    md.append(
        f"\n\n<!-- SOURCE PAGE {page_data['page']} -->\n"
    )

    for element in page_data["elements"]:

        kind = element["type"]

        if kind == "text":

            text = element.get("text", "").strip()

            if not text:
                continue

            label = element.get("label")

            if label == "doc_title":
                md.append(f"# {text}\n")

            elif label == "paragraph_title":
                md.append(f"## {text}\n")

            else:
                md.append(text + "\n")

        elif kind == "formula":

            latex = element.get("latex", "").strip()

            if latex:
                md.append(
                    f"\n$$\n{latex}\n$$\n"
                )

        elif kind == "figure":

            path = element["image"]

            md.append(
                f"\n![Figure from page {page_data['page']}]"
                f"({path})\n"
            )

        elif kind == "table":

            # First version:
            # retain the image and any HTML Paddle produced.
            html = element.get("html")

            if html:
                md.append("\n" + html + "\n")
            else:
                md.append(
                    f"\n[Table image: {element['image']}]\n"
                )

    return "\n".join(md)


# =========================================================
# MAIN
# =========================================================

def main():

    ensure_dirs()

    print("Opening PDF...")
    doc = pymupdf.open(PDF_PATH)

    print("Loading PP-StructureV3...")

    pipeline = PPStructureV3(
        device="cpu",

        use_formula_recognition=True,
        use_table_recognition=True,

        # No need for these on a clean digital textbook:
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        use_seal_recognition=False,
        use_chart_recognition=False,
    )

    total_pages = len(doc)

    if MAX_PAGES is not None:
        total_pages = min(
            total_pages,
            MAX_PAGES,
        )

    book_pages = []
    complete_markdown = []

    for page_index in range(total_pages):

        print(
            f"Processing page "
            f"{page_index + 1}/{total_pages}"
        )

        page = doc[page_index]

        # -------------------------------------------------
        # 1. Render
        # -------------------------------------------------

        image = render_page(page)

        page_image_path = (
            PAGE_IMAGES_DIR /
            f"page_{page_index + 1:04d}.png"
        )

        image.save(page_image_path)

        # -------------------------------------------------
        # 2. Layout + formula analysis
        # -------------------------------------------------

        image_array = np.asarray(image)

        predictions = list(
            pipeline.predict(
                input=image_array
            )
        )

        if not predictions:
            print("No Paddle result.")
            continue

        result_object = predictions[0]

        raw = result_object.json

        # Paddle versions may expose the payload wrapped in
        # {"res": {...}}.
        result = raw.get("res", raw)

        parsing_blocks = result.get(
            "parsing_res_list",
            []
        )

        formula_results = result.get(
            "formula_res_list",
            []
        )

        table_results = result.get(
            "table_res_list",
            []
        )

        # -------------------------------------------------
        # 3. Build canonical page
        # -------------------------------------------------

        page_data = {
            "page": page_index + 1,
            "width_pdf": float(page.rect.width),
            "height_pdf": float(page.rect.height),
            "width_image": image.width,
            "height_image": image.height,
            "elements": [],
        }

        figure_number = 0
        formula_number = 0
        table_number = 0

        # parsing_res_list is already reading-order sorted.
        for order, block in enumerate(parsing_blocks):

            label = block.get(
                "block_label",
                "unknown"
            )

            bbox = normalize_bbox(
                block["block_bbox"]
            )

            # =============================================
            # FORMULA
            # =============================================

            if label in FORMULA_LABELS:

                formula_number += 1

                formula_path = (
                    FORMULAS_DIR /
                    (
                        f"page_{page_index + 1:04d}"
                        f"_formula_{formula_number:03d}.png"
                    )
                )

                save_crop(
                    image,
                    bbox,
                    formula_path,
                )

                match, overlap = find_matching_formula(
                    bbox,
                    formula_results,
                )

                if match:
                    latex = match.get(
                        "rec_formula",
                        ""
                    )
                else:
                    # Paddle sometimes places formula output
                    # directly into block_content.
                    latex = block.get(
                        "block_content",
                        ""
                    )

                element = {
                    "type": "formula",
                    "label": label,
                    "reading_order": order,
                    "bbox_image": bbox,
                    "latex": latex,
                    "formula_image": str(
                        formula_path.relative_to(
                            OUTPUT_DIR
                        )
                    ),
                    "formula_match_iou": overlap,
                    "source": "paddle_formula_recognition",
                }

                page_data["elements"].append(
                    element
                )

                continue

            # =============================================
            # FIGURE / IMAGE
            # =============================================

            if label in FIGURE_LABELS:

                figure_number += 1

                figure_path = (
                    FIGURES_DIR /
                    (
                        f"page_{page_index + 1:04d}"
                        f"_figure_{figure_number:03d}.png"
                    )
                )

                save_crop(
                    image,
                    bbox,
                    figure_path,
                    padding=8,
                )

                # Sometimes diagrams contain labels like
                # A, B, x, y, 5 cm, etc.
                native_inside = extract_native_text(
                    page,
                    bbox,
                    image,
                )

                element = {
                    "type": "figure",
                    "label": label,
                    "reading_order": order,
                    "bbox_image": bbox,
                    "image": str(
                        figure_path.relative_to(
                            OUTPUT_DIR
                        )
                    ),
                    "native_text_inside": native_inside,
                    "source": "original_page_crop",
                }

                page_data["elements"].append(
                    element
                )

                continue

            # =============================================
            # TABLE
            # =============================================

            if label in TABLE_LABELS:

                table_number += 1

                table_path = (
                    TABLES_DIR /
                    (
                        f"page_{page_index + 1:04d}"
                        f"_table_{table_number:03d}.png"
                    )
                )

                save_crop(
                    image,
                    bbox,
                    table_path,
                    padding=5,
                )

                # For V1, keep native text as well.
                native_table_text = extract_native_text(
                    page,
                    bbox,
                    image,
                )

                # Matching tables perfectly is more
                # complicated; use the same sequence order
                # as a provisional association.
                html = None

                if table_number <= len(table_results):
                    table_res = table_results[
                        table_number - 1
                    ]

                    html = table_res.get(
                        "pred_html"
                    )

                element = {
                    "type": "table",
                    "label": label,
                    "reading_order": order,
                    "bbox_image": bbox,
                    "image": str(
                        table_path.relative_to(
                            OUTPUT_DIR
                        )
                    ),
                    "native_text": native_table_text,
                    "html": html,
                    "source": "paddle_table_structure",
                }

                page_data["elements"].append(
                    element
                )

                continue

            # =============================================
            # NORMAL TEXT
            # =============================================

            native_text = extract_native_text(
                page,
                bbox,
                image,
            )

            paddle_hint = block.get(
                "block_content",
                ""
            )

            element = {
                "type": "text",
                "label": label,
                "reading_order": order,
                "bbox_image": bbox,

                # THIS is the important part:
                # use the original PDF text,
                # not Paddle OCR.
                "text": native_text,

                # Keep Paddle text only for debugging.
                "paddle_text_hint": paddle_hint,

                "source": "native_pdf",

                # If PDF extraction returned nothing,
                # review/fallback later.
                "needs_review": not bool(
                    native_text.strip()
                ),
            }

            page_data["elements"].append(
                element
            )

        # -------------------------------------------------
        # Save page JSON
        # -------------------------------------------------

        page_json_path = (
            OUTPUT_DIR /
            f"page_{page_index + 1:04d}.json"
        )

        with open(
            page_json_path,
            "w",
            encoding="utf-8",
        ) as f:

            json.dump(
                page_data,
                f,
                ensure_ascii=False,
                indent=2,
            )

        book_pages.append(page_data)

        # -------------------------------------------------
        # Markdown
        # -------------------------------------------------

        complete_markdown.append(
            page_to_markdown(page_data)
        )

    # =====================================================
    # SAVE WHOLE BOOK
    # =====================================================

    book_json = {
        "source": str(PDF_PATH),
        "pages": book_pages,
    }

    with open(
        OUTPUT_DIR / "book.json",
        "w",
        encoding="utf-8",
    ) as f:

        json.dump(
            book_json,
            f,
            ensure_ascii=False,
            indent=2,
        )

    with open(
        OUTPUT_DIR / "book.md",
        "w",
        encoding="utf-8",
    ) as f:

        f.write(
            "\n".join(complete_markdown)
        )

    print()
    print("DONE")
    print(
        "JSON:",
        OUTPUT_DIR / "book.json"
    )
    print(
        "Markdown:",
        OUTPUT_DIR / "book.md"
    )


if __name__ == "__main__":
    main()

PP-StructureV3's official Python API is indeed PPStructureV3() followed by pipeline.predict(...), and its result object exposes .json. The documented parsing result is already returned in reading order.

4. What this script actually does

Take a page containing:

§ 4. Բազմանդամներ

Գտեք արտահայտության արժեքը։

      x² + 5x + 6
      ────────── = 4
           3

        [graph]

Խնդիր 145. ...

Paddle might detect:

doc_title
text
formula
figure
text

The script then treats them differently.

Armenian title

Paddle says only:

bbox = [121, 140, 920, 220]
label = doc_title

We convert that rectangle back into PDF coordinates and ask the PDF itself:

page.get_text(
    "text",
    clip=rect
)

Result:

§ 4. Բազմանդամներ

So Armenian comes from the trusted embedded text layer.

PyMuPDF provides coordinate-bearing blocks/words and clipping specifically for this sort of page-region extraction.

5. Formula

Paddle detects the formula region:

formula
bbox = [...]

Its formula recognizer produces something like:

\frac{x^2+5x+6}{3}=4

PP-StructureV3 exposes these formula results as formula_res_list, including rec_formula and its bounding polygon.

Your JSON becomes:

{
  "type": "formula",
  "latex": "\\frac{x^2+5x+6}{3}=4",
  "formula_image": "formulas/page_0025_formula_001.png"
}

Notice that you keep both the LaTeX AND the original image.

That is very important.

6. Figures

Suppose Paddle detects:

label = figure
bbox = [...]

The script crops exactly that region from the original rendered page:

output/
└── figures/
    └── page_0025_figure_001.png

And JSON:

{
  "type": "figure",
  "image": "figures/page_0025_figure_001.png",
  "native_text_inside": "A B C 5 սմ"
}

You therefore retain the diagram.

You are not trying to turn geometry into plaintext.

PP-StructureV3's current layout model explicitly includes image/figure/formula/table categories.

7. Your output should look like this
output/
│
├── book.json
├── book.md
│
├── page_0001.json
├── page_0002.json
├── ...
│
├── pages/
│   ├── page_0001.png
│   ├── page_0002.png
│   └── ...
│
├── formulas/
│   ├── page_0012_formula_001.png
│   ├── page_0012_formula_002.png
│   └── ...
│
├── figures/
│   ├── page_0018_figure_001.png
│   └── ...
│
└── tables/
    └── ...

And book.md could become:

## Գծային հավասարումներ

Լուծենք հետևյալ հավասարումը։

$$
\frac{2x+7}{3}=4
$$

Հետևյալ նկարը ցույց է տալիս...

![Figure from page 52](figures/page_0052_figure_001.png)

### Խնդիր 214

Լուծեք հավասարումը։

$$
3x-7=14
$$

That's already extremely useful for RAG.

8. Do NOT process the whole book immediately

Keep:

MAX_PAGES = 10

Initially.

Pick pages containing:

normal Armenian text
lots of equations
fractions
exponents
geometry
graphs
exercises

Then inspect:

output/book.md

and:

output/page_XXXX.json

alongside the original page.

Only when you are happy change:

MAX_PAGES = None
9. Your most important QA test

For every page compare three things:

Armenian

Original:

Լուծեք հետևյալ հավասարումը։

Output:

Լուծեք հետևյալ հավասարումը։

Should essentially be exact because it came from the PDF rather than OCR.

Math

Original image:

5
3x+7
	​

=8

Output:

\frac{3x+7}{5}=8

Check carefully.

Formula recognition matters far more than minor prose mistakes because changing one digit or exponent changes the mathematics.

Paddle's current formula-recognition pipeline specifically produces LaTeX and is intended for simple and complex printed formula recognition.

Figures

Original:

triangle/graph/diagram

Output:

figures/page_0071_figure_002.png

Check that the detector didn't cut important parts off.

10. One issue you'll almost certainly encounter: inline math

You may have:

Եթե x = 3, ապա 2x + 7 = 13։

If native PDF extraction returns:

Եթե x = 3, ապա 2x + 7 = 13։

leave it alone.

You don't need formula OCR.

Formula OCR is most valuable for things like:

      x + 3
      ───── = 7
        4

or:

x
2
+4x+4
	​


where ordinary PDF text extraction often loses the visual mathematical hierarchy. pypdf itself points out formulas as one of the semantic structures that normal PDF text extraction cannot inherently understand.

So my rule would be:

Simple inline math
        ↓
native PDF text

Complex/display math
        ↓
formula recognition → LaTeX
11. One thing I would change after the MVP works

The current script stores:

{
  "type": "text",
  "text": "145. Լուծեք հավասարումը..."
}

Eventually I'd run a second semantic parsing step that turns that into:

{
  "type": "exercise",
  "number": 145,
  "instruction": "Լուծեք հավասարումը։",
  "items": [
    {
      "label": "ա",
      "formula": "3x+7=25"
    },
    {
      "label": "բ",
      "formula": "\\frac{x-3}{4}=7"
    }
  ]
}

But do not do that yet.

First make sure this layer works:

PDF
 ↓
correct text
+
correct formulas
+
correct figures
+
correct reading order

Then add exercise/chapter understanding.

The stack I recommend now

Because you've confirmed the embedded PDF text is good, I would use:

Armenian: native PDF text
Text coordinates: PyMuPDF
Layout: PP-StructureV3
Math: PP-StructureV3 / PP-FormulaNet
Figures: layout-detected crop from original page
Tables: PP-StructureV3 initially
Canonical representation: JSON
Human-readable representation: Markdown
OCArm: only later as a fallback for pages/regions where native PDF extraction is missing.

This is significantly better for this particular book than the OCR-heavy architecture we discussed earlier.

And importantly, Paddle's current PP-StructureV3 can give you the layout blocks, formulas, tables, images and reading order in a single pass, while your code deliberately throws away Paddle's Armenian OCR output and substitutes the original PDF text.

The next step after you run this should be to inspect 5–10 generated page JSON files and see exactly where it fails—especially formulas and figure boundaries. Then those failures will tell you whether we need to improve formula recognition, inline math handling, figure extraction, or reading order.
"""Plan V7: reliable semantic textbook extraction + figure-content math.

Designed for Google Colab and the algebra_7.pdf textbook.

V7 keeps the figure-content work and hardens consumer-facing semantics:
- Distinguishes cue-led numbered instructional lists from exercises.
- Removes running headers and callout markers from the linear content stream.
- Preserves side notes and questions as explicit semantic collections.
- Retains math-aware prose and clean inline formula evidence separately.
- Associates otherwise-unmatched formula recognizer results with containing
  text blocks by geometry.
- Suppresses only strongly evidenced clipped glyph fragments from semantics,
  while retaining the original text in provenance fields.
- Writes overlays containing top-level layout and nested embedded-math boxes.

Figure-content behavior:
- Reuses PP-StructureV3's existing ``overall_ocr_res`` from the SAME page pass.
  No second OCR model is required.
- OCR tokens geometrically inside a figure/chapter-opener are inspected only
  for conservative math-like strings such as ``1+2`` or ``1×2``.
- Figure math is normalized to LaTeX and stored as ``embedded_math`` with
  source coordinates, OCR score, raw text and normalized LaTeX.
- Generic OCR Armenian text inside figures is NOT promoted to authoritative
  prose; native PDF text remains authoritative whenever available.
- Chapter titles are normalized to a single searchable line while preserving
  ``chapter_title_layout`` with original line breaks.
- Page semantic objects propagate embedded figure math so an AI tutor can
  retrieve the image together with its visible mathematical labels.

V5's chapter/section semantics, strict exercise detection, source arbitration,
formula repair, inline PDF-span math, QR handling and exercise resolution remain
unchanged.

The full JSON remains the provenance source of truth; ``semantic_book.json`` is
the consumer-facing resolved representation.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pymupdf
from PIL import Image, ImageDraw
from paddleocr import PPStructureV3


PIPELINE_VERSION = "7.1-multiblock-exercises"

FIGURE_LABELS = {"image", "figure", "chart"}
FORMULA_LABELS = {"formula"}
TABLE_LABELS = {"table"}
TITLE_LABELS = {"doc_title"}
SUBTITLE_LABELS = {"paragraph_title"}
MARKDOWN_IGNORE_LABELS = {
    "number",
    "page_number",
    "header",
    "footer",
    "header_image",
    "footer_image",
    "aside_text",
}

ARMENIAN_CLASS = r"\u0531-\u058F"
SUPERSCRIPT_CHARS = "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾"

# Strong signals that Paddle's block_content contains structured math that
# native PDF text extraction may flatten (x^2 -> x 2, fractions -> underscores).
MATH_SIGNAL_RE = re.compile(
    rf"(\\(?:frac|sqrt|cdot|times|div|left|right|Big|big|sum|prod|overline|underline)\b"
    rf"|\$|\^|[{re.escape(SUPERSCRIPT_CHARS)}]|[∑√≤≥≠≈∞])"
)

# Extract explicit LaTeX segments when Paddle wrapped them in $...$ / $$...$$.
DISPLAY_MATH_RE = re.compile(r"\$\$(.+?)\$\$", re.DOTALL)
INLINE_MATH_RE = re.compile(r"(?<!\$)\$(?!\$)(.+?)(?<!\$)\$(?!\$)", re.DOTALL)

# PyMuPDF span flag bit 0 denotes superscript in current MuPDF/PyMuPDF text
# dictionaries. We still use geometry as a fallback because PDF producers vary.
PDF_SPAN_SUPERSCRIPT_FLAG = 1

# Exercise starts must be ``17. ...`` but NOT section numbers like ``1.1``.
EXERCISE_START_RE = re.compile(
    r"^\s*(\d{1,4})\.(?!\d)(?:\s+|$)(.*)",
    re.DOTALL,
)
RUNNING_CHAPTER_HEADER_RE = re.compile(
    r"^\s*ԳԼՈՒԽ\s+\d+\s*[|｜]",
    re.IGNORECASE,
)
NUMBERED_LIST_CUE_RE = re.compile(
    r"(?:հետևյալ|առաջնահերթ|հերթական|քայլ|կանոն|կարգ)",
    re.IGNORECASE,
)
ARMENIAN_ITEM_RE = re.compile(r"(?<![\u0561-\u0587A-Za-z0-9])([\u0561-\u0587])\)\s*")
ARMENIAN_ITEM_ORDER = "աբգդեզէըթժիլխծկհձղճմյնշոչպջռսվտրցւփքևօֆ"

# Section titles can be extracted by the PDF in either visual order:
# ``1.1 Բնական ...`` or ``Բնական ... 1.1``.
SECTION_LEADING_RE = re.compile(
    r"^\s*(\d+(?:\.\d+)+)\s+(.+?)\s*$",
    re.DOTALL,
)
SECTION_TRAILING_RE = re.compile(
    r"^\s*(.+?)\s+(\d+(?:\.\d+)+)\s*$",
    re.DOTALL,
)
CHAPTER_RE = re.compile(
    r"^\s*ԳԼՈՒԽ\s+(\d+)\s*(.*)$",
    re.IGNORECASE | re.DOTALL,
)

HEADING_LABELS = TITLE_LABELS | SUBTITLE_LABELS

# Strong enough to justify math geometry inside a heading. A decimal section
# number by itself is intentionally NOT a signal.
HEADING_EXPLICIT_MATH_RE = re.compile(
    r"(\\(?:frac|sqrt|cdot|times|div|sum|prod)\b"
    r"|\$[^$]+\$|\^|[=+×⋅÷√≤≥≠≈∞]"
    r"|[⁰¹²³⁴⁵⁶⁷⁸⁹])"
)

# Labels that should not participate in the main educational content order.
CONTENT_IGNORE_LABELS = MARKDOWN_IGNORE_LABELS | {"figure_title"}
NON_LINEAR_CONTENT_ROLES = {
    "running_header",
    "decorative_marker",
    "callout_marker",
    "aside_note",
}


# -----------------------------------------------------------------------------
# CLI
# -----------------------------------------------------------------------------


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf", default="algebra_7.pdf")
    parser.add_argument("--output", default="output_v71")
    parser.add_argument(
        "--pages",
        default="11,18,23,28,94,101,106,121,127,149",
        help="1-based comma/range list, e.g. 11,18,20-25; use 'all'",
    )
    parser.add_argument("--dpi", type=int, default=200)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--tables", action="store_true")
    parser.add_argument("--keep-page-images", action="store_true")
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument(
        "--no-figure-content",
        action="store_true",
        help=(
            "Disable extraction of conservative math-like OCR tokens from "
            "inside figure/chapter-opener regions"
        ),
    )
    parser.add_argument(
        "--keep-span-debug",
        action="store_true",
        help="Store detailed PyMuPDF span geometry in each mixed/text element",
    )
    return parser.parse_args()


def parse_pages(spec: str, page_count: int):
    if spec.strip().lower() == "all":
        return list(range(1, page_count + 1))

    pages = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start, end = map(int, part.split("-", 1))
            pages.update(range(start, end + 1))
        else:
            pages.add(int(part))

    invalid = [p for p in pages if not 1 <= p <= page_count]
    if invalid:
        raise ValueError(f"Pages outside 1..{page_count}: {invalid}")
    return sorted(pages)


# -----------------------------------------------------------------------------
# Text cleanup / math signals
# -----------------------------------------------------------------------------


def clean_text(text: str) -> str:
    """Normalize PDF text without destroying ordinary Armenian prose.

    Important: join line breaks introduced specifically by soft hyphen BEFORE
    deleting remaining soft hyphen characters.
    """
    text = unicodedata.normalize("NFC", text)

    # Example: "արտա\u00ad\n դրիչների" -> "արտադրիչների"
    text = re.sub(r"\u00ad[ \t]*\n[ \t]*", "", text)

    text = text.replace("\u00ad", "")
    text = text.replace("\u200b", "").replace("\ufeff", "")

    lines = [
        re.sub(r"[^\S\n]+", " ", line).strip()
        for line in text.splitlines()
    ]
    text = "\n".join(line for line in lines if line).strip()

    # Fix common PDF extraction joins such as "48և 180թվերը" while avoiding
    # broad punctuation rewriting that could damage formulas.
    text = re.sub(rf"(?<=\d)(?=[{ARMENIAN_CLASS}])", " ", text)
    text = re.sub(rf"(?<=[{ARMENIAN_CLASS}])(?=\d)", " ", text)

    return text


def strip_math_delimiters(text: str) -> str:
    text = str(text or "").strip()
    if text.startswith("$$") and text.endswith("$$") and len(text) >= 4:
        return text[2:-2].strip()
    if text.startswith("$") and text.endswith("$") and len(text) >= 2:
        return text[1:-1].strip()
    if text.startswith(r"\[") and text.endswith(r"\]"):
        return text[2:-2].strip()
    if text.startswith(r"\(") and text.endswith(r"\)"):
        return text[2:-2].strip()
    return text


def extract_math_spans(paddle_text: str) -> list[str]:
    """Extract explicit LaTeX math spans from Paddle block_content.

    Not all Paddle outputs wrap every math expression in dollar signs, so the
    full paddle_text_hint is also retained separately for mixed blocks.
    """
    text = str(paddle_text or "")
    spans: list[str] = []

    for regex in (DISPLAY_MATH_RE, INLINE_MATH_RE):
        for match in regex.finditer(text):
            candidate = strip_math_delimiters(match.group(1)).strip()
            # Preserve occurrences, not only unique values. Repeated formulas
            # can belong to different labeled exercise items and must remain
            # positionally aligned with those labels.
            if candidate:
                spans.append(candidate)

    return spans


def has_math_signal(paddle_text: str) -> bool:
    return bool(MATH_SIGNAL_RE.search(str(paddle_text or "")))


def parse_section_heading(text: str):
    """Return ``{"number", "title"}`` for a section heading, else None."""
    value = clean_text(str(text or "")).replace("\n", " ").strip()
    if not value:
        return None

    match = SECTION_LEADING_RE.match(value)
    if match:
        return {"number": match.group(1), "title": match.group(2).strip()}

    match = SECTION_TRAILING_RE.match(value)
    if match:
        return {"number": match.group(2), "title": match.group(1).strip()}

    return None


def parse_chapter_text(text: str):
    """Parse chapter text such as ``ԳԼՈՒԽ 1\\nԹվային և տառային ...``."""
    value = clean_text(str(text or "")).strip()
    if not value:
        return None
    match = CHAPTER_RE.match(value)
    if not match:
        return None

    number = int(match.group(1))
    title_layout = clean_text(match.group(2)).strip()
    title = re.sub(r"\s+", " ", title_layout).strip()
    return {
        "number": number,
        "title": title,
        "title_layout": title_layout,
    }


def heading_has_explicit_math(native_text: str, paddle_hint: str) -> bool:
    """Avoid interpreting title typography as exponents.

    ``1.1 Բնական թվի ...`` is a section title, not math. Only run the PDF span
    math reconstructor on headings when explicit operators/scripts are present.
    """
    native = str(native_text or "")
    paddle = str(paddle_hint or "")

    # Ignore the section-number prefix/suffix before looking for math.
    parsed = parse_section_heading(native)
    if parsed:
        native = parsed["title"]

    return bool(
        HEADING_EXPLICIT_MATH_RE.search(native)
        or HEADING_EXPLICIT_MATH_RE.search(paddle)
        or extract_math_spans(paddle)
    )


def extract_simple_inline_math(markup: str) -> list[str]:
    """Extract conservative numeric inline arithmetic from hybrid PDF markup.

    Intended for cases like ``72\\cdot54`` embedded in otherwise plain prose.
    """
    value = normalize_item_latex(str(markup or ""))
    # Numeric operand optionally with a decimal / exponent.
    atom = r"(?:\(?-?\d+(?:\.\d+)?(?:\^\{\d+\})?\)?)"
    op = r"(?:\\cdot|\\times|\\div|[+\-=/])"
    pattern = re.compile(rf"(?<![\w])({atom}(?:\s*{op}\s*{atom})+)")
    out = []
    for match in pattern.finditer(value):
        candidate = normalize_item_latex(match.group(1))
        if plausible_math_item(candidate) and candidate not in out:
            out.append(candidate)
    return out


def review_reasons(native_text: str, paddle_hint: str, math_spans: list[str]) -> list[str]:
    reasons: list[str] = []
    native_text = str(native_text or "")
    paddle_hint = str(paddle_hint or "")

    if not native_text.strip():
        reasons.append("empty_native_text")

    if has_math_signal(paddle_hint):
        reasons.append("mixed_math_native_structure_may_be_flattened")

    # Heuristic for obvious fragmentation like "շվ ք թվ յի ր քը".
    words = re.findall(r"\S+", native_text)
    armenian_words = [w for w in words if re.search(rf"[{ARMENIAN_CLASS}]", w)]
    if len(armenian_words) >= 5:
        tiny = sum(len(w) <= 2 for w in armenian_words)
        if tiny / len(armenian_words) > 0.55:
            reasons.append("suspicious_fragmented_armenian")

    # Paddle found explicit math but native text contains none of the common
    # structure-preserving markers. This is a useful QA signal, not a proof.
    if math_spans and not any(ch in native_text for ch in "^⁰¹²³⁴⁵⁶⁷⁸⁹√"):
        reasons.append("explicit_paddle_math_not_preserved_in_native_text")

    return list(dict.fromkeys(reasons))


# -----------------------------------------------------------------------------
# Page/image geometry
# -----------------------------------------------------------------------------


def render_page(page, dpi: int) -> Image.Image:
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def normalize_bbox(bbox):
    values = np.asarray(bbox, dtype=float).reshape(-1)
    if values.size != 4:
        raise ValueError(f"Expected four bbox values, got {bbox}")
    return [float(v) for v in values]


def polygon_to_bbox(poly):
    points = np.asarray(poly, dtype=float).reshape(-1, 2)
    return [
        float(points[:, 0].min()),
        float(points[:, 1].min()),
        float(points[:, 0].max()),
        float(points[:, 1].max()),
    ]


def clamp_bbox(bbox, width, height):
    x1, y1, x2, y2 = bbox
    return [
        max(0.0, min(float(width), x1)),
        max(0.0, min(float(height), y1)),
        max(0.0, min(float(width), x2)),
        max(0.0, min(float(height), y2)),
    ]


def image_bbox_to_pdf_bbox(image_bbox, page, image):
    x1, y1, x2, y2 = image_bbox
    rect = page.rect
    sx = rect.width / image.width
    sy = rect.height / image.height
    return [
        rect.x0 + x1 * sx,
        rect.y0 + y1 * sy,
        rect.x0 + x2 * sx,
        rect.y0 + y2 * sy,
    ]


def extract_native_text(page, image_bbox, image, padding_pt=1.5):
    pdf_bbox = image_bbox_to_pdf_bbox(image_bbox, page, image)
    rect = pymupdf.Rect(*pdf_bbox)
    rect = pymupdf.Rect(
        rect.x0 - padding_pt,
        rect.y0 - padding_pt,
        rect.x1 + padding_pt,
        rect.y1 + padding_pt,
    ) & page.rect
    raw = page.get_text("text", clip=rect, sort=True).strip()
    return raw, clean_text(raw), [float(v) for v in rect]


# -----------------------------------------------------------------------------
# PDF span-level inline-math reconstruction
# -----------------------------------------------------------------------------


def _clean_span_text(text: str) -> str:
    text = unicodedata.normalize("NFC", str(text or ""))
    return text.replace("\u00ad", "").replace("\u200b", "").replace("\ufeff", "")


def extract_pdf_chars(page, pdf_bbox):
    """Return character-level PDF geometry inside a rectangle.

    ``rawdict`` is intentional: individual character origins are often more
    reliable than span origins for superscripts in born-digital math PDFs.
    """
    rect = pymupdf.Rect(*pdf_bbox) & page.rect
    data = page.get_text("rawdict", clip=rect, sort=True)
    chars = []
    source_line = 0

    for block in data.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                size = float(span.get("size", 0.0) or 0.0)
                flags = int(span.get("flags", 0) or 0)
                font = str(span.get("font", ""))
                for char in span.get("chars", []):
                    c = _clean_span_text(char.get("c", ""))
                    if not c:
                        continue
                    bbox = [float(v) for v in char.get("bbox", (0, 0, 0, 0))]
                    origin = char.get("origin", (bbox[0], bbox[3]))
                    chars.append(
                        {
                            "text": c,
                            "bbox_pdf_pt": bbox,
                            "origin_pdf_pt": [float(origin[0]), float(origin[1])],
                            "size": size,
                            "flags": flags,
                            "font": font,
                            "source_line": source_line,
                        }
                    )
            source_line += 1
    return chars


def _char_center(char):
    x1, y1, x2, y2 = char["bbox_pdf_pt"]
    return ((x1 + x2) / 2.0, (y1 + y2) / 2.0)


def _dominant_font_size(chars):
    sizes = [c["size"] for c in chars if c["text"].strip() and c["size"] > 0]
    if not sizes:
        return 0.0
    # The median is robust because superscripts are usually a minority.
    return float(np.median(sizes))


def _cluster_values(values, tolerance):
    clusters = []
    for value in sorted(values):
        if not clusters or abs(value - float(np.median(clusters[-1]))) > tolerance:
            clusters.append([value])
        else:
            clusters[-1].append(value)
    return [float(np.median(cluster)) for cluster in clusters]


def infer_baselines(chars):
    """Infer normal-text baselines for one layout block."""
    dominant = _dominant_font_size(chars)
    if not dominant:
        return [], 0.0

    normal_origins = [
        c["origin_pdf_pt"][1]
        for c in chars
        if c["text"].strip()
        and c["size"] >= 0.84 * dominant
        and not (c["flags"] & PDF_SPAN_SUPERSCRIPT_FLAG)
    ]
    if not normal_origins:
        normal_origins = [
            c["origin_pdf_pt"][1] for c in chars if c["text"].strip()
        ]

    tolerance = max(1.5, 0.35 * dominant)
    baselines = _cluster_values(normal_origins, tolerance)
    return baselines, dominant


def nearest_baseline(y, baselines):
    if not baselines:
        return y
    return min(baselines, key=lambda b: abs(y - b))


def classify_char_role(char, baselines, dominant_size):
    if not char["text"].strip():
        return "baseline"

    y = char["origin_pdf_pt"][1]
    baseline = nearest_baseline(y, baselines)
    size = char["size"] or dominant_size
    smaller = bool(dominant_size and size <= 0.88 * dominant_size)
    above = bool(dominant_size and y <= baseline - 0.12 * dominant_size)
    below = bool(dominant_size and y >= baseline + 0.18 * dominant_size)
    # Some PDFs propagate the superscript flag to a neighboring full-size
    # glyph (for example a closing parenthesis). Require either smaller size
    # or actual raised geometry before trusting the flag.
    explicit_super = bool(char["flags"] & PDF_SPAN_SUPERSCRIPT_FLAG) and (
        smaller or above
    )

    if explicit_super or (smaller and above):
        return "superscript"
    if smaller and below:
        return "subscript"
    return "baseline"


def latexify_pdf_text(text: str) -> str:
    """Minimal operator normalization for hybrid (Armenian + TeX) markup."""
    text = _clean_span_text(text)
    replacements = {
        "⋅": r"\cdot ",
        "·": r"\cdot ",
        "×": r"\times ",
        "÷": r"\div ",
        "−": "-",
        "≤": r"\le ",
        "≥": r"\ge ",
        "≠": r"\ne ",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    return text


def _group_by_y(chars, tolerance):
    groups = []
    for char in sorted(chars, key=lambda c: (c["origin_pdf_pt"][1], c["bbox_pdf_pt"][0])):
        y = char["origin_pdf_pt"][1]
        placed = False
        for group in groups:
            gy = float(np.median([x["origin_pdf_pt"][1] for x in group]))
            if abs(y - gy) <= tolerance:
                group.append(char)
                placed = True
                break
        if not placed:
            groups.append([char])
    return groups


def detect_fraction_candidates(chars, baselines, dominant_size):
    """Detect clear stacked fractions around underscore-like PDF bars.

    Returns both human-readable candidates and internal consumed-character sets
    used by the renderer. Ambiguous bars are left untouched.
    """
    bars = [
        c
        for c in chars
        if c["text"].strip() in {"_", "―", "—", "–"}
        or (c["text"].strip() and set(c["text"].strip()) == {"_"})
    ]
    public = []
    replacements = []

    for bar in bars:
        bx1, by1, bx2, by2 = bar["bbox_pdf_pt"]
        bx, by = _char_center(bar)
        width = max(1.0, bx2 - bx1)
        vertical_window = max(8.0, 1.4 * (dominant_size or bar["size"] or 8.0))
        horizontal_pad = max(2.0, 0.55 * width)

        nearby = []
        for char in chars:
            if char is bar or not char["text"].strip():
                continue
            cx, cy = _char_center(char)
            if not (bx1 - horizontal_pad <= cx <= bx2 + horizontal_pad):
                continue
            if abs(cy - by) > vertical_window:
                continue
            # Fraction numerator/denominator glyphs are normally not larger
            # than the local baseline font.
            if dominant_size and char["size"] > 1.05 * dominant_size:
                continue
            nearby.append(char)

        above = [c for c in nearby if _char_center(c)[1] < by - 0.4]
        below = [c for c in nearby if _char_center(c)[1] > by + 0.4]
        if not above or not below:
            continue

        tol = max(1.0, 0.25 * (dominant_size or 8.0))
        above_groups = _group_by_y(above, tol)
        below_groups = _group_by_y(below, tol)
        num_group = min(
            above_groups,
            key=lambda g: abs(by - float(np.median([_char_center(c)[1] for c in g]))),
        )
        den_group = min(
            below_groups,
            key=lambda g: abs(by - float(np.median([_char_center(c)[1] for c in g]))),
        )

        num_group = sorted(num_group, key=lambda c: c["bbox_pdf_pt"][0])
        den_group = sorted(den_group, key=lambda c: c["bbox_pdf_pt"][0])
        numerator = "".join(c["text"] for c in num_group).strip()
        denominator = "".join(c["text"] for c in den_group).strip()
        if not numerator or not denominator or len(numerator) > 12 or len(denominator) > 12:
            continue

        # Long dash glyphs also occur at the start of Armenian dialogue. Only
        # accept a stacked fraction when both sides contain conservative
        # math atoms; this prevents prose above and below a dialogue dash from
        # being consumed as a false fraction.
        fraction_atom_re = re.compile(r"^[0-9A-Za-z()+\-.,]+$")
        if not (
            fraction_atom_re.fullmatch(numerator)
            and fraction_atom_re.fullmatch(denominator)
        ):
            continue

        latex = rf"\frac{{{latexify_pdf_text(numerator)}}}{{{latexify_pdf_text(denominator)}}}"
        baseline = nearest_baseline(bar["origin_pdf_pt"][1], baselines)
        consumed = {id(bar), *(id(c) for c in num_group), *(id(c) for c in den_group)}
        public.append(
            {
                "numerator": numerator,
                "denominator": denominator,
                "latex": latex,
                "bar_text": bar["text"],
                "bar_bbox_pdf_pt": bar["bbox_pdf_pt"],
                "confidence": "heuristic_geometry",
            }
        )
        replacements.append(
            {
                "x": bx1,
                "baseline": baseline,
                "latex": latex,
                "consumed": consumed,
            }
        )

    return public, replacements


def build_pdf_char_markup(chars):
    """Reconstruct a conservative math-aware string from PDF characters."""
    if not chars:
        return "", False, [], []

    baselines, dominant = infer_baselines(chars)
    fractions, fraction_replacements = detect_fraction_candidates(chars, baselines, dominant)
    consumed = set()
    for rep in fraction_replacements:
        consumed.update(rep["consumed"])

    rows = {baseline: [] for baseline in baselines}
    if not rows:
        rows[0.0] = []
        baselines = [0.0]

    # Synthetic fraction tokens participate in baseline rendering.
    for rep in fraction_replacements:
        rows.setdefault(rep["baseline"], []).append(
            {
                "text": rep["latex"],
                "bbox_pdf_pt": [rep["x"], rep["baseline"], rep["x"] + 1, rep["baseline"]],
                "origin_pdf_pt": [rep["x"], rep["baseline"]],
                "size": dominant,
                "flags": 0,
                "font": "<synthetic_fraction>",
                "role": "fraction",
                "synthetic": True,
            }
        )

    structured_math = bool(fractions)
    debug_chars = []

    for char in chars:
        if id(char) in consumed:
            continue
        y = char["origin_pdf_pt"][1]
        baseline = nearest_baseline(y, baselines)
        annotated = dict(char)
        annotated["role"] = classify_char_role(char, baselines, dominant)
        annotated["assigned_baseline"] = baseline
        rows.setdefault(baseline, []).append(annotated)
        debug_chars.append(annotated)
        if annotated["role"] in {"superscript", "subscript"}:
            structured_math = True

    rendered_rows = []
    for baseline in sorted(rows):
        row = sorted(rows[baseline], key=lambda c: (c["bbox_pdf_pt"][0], c["bbox_pdf_pt"][1]))
        if not row:
            continue

        parts = []
        active_role = None
        active_buffer = []

        def flush_role():
            nonlocal active_role, active_buffer
            if not active_buffer:
                active_role = None
                return
            text = "".join(active_buffer).strip()
            if text:
                if active_role == "superscript":
                    parts.append("^{" + latexify_pdf_text(text) + "}")
                elif active_role == "subscript":
                    parts.append("_{" + latexify_pdf_text(text) + "}")
            active_role = None
            active_buffer = []

        for char in row:
            role = char.get("role", "baseline")
            if role in {"superscript", "subscript"}:
                if active_role not in {None, role}:
                    flush_role()
                active_role = role
                active_buffer.append(char["text"])
                continue

            flush_role()
            if role == "fraction":
                parts.append(char["text"])
            else:
                parts.append(latexify_pdf_text(char["text"]))

        flush_role()
        rendered = "".join(parts)
        rendered = re.sub(r"[ \t]+", " ", rendered).strip()
        rendered = re.sub(r"\s+([),.;:])", r"\1", rendered)
        rendered = re.sub(r"([(])\s+", r"\1", rendered)
        if rendered:
            rendered_rows.append(rendered)

    return "\n".join(rendered_rows).strip(), structured_math, fractions, debug_chars


def extract_pdf_span_math(page, pdf_bbox, keep_debug=False):
    chars = extract_pdf_chars(page, pdf_bbox)
    markup, structured_math, fractions, debug_chars = build_pdf_char_markup(chars)
    result = {
        "markup": markup,
        "structured_math_detected": bool(structured_math),
        "fraction_candidates": fractions,
    }
    if keep_debug:
        result["chars"] = debug_chars
    return result


def crop_region(image, bbox, padding=6) -> Image.Image:
    x1, y1, x2, y2 = clamp_bbox(bbox, image.width, image.height)
    crop_box = (
        max(0, int(x1) - padding),
        max(0, int(y1) - padding),
        min(image.width, int(x2) + padding),
        min(image.height, int(y2) + padding),
    )
    return image.crop(crop_box)


def save_crop(image, bbox, path: Path, padding=6) -> Image.Image:
    path.parent.mkdir(parents=True, exist_ok=True)
    crop = crop_region(image, bbox, padding=padding)
    crop.save(path)
    return crop


def bbox_iou(a, b):
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    intersection = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    area_a = max(0, ax2 - ax1) * max(0, ay2 - ay1)
    area_b = max(0, bx2 - bx1) * max(0, by2 - by1)
    union = area_a + area_b - intersection
    return intersection / union if union else 0.0


def bbox_overlap_over_smaller(a, b):
    """Intersection divided by the smaller box area."""
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    intersection = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    area_a = max(0, ax2 - ax1) * max(0, ay2 - ay1)
    area_b = max(0, bx2 - bx1) * max(0, by2 - by1)
    smaller = min(area_a, area_b)
    return intersection / smaller if smaller else 0.0


def bbox_center_inside(inner_bbox, outer_bbox) -> bool:
    x1, y1, x2, y2 = inner_bbox
    cx = (x1 + x2) / 2
    cy = (y1 + y2) / 2
    ox1, oy1, ox2, oy2 = outer_bbox
    return ox1 <= cx <= ox2 and oy1 <= cy <= oy2


def geometry_match_score(block_bbox, result_bbox) -> float:
    """Conservative geometry score for matching recognition results to blocks."""
    iou = bbox_iou(block_bbox, result_bbox)
    containment = bbox_overlap_over_smaller(block_bbox, result_bbox)

    # A result whose center is nowhere near the block should not win merely
    # because of an accidental long/thin overlap.
    center_ok = bbox_center_inside(result_bbox, block_bbox) or bbox_center_inside(
        block_bbox, result_bbox
    )
    if not center_ok and containment < 0.5:
        return 0.0

    return max(iou, containment)


# -----------------------------------------------------------------------------
# Generic result matching
# -----------------------------------------------------------------------------


def result_bbox_generic(item: dict[str, Any]):
    """Try common Paddle coordinate fields and return an image-space bbox."""
    for key in ("rec_polys", "dt_polys", "polys"):
        value = item.get(key)
        if value is not None and np.asarray(value).size >= 8:
            try:
                return polygon_to_bbox(value)
            except (TypeError, ValueError):
                pass

    for key in ("bbox", "block_bbox", "table_bbox"):
        value = item.get(key)
        if value is not None and np.asarray(value).size == 4:
            try:
                return normalize_bbox(value)
            except (TypeError, ValueError):
                pass

    return None


def formula_bbox(formula):
    return result_bbox_generic(formula)


def inline_formula_candidates_for_block(block_bbox, formulas, excluded_indices=None):
    """Return formula recognizer results geometrically contained in a text block."""
    excluded_indices = set(excluded_indices or [])
    candidates = []
    for result_index, formula in enumerate(formulas):
        if result_index in excluded_indices:
            continue
        result_bbox = formula_bbox(formula)
        if result_bbox is None:
            continue
        containment = bbox_overlap_over_smaller(block_bbox, result_bbox)
        if not bbox_center_inside(result_bbox, block_bbox) and containment < 0.65:
            continue
        latex = normalize_formula_candidate(formula.get("rec_formula", ""))
        if not latex:
            continue
        candidates.append(
            {
                "latex": latex,
                "result_index": result_index,
                "bbox_image_px": [float(v) for v in result_bbox],
                "containment_score": float(containment),
                "source": "paddle_formula_result_inside_text_block",
            }
        )
    candidates.sort(key=lambda item: (item["bbox_image_px"][1], item["bbox_image_px"][0]))
    return candidates


def table_bbox(table):
    # Some versions nest table recognition output.
    direct = result_bbox_generic(table)
    if direct is not None:
        return direct

    for key in ("table_ocr_pred", "structure_result", "res"):
        nested = table.get(key)
        if isinstance(nested, dict):
            candidate = result_bbox_generic(nested)
            if candidate is not None:
                return candidate
    return None


def assign_results_one_to_one(
    blocks: list[dict[str, Any]],
    results: list[dict[str, Any]],
    labels: set[str],
    result_bbox_fn: Callable[[dict[str, Any]], list[float] | None],
    *,
    min_score: float = 0.50,
    result_region_id_field: str | None = None,
):
    """Greedy one-to-one geometry assignment.

    Returns mapping:
        parsing_block_index -> {
            "result": result_dict,
            "result_index": int,
            "score": float,
            "method": str,
            "result_bbox": [...],
        }

    Geometry is the gate. Region IDs only provide a small tie-break bonus and
    can never rescue a bad geometric match.
    """
    candidates = []

    for block_index, block in enumerate(blocks):
        label = str(block.get("block_label", "unknown")).lower()
        if label not in labels:
            continue

        try:
            block_bbox = normalize_bbox(block["block_bbox"])
        except Exception:
            continue

        block_id = block.get("block_id")

        for result_index, item in enumerate(results):
            candidate_bbox = result_bbox_fn(item)
            if candidate_bbox is None:
                continue

            geom = geometry_match_score(block_bbox, candidate_bbox)
            if geom < min_score:
                continue

            id_agrees = False
            if result_region_id_field and block_id is not None:
                id_agrees = item.get(result_region_id_field) == block_id

            # Geometry remains dominant. ID is only a tie-breaker.
            ranking_score = geom + (0.02 if id_agrees else 0.0)
            candidates.append(
                (
                    ranking_score,
                    geom,
                    block_index,
                    result_index,
                    id_agrees,
                    candidate_bbox,
                )
            )

    candidates.sort(reverse=True, key=lambda x: x[0])

    used_blocks: set[int] = set()
    used_results: set[int] = set()
    assignments = {}

    for _, geom, block_index, result_index, id_agrees, candidate_bbox in candidates:
        if block_index in used_blocks or result_index in used_results:
            continue

        used_blocks.add(block_index)
        used_results.add(result_index)
        assignments[block_index] = {
            "result": results[result_index],
            "result_index": result_index,
            "score": float(geom),
            "method": "geometry+region_id" if id_agrees else "geometry",
            "result_bbox": [float(v) for v in candidate_bbox],
        }

    return assignments


# -----------------------------------------------------------------------------
# Formula/table helpers
# -----------------------------------------------------------------------------


def normalize_formula_candidate(value: Any) -> str:
    return strip_math_delimiters(str(value or "").strip())


def compact_formula_for_compare(value: str) -> str:
    """Loose comparison only for disagreement QA; does not rewrite output."""
    value = normalize_formula_candidate(value)
    value = re.sub(r"\s+", "", value)
    value = value.replace(r"\,", "").replace(r"\;", "").replace(r"\!", "")
    return value


def extract_table_html(item: dict[str, Any] | None):
    if not item:
        return None

    for key in ("pred_html", "html"):
        value = item.get(key)
        if value:
            return value

    for key in ("table_ocr_pred", "structure_result", "res"):
        nested = item.get(key)
        if isinstance(nested, dict):
            for html_key in ("pred_html", "html"):
                value = nested.get(html_key)
                if value:
                    return value

    return None


# -----------------------------------------------------------------------------
# Formula plausibility / semantic content order / exercise grouping
# -----------------------------------------------------------------------------


def formula_review_reasons(latex: str, block_latex: str, matched_latex: str, assignment):
    reasons = []
    latex = str(latex or "").strip()
    if not latex:
        return ["empty_formula"]

    # A block-owned formula is already spatially associated by PP-StructureV3;
    # absence of a second formula_res_list geometry match is only diagnostic.
    if block_latex and matched_latex:
        if compact_formula_for_compare(block_latex) != compact_formula_for_compare(matched_latex):
            reasons.append("formula_sources_disagree")

    # Conservative anomaly hints seen in OCR of ordinary arithmetic. They do
    # not auto-correct the formula; they simply make QA inspect the crop.
    if r"\sqcup" in latex:
        reasons.append("suspicious_formula_token_sqcup")
    if r"\cup" in latex and re.search(r"\d", latex) and r"\cdot" in latex:
        reasons.append("suspicious_formula_token_cup")

    if assignment is None and not block_latex and matched_latex:
        reasons.append("formula_result_without_block_owned_formula")

    return list(dict.fromkeys(reasons))


def extract_item_labels(text: str):
    labels = []
    for match in ARMENIAN_ITEM_RE.finditer(str(text or "")):
        label = match.group(1)
        if label not in labels:
            labels.append(label)
    return labels


def split_labeled_items(text: str):
    """Split Armenian ``ա) ... բ) ...`` item lists without guessing content."""
    text = str(text or "")
    matches = list(ARMENIAN_ITEM_RE.finditer(text))
    if not matches:
        return text.strip(), []

    prefix = text[: matches[0].start()].strip()
    items = []
    for idx, match in enumerate(matches):
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        items.append(
            {
                "label": match.group(1),
                "raw": text[match.end() : end].strip(),
            }
        )
    return prefix, items


def normalize_item_latex(value: str) -> str:
    """Normalize a math-item candidate without changing mathematical meaning."""
    value = unicodedata.normalize("NFC", str(value or "")).strip()
    value = value.replace("−", "-")
    value = value.replace("⋅", r"\cdot ").replace("·", r"\cdot ").replace("×", r"\cdot ")
    value = re.sub(r"[\u2000-\u200b\u202f\u205f\u3000]+", " ", value)
    value = re.sub(r"[ \t]+", " ", value).strip()

    # The PDF sometimes stores the two digits in 10^4 with a thin gap.
    value = re.sub(r"(?<=\d)\s+(?=\d)", "", value)

    # Tighten normal LaTeX script syntax and common operators.
    value = re.sub(r"\s+(?=\^\{|_\{)", "", value)
    value = re.sub(r"\}\s+(?=\^\{|_\{)", "}", value)
    value = re.sub(r"\s*\\cdot\s*", r"\\cdot ", value)
    value = re.sub(r"\s*([+\-=])\s*", r"\1", value)
    value = re.sub(
        r"(?<=[0-9)}\]])\s*։\s*(?=[0-9({\[-])",
        r"\\div ",
        value,
    )
    value = re.sub(r"\(\s+", "(", value)
    value = re.sub(r"\s+\)", ")", value)

    # A denominator character from a stacked fraction can occasionally be
    # emitted after the final list item (exercise 21 on the test page). If it
    # appears only as an orphan numeric line after item punctuation, drop it.
    value = re.sub(r"([,;:։])\s*\n\s*\d{1,3}\s*$", r"\1", value)

    # Item-ending punctuation belongs to the textbook list, not the formula.
    value = value.rstrip(" ,;:։")
    return value.strip()


def balanced_delimiters(value: str) -> bool:
    pairs = {"{": "}", "(": ")", "[": "]"}
    closing = set(pairs.values())
    stack = []
    escaped = False
    for ch in value:
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch in pairs:
            stack.append(pairs[ch])
        elif ch in closing:
            if not stack or stack.pop() != ch:
                return False
    return not stack


def plausible_math_item(value: str) -> bool:
    """Conservative validator for an automatically resolved exercise item."""
    value = normalize_item_latex(value)
    if not value or not re.search(r"\d", value):
        return False
    if re.search(rf"[{ARMENIAN_CLASS}]", value):
        return False
    if not balanced_delimiters(value):
        return False
    if r"\cup" in value or r"\sqcup" in value:
        return False
    if "_" in value and not re.search(r"_\{[^{}]+\}", value):
        return False
    if value.startswith("^") or value.endswith(("+", "-", "=", r"\cdot")):
        return False
    if "()" in value:
        return False
    return True


def item_digit_signature(value: str) -> str:
    return "".join(re.findall(r"\d", str(value or "")))


def repair_formula_connectors(latex: str, native_formula_text: str):
    """Repair only an obvious OCR/layout connector when native PDF confirms it.

    Example from this textbook: Paddle may render Armenian ``և`` between the
    48 and 180 factorizations as ``\\cup``. We only replace that token when the
    same formula crop's native PDF text actually contains Armenian ``և``/``եւ``.
    """
    latex = str(latex or "")
    native = str(native_formula_text or "")
    repairs = []
    if (r"\cup" in latex or r"\sqcup" in latex) and re.search(r"(?:և|եւ)", native):
        repaired = latex.replace(r"\sqcup", r"\quad\text{և}\quad")
        repaired = repaired.replace(r"\cup", r"\quad\text{և}\quad")
        if repaired != latex:
            repairs.append(
                {
                    "type": "connector_from_native_pdf",
                    "from": "\\cup/\\sqcup",
                    "to": r"\text{և}",
                    "evidence": "native_formula_text_contains_armenian_and",
                }
            )
            latex = repaired
    return latex, repairs


def suppress_fragmented_semantic_lines(element, value):
    """Drop only short, visibly over-spaced PDF glyph fragments from semantics."""
    value_lines = str(value or "").splitlines()
    raw_lines = str(element.get("text_raw") or "").splitlines()
    if len(value_lines) != len(raw_lines):
        return str(value or "").strip()

    kept = []
    suppressed = []
    for value_line, raw_line in zip(value_lines, raw_lines):
        armenian_chars = re.findall(rf"[{ARMENIAN_CLASS}]", raw_line)
        raw_without_armenian_or_space = re.sub(
            rf"[{ARMENIAN_CLASS}\s]", "", raw_line
        )
        suspicious = bool(
            2 <= len(armenian_chars) <= 8
            and re.search(r"\s{2,}", raw_line)
            and not raw_without_armenian_or_space
        )
        if suspicious:
            suppressed.append(value_line.strip())
        else:
            kept.append(value_line)

    if suppressed:
        element["semantic_suppressed_fragments"] = suppressed
    return "\n".join(kept).strip()


def plain_text_for_semantics(element):
    return suppress_fragmented_semantic_lines(element, element.get("text") or "")


def element_text_for_semantics(element):
    if element.get("type") == "mixed":
        value = (
            element.get("pdf_span_markup")
            or element.get("text")
            or element.get("paddle_text_hint")
            or ""
        )
        return suppress_fragmented_semantic_lines(element, value)
    return plain_text_for_semantics(element)


def element_marker_text(element):
    return clean_text(
        element.get("text")
        or element.get("native_text_inside")
        or element.get("native_text")
        or ""
    ).strip()


def classify_structural_roles(elements, page_width, page_height):
    """Identify running headers and icon-owned callouts before linear ordering."""
    marker_indices = []
    for index, element in enumerate(elements):
        text = element_marker_text(element)
        bbox = element.get("bbox_image_px", [0, 0, 0, 0])
        width = max(0.0, bbox[2] - bbox[0]) if len(bbox) == 4 else 0.0

        if (
            text
            and RUNNING_CHAPTER_HEADER_RE.match(text)
            and bbox[1] <= 0.10 * page_height
        ):
            element["semantic_role"] = "running_header"
            continue

        compact = re.sub(r"\s+", "", text).lower()
        is_bang = compact in {"!", "！"}
        is_question_marker = bool(re.fullmatch(r"(?:հարց|hարց)\d*[-?՞]*", compact))
        if element.get("type") == "figure" and (is_bang or is_question_marker):
            element["semantic_role"] = "callout_marker"
            element["callout_kind"] = "question" if is_question_marker else "note"
            marker_indices.append(index)
        elif is_bang and width <= 0.08 * page_width:
            element["semantic_role"] = "decorative_marker"
            element["callout_kind"] = "note"
            marker_indices.append(index)

    # Associate a marker with the nearest text block on the same visual row.
    for marker_index in marker_indices:
        marker = elements[marker_index]
        marker_bbox = marker.get("bbox_image_px", [0, 0, 0, 0])
        marker_cy = (marker_bbox[1] + marker_bbox[3]) / 2.0
        marker_height = max(1.0, marker_bbox[3] - marker_bbox[1])
        candidates = []
        for index, element in enumerate(elements):
            if index == marker_index or element.get("type") not in {"text", "mixed"}:
                continue
            if element.get("semantic_role") in {"running_header", "decorative_marker"}:
                continue
            bbox = element.get("bbox_image_px", [0, 0, 0, 0])
            cy = (bbox[1] + bbox[3]) / 2.0
            height = max(1.0, bbox[3] - bbox[1])
            if abs(cy - marker_cy) > 0.80 * max(marker_height, height):
                continue
            horizontal_gap = min(abs(bbox[0] - marker_bbox[2]), abs(marker_bbox[0] - bbox[2]))
            if horizontal_gap > 0.08 * page_width:
                continue
            candidates.append((horizontal_gap + abs(cy - marker_cy), index))

        if not candidates:
            continue
        _, owner_index = min(candidates)
        owner = elements[owner_index]
        owner["callout_marker_element_index"] = marker_index
        if marker.get("callout_kind") == "question":
            owner["semantic_role"] = owner.get("semantic_role") or "callout_question"
        else:
            owner["semantic_role"] = owner.get("semantic_role") or "aside_note"


def assign_content_order(elements):
    """Assign a unique educational flow order without mutating layout order."""
    eligible = []
    for index, element in enumerate(elements):
        element["content_order"] = None
        if element.get("type") == "qr_code":
            continue
        if element.get("label", "") in CONTENT_IGNORE_LABELS:
            continue
        if element.get("semantic_role") in NON_LINEAR_CONTENT_ROLES:
            continue

        paddle_order = element.get("paddle_reading_order")
        fallback = element.get("fallback_reading_order", index)
        bbox = element.get("bbox_image_px", [0, 0, 0, 0])
        primary = paddle_order if isinstance(paddle_order, int) else fallback
        eligible.append((primary, bbox[1], bbox[0], index))

    eligible.sort()
    for content_order, (_, _, _, index) in enumerate(eligible, start=1):
        elements[index]["content_order"] = content_order


def build_numbered_list_semantics(elements):
    """Recognize cue-led ``1. 2. 3.`` instructional lists, not exercises."""
    ordered = [
        (index, element)
        for index, element in enumerate(elements)
        if isinstance(element.get("content_order"), int)
    ]
    ordered.sort(key=lambda pair: pair[1]["content_order"])

    numbered = []
    for position, (element_index, element) in enumerate(ordered):
        match = EXERCISE_START_RE.match(element_text_for_semantics(element))
        if match:
            numbered.append(
                {
                    "position": position,
                    "element_index": element_index,
                    "number": int(match.group(1)),
                    "match": match,
                }
            )

    runs = []
    current = []
    for item in numbered:
        if not current:
            current = [item]
            continue
        previous = current[-1]
        position_gap = item["position"] - previous["position"]
        if item["number"] == previous["number"] + 1 and position_gap <= 4:
            current.append(item)
        else:
            if current:
                runs.append(current)
            current = [item]
    if current:
        runs.append(current)

    ordered_lists = []
    for run in runs:
        if len(run) < 3 or run[0]["number"] != 1:
            continue
        first_position = run[0]["position"]
        previous_text = ""
        if first_position > 0:
            previous_text = element_text_for_semantics(ordered[first_position - 1][1])
        if not NUMBERED_LIST_CUE_RE.search(previous_text):
            continue

        list_items = []
        member_indices = set()
        for item_position, item in enumerate(run):
            start_position = item["position"]
            end_position = (
                run[item_position + 1]["position"]
                if item_position + 1 < len(run)
                else start_position + 1
            )
            pieces = []
            item_element_indices = []
            for position in range(start_position, end_position):
                element_index, element = ordered[position]
                if element.get("semantic_role") in NON_LINEAR_CONTENT_ROLES:
                    continue
                text = element_text_for_semantics(element)
                if position == start_position:
                    match = EXERCISE_START_RE.match(text)
                    text = match.group(2).strip() if match else text
                    element["semantic_role"] = "ordered_list_item"
                    element["list_item_number"] = item["number"]
                else:
                    element["semantic_role"] = "ordered_list_continuation"
                if text:
                    pieces.append(text)
                item_element_indices.append(element_index)
                member_indices.add(element_index)

            list_items.append(
                {
                    "number": item["number"],
                    "text": "\n".join(pieces).strip(),
                    "element_indices": item_element_indices,
                }
            )

        ordered_lists.append(
            {
                "cue_text": previous_text,
                "items": list_items,
                "element_indices": sorted(member_indices),
                "classification_method": "cue_led_consecutive_numbered_sequence",
            }
        )

    return ordered_lists


def semantic_inline_math_candidates(element):
    """Collect conservative inline math evidence without replacing prose."""
    candidates = []
    for latex in extract_simple_inline_math(element.get("pdf_span_markup", "")):
        candidates.append({"latex": latex, "source": "pdf_span_geometry"})
    for latex in element.get("math_spans", []):
        latex = normalize_item_latex(latex)
        plain_letters = re.sub(r"\\[A-Za-z]+", "", latex)
        looks_like_ocr_prose = bool(
            re.search(r"[A-Za-z]\s+[A-Za-z]", plain_letters)
            or (
                re.fullmatch(r"\d+-[A-Za-z]", plain_letters)
                and not re.search(r"[=+*/^]", plain_letters)
            )
        )
        if plausible_math_item(latex) and not looks_like_ocr_prose:
            candidates.append({"latex": latex, "source": "paddle_block_content"})
    for candidate in element.get("paddle_formula_candidates", []):
        latex = normalize_item_latex(candidate.get("latex", ""))
        if plausible_math_item(latex):
            candidates.append(
                {
                    "latex": latex,
                    "source": candidate.get("source"),
                    "bbox_image_px": candidate.get("bbox_image_px"),
                    "result_index": candidate.get("result_index"),
                }
            )

    deduped = []
    seen = set()
    for candidate in candidates:
        key = compact_formula_for_compare(candidate["latex"])
        if key and key not in seen:
            seen.add(key)
            deduped.append(candidate)
    return deduped


def pdf_span_markup_is_plausible(markup):
    """Reject obvious script-placement corruption while retaining provenance."""
    value = normalize_item_latex(str(markup or ""))
    if not value:
        return False
    if re.search(r"(?<![0-9A-Za-z)}\]])\^\{", value):
        return False
    if re.search(r"\^\{[()\[\],.;:՝։]+\}", value):
        return False
    return True


def collect_item_evidence(element, element_index: int):
    """Return label-aligned evidence from PDF geometry, native text and Paddle."""
    span_markup = str(element.get("pdf_span_markup") or "")
    native_text = str(element.get("text") or "")
    math_spans = [normalize_item_latex(x) for x in (element.get("math_spans") or [])]

    _, span_items = split_labeled_items(span_markup)
    _, native_items = split_labeled_items(native_text)
    native_map = {item["label"]: item["raw"] for item in native_items}

    evidence = []
    for item in span_items:
        candidate = normalize_item_latex(item["raw"])
        evidence.append(
            {
                "label": item["label"],
                "pdf_span_raw": item["raw"],
                "pdf_span_latex": candidate,
                "pdf_span_valid": plausible_math_item(candidate),
                "native_raw": native_map.get(item["label"], ""),
            }
        )

    return {
        "element_index": element_index,
        "labels": [item["label"] for item in span_items],
        "items": evidence,
        "paddle_math_spans": math_spans,
        "span_markup": span_markup,
        "native_text": native_text,
    }


def map_partial_paddle_repairs(item_evidence, paddle_spans):
    """Map a small number of Paddle spans to the one item PDF geometry mangled.

    The primary intended case is a stacked fraction: PDF geometry reconstructs
    most superscripts correctly but may mangle one ``2/3`` item, while Paddle
    exposes that exact fraction as a clean explicit math span.
    """
    mapped = {}
    unused = list(enumerate(paddle_spans))

    for span_index, span in list(unused):
        candidates = []
        span_digits = item_digit_signature(span)
        span_has_fraction = r"\frac" in span

        for idx, item in enumerate(item_evidence):
            if item.get("pdf_span_valid"):
                continue
            raw = f"{item.get('pdf_span_raw','')} {item.get('native_raw','')}"
            score = 0
            if span_has_fraction and "_" in raw:
                score += 5
            if span_has_fraction and "(" in raw and ")" in raw:
                score += 2
            raw_digits = item_digit_signature(raw)
            if span_digits and raw_digits:
                # Prefix/containment is useful because broken fractions often
                # lose one denominator character from reading order.
                if span_digits == raw_digits:
                    score += 4
                elif span_digits in raw_digits or raw_digits in span_digits:
                    score += 2
            if score:
                candidates.append((score, idx))

        candidates.sort(reverse=True)
        if candidates and (len(candidates) == 1 or candidates[0][0] > candidates[1][0]):
            _, idx = candidates[0]
            if plausible_math_item(span):
                mapped[idx] = {
                    "latex": span,
                    "source": "paddle_partial_repair",
                    "paddle_span_index": span_index,
                }

    return mapped


def resolve_element_math_items(element, element_index: int):
    """Resolve one mixed block into authoritative labeled math items when safe."""
    evidence = collect_item_evidence(element, element_index)
    labels = evidence["labels"]
    paddle_spans = evidence["paddle_math_spans"]
    item_evidence = evidence["items"]

    alternatives = {
        "pdf_span_geometry": evidence["span_markup"],
        "paddle_explicit_math_spans": paddle_spans,
    }

    if not labels:
        return {
            "resolved": False,
            "items": [],
            "confidence": "low",
            "resolution_method": "no_labeled_items",
            "alternatives": alternatives,
        }

    # Strongest rule: exact one-to-one label count + Paddle math count.
    if paddle_spans and len(labels) == len(paddle_spans) and all(
        plausible_math_item(span) for span in paddle_spans
    ):
        return {
            "resolved": True,
            "items": [
                {
                    "label": label,
                    "latex": span,
                    "source": "paddle_exact_label_count",
                    "element_index": element_index,
                }
                for label, span in zip(labels, paddle_spans)
            ],
            "confidence": "high",
            "resolution_method": "exact_label_count+paddle_explicit_math",
            "alternatives": alternatives,
        }

    # Otherwise start with PDF geometry, which is very strong for simple
    # superscript-heavy lines such as exercise 19.
    resolved_items = []
    for item in item_evidence:
        resolved_items.append(
            {
                "label": item["label"],
                "latex": item["pdf_span_latex"],
                "source": "pdf_span_geometry",
                "element_index": element_index,
                "valid": bool(item["pdf_span_valid"]),
            }
        )

    # Selectively repair only invalid PDF items with uniquely matching Paddle
    # evidence (notably the -2/3 cubed item in exercise 21).
    repairs = map_partial_paddle_repairs(item_evidence, paddle_spans)
    for idx, repair in repairs.items():
        resolved_items[idx]["latex"] = repair["latex"]
        resolved_items[idx]["source"] = "hybrid_pdf_geometry+paddle_repair"
        resolved_items[idx]["valid"] = True
        resolved_items[idx]["paddle_span_index"] = repair["paddle_span_index"]

    all_valid = bool(resolved_items) and all(item.get("valid") for item in resolved_items)
    for item in resolved_items:
        item.pop("valid", None)

    if all_valid:
        method = (
            "pdf_span_geometry+selective_paddle_repair"
            if repairs
            else "pdf_span_geometry"
        )
        return {
            "resolved": True,
            "items": resolved_items,
            "confidence": "medium",
            "resolution_method": method,
            "alternatives": alternatives,
        }

    return {
        "resolved": False,
        "items": resolved_items,
        "confidence": "low",
        "resolution_method": "insufficient_or_conflicting_math_evidence",
        "alternatives": alternatives,
    }


def resolve_exercise(exercise, elements):
    """Apply source arbitration and produce the consumer-facing exercise."""
    indices = exercise["element_indices"]
    start_element = elements[indices[0]]
    start_text = element_text_for_semantics(start_element)
    start = EXERCISE_START_RE.match(start_text)
    body = start.group(2).strip() if start else start_text
    instruction_prefix, body_labeled_items = split_labeled_items(body)

    resolution_candidates = []
    for element_index in indices:
        element = elements[element_index]
        if element.get("type") != "mixed":
            continue
        candidate = resolve_element_math_items(element, element_index)
        if candidate["items"] or candidate["alternatives"].get("paddle_explicit_math_spans"):
            resolution_candidates.append(candidate)

    # Prefer resolved candidates, then high confidence, then more labeled items.
    confidence_rank = {"high": 3, "medium": 2, "low": 1}
    resolution_candidates.sort(
        key=lambda c: (
            1 if c.get("resolved") else 0,
            confidence_rank.get(c.get("confidence"), 0),
            len(c.get("items") or []),
        ),
        reverse=True,
    )
    chosen = resolution_candidates[0] if resolution_candidates else None

    raw_element_review = any(bool(elements[i].get("needs_review")) for i in indices)

    if chosen and chosen.get("resolved"):
        resolved = True
        items = chosen["items"]
        confidence = chosen["confidence"]
        method = chosen["resolution_method"]
        needs_review = False
        qa_recommended = confidence != "high"
        instruction = instruction_prefix

        # Promote the chosen arbitration result back onto the contributing
        # mixed element(s). Raw candidates remain elsewhere as provenance.
        contributing = sorted(
            {item.get("element_index") for item in items if item.get("element_index") is not None}
        )
        for idx in contributing:
            elements[idx]["resolved_segments"] = [
                {
                    "type": "exercise_item_list",
                    "items": [
                        {
                            "label": item["label"],
                            "latex": item["latex"],
                            "source": item["source"],
                        }
                        for item in items
                        if item.get("element_index") == idx
                    ],
                    "resolution_method": method,
                    "confidence": confidence,
                    "authoritative": True,
                }
            ]
            elements[idx]["semantic_resolution"] = {
                "exercise_number": exercise["number"],
                "resolved": True,
                "confidence": confidence,
                "resolution_method": method,
            }
    elif not resolution_candidates and not raw_element_review:
        # Plain-text exercise. Split simple Armenian labeled subitems when the
        # source already contains them cleanly (e.g. exercise 17).
        if body_labeled_items:
            resolved = True
            items = [
                {
                    "label": item["label"],
                    "text": clean_text(item["raw"]).rstrip(" ,;:։"),
                    "source": "native_pdf_text",
                    "element_index": indices[0],
                }
                for item in body_labeled_items
                if clean_text(item["raw"]).strip()
            ]
            confidence = "high"
            method = "native_pdf_labeled_items"
            needs_review = False
            qa_recommended = False
            instruction = instruction_prefix
        else:
            # Try a conservative inline arithmetic candidate from the PDF span
            # markup (e.g. 72·54). It supplements rather than replaces prose.
            inline_candidates = []
            for idx in indices:
                inline_candidates.extend(
                    extract_simple_inline_math(elements[idx].get("pdf_span_markup", ""))
                )
            inline_candidates = list(dict.fromkeys(inline_candidates))

            resolved = True
            items = [
                {
                    "label": None,
                    "latex": candidate,
                    "source": "pdf_span_inline_operator",
                    "element_index": indices[0],
                }
                for candidate in inline_candidates
            ]
            confidence = "high" if not inline_candidates else "medium"
            method = (
                "native_pdf_text+simple_inline_math"
                if inline_candidates
                else "native_pdf_text"
            )
            needs_review = False
            qa_recommended = bool(inline_candidates)
            instruction = body
    else:
        resolved = False
        items = chosen["items"] if chosen else []
        confidence = chosen["confidence"] if chosen else "low"
        method = chosen["resolution_method"] if chosen else "unresolved"
        needs_review = True
        qa_recommended = True
        instruction = instruction_prefix or body

    alternatives = []
    for candidate in resolution_candidates:
        alternatives.append(
            {
                "resolved": candidate["resolved"],
                "confidence": candidate["confidence"],
                "resolution_method": candidate["resolution_method"],
                "evidence": candidate["alternatives"],
            }
        )

    return {
        "number": exercise["number"],
        "element_indices": indices,
        "content_orders": exercise["content_orders"],
        "instruction_or_text": instruction,
        "items": items,
        "resolved": resolved,
        "confidence": confidence,
        "resolution_method": method,
        "needs_review": needs_review,
        "qa_recommended": qa_recommended,
        "alternatives": alternatives,
    }


def build_exercise_semantics(elements):
    """Group exercise blocks first, then resolve math with source arbitration."""
    ordered = [
        (i, e)
        for i, e in enumerate(elements)
        if isinstance(e.get("content_order"), int)
    ]
    ordered.sort(key=lambda pair: pair[1]["content_order"])

    groups = []
    current = None

    for element_index, element in ordered:
        if element.get("semantic_role") in {
            "ordered_list_item",
            "ordered_list_continuation",
        }:
            if current:
                groups.append(current)
                current = None
            continue

        text = element_text_for_semantics(element)
        start = EXERCISE_START_RE.match(text)

        if start:
            if current:
                groups.append(current)
            current = {
                "number": int(start.group(1)),
                "element_indices": [element_index],
                "content_orders": [element["content_order"]],
            }
            continue

        if current is None:
            continue

        if (
            element.get("label") in TITLE_LABELS | SUBTITLE_LABELS
            or element.get("semantic_role") in {"section_title", "chapter_opener"}
            or element.get("type") == "chapter_opener"
        ):
            groups.append(current)
            current = None
            continue

        current["element_indices"].append(element_index)
        current["content_orders"].append(element["content_order"])

    if current:
        groups.append(current)

    groups = [
        group
        for group in groups
        if 1 <= group["number"] <= 10000 and group["element_indices"]
    ]
    return [resolve_exercise(group, elements) for group in groups]


def build_page_structure(elements):
    """Build page-local chapter/section/content semantics."""
    chapter = None
    sections = []
    content_blocks = []
    asides = []
    callout_questions = []
    running_headers = []

    for index, element in enumerate(elements):
        content_order = element.get("content_order")
        role = element.get("semantic_role")

        if role == "running_header":
            running_headers.append(
                {"text": element_marker_text(element), "element_index": index}
            )
        elif role == "aside_note":
            asides.append(
                {
                    "text": plain_text_for_semantics(element),
                    "math_aware_text": element_text_for_semantics(element),
                    "inline_math": semantic_inline_math_candidates(element),
                    "element_index": index,
                }
            )
        elif role == "callout_question":
            callout_questions.append(
                {
                    "text": plain_text_for_semantics(element),
                    "math_aware_text": element_text_for_semantics(element),
                    "inline_math": semantic_inline_math_candidates(element),
                    "element_index": index,
                    "content_order": content_order,
                }
            )

        if element.get("type") == "chapter_opener":
            chapter = {
                "number": element.get("chapter_number"),
                "title": element.get("chapter_title") or "",
                "title_layout": element.get("chapter_title_layout")
                or element.get("chapter_title")
                or "",
                "image": element.get("image"),
                "embedded_math": element.get("embedded_math", []),
                "element_index": index,
                "content_order": content_order,
            }

        if element.get("semantic_role") == "section_title":
            sections.append(
                {
                    "number": element.get("section_number"),
                    "title": element.get("section_title") or element.get("text") or "",
                    "element_index": index,
                    "content_order": content_order,
                }
            )

        if not isinstance(content_order, int):
            continue

        block = {
            "content_order": content_order,
            "element_index": index,
            "type": element.get("type"),
            "semantic_role": role,
        }
        if element.get("type") in {"text", "mixed"}:
            block["text"] = plain_text_for_semantics(element)
            if element.get("type") == "mixed":
                math_aware_candidate = element_text_for_semantics(element)
                math_aware_plausible = pdf_span_markup_is_plausible(
                    math_aware_candidate
                )
                block["math_aware_text"] = (
                    math_aware_candidate
                    if math_aware_plausible
                    else block["text"]
                )
                if not math_aware_plausible:
                    block["math_aware_text_candidate"] = math_aware_candidate
                block["inline_math"] = semantic_inline_math_candidates(element)
                block["math_representation_status"] = (
                    "geometry_preserved"
                    if math_aware_plausible
                    else "candidate_rejected_use_inline_math"
                )
        elif element.get("type") == "formula":
            block["latex"] = element.get("latex") or ""
        elif element.get("type") in {"figure", "chapter_opener", "table"}:
            block["image"] = element.get("image")
            if element.get("type") in {"figure", "chapter_opener"}:
                block["embedded_math"] = element.get("embedded_math", [])
        content_blocks.append(block)

    return {
        "chapter": chapter,
        "sections": sections,
        "content_blocks": content_blocks,
        "asides": asides,
        "callout_questions": callout_questions,
        "running_headers": running_headers,
    }


def finalize_page_semantics(page_data):
    elements = page_data.get("elements", [])
    classify_structural_roles(
        elements,
        float(page_data.get("width_image_px") or 1),
        float(page_data.get("height_image_px") or 1),
    )
    assign_content_order(elements)
    ordered_lists = build_numbered_list_semantics(elements)
    exercises = build_exercise_semantics(elements)

    # Semantic resolution can clear a raw QA flag without deleting provenance.
    resolved_element_indices = {
        idx
        for exercise in exercises
        if exercise.get("resolved")
        for idx in exercise.get("element_indices", [])
    }
    for idx, element in enumerate(elements):
        raw_review = bool(
            element.get("raw_extraction_needs_review", element.get("needs_review", False))
        )
        element["raw_extraction_needs_review"] = raw_review

        if idx in resolved_element_indices:
            element["semantic_needs_review"] = False
        elif element.get("semantic_role") == "section_title":
            element["semantic_needs_review"] = False
        else:
            element["semantic_needs_review"] = bool(
                element.get("semantic_needs_review", raw_review)
            )

    structure = build_page_structure(elements)
    page_data["semantic"] = {
        **structure,
        "exercise_count": len(exercises),
        "resolved_exercise_count": sum(1 for ex in exercises if ex.get("resolved")),
        "review_exercise_count": sum(1 for ex in exercises if ex.get("needs_review")),
        "exercises": exercises,
        "ordered_lists": ordered_lists,
    }


# -----------------------------------------------------------------------------
# Figure/chapter-opener embedded math from PP-StructureV3 overall OCR
# -----------------------------------------------------------------------------


VISUAL_MATH_OP_RE = re.compile(r"[+\-−×xX·⋅*/÷=:]")
VISUAL_MATH_ALLOWED_RE = re.compile(
    r"^[\s0-9A-Za-z+\-−×xX·⋅*/÷=:.(),\[\]{}^]+$"
)
VISUAL_MATH_FRAGMENT_RE = re.compile(
    r"^[\s0-9+\-−×xX·⋅*/÷=:.(),\[\]{}^]+$"
)


def normalize_visual_math_ocr(text: str) -> str | None:
    """Normalize a conservative OCR string from inside a figure to LaTeX.

    This deliberately does NOT try to understand ordinary words. It is only
    intended for short visual labels such as ``1+2`` or ``1 x 2``.
    """
    raw = unicodedata.normalize("NFKC", str(text or "")).strip()
    if not raw:
        return None

    # Normalize common OCR punctuation and whitespace first.
    value = raw.replace("−", "-")
    value = value.replace("⋅", "×").replace("·", "×")
    value = re.sub(r"\s+", "", value)

    # Require a small, math-like alphabet. This prevents Paddle's poor Armenian
    # OCR inside illustrations from entering the semantic text stream.
    if not VISUAL_MATH_ALLOWED_RE.fullmatch(value):
        return None

    if not VISUAL_MATH_OP_RE.search(value):
        return None

    # Require at least two digits somewhere in the expression. This catches the
    # intended textbook labels while rejecting isolated punctuation/noise.
    if len(re.findall(r"\d", value)) < 2:
        return None

    # Normalize x/X used between numeric atoms as multiplication.
    value = re.sub(r"(?<=\d)[xX](?=\d)", r"\\times ", value)
    value = value.replace("×", r"\times ")
    value = value.replace("*", r"\times ")
    value = value.replace("÷", r"\div ")

    # Keep slash as slash; do not invent a fraction unless OCR explicitly
    # returned a fraction structure elsewhere.
    value = re.sub(r"\s+", " ", value).strip()

    # Very conservative balance check.
    if not balanced_delimiters(value):
        return None

    return value


def overall_ocr_entries(overall_ocr_res: dict[str, Any] | None):
    """Convert PP-StructureV3 ``overall_ocr_res`` into simple token entries."""
    if not isinstance(overall_ocr_res, dict):
        return []

    texts = overall_ocr_res.get("rec_texts")
    scores = overall_ocr_res.get("rec_scores")
    boxes = overall_ocr_res.get("rec_boxes")
    polys = overall_ocr_res.get("rec_polys")

    if texts is None:
        return []

    try:
        texts = list(texts)
    except TypeError:
        return []

    scores_list = list(scores) if scores is not None else [None] * len(texts)
    boxes_list = list(boxes) if boxes is not None else [None] * len(texts)
    polys_list = list(polys) if polys is not None else [None] * len(texts)

    entries = []
    for i, raw_text in enumerate(texts):
        raw_text = str(raw_text or "").strip()
        if not raw_text:
            continue

        bbox = None
        if i < len(boxes_list) and boxes_list[i] is not None:
            try:
                bbox = normalize_bbox(boxes_list[i])
            except Exception:
                bbox = None

        if bbox is None and i < len(polys_list) and polys_list[i] is not None:
            try:
                bbox = polygon_to_bbox(polys_list[i])
            except Exception:
                bbox = None

        if bbox is None:
            continue

        score = None
        if i < len(scores_list) and scores_list[i] is not None:
            try:
                score = float(scores_list[i])
            except Exception:
                score = None

        entries.append(
            {
                "ocr_index": i,
                "text": raw_text,
                "score": score,
                "bbox_image_px": [float(v) for v in bbox],
            }
        )

    return entries


def ocr_entry_inside_region(entry_bbox, region_bbox, *, min_overlap=0.55) -> bool:
    """Require the OCR token to be geometrically owned by the figure region."""
    if bbox_center_inside(entry_bbox, region_bbox):
        return True
    return bbox_overlap_over_smaller(entry_bbox, region_bbox) >= min_overlap


def _merge_neighboring_visual_math_entries(entries):
    """Join nearby OCR fragments such as ``1``, ``+``, ``2`` on one row."""
    rows = []
    for entry in sorted(
        entries,
        key=lambda item: (
            (item["bbox_image_px"][1] + item["bbox_image_px"][3]) / 2.0,
            item["bbox_image_px"][0],
        ),
    ):
        bbox = entry["bbox_image_px"]
        center_y = (bbox[1] + bbox[3]) / 2.0
        height = max(1.0, bbox[3] - bbox[1])
        target = None
        for row in rows:
            if abs(center_y - row["center_y"]) <= 0.55 * max(height, row["height"]):
                target = row
                break
        if target is None:
            rows.append({"center_y": center_y, "height": height, "entries": [entry]})
        else:
            target["entries"].append(entry)
            count = len(target["entries"])
            target["center_y"] = ((count - 1) * target["center_y"] + center_y) / count
            target["height"] = max(target["height"], height)

    merged = []
    for row in rows:
        row_entries = sorted(row["entries"], key=lambda item: item["bbox_image_px"][0])
        for start in range(len(row_entries)):
            fragments = []
            selected = []
            previous_bbox = None

            for entry in row_entries[start : start + 5]:
                bbox = entry["bbox_image_px"]
                fragment = unicodedata.normalize("NFKC", str(entry.get("text", "")))
                fragment = re.sub(r"\s+", "", fragment)
                if not fragment or not VISUAL_MATH_FRAGMENT_RE.fullmatch(fragment):
                    break

                if previous_bbox is not None:
                    gap = bbox[0] - previous_bbox[2]
                    local_height = max(
                        1.0,
                        bbox[3] - bbox[1],
                        previous_bbox[3] - previous_bbox[1],
                    )
                    if gap > max(24.0, 1.25 * local_height):
                        break

                fragments.append(fragment)
                selected.append(entry)
                previous_bbox = bbox

                if len(selected) < 2:
                    continue

                raw_text = "".join(fragments)
                latex = normalize_visual_math_ocr(raw_text)
                if not latex:
                    continue

                boxes = [item["bbox_image_px"] for item in selected]
                scores = [item.get("score") for item in selected if item.get("score") is not None]
                merged.append(
                    {
                        "raw_text": raw_text,
                        "latex": latex,
                        "ocr_score": min(scores) if scores else None,
                        "bbox_image_px": [
                            min(box[0] for box in boxes),
                            min(box[1] for box in boxes),
                            max(box[2] for box in boxes),
                            max(box[3] for box in boxes),
                        ],
                        "ocr_indices": [item.get("ocr_index") for item in selected],
                        "source": "paddle_overall_ocr_neighbor_merge",
                    }
                )

    return merged


def extract_embedded_math_from_ocr(
    region_bbox,
    ocr_entries,
    *,
    min_score: float = 0.30,
):
    """Return conservative math-like OCR labels geometrically inside a figure."""
    found = []
    owned_entries = []

    for entry in ocr_entries:
        score = entry.get("score")
        if score is not None and score < min_score:
            continue

        bbox = entry.get("bbox_image_px")
        if not bbox or not ocr_entry_inside_region(bbox, region_bbox):
            continue

        owned_entries.append(entry)

        latex = normalize_visual_math_ocr(entry.get("text", ""))
        if not latex:
            continue

        found.append(
            {
                "raw_text": entry.get("text", ""),
                "latex": latex,
                "ocr_score": score,
                "bbox_image_px": bbox,
                "source": "paddle_overall_ocr_inside_figure",
            }
        )

    # Paddle may split a visually simple expression into separate OCR tokens.
    # Merge only nearby, same-row fragments drawn from a strict math alphabet.
    found.extend(_merge_neighboring_visual_math_entries(owned_entries))

    # Remove overlapping duplicate readings while preserving repeated formulas
    # that genuinely occur at different positions in the illustration.
    items = []
    for item in sorted(
        found,
        key=lambda value: (
            value.get("ocr_score") is not None,
            value.get("ocr_score") or 0.0,
            value.get("source") == "paddle_overall_ocr_inside_figure",
        ),
        reverse=True,
    ):
        duplicate = next(
            (
                previous
                for previous in items
                if previous["latex"] == item["latex"]
                and bbox_overlap_over_smaller(
                    previous["bbox_image_px"], item["bbox_image_px"]
                )
                >= 0.75
            ),
            None,
        )
        if duplicate is None:
            items.append(item)

    items.sort(key=lambda x: (x["bbox_image_px"][1], x["bbox_image_px"][0]))
    return items


# -----------------------------------------------------------------------------
# QR classification (optional; no crash if OpenCV is not installed)
# -----------------------------------------------------------------------------


def detect_qr_payload(crop: Image.Image):
    try:
        import cv2  # type: ignore
    except Exception:
        return None

    try:
        detector = cv2.QRCodeDetector()
        rgb = np.asarray(crop.convert("RGB"))
        data, points, _ = detector.detectAndDecode(rgb)
        if points is not None:
            return data or ""
    except Exception:
        return None

    return None


# -----------------------------------------------------------------------------
# Output helpers
# -----------------------------------------------------------------------------


def atomic_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    os.replace(temp, path)


def relative(path: Path, output_dir: Path):
    return path.relative_to(output_dir).as_posix()


def _draw_overlay_label(draw, xy, text, color, image_size):
    x, y = xy
    text = str(text)
    try:
        text_bbox = draw.textbbox((0, 0), text)
        text_width = text_bbox[2] - text_bbox[0]
        text_height = text_bbox[3] - text_bbox[1]
    except AttributeError:
        text_width, text_height = max(1, len(text)) * 7, 12

    x = max(0, min(int(x), max(0, image_size[0] - text_width - 6)))
    y = max(0, int(y) - text_height - 6)
    draw.rectangle(
        [x, y, x + text_width + 6, y + text_height + 5],
        fill=color,
    )
    draw.text((x + 3, y + 2), text, fill="white")


def save_extraction_overlay(image, page_data, output_dir: Path):
    """Save top-level layout boxes plus nested figure-math detections."""
    canvas = image.copy().convert("RGB")
    draw = ImageDraw.Draw(canvas)
    line_width = max(2, int(round(image.width / 450)))
    colors = {
        "chapter_opener": (255, 140, 0),
        "figure": (255, 140, 0),
        "formula": (220, 40, 40),
        "table": (150, 70, 200),
        "qr_code": (20, 150, 80),
        "mixed": (30, 120, 255),
        "text": (45, 80, 255),
    }
    math_color = (235, 0, 190)

    for element_index, element in enumerate(page_data.get("elements", [])):
        bbox = element.get("bbox_image_px")
        if not bbox or len(bbox) != 4:
            continue

        kind = element.get("type", "unknown")
        color = colors.get(kind, (0, 170, 150))
        draw.rectangle(bbox, outline=color, width=line_width)
        _draw_overlay_label(
            draw,
            (bbox[0], bbox[1]),
            f"{element_index}:{kind}:{element.get('label', '')}",
            color,
            canvas.size,
        )

        for math_index, item in enumerate(element.get("embedded_math", [])):
            math_bbox = item.get("bbox_image_px")
            if not math_bbox or len(math_bbox) != 4:
                continue
            draw.rectangle(
                math_bbox,
                outline=math_color,
                width=max(line_width + 1, 3),
            )
            _draw_overlay_label(
                draw,
                (math_bbox[0], math_bbox[1]),
                f"math[{math_index}]: {item.get('latex', '')}",
                math_color,
                canvas.size,
            )

    overlay_path = output_dir / "overlays" / (
        f"page_{int(page_data['page']):04d}_overlay.png"
    )
    overlay_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(overlay_path)
    return overlay_path


def page_to_markdown(page_data):
    """Debug/human-readable Markdown.

    book.json remains the source of truth. Mixed blocks intentionally expose
    math candidates rather than pretending automatic Armenian/math fusion is
    already perfect.
    """
    lines = [f"\n<!-- SOURCE PDF PAGE {page_data['page']} -->\n"]

    for element in page_data.get("elements", []):
        label = element.get("label", "")
        if label in MARKDOWN_IGNORE_LABELS:
            continue
        if element.get("semantic_role") in {
            "running_header",
            "decorative_marker",
            "callout_marker",
        }:
            continue

        kind = element["type"]

        if kind in {"text", "mixed"}:
            text = element.get("text", "").strip()
            if text:
                if label in TITLE_LABELS:
                    lines.append(f"# {text}\n")
                elif label in SUBTITLE_LABELS:
                    lines.append(f"## {text}\n")
                else:
                    lines.append(text + "\n")

            if kind == "mixed":
                math_spans = element.get("math_spans", [])
                paddle_hint = element.get("paddle_text_hint", "").strip()
                span_markup = element.get("pdf_span_markup", "").strip()
                if span_markup:
                    lines.append("\n<!-- PDF SPAN MATH-AWARE CANDIDATE\n")
                    lines.append(span_markup + "\n")
                    lines.append("-->\n")
                if math_spans:
                    lines.append("\n<!-- PADDLE EXPLICIT MATH CANDIDATES\n")
                    for span in math_spans:
                        lines.append(f"- {span}\n")
                    lines.append("-->\n")
                elif paddle_hint:
                    lines.append(
                        "\n<!-- MIXED MATH BLOCK; inspect paddle_text_hint in JSON -->\n"
                    )

        elif kind == "formula":
            latex = element.get("latex", "").strip()
            if latex:
                lines.append(f"\n$$\n{latex}\n$$\n")
            else:
                lines.append(f"\n![Unrecognized formula]({element['image']})\n")

        elif kind in {"figure", "chapter_opener"}:
            role = "Chapter opener" if kind == "chapter_opener" else "Figure"
            lines.append(
                f"\n![{role} from PDF page {page_data['page']}]({element['image']})\n"
            )
            embedded_math = element.get("embedded_math", [])
            if embedded_math:
                lines.append("\n<!-- EMBEDDED FIGURE MATH\n")
                for item in embedded_math:
                    lines.append(
                        f"- {item.get('latex','')} "
                        f"(ocr={item.get('raw_text','')!r}, "
                        f"score={item.get('ocr_score')})\n"
                    )
                lines.append("-->\n")

        elif kind == "qr_code":
            # Keep in JSON/provenance, but do not pollute educational Markdown.
            continue

        elif kind == "table":
            lines.append(
                f"\n![Table from PDF page {page_data['page']}]({element['image']})\n"
            )
            native_text = element.get("native_text", "").strip()
            if native_text:
                lines.append(native_text + "\n")

    return "\n".join(lines)


# -----------------------------------------------------------------------------
# Paddle setup
# -----------------------------------------------------------------------------


def build_pipeline(device: str, tables: bool):
    if device == "auto":
        import paddle

        device = (
            "gpu:0"
            if paddle.device.is_compiled_with_cuda()
            and paddle.device.cuda.device_count() > 0
            else "cpu"
        )

    print(f"Using device: {device}")
    return PPStructureV3(
        device=device,
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        use_seal_recognition=False,
        use_table_recognition=tables,
        use_formula_recognition=True,
        use_chart_recognition=False,
        use_region_detection=True,
    )


# -----------------------------------------------------------------------------
# Page processing
# -----------------------------------------------------------------------------


def process_page(doc, page_number, pipeline, args, output_dir):
    page = doc[page_number - 1]
    image = render_page(page, args.dpi)
    full_raw = page.get_text("text", sort=True).strip()

    if args.keep_page_images:
        page_image_path = output_dir / "pages" / f"page_{page_number:04d}.png"
        page_image_path.parent.mkdir(parents=True, exist_ok=True)
        image.save(page_image_path)

    # Paddle may mutate inputs during preprocessing; use a writable copy.
    image_array = np.array(image, dtype=np.uint8, copy=True)
    predictions = list(pipeline.predict(input=image_array))
    if not predictions:
        raise RuntimeError("PP-StructureV3 returned no result")

    raw = predictions[0].json
    result = raw.get("res", raw)
    blocks = result.get("parsing_res_list", [])
    formulas = result.get("formula_res_list", [])
    tables = result.get("table_res_list", [])
    overall_ocr_res = result.get("overall_ocr_res", {})
    figure_ocr_entries = (
        []
        if args.no_figure_content
        else overall_ocr_entries(overall_ocr_res)
    )

    # Match all recognition results globally once. This prevents the same
    # recognition result from being attached to multiple parsing blocks.
    formula_assignments = assign_results_one_to_one(
        blocks,
        formulas,
        FORMULA_LABELS,
        formula_bbox,
        min_score=0.50,
        result_region_id_field="formula_region_id",
    )
    formula_result_indices_owned_by_formula_blocks = {
        assignment["result_index"] for assignment in formula_assignments.values()
    }

    table_assignments = assign_results_one_to_one(
        blocks,
        tables,
        TABLE_LABELS,
        table_bbox,
        min_score=0.45,
    )

    page_data = {
        "status": "ok",
        "pipeline_version": PIPELINE_VERSION,
        "page": page_number,
        "page_index": page_number - 1,
        "width_pdf_pt": float(page.rect.width),
        "height_pdf_pt": float(page.rect.height),
        "width_image_px": image.width,
        "height_image_px": image.height,
        "native_text_full_raw": full_raw,
        "native_text_full": clean_text(full_raw),
        "diagnostics": {
            "paddle_formula_results": len(formulas),
            "formula_blocks_matched": len(formula_assignments),
            "paddle_table_results": len(tables),
            "table_blocks_matched": len(table_assignments),
            "paddle_overall_ocr_entries": len(figure_ocr_entries),
        },
        "elements": [],
    }

    counters = {"formula": 0, "figure": 0, "table": 0, "qr_code": 0}

    for fallback_order, block in enumerate(blocks):
        label = str(block.get("block_label", "unknown")).lower()
        bbox = clamp_bbox(
            normalize_bbox(block["block_bbox"]), image.width, image.height
        )

        paddle_order = block.get("block_order")
        reading_order = paddle_order if isinstance(paddle_order, int) else fallback_order

        common = {
            "label": label,
            "block_id": block.get("block_id"),
            "reading_order": reading_order,
            "paddle_reading_order": paddle_order,
            "fallback_reading_order": fallback_order,
            "bbox_image_px": bbox,
            "bbox_pdf_pt": image_bbox_to_pdf_bbox(bbox, page, image),
        }

        # ------------------------------------------------------------------
        # Formula block
        # ------------------------------------------------------------------
        if label in FORMULA_LABELS:
            counters["formula"] += 1
            path = output_dir / "formulas" / (
                f"page_{page_number:04d}_formula_{counters['formula']:03d}.png"
            )
            save_crop(image, bbox, path)

            assignment = formula_assignments.get(fallback_order)
            matched = assignment["result"] if assignment else None
            matched_latex = normalize_formula_candidate(
                (matched or {}).get("rec_formula", "")
            )

            # IMPORTANT V3 behavior:
            # block_content belongs to this parsing block, so prefer it when it
            # contains a usable formula. The matched result is a cross-check and
            # fallback, not the primary source.
            block_latex = normalize_formula_candidate(block.get("block_content", ""))
            latex_raw = block_latex or matched_latex
            formula_source = (
                "parsing_block_content"
                if block_latex
                else "matched_formula_result"
                if matched_latex
                else "none"
            )

            # V4 source arbitration: when Paddle confuses the Armenian connector
            # between two equations with \cup/\sqcup, use the native PDF text
            # from this exact formula crop as evidence for a narrow repair.
            native_formula_raw, native_formula_text, _ = extract_native_text(
                page, bbox, image, padding_pt=2.0
            )
            latex, formula_repairs = repair_formula_connectors(
                latex_raw, native_formula_text
            )
            if formula_repairs:
                formula_source += "+native_pdf_connector_repair"

            reasons = formula_review_reasons(
                latex, block_latex, matched_latex, assignment
            )

            page_data["elements"].append(
                {
                    **common,
                    "type": "formula",
                    "latex": latex,
                    "latex_before_repairs": latex_raw,
                    "image": relative(path, output_dir),
                    "formula_source": formula_source,
                    "formula_repairs": formula_repairs,
                    "native_formula_text_raw": native_formula_raw,
                    "native_formula_text": native_formula_text,
                    "block_content_formula": block_latex,
                    "matched_formula_candidate": matched_latex,
                    "match_method": assignment["method"] if assignment else None,
                    "match_score": assignment["score"] if assignment else 0.0,
                    "matched_formula_result_index": (
                        assignment["result_index"] if assignment else None
                    ),
                    "matched_formula_bbox_image_px": (
                        assignment["result_bbox"] if assignment else None
                    ),
                    "geometric_crosscheck_available": assignment is not None,
                    "needs_review": bool(reasons),
                    "raw_extraction_needs_review": bool(reasons),
                    "semantic_needs_review": bool(reasons),
                    "review_reasons": reasons,
                    "source": "paddle_formula_hybrid",
                }
            )
            continue

        # ------------------------------------------------------------------
        # Figure / image / possible QR
        # ------------------------------------------------------------------
        if label in FIGURE_LABELS:
            counters["figure"] += 1
            provisional_path = output_dir / "figures" / (
                f"page_{page_number:04d}_figure_{counters['figure']:03d}.png"
            )
            crop = save_crop(image, bbox, provisional_path, padding=10)
            raw_text, text, pdf_bbox = extract_native_text(page, bbox, image)
            embedded_math = (
                []
                if args.no_figure_content
                else extract_embedded_math_from_ocr(bbox, figure_ocr_entries)
            )

            qr_payload = detect_qr_payload(crop)
            if qr_payload is not None:
                counters["qr_code"] += 1
                qr_path = output_dir / "qr_codes" / (
                    f"page_{page_number:04d}_qr_{counters['qr_code']:03d}.png"
                )
                qr_path.parent.mkdir(parents=True, exist_ok=True)
                crop.save(qr_path)
                try:
                    provisional_path.unlink()
                except OSError:
                    pass

                page_data["elements"].append(
                    {
                        **common,
                        "type": "qr_code",
                        "image": relative(qr_path, output_dir),
                        "payload": qr_payload,
                        "native_text_inside_raw": raw_text,
                        "native_text_inside": text,
                        "embedded_math": [],
                        "bbox_pdf_pt": pdf_bbox,
                        "needs_review": False,
                        "raw_extraction_needs_review": False,
                        "semantic_needs_review": False,
                        "review_reasons": [],
                        "source": "original_page_crop+opencv_qr",
                    }
                )
            else:
                chapter = parse_chapter_text(text)
                if chapter:
                    page_data["elements"].append(
                        {
                            **common,
                            "type": "chapter_opener",
                            "semantic_role": "chapter_opener",
                            "chapter_number": chapter["number"],
                            "chapter_title": chapter["title"],
                            "chapter_title_layout": chapter.get(
                                "title_layout", chapter["title"]
                            ),
                            "image": relative(provisional_path, output_dir),
                            "native_text_inside_raw": raw_text,
                            "native_text_inside": text,
                            "embedded_math": embedded_math,
                            "bbox_pdf_pt": pdf_bbox,
                            "needs_review": False,
                            "raw_extraction_needs_review": False,
                            "semantic_needs_review": False,
                            "review_reasons": [],
                            "source": "original_page_crop+native_pdf_chapter",
                        }
                    )
                else:
                    page_data["elements"].append(
                        {
                            **common,
                            "type": "figure",
                            "image": relative(provisional_path, output_dir),
                            "native_text_inside_raw": raw_text,
                            "native_text_inside": text,
                            "embedded_math": embedded_math,
                            "bbox_pdf_pt": pdf_bbox,
                            "needs_review": False,
                            "raw_extraction_needs_review": False,
                            "semantic_needs_review": False,
                            "review_reasons": [],
                            "source": "original_page_crop",
                        }
                    )
            continue

        # ------------------------------------------------------------------
        # Table
        # ------------------------------------------------------------------
        if label in TABLE_LABELS:
            counters["table"] += 1
            path = output_dir / "tables" / (
                f"page_{page_number:04d}_table_{counters['table']:03d}.png"
            )
            save_crop(image, bbox, path, padding=8)
            raw_text, text, pdf_bbox = extract_native_text(page, bbox, image)

            assignment = table_assignments.get(fallback_order)
            matched_table = assignment["result"] if assignment else None
            debug_html = extract_table_html(matched_table)

            reasons = []
            if args.tables and tables and assignment is None:
                reasons.append("no_one_to_one_geometric_table_match")

            page_data["elements"].append(
                {
                    **common,
                    "type": "table",
                    "image": relative(path, output_dir),
                    "native_text_raw": raw_text,
                    "native_text": text,
                    "bbox_pdf_pt": pdf_bbox,
                    "paddle_html_debug": debug_html,
                    "table_match_method": assignment["method"] if assignment else None,
                    "table_match_score": assignment["score"] if assignment else 0.0,
                    "matched_table_result_index": (
                        assignment["result_index"] if assignment else None
                    ),
                    "matched_table_bbox_image_px": (
                        assignment["result_bbox"] if assignment else None
                    ),
                    "needs_review": bool(reasons),
                    "raw_extraction_needs_review": bool(reasons),
                    "semantic_needs_review": bool(reasons),
                    "review_reasons": reasons,
                    "source": "native_pdf+original_crop+paddle_table_optional",
                }
            )
            continue

        # ------------------------------------------------------------------
        # Text or mixed Armenian + math block
        # ------------------------------------------------------------------
        raw_text, text, pdf_bbox = extract_native_text(page, bbox, image)
        paddle_hint = str(block.get("block_content", "") or "")
        math_spans = extract_math_spans(paddle_hint)
        paddle_formula_candidates = inline_formula_candidates_for_block(
            bbox,
            formulas,
            formula_result_indices_owned_by_formula_blocks,
        )

        section = parse_section_heading(text) if label in HEADING_LABELS else None
        heading_math_allowed = (
            label not in HEADING_LABELS
            or heading_has_explicit_math(text, paddle_hint)
        )

        if heading_math_allowed:
            pdf_span = extract_pdf_span_math(
                page, pdf_bbox, keep_debug=args.keep_span_debug
            )
            span_markup = pdf_span.get("markup", "")
            span_structured = bool(pdf_span.get("structured_math_detected"))
            fraction_candidates = pdf_span.get("fraction_candidates", [])
        else:
            # Typography in headings frequently uses different baselines/font
            # sizes. Do not reinterpret that typography as superscripts.
            pdf_span = {}
            span_markup = text
            span_structured = False
            fraction_candidates = []

        mixed = (
            heading_math_allowed
            and (
                has_math_signal(paddle_hint)
                or span_structured
                or bool(paddle_formula_candidates)
            )
        )

        reasons = review_reasons(text, paddle_hint, math_spans) if mixed else []
        if span_structured and "mixed_math_native_structure_may_be_flattened" not in reasons:
            reasons.append("pdf_span_geometry_detected_structured_math")
        if paddle_formula_candidates and not span_structured:
            reasons.append("paddle_inline_formula_geometry_without_pdf_span_structure")

        # A section heading is authoritative native PDF text.
        if section and not mixed:
            resolved_segments = [
                {
                    "type": "section_title",
                    "number": section["number"],
                    "title": section["title"],
                    "text": text,
                    "source": "native_pdf",
                    "authoritative": True,
                }
            ]
        elif mixed and span_markup:
            resolved_segments = [
                {
                    "type": "hybrid_markup_candidate",
                    "text": span_markup,
                    "source": "pdf_span_geometry",
                    "authoritative": False,
                }
            ]
        else:
            resolved_segments = [{"type": "text", "text": text, "source": "native_pdf"}]

        raw_needs_review = bool(reasons)
        element = {
            **common,
            "type": "mixed" if mixed else "text",
            "semantic_role": "section_title" if section else None,
            "section_number": section["number"] if section else None,
            "section_title": section["title"] if section else None,
            "text_raw": raw_text,
            "text": text,
            "bbox_pdf_pt": pdf_bbox,
            "paddle_text_hint": paddle_hint,
            "math_spans": math_spans,
            "paddle_formula_candidates": paddle_formula_candidates,
            "math_signal_detected": mixed,
            "heading_math_inference_allowed": bool(heading_math_allowed),
            "pdf_span_markup": span_markup,
            "pdf_span_structured_math_detected": span_structured,
            "pdf_fraction_candidates": fraction_candidates,
            "resolved_segments": resolved_segments,
            "needs_review": raw_needs_review,
            "raw_extraction_needs_review": raw_needs_review,
            "semantic_needs_review": raw_needs_review,
            "review_reasons": list(dict.fromkeys(reasons)),
            "source": (
                "native_pdf+paddle_math_hint+pdf_span_geometry"
                if mixed
                else "native_pdf"
            ),
        }
        if args.keep_span_debug and "chars" in pdf_span:
            element["pdf_span_chars_debug"] = pdf_span["chars"]

        page_data["elements"].append(element)

    finalize_page_semantics(page_data)
    page_data["diagnostics"]["semantic_exercises"] = page_data.get("semantic", {}).get("exercise_count", 0)
    page_data["diagnostics"]["resolved_exercises"] = page_data.get("semantic", {}).get("resolved_exercise_count", 0)
    page_data["diagnostics"]["review_exercises"] = page_data.get("semantic", {}).get("review_exercise_count", 0)
    page_data["diagnostics"]["mixed_blocks"] = sum(
        1 for e in page_data["elements"] if e.get("type") == "mixed"
    )
    page_data["diagnostics"]["pdf_span_math_blocks"] = sum(
        1 for e in page_data["elements"] if e.get("pdf_span_structured_math_detected")
    )
    page_data["diagnostics"]["chapters_on_page"] = (
        1 if page_data.get("semantic", {}).get("chapter") else 0
    )
    page_data["diagnostics"]["sections_on_page"] = len(
        page_data.get("semantic", {}).get("sections", [])
    )
    page_data["diagnostics"]["raw_review_elements"] = sum(
        1 for e in page_data["elements"] if e.get("raw_extraction_needs_review")
    )
    page_data["diagnostics"]["semantic_review_elements"] = sum(
        1 for e in page_data["elements"] if e.get("semantic_needs_review")
    )
    page_data["diagnostics"]["figures_with_embedded_math"] = sum(
        1
        for e in page_data["elements"]
        if e.get("type") in {"figure", "chapter_opener"}
        and e.get("embedded_math")
    )
    page_data["diagnostics"]["embedded_math_items"] = sum(
        len(e.get("embedded_math", []))
        for e in page_data["elements"]
        if e.get("type") in {"figure", "chapter_opener"}
    )
    page_data["diagnostics"]["inline_formula_candidates"] = sum(
        len(e.get("paddle_formula_candidates", []))
        for e in page_data["elements"]
    )
    page_data["diagnostics"]["ordered_instruction_lists"] = len(
        page_data.get("semantic", {}).get("ordered_lists", [])
    )
    overlay_path = save_extraction_overlay(image, page_data, output_dir)
    page_data["overlay_image"] = relative(overlay_path, output_dir)
    return page_data


# -----------------------------------------------------------------------------
# Consumer-facing semantic output
# -----------------------------------------------------------------------------


def semantic_page_to_markdown(page_data):
    lines = []
    page_number = page_data.get("page")
    semantic = page_data.get("semantic", {})
    exercises = semantic.get("exercises", [])

    chapter = semantic.get("chapter")
    if chapter:
        lines.append(
            f"\n# ԳԼՈՒԽ {chapter.get('number')} — {chapter.get('title','').strip()}\n"
        )
        embedded_math = chapter.get("embedded_math", [])
        if embedded_math:
            labels = ", ".join(
                f"${item.get('latex','')}$"
                for item in embedded_math
                if item.get("latex")
            )
            if labels:
                lines.append(f"\nIllustration math: {labels}\n")

    for section in semantic.get("sections", []):
        lines.append(
            f"\n## {section.get('number')} {section.get('title','').strip()}\n"
        )

    if exercises:
        lines.append(f"\n<!-- RESOLVED EXERCISES FROM PDF PAGE {page_number} -->\n")
    for exercise in exercises:
        status = "resolved" if exercise.get("resolved") else "REVIEW"
        confidence = exercise.get("confidence", "unknown")
        instruction = str(exercise.get("instruction_or_text") or "").strip()
        lines.append(
            f"### {exercise['number']}. {instruction}\n\n"
            f"<!-- {status}; confidence={confidence}; "
            f"method={exercise.get('resolution_method')} -->\n"
        )
        for item in exercise.get("items", []):
            latex = str(item.get("latex") or "").strip().rstrip(" ,;:")
            if latex:
                lines.append(f"- **{item['label']})** ${latex}$\n")
        lines.append("\n")
    return "".join(lines)


def build_semantic_book(pages, pdf_path: Path):
    return {
        "pipeline_version": PIPELINE_VERSION,
        "source": str(pdf_path),
        "pages": [
            {
                "page": page.get("page"),
                "semantic": page.get("semantic", {}),
            }
            for page in pages
            if page.get("status") == "ok"
        ],
    }


# -----------------------------------------------------------------------------
# Rebuild book
# -----------------------------------------------------------------------------


def rebuild_book(output_dir: Path, pdf_path: Path):
    pages = []
    for path in sorted(output_dir.glob("page_*.json")):
        with path.open(encoding="utf-8") as handle:
            pages.append(json.load(handle))

    book = {
        "pipeline_version": PIPELINE_VERSION,
        "source": str(pdf_path),
        "pages": pages,
    }
    atomic_json(output_dir / "book.json", book)
    atomic_json(
        output_dir / "semantic_book.json",
        build_semantic_book(pages, pdf_path),
    )

    markdown = "\n".join(
        page_to_markdown(page) for page in pages if page.get("status") == "ok"
    )
    (output_dir / "book.md").write_text(markdown, encoding="utf-8")

    resolved_markdown = "\n".join(
        semantic_page_to_markdown(page)
        for page in pages
        if page.get("status") == "ok"
    )
    (output_dir / "exercises_resolved.md").write_text(
        resolved_markdown, encoding="utf-8"
    )


# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------


def main():
    args = parse_args()
    pdf_path = Path(args.pdf)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    doc = pymupdf.open(pdf_path)
    page_numbers = parse_pages(args.pages, len(doc))
    pipeline = build_pipeline(args.device, args.tables)

    for position, page_number in enumerate(page_numbers, start=1):
        page_json = output_dir / f"page_{page_number:04d}.json"

        if not args.no_resume and page_json.exists():
            try:
                with page_json.open(encoding="utf-8") as handle:
                    previous = json.load(handle)
            except (OSError, json.JSONDecodeError):
                previous = {}

            # Do not silently reuse stale pages after changing extraction logic.
            if (
                previous.get("status") == "ok"
                and previous.get("pipeline_version") == PIPELINE_VERSION
            ):
                print(
                    f"[{position}/{len(page_numbers)}] page {page_number}: "
                    "already done with current pipeline"
                )
                continue

            print(
                f"[{position}/{len(page_numbers)}] page {page_number}: "
                "reprocessing stale/error page"
            )

        print(f"[{position}/{len(page_numbers)}] page {page_number}: processing")

        try:
            page_data = process_page(doc, page_number, pipeline, args, output_dir)
        except Exception as exc:
            page_data = {
                "status": "error",
                "pipeline_version": PIPELINE_VERSION,
                "page": page_number,
                "page_index": page_number - 1,
                "error_type": type(exc).__name__,
                "error": str(exc),
                "elements": [],
            }
            print(f"  ERROR: {type(exc).__name__}: {exc}")

        atomic_json(page_json, page_data)

    rebuild_book(output_dir, pdf_path)
    print(f"Done: {output_dir / 'book.json'}")
    print(f"Done: {output_dir / 'semantic_book.json'}")
    print(f"Done: {output_dir / 'book.md'}")
    print(f"Done: {output_dir / 'exercises_resolved.md'}")


if __name__ == "__main__":
    main()

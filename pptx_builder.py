"""Builds the PPTX deck. Each 'slide entry' = {category, subtitle, date, font_size, images:[path0, path1]}.

Design matches the uploaded reference slides exactly:
  - 16:9 widescreen slide (13.333in x 7.5in) -- NOT A4.
  - Peach header bar (title+subtitle) spanning the full slide width, bold black border,
    drawn as a real vector shape (not baked into the background image) so the border
    is always crisp and never distorted by image cropping.
  - Watermark/pattern background below the header.
  - Two bordered image boxes (or one full-width box in single-image layout), each a
    FIXED size/position. By default the photo fills the box edge-to-edge (no white
    space/blur border), centered, with only the minimum needed cropped off the edges
    if the photo's ratio doesn't exactly match the box's ratio ("cover" mode). A
    "contain" mode is also available (whole photo visible, letterboxed with white)
    and can be switched globally from the admin panel or per-image from the website.
    Because the fitted image is prepared before it is placed in the pptx, the
    box/border/position can never shift afterwards in PowerPoint.
  - Bold centered date at the bottom.

All box positions below are fractions of the slide width/height, measured directly
(pixel-for-pixel) off the reference design so the exported .pptx matches it exactly.
"""
import os
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from PIL import Image, ImageFilter

# --- 16:9 widescreen (standard PowerPoint widescreen size) ---
SLIDE_W_IN = 13.333
SLIDE_H_IN = 7.5

HEADER_FILL = RGBColor(0xF9, 0xCB, 0xA9)
BORDER_COLOR = RGBColor(0x00, 0x00, 0x00)
TEXT_COLOR = RGBColor(0x00, 0x00, 0x00)
BORDER_WEIGHT_PT = 2.25  # measured off the reference (bold, crisp border)

# --- Default admin-editable layout (all values are PERCENTAGES of slide
# width/height, 0-100). This is the single source of truth for box
# positions/sizes; the admin panel edits a copy of this saved in
# data/state.json ("layout_settings"), and build_presentation() uses
# whatever is passed to it (falling back to these defaults). ---
DEFAULT_LAYOUT = {
    "header": {"x0": 0.0, "y0": 0.0, "x1": 100.0, "y1": 19.1},
    "box1":   {"x0": 1.9, "y0": 23.0, "x1": 48.15, "y1": 89.9},
    "box2":   {"x0": 51.85, "y0": 23.0, "x1": 98.1, "y1": 89.9},
    "date":   {"y0": 92.5, "y1": 99.0},
    "border_weight_pt": 2.25,
    # "cover" (default): the box is filled edge-to-edge with no gap/white
    # space at all -- if the photo's own ratio doesn't match the box's
    # (landscape photo in a portrait-shaped box or vice versa), the minimum
    # needed is cropped off the edges to make it fit exactly, centered by
    # default. Per-image zoom/position (set from the website, per photo)
    # lets the person choose what gets cropped instead of it being
    # automatic, and image_padding_pct below adds a small inset gap if
    # wanted. "contain" = whole photo always fully visible, but the box
    # can show a background gap on two sides when the ratio doesn't match.
    # "stretch" (default): box hamesha 100% edge-to-edge bharti hai AUR
    # photo ka koi hissa (jaise bottom GPS/location watermark) kabhi crop
    # nahi hota -- poori photo har waqt maujood rehti hai, bas agar uska
    # ratio box se bahut mismatch ho to thora sa stretch/squeeze ho sakta
    # hai. Koi blur ya khali jagah kabhi nahi.
    "image_fit": "stretch",
    # Only used in "cover" mode. A photo can never fill a box edge-to-edge
    # AND show 100% of itself unless its own ratio happens to match the
    # box's ratio -- some crop is unavoidable either way (landscape or
    # portrait). This gives a manual knob for how much breathing room to
    # leave: percentage of the box's own width/height kept as an empty
    # "mat" gap between the photo and the fixed outer border, so the photo
    # is fit (still cropped to fill, no white bars) into that slightly
    # smaller inset area instead of touching the border edge-to-edge. The
    # outer box/border position never moves. 0 = old behaviour (edge-to-edge).
    "image_padding_pct": 0.0,
}


def _norm_layout(layout):
    """Merge a (possibly partial) layout dict on top of the defaults, and
    clamp everything into sane ranges so bad admin input can never corrupt
    a slide (box collapsed to zero size, coords outside the slide, etc.)."""
    import copy
    out = copy.deepcopy(DEFAULT_LAYOUT)
    layout = layout or {}
    for box_key in ("header", "box1", "box2"):
        src = layout.get(box_key) or {}
        for k in ("x0", "y0", "x1", "y1"):
            if k in src:
                try:
                    out[box_key][k] = float(src[k])
                except (TypeError, ValueError):
                    pass
        b = out[box_key]
        b["x0"] = min(max(b["x0"], 0.0), 100.0)
        b["x1"] = min(max(b["x1"], 0.0), 100.0)
        b["y0"] = min(max(b["y0"], 0.0), 100.0)
        b["y1"] = min(max(b["y1"], 0.0), 100.0)
        if b["x1"] <= b["x0"]:
            b["x1"] = min(b["x0"] + 5.0, 100.0)
        if b["y1"] <= b["y0"]:
            b["y1"] = min(b["y0"] + 5.0, 100.0)
    src = layout.get("date") or {}
    for k in ("y0", "y1"):
        if k in src:
            try:
                out["date"][k] = float(src[k])
            except (TypeError, ValueError):
                pass
    if "border_weight_pt" in layout:
        try:
            out["border_weight_pt"] = max(0.25, min(float(layout["border_weight_pt"]), 12.0))
        except (TypeError, ValueError):
            pass
    if layout.get("image_fit") in ("contain", "cover", "blur_fill", "stretch"):
        out["image_fit"] = layout["image_fit"]
    if "image_padding_pct" in layout:
        try:
            out["image_padding_pct"] = max(0.0, min(float(layout["image_padding_pct"]), 15.0))
        except (TypeError, ValueError):
            pass
    return out

ASSETS_DIR = os.path.join(os.path.dirname(__file__), "assets")
BLANK_BG_SOURCE = os.path.join(ASSETS_DIR, "bg_template_source.jpeg")
PREPARED_BG = os.path.join(ASSETS_DIR, "bg_prepared.png")

# working resolution for the prepared background -- kept at the true 16:9 ratio so
# the source pattern is never stretched or mis-cropped
BG_TARGET_W_PX = 2400
BG_TARGET_H_PX = 1350


def prepare_background(source_path=BLANK_BG_SOURCE, out_path=PREPARED_BG,
                        target_w_px=BG_TARGET_W_PX, target_h_px=BG_TARGET_H_PX):
    """Center-crops the uploaded blank template image to the 16:9 aspect ratio
    (no distortion), then upsizes it to a clean working resolution."""
    from PIL import ImageOps
    im = Image.open(source_path)
    im = ImageOps.exif_transpose(im).convert("RGB")
    src_w, src_h = im.size
    target_ratio = target_w_px / target_h_px
    src_ratio = src_w / src_h

    if src_ratio > target_ratio:
        # source wider than needed -> crop width
        new_w = int(src_h * target_ratio)
        x0 = (src_w - new_w) // 2
        im = im.crop((x0, 0, x0 + new_w, src_h))
    else:
        # source taller than needed -> crop height
        new_h = int(src_w / target_ratio)
        y0 = (src_h - new_h) // 2
        im = im.crop((0, y0, src_w, y0 + new_h))

    im = im.resize((target_w_px, target_h_px), Image.LANCZOS)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    im.save(out_path)
    return out_path


def _ensure_background():
    """(Re)generate the prepared background if missing or stale (wrong aspect/res),
    so a slide-size change always regenerates it correctly."""
    if os.path.exists(PREPARED_BG):
        try:
            with Image.open(PREPARED_BG) as im:
                if im.size == (BG_TARGET_W_PX, BG_TARGET_H_PX):
                    return PREPARED_BG
        except Exception:
            pass
    try:
        return prepare_background()
    except Exception:
        # no usable background source at all -- fall back to a plain white
        # slide rather than crashing the whole download
        blank = Image.new("RGB", (BG_TARGET_W_PX, BG_TARGET_H_PX), (255, 255, 255))
        os.makedirs(os.path.dirname(PREPARED_BG), exist_ok=True)
        blank.save(PREPARED_BG)
        return PREPARED_BG


def _fit_inside_box(image_path, target_w, target_h, out_path, mode="contain",
                     zoom=1.0, pos_x=50.0, pos_y=50.0):
    """Prepare the photo for its FIXED box.

    mode="contain" (default): the ENTIRE photo is always visible -- nothing
    is ever cropped or cut off (faces, GPS/location tags, etc. always stay
    intact). The photo is scaled preserving its own aspect ratio. Unlike a
    plain "fit with white bars" approach, no white canvas is added here --
    this function returns just the resized photo at its own (new_w, new_h),
    and the caller (_add_image_box) draws the border tightly around those
    exact dimensions instead of the full box, so there is never any visible
    white space either.

    mode="cover": the box is filled edge-to-edge with no white space, but
    the photo's edges may be cropped if its ratio doesn't match the box's.
    zoom (>=1.0) lets the user zoom in further beyond the minimum needed to
    cover the box; pos_x/pos_y (0-100, percentage of the photo) choose which
    part of the photo stays centered in the box -- this is how the person
    manually decides what (if anything) gets trimmed off the edges, instead
    of it being decided automatically.

    Returns (out_path, fitted_w, fitted_h) on success, or (None, 0, 0) if the
    image file is missing/corrupt, so one bad photo can never abort the
    whole presentation build. fitted_w/fitted_h equal target_w/target_h for
    "cover" (box fully filled); for "contain" they are the photo's own
    scaled-down size (<= target_w/target_h).
    """
    from PIL import ImageOps

    try:
        im = Image.open(image_path)
        im = ImageOps.exif_transpose(im).convert("RGB")
    except Exception:
        return None, 0, 0

    target_w = max(int(target_w), 10)
    target_h = max(int(target_h), 10)

    if mode == "cover":
        base_scale = max(target_w / src_w, target_h / src_h)
        scale = base_scale * max(float(zoom or 1.0), 1.0)
        new_w = max(target_w, round(src_w * scale))
        new_h = max(target_h, round(src_h * scale))
        resized = im.resize((new_w, new_h), Image.LANCZOS)

        pos_x = min(max(float(pos_x or 50.0), 0.0), 100.0)
        pos_y = min(max(float(pos_y or 50.0), 0.0), 100.0)
        focus_x = pos_x / 100.0 * new_w
        focus_y = pos_y / 100.0 * new_h
        left = int(round(focus_x - target_w / 2))
        top = int(round(focus_y - target_h / 2))
        left = max(0, min(left, new_w - target_w))
        top = max(0, min(top, new_h - target_h))
        fitted = resized.crop((left, top, left + target_w, top + target_h))
        out_w, out_h = target_w, target_h
    elif mode == "blur_fill":
        # Whole photo fully visible (like "contain") PLUS the entire box
        # filled edge-to-edge (like "cover") -- the leftover gap (whichever
        # two sides don't match the box's ratio) is filled with a blurred,
        # zoomed-in copy of the SAME photo instead of showing the slide's
        # background pattern through. Nothing is ever cropped from the
        # sharp foreground photo; only the blurred backdrop (which the
        # viewer never reads as "the photo") is cropped/zoomed to cover.
        src_w, src_h = im.size

        # sharp foreground: scaled to fit fully inside the box, uncropped
        fg_scale = min(target_w / src_w, target_h / src_h)
        fg_w = max(1, round(src_w * fg_scale))
        fg_h = max(1, round(src_h * fg_scale))
        fg = im.resize((fg_w, fg_h), Image.LANCZOS)

        if fg_w >= target_w and fg_h >= target_h:
            # photo's ratio already matches the box -- it fills it exactly,
            # so there's no gap left to blur-fill at all
            fitted = fg
            out_w, out_h = fg_w, fg_h
        else:
            # blurred backdrop: scaled to fully COVER the box (cropped,
            # like "cover" mode), then blurred so it reads as a soft glow
            # rather than a second copy of the photo
            bg_scale = max(target_w / src_w, target_h / src_h)
            bg_w = max(target_w, round(src_w * bg_scale))
            bg_h = max(target_h, round(src_h * bg_scale))
            bg = im.resize((bg_w, bg_h), Image.LANCZOS)
            bg_left = (bg_w - target_w) // 2
            bg_top = (bg_h - target_h) // 2
            bg = bg.crop((bg_left, bg_top, bg_left + target_w, bg_top + target_h))
            blur_radius = max(6, round(max(target_w, target_h) * 0.02))
            bg = bg.filter(ImageFilter.GaussianBlur(radius=blur_radius))
            from PIL import ImageEnhance
            bg = ImageEnhance.Brightness(bg).enhance(0.82)  # dim slightly so the sharp photo pops

            canvas = bg.convert("RGB")
            paste_x = (target_w - fg_w) // 2
            paste_y = (target_h - fg_h) // 2
            canvas.paste(fg, (paste_x, paste_y))
            fitted = canvas
            out_w, out_h = target_w, target_h
    elif mode == "stretch":
        # Box filled 100% edge-to-edge AND nothing is ever cropped -- the
        # photo is simply scaled non-uniformly (width and height scaled by
        # different factors) so it exactly matches target_w x target_h.
        # Trade-off: if the photo's own ratio is very different from the
        # box's, people/objects can look slightly squeezed or stretched --
        # but every pixel of the original photo (including any GPS/location
        # watermark at the very edge) is always kept, and there is never
        # any blur or empty gap.
        fitted = im.resize((target_w, target_h), Image.LANCZOS)
        out_w, out_h = target_w, target_h
    else:
        # contain: scale the photo (keeping its own aspect ratio) so it fits
        # entirely within target_w x target_h -- no cropping, and no white
        # canvas added here (the caller sizes the border to match).
        src_w, src_h = im.size
        scale = min(target_w / src_w, target_h / src_h)
        new_w = max(1, round(src_w * scale))
        new_h = max(1, round(src_h * scale))
        fitted = im.resize((new_w, new_h), Image.LANCZOS)
        out_w, out_h = new_w, new_h

    fitted.save(out_path, quality=95, subsampling=0)
    return out_path, out_w, out_h


def _add_border_rect(slide, left, top, width, height, border_weight_pt=BORDER_WEIGHT_PT):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
    shape.fill.background()
    shape.line.color.rgb = BORDER_COLOR
    shape.line.width = Pt(border_weight_pt)
    shape.shadow.inherit = False
    return shape


def _add_image_box(slide, image_path, left, top, width, height, tmp_dir,
                    border_weight_pt=BORDER_WEIGHT_PT, image_fit="contain",
                    zoom=1.0, pos_x=50.0, pos_y=50.0, padding_pct=0.0):
    # The box AREA and its border ALWAYS stay at the exact fixed
    # position/size designed in the admin panel -- every slide's boxes line
    # up identically no matter what photo (landscape or portrait) goes in.
    #   "blur_fill" (default): the whole photo is always fully visible --
    #            nothing is ever cropped -- AND the box is always filled
    #            edge-to-edge with no gap at all. Any leftover space (photo
    #            ratio doesn't match the box's) is filled with a softly
    #            blurred, zoomed copy of that same photo instead of the
    #            slide's background pattern.
    #   "contain": the whole photo is always fully visible -- nothing is
    #            ever cropped (faces, GPS/location tags always stay
    #            intact). The photo is scaled to fit inside the fixed box
    #            and centered; if its ratio doesn't match the box's, a
    #            small gap is left on two sides showing the slide's own
    #            background through -- the box itself never shrinks.
    #   "cover": the box is filled edge-to-edge with no gap at all, but the
    #            photo's edges may be cropped if the ratio doesn't match.
    #            padding_pct adds an inset "mat" gap in this mode.
    base = os.path.splitext(os.path.basename(image_path))[0]
    tmp_path = os.path.join(tmp_dir, f"_fit_{base}.jpg")

    if image_fit == "cover" and padding_pct > 0:
        pad_w = int(int(width) * padding_pct / 100.0)
        pad_h = int(int(height) * padding_pct / 100.0)
        fit_left = int(left) + pad_w
        fit_top = int(top) + pad_h
        fit_width = max(int(width) - 2 * pad_w, 10)
        fit_height = max(int(height) - 2 * pad_h, 10)
    else:
        fit_left, fit_top, fit_width, fit_height = int(left), int(top), int(width), int(height)

    px_w = int(Emu(fit_width) / Emu(1) / 914400 * 200)  # ~200dpi working res
    px_h = int(Emu(fit_height) / Emu(1) / 914400 * 200)
    result, fitted_px_w, fitted_px_h = _fit_inside_box(
        image_path, max(px_w, 10), max(px_h, 10), tmp_path,
        mode=image_fit, zoom=zoom, pos_x=pos_x, pos_y=pos_y)

    if result and image_fit == "contain" and fitted_px_w and fitted_px_h:
        # scale the fitted pixel size back down to EMUs, preserving the
        # photo's own aspect ratio, and center that rect inside the box
        pic_w = Emu(int(width) * fitted_px_w // max(px_w, 1)) if px_w else width
        pic_h = Emu(int(height) * fitted_px_h // max(px_h, 1)) if px_h else height
        pic_left = Emu(int(left) + (int(width) - int(pic_w)) // 2)
        pic_top = Emu(int(top) + (int(height) - int(pic_h)) // 2)
        slide.shapes.add_picture(tmp_path, pic_left, pic_top, width=pic_w, height=pic_h)
        # Border stays on the FULL fixed box (not shrunk to the photo), so
        # every box on every slide is the exact same size/shape -- any
        # left-over gap (landscape photo in a taller box, etc.) just shows
        # the slide's own background pattern through, never a white bar.
        _add_border_rect(slide, left, top, width, height, border_weight_pt)
        return

    if result:
        slide.shapes.add_picture(tmp_path, Emu(fit_left), Emu(fit_top), width=Emu(fit_width), height=Emu(fit_height))
    # if the image was missing/corrupt, we just skip the picture and still draw
    # the border below, so the slide stays intact instead of the whole file failing
    _add_border_rect(slide, left, top, width, height, border_weight_pt)


def _add_header_box(slide, left, top, width, height, title_text, subtitle_text, font_size_pt):
    """Draws the peach header as a real vector shape (fill + bold border) with the
    title/subtitle inside -- crisp at any resolution and always exactly positioned,
    regardless of how the background image happens to be cropped underneath it."""
    box = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
    box.fill.solid()
    box.fill.fore_color.rgb = HEADER_FILL
    box.line.color.rgb = BORDER_COLOR
    box.line.width = Pt(BORDER_WEIGHT_PT)
    box.shadow.inherit = False

    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_top = 0
    tf.margin_bottom = 0
    tf.margin_left = Inches(0.15)
    tf.margin_right = Inches(0.15)
    tf.clear()

    p1 = tf.paragraphs[0]
    p1.alignment = PP_ALIGN.CENTER
    r1 = p1.add_run()
    r1.text = title_text
    r1.font.size = Pt(font_size_pt)
    r1.font.bold = True
    r1.font.color.rgb = TEXT_COLOR

    if subtitle_text:
        p2 = tf.add_paragraph()
        p2.alignment = PP_ALIGN.CENTER
        r2 = p2.add_run()
        r2.text = subtitle_text
        r2.font.size = Pt(max(font_size_pt * 0.55, 14))
        r2.font.color.rgb = TEXT_COLOR

    return box


def build_presentation(slide_entries, out_path, tmp_dir, layout=None):
    """slide_entries: list of dicts:
        {category, subtitle, date, font_size, images: [path, path], background_path}

    `background_path` is optional per-slide: when present (and the file is
    readable) it's used as that slide's design/background instead of the
    default one.

    `layout`: optional dict (see DEFAULT_LAYOUT) controlling header/box
    positions, border weight and image-fit mode. Anything left out falls
    back to the default. This is what the admin panel edits.
    """
    L = _norm_layout(layout)
    default_bg = _ensure_background()

    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W_IN)
    prs.slide_height = Inches(SLIDE_H_IN)
    blank_layout = prs.slide_layouts[6]

    def X(pct): return Inches(pct / 100.0 * SLIDE_W_IN)
    def Y(pct): return Inches(pct / 100.0 * SLIDE_H_IN)

    header = L["header"]
    box1 = L["box1"]
    box2 = L["box2"]
    single = {"x0": box1["x0"], "y0": box1["y0"], "x1": box2["x1"], "y1": box2["y1"]}
    date_l = L["date"]
    border_w = L["border_weight_pt"]
    image_fit = L["image_fit"]
    image_padding_pct = L["image_padding_pct"]

    for entry in slide_entries:
        slide = prs.slides.add_slide(blank_layout)

        # full-bleed pattern background -- per-slide design if one was
        # selected for it, otherwise the default template
        bg_path = entry.get("background_path")
        if not bg_path or not os.path.exists(bg_path):
            bg_path = default_bg
        slide.shapes.add_picture(bg_path, 0, 0, width=Inches(SLIDE_W_IN), height=Inches(SLIDE_H_IN))

        # header (vector shape: fill + bold border + text, always crisp/exact)
        h_left, h_top = X(header["x0"]), Y(header["y0"])
        h_w, h_h = X(header["x1"] - header["x0"]), Y(header["y1"] - header["y0"])
        _add_header_box(slide, h_left, h_top, h_w, h_h,
                         entry.get("category", ""), entry.get("subtitle", ""),
                         entry.get("font_size", 32))

        # image boxes
        images = entry.get("images", [])
        img_settings = entry.get("image_settings") or []

        def _resolve(i):
            """Per-image override (fit/zoom/pos) if the person set one for
            this photo, else fall back to the admin panel's global default."""
            s = img_settings[i] if i < len(img_settings) and img_settings[i] else {}
            fit = s.get("fit") or image_fit
            zoom = s.get("zoom", 1.0) or 1.0
            pos_x = s.get("pos_x", 50.0)
            pos_y = s.get("pos_y", 50.0)
            if pos_x is None:
                pos_x = 50.0
            if pos_y is None:
                pos_y = 50.0
            return fit, zoom, pos_x, pos_y

        if str(entry.get("layout", "2")) == "1":
            # one image, full-width box
            left, top = X(single["x0"]), Y(single["y0"])
            width, height = X(single["x1"] - single["x0"]), Y(single["y1"] - single["y0"])
            if images and images[0]:
                fit, zoom, pos_x, pos_y = _resolve(0)
                _add_image_box(slide, images[0], left, top, width, height, tmp_dir,
                                border_w, fit, zoom, pos_x, pos_y, image_padding_pct)
            else:
                _add_border_rect(slide, left, top, width, height, border_w)
        else:
            boxes = [box1, box2]
            for i, b in enumerate(boxes):
                left, top = X(b["x0"]), Y(b["y0"])
                width, height = X(b["x1"] - b["x0"]), Y(b["y1"] - b["y0"])
                if i < len(images) and images[i]:
                    fit, zoom, pos_x, pos_y = _resolve(i)
                    _add_image_box(slide, images[i], left, top, width, height, tmp_dir,
                                    border_w, fit, zoom, pos_x, pos_y, image_padding_pct)
                else:
                    _add_border_rect(slide, left, top, width, height, border_w)

        # date
        d_left, d_top = X(35), Y(date_l["y0"])
        d_w, d_h = X(30), Y(date_l["y1"] - date_l["y0"])
        date_box = slide.shapes.add_textbox(d_left, d_top, d_w, d_h)
        tf = date_box.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = entry.get("date", "")
        r.font.size = Pt(16)
        r.font.bold = True
        r.font.color.rgb = TEXT_COLOR

    prs.save(out_path)
    return out_path

import os
import uuid
import tempfile
import traceback
import shutil
import subprocess
from functools import wraps
from datetime import datetime
from flask import Flask, request, jsonify, send_file, render_template, session, redirect, url_for

import storage
from pptx_builder import (
    build_presentation, prepare_background, PREPARED_BG, BLANK_BG_SOURCE,
    DEFAULT_LAYOUT, _norm_layout,
)

APP_DIR = os.path.dirname(__file__)
UPLOAD_DIR = os.path.join(APP_DIR, "static", "uploads")
ASSETS_DIR = os.path.join(APP_DIR, "assets")
TEMPLATES_DIR = os.path.join(APP_DIR, "static", "templates")  # under static/ so the browser can load thumbnails directly
MAX_CATEGORIES = 30
MAX_HISTORY = 25  # how many past downloads we keep on disk
MAX_TEMPLATES = 10

# ---------- Admin login (protects /admin and the layout-settings API) ----------
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")

os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(ASSETS_DIR, exist_ok=True)
os.makedirs(TEMPLATES_DIR, exist_ok=True)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 300 * 1024 * 1024  # 300MB, plenty for bulk photo uploads
app.secret_key = os.environ.get("SECRET_KEY", "pptx-generator-admin-secret-change-me")


def admin_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get("is_admin"):
            if request.path.startswith("/api/"):
                return jsonify({"error": "Login required"}), 401
            return redirect(url_for("admin_login", next=request.path))
        return f(*args, **kwargs)
    return wrapper


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    error = None
    if request.method == "POST":
        u = (request.form.get("username") or "").strip()
        p = (request.form.get("password") or "").strip()
        if u == ADMIN_USERNAME and p == ADMIN_PASSWORD:
            session["is_admin"] = True
            return redirect(request.args.get("next") or url_for("admin"))
        error = "Username ya password ghalat hai"
    return render_template("admin_login.html", error=error)


@app.route("/admin/logout")
def admin_logout():
    session.pop("is_admin", None)
    return redirect(url_for("admin_login"))


def counts(state):
    return {"slides": len(state["slides"]), "images": sum(
        1 for s in state["slides"] for img in s.get("images", []) if img
    )}


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/admin")
@admin_required
def admin():
    return render_template("admin.html")


# ---------- Categories ----------

@app.route("/api/state")
def get_state():
    state = storage.load_state()
    return jsonify({
        "categories": state["categories"],
        "slides": state["slides"],
        "counts": counts(state),
        "history": state["history"],
        "templates": state["templates"],
        "active_template_id": state["active_template_id"],
        "layout_settings": state["layout_settings"],
        "footer": state["footer"],
    })


# ---------- Admin: slide/box layout settings ----------

@app.route("/api/layout", methods=["GET"])
@admin_required
def get_layout():
    state = storage.load_state()
    return jsonify({"layout_settings": state["layout_settings"]})


@app.route("/api/layout", methods=["POST"])
@admin_required
def save_layout():
    """Save new header/box positions, border weight and image-fit mode.
    Applies immediately to every future PPTX download -- no need to repeat
    it per slide. Values are validated/clamped by _norm_layout so bad input
    can never break a future export."""
    data = request.get_json(force=True) or {}
    state = storage.load_state()
    state["layout_settings"] = _norm_layout(data)
    storage.save_state(state)
    return jsonify({"layout_settings": state["layout_settings"]})


@app.route("/api/layout/reset", methods=["POST"])
@admin_required
def reset_layout():
    state = storage.load_state()
    state["layout_settings"] = _norm_layout(DEFAULT_LAYOUT)
    storage.save_state(state)
    return jsonify({"layout_settings": state["layout_settings"]})


@app.route("/api/categories", methods=["POST"])
def add_category():
    data = request.get_json(force=True)
    name = (data.get("name") or "").strip()
    subtitle = (data.get("subtitle") or "").strip()
    if not name:
        return jsonify({"error": "Title khali nahi ho sakta"}), 400
    state = storage.load_state()
    # a title can repeat with a different subtitle (e.g. "5. Transfer Station
    # Management" / "5.2 ..." and "5. Transfer Station Management" / "5.3 ...")
    # but the exact same title+subtitle pair can't be saved twice
    if any(c["name"].lower() == name.lower() and c["subtitle"].lower() == subtitle.lower()
           for c in state["categories"]):
        return jsonify({"error": "Ye title/subtitle pehle se saved hai"}), 400
    if len(state["categories"]) >= MAX_CATEGORIES:
        return jsonify({"error": f"Zyada se zyada {MAX_CATEGORIES} saved titles ki ijazat hai"}), 400
    state["categories"].append({"id": uuid.uuid4().hex, "name": name, "subtitle": subtitle})
    storage.save_state(state)
    return jsonify({"categories": state["categories"]})


@app.route("/api/categories/<cat_id>", methods=["PUT"])
def edit_category(cat_id):
    data = request.get_json(force=True)
    name = (data.get("name") or "").strip()
    subtitle = (data.get("subtitle") or "").strip()
    if not name:
        return jsonify({"error": "Title khali nahi ho sakta"}), 400
    state = storage.load_state()
    cat = next((c for c in state["categories"] if c["id"] == cat_id), None)
    if not cat:
        return jsonify({"error": "Ye title nahi mila"}), 404
    if any(c["id"] != cat_id and c["name"].lower() == name.lower()
           and c["subtitle"].lower() == subtitle.lower() for c in state["categories"]):
        return jsonify({"error": "Ye title/subtitle pehle se saved hai"}), 400
    cat["name"], cat["subtitle"] = name, subtitle
    storage.save_state(state)
    return jsonify({"categories": state["categories"]})


@app.route("/api/categories/<cat_id>", methods=["DELETE"])
def delete_category(cat_id):
    state = storage.load_state()
    state["categories"] = [c for c in state["categories"] if c["id"] != cat_id]
    storage.save_state(state)
    return jsonify({"categories": state["categories"]})


# ---------- Upload (bulk images -> auto-paired into slides) ----------

@app.route("/api/upload", methods=["POST"])
def upload():
    category = (request.form.get("category") or "").strip()
    subtitle = (request.form.get("subtitle") or "").strip()
    date = (request.form.get("date") or "").strip()
    try:
        font_size = int(request.form.get("font_size") or 32)
    except ValueError:
        font_size = 32

    try:
        per_slide = int(request.form.get("per_slide") or 2)
    except ValueError:
        per_slide = 2
    per_slide = 1 if per_slide == 1 else 2  # only 1 or 2 supported

    if not category:
        return jsonify({"error": "Pehle category select karein"}), 400

    files = request.files.getlist("files")
    if not files:
        return jsonify({"error": "Koi image select nahi hui"}), 400

    saved_paths = []
    for f in files:
        if not f or not f.filename:
            continue
        ext = os.path.splitext(f.filename)[1].lower() or ".jpg"
        fname = f"{uuid.uuid4().hex}{ext}"
        fpath = os.path.join(UPLOAD_DIR, fname)
        f.save(fpath)
        saved_paths.append(f"uploads/{fname}")

    state = storage.load_state()
    # pair images per_slide-per-slide, in the order they were selected
    for i in range(0, len(saved_paths), per_slide):
        pair = saved_paths[i:i + per_slide]
        while len(pair) < 2:
            pair.append(None)
        state["slides"].append({
            "id": uuid.uuid4().hex,
            "category": category,
            "subtitle": subtitle,
            "date": date,
            "font_size": font_size,
            "layout": str(per_slide),
            "images": pair,
            "image_settings": [storage._default_image_settings(), storage._default_image_settings()],
        })

    storage.save_state(state)
    return jsonify({"slides": state["slides"], "counts": counts(state)})


# ---------- Slide editing ----------

@app.route("/api/slides/<slide_id>", methods=["DELETE"])
def delete_slide(slide_id):
    state = storage.load_state()
    state["slides"] = [s for s in state["slides"] if s["id"] != slide_id]
    storage.save_state(state)
    return jsonify({"slides": state["slides"], "counts": counts(state)})


@app.route("/api/slides", methods=["DELETE"])
def delete_all_slides():
    """Wipe every slide so a fresh category/report can be started from scratch."""
    state = storage.load_state()
    state["slides"] = []
    storage.save_state(state)
    return jsonify({"slides": state["slides"], "counts": counts(state)})


@app.route("/api/slides/<slide_id>/replace", methods=["POST"])
def replace_image(slide_id):
    box = request.form.get("box")
    file = request.files.get("file")
    if box not in ("0", "1") or not file:
        return jsonify({"error": "Invalid request"}), 400

    state = storage.load_state()
    slide = next((s for s in state["slides"] if s["id"] == slide_id), None)
    if not slide:
        return jsonify({"error": "Slide nahi mili"}), 404

    ext = os.path.splitext(file.filename)[1].lower() or ".jpg"
    fname = f"{uuid.uuid4().hex}{ext}"
    fpath = os.path.join(UPLOAD_DIR, fname)
    file.save(fpath)

    slide["images"][int(box)] = f"uploads/{fname}"
    # a fresh photo starts with default fit/zoom/position -- any previous
    # adjustment belonged to the old photo, not this one
    settings = slide.get("image_settings") or []
    while len(settings) <= int(box):
        settings.append(storage._default_image_settings())
    settings[int(box)] = storage._default_image_settings()
    slide["image_settings"] = settings
    storage.save_state(state)
    return jsonify({"slides": state["slides"], "counts": counts(state)})


@app.route("/api/slides/<slide_id>/image_settings", methods=["POST"])
def update_image_settings(slide_id):
    """Per-image fit/zoom/position override, so the person can decide for
    each individual photo how it sits in its box -- e.g. switch that one
    photo to 'cover' and nudge the zoom/position themselves so nothing
    important gets cropped and there's no white space either."""
    data = request.get_json(force=True) or {}
    box = data.get("box")
    if box not in ("0", "1", 0, 1):
        return jsonify({"error": "Invalid box"}), 400
    box = int(box)

    state = storage.load_state()
    slide = next((s for s in state["slides"] if s["id"] == slide_id), None)
    if not slide:
        return jsonify({"error": "Slide nahi mili"}), 404

    settings = slide.get("image_settings") or []
    while len(settings) <= box:
        settings.append(storage._default_image_settings())

    entry = settings[box]
    fit = data.get("fit")
    if fit in ("contain", "cover"):
        entry["fit"] = fit
    elif fit is None:
        entry["fit"] = None  # "Auto" -- use the admin panel's global default
    if "zoom" in data:
        try:
            entry["zoom"] = max(1.0, min(float(data["zoom"]), 4.0))
        except (TypeError, ValueError):
            pass
    if "pos_x" in data:
        try:
            entry["pos_x"] = max(0.0, min(float(data["pos_x"]), 100.0))
        except (TypeError, ValueError):
            pass
    if "pos_y" in data:
        try:
            entry["pos_y"] = max(0.0, min(float(data["pos_y"]), 100.0))
        except (TypeError, ValueError):
            pass

    slide["image_settings"] = settings
    storage.save_state(state)
    return jsonify({"slides": state["slides"]})


@app.route("/api/slides/<slide_id>/meta", methods=["POST"])
def update_meta(slide_id):
    data = request.get_json(force=True)
    state = storage.load_state()
    slide = next((s for s in state["slides"] if s["id"] == slide_id), None)
    if not slide:
        return jsonify({"error": "Slide nahi mili"}), 404
    for key in ("category", "subtitle", "date", "font_size", "layout"):
        if key in data:
            slide[key] = data[key]
    storage.save_state(state)
    return jsonify({"slides": state["slides"]})


# ---------- Background template upload (optional — replaces default design) ----------

@app.route("/api/background", methods=["POST"])
def upload_background():
    file = request.files.get("file")
    if not file:
        return jsonify({"error": "Koi file nahi mili"}), 400
    file.save(BLANK_BG_SOURCE)
    if os.path.exists(PREPARED_BG):
        os.remove(PREPARED_BG)
    prepare_background()
    return jsonify({"ok": True})


# ---------- Design template library (multiple designs, choose per slide) ----------

@app.route("/api/templates", methods=["GET"])
def list_templates():
    state = storage.load_state()
    return jsonify({"templates": state["templates"]})


@app.route("/api/templates", methods=["POST"])
def upload_template():
    file = request.files.get("file")
    name = (request.form.get("name") or "").strip()
    if not file or not file.filename:
        return jsonify({"error": "Koi design file nahi mili"}), 400

    state = storage.load_state()
    if len(state["templates"]) >= MAX_TEMPLATES:
        return jsonify({"error": f"Zyada se zyada {MAX_TEMPLATES} designs allowed hain"}), 400

    tid = uuid.uuid4().hex
    ext = os.path.splitext(file.filename)[1].lower() or ".jpg"
    src_path = os.path.join(TEMPLATES_DIR, f"{tid}_src{ext}")
    prepared_path = os.path.join(TEMPLATES_DIR, f"{tid}.png")
    file.save(src_path)
    try:
        prepare_background(source_path=src_path, out_path=prepared_path)
    except Exception:
        try:
            os.remove(src_path)
        except OSError:
            pass
        return jsonify({"error": "Ye image design ke liye use nahi ho saki"}), 400

    entry = {
        "id": tid,
        "name": name or f"Design {len(state['templates']) + 1}",
        "file": f"{tid}.png",
        "src_file": os.path.basename(src_path),
    }
    state["templates"].append(entry)
    storage.save_state(state)
    return jsonify({"templates": state["templates"]})


@app.route("/api/templates/<tid>", methods=["DELETE"])
def delete_template(tid):
    state = storage.load_state()
    entry = next((t for t in state["templates"] if t["id"] == tid), None)
    if entry:
        for fname in (entry.get("file"), entry.get("src_file")):
            if fname:
                fpath = os.path.join(TEMPLATES_DIR, fname)
                try:
                    os.remove(fpath)
                except OSError:
                    pass
        state["templates"] = [t for t in state["templates"] if t["id"] != tid]
        # if the deleted design was the active one, fall back to the default
        if state["active_template_id"] == tid:
            state["active_template_id"] = None
        storage.save_state(state)
    return jsonify({"templates": state["templates"], "active_template_id": state["active_template_id"]})


@app.route("/api/templates/activate", methods=["POST"])
def activate_template():
    """Set the design that applies to ALL slides -- current and future.
    template_id: null/None selects the built-in default design."""
    data = request.get_json(force=True)
    template_id = data.get("template_id")

    state = storage.load_state()
    if template_id and not any(t["id"] == template_id for t in state["templates"]):
        return jsonify({"error": "Ye design nahi mila"}), 404

    state["active_template_id"] = template_id
    storage.save_state(state)
    return jsonify({"active_template_id": state["active_template_id"]})


# ---------- Footer (site-wide contact info, admin-editable) ----------

@app.route("/api/footer", methods=["GET"])
def get_footer():
    state = storage.load_state()
    return jsonify({"footer": state["footer"]})


@app.route("/api/footer", methods=["POST"])
@admin_required
def save_footer():
    state = storage.load_state()
    footer = state["footer"]

    for key in ("name", "email", "phone", "title", "address", "website"):
        if key in request.form:
            footer[key] = (request.form.get(key) or "").strip()

    file = request.files.get("image")
    if file and file.filename:
        # remove old footer image before saving the new one
        old = footer.get("image")
        if old:
            old_path = os.path.join(UPLOAD_DIR, os.path.basename(old))
            try:
                os.remove(old_path)
            except OSError:
                pass
        ext = os.path.splitext(file.filename)[1].lower() or ".jpg"
        fname = f"footer_{uuid.uuid4().hex}{ext}"
        fpath = os.path.join(UPLOAD_DIR, fname)
        file.save(fpath)
        footer["image"] = f"uploads/{fname}"

    if request.form.get("remove_image") == "1":
        old = footer.get("image")
        if old:
            old_path = os.path.join(UPLOAD_DIR, os.path.basename(old))
            try:
                os.remove(old_path)
            except OSError:
                pass
        footer["image"] = None

    state["footer"] = footer
    storage.save_state(state)
    return jsonify({"footer": state["footer"]})


# ---------- Download + History ----------

GENERATED_DIR = os.path.join(APP_DIR, "tmp", "generated")


def _prune_history(state):
    """Keep only the newest MAX_HISTORY entries; delete older files from disk."""
    history = state.get("history", [])
    if len(history) <= MAX_HISTORY:
        return
    keep, drop = history[:MAX_HISTORY], history[MAX_HISTORY:]
    for entry in drop:
        fpath = os.path.join(GENERATED_DIR, entry["filename"])
        try:
            os.remove(fpath)
        except OSError:
            pass
    state["history"] = keep


@app.route("/api/download")
def download():
    state = storage.load_state()
    if not state["slides"]:
        return jsonify({"error": "Koi slide nahi bani abhi tak"}), 400

    try:
        out_path, fname, hist_id = _build_pptx_file(state)
    except Exception:
        # never let a single bad image/design crash the whole download --
        # log the real error server-side and tell the user plainly instead
        traceback.print_exc()
        return jsonify({"error": "PPTX banate waqt masla aaya. Dobara koshish karein."}), 500

    state["history"].insert(0, {
        "id": hist_id,
        "filename": fname,
        "format": "pptx",
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "slide_count": len(state["slides"]),
    })
    _prune_history(state)
    storage.save_state(state)

    return send_file(out_path, as_attachment=True, download_name="presentation.pptx")


def _build_pptx_file(state):
    """Builds the .pptx from current state and returns (out_path, fname, hist_id).
    Shared by both the PPTX and PDF download routes so they never drift apart."""
    # single global design applies to every slide -- default (built-in) unless
    # the user picked something else from the design library
    bg_path = None
    active = state.get("active_template_id")
    if active:
        tpl = next((t for t in state["templates"] if t["id"] == active), None)
        if tpl:
            bg_path = os.path.join(TEMPLATES_DIR, tpl["file"])

    abs_slides = []
    for s in state["slides"]:
        imgs = []
        for p in s.get("images", []):
            imgs.append(os.path.join(APP_DIR, "static", p) if p else None)
        abs_slides.append({**s, "images": imgs, "background_path": bg_path})

    os.makedirs(GENERATED_DIR, exist_ok=True)
    hist_id = uuid.uuid4().hex
    fname = f"presentation_{hist_id}.pptx"
    out_path = os.path.join(GENERATED_DIR, fname)
    build_presentation(abs_slides, out_path, GENERATED_DIR, layout=state.get("layout_settings"))
    return out_path, fname, hist_id


def _find_soffice():
    return shutil.which("soffice") or shutil.which("libreoffice")


def _convert_to_pdf(pptx_path, out_dir):
    """Converts a .pptx to .pdf using headless LibreOffice (must be installed
    on the server -- see README for the deployment note)."""
    soffice = _find_soffice()
    if not soffice:
        raise RuntimeError(
            "PDF banane ke liye server par LibreOffice install hona zaroori hai "
            "(is machine par 'soffice' nahi mila)."
        )
    # LibreOffice needs its own writable profile dir, especially when several
    # conversions could happen close together -- keep each run isolated
    with tempfile.TemporaryDirectory() as profile_dir:
        cmd = [
            soffice, "--headless", "--norestore",
            f"-env:UserInstallation=file://{profile_dir}",
            "--convert-to", "pdf", "--outdir", out_dir, pptx_path,
        ]
        result = subprocess.run(cmd, capture_output=True, timeout=120)
        if result.returncode != 0:
            raise RuntimeError(
                "LibreOffice conversion fail hui: " + result.stderr.decode(errors="ignore")[-400:]
            )
    pdf_path = os.path.join(out_dir, os.path.splitext(os.path.basename(pptx_path))[0] + ".pdf")
    if not os.path.exists(pdf_path):
        raise RuntimeError("PDF file generate nahi hui.")
    return pdf_path


@app.route("/api/download/pdf")
def download_pdf():
    state = storage.load_state()
    if not state["slides"]:
        return jsonify({"error": "Koi slide nahi bani abhi tak"}), 400

    try:
        pptx_path, fname, hist_id = _build_pptx_file(state)
        pdf_path = _convert_to_pdf(pptx_path, GENERATED_DIR)
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"PDF banate waqt masla aaya: {e}"}), 500

    pdf_fname = os.path.basename(pdf_path)
    state["history"].insert(0, {
        "id": hist_id,
        "filename": pdf_fname,
        "format": "pdf",
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "slide_count": len(state["slides"]),
    })
    _prune_history(state)
    storage.save_state(state)

    return send_file(pdf_path, as_attachment=True, download_name="presentation.pdf")


@app.route("/api/history")
def get_history():
    state = storage.load_state()
    return jsonify({"history": state["history"]})


@app.route("/api/history/<hist_id>/download")
def download_history(hist_id):
    state = storage.load_state()
    entry = next((h for h in state["history"] if h["id"] == hist_id), None)
    if not entry:
        return jsonify({"error": "Ye file ab available nahi hai"}), 404
    fpath = os.path.join(GENERATED_DIR, entry["filename"])
    if not os.path.exists(fpath):
        return jsonify({"error": "Ye file ab available nahi hai"}), 404
    fmt = entry.get("format", "pptx")
    name = f"presentation.{fmt}"
    return send_file(fpath, as_attachment=True, download_name=name)


@app.route("/api/history/<hist_id>", methods=["DELETE"])
def delete_history(hist_id):
    state = storage.load_state()
    entry = next((h for h in state["history"] if h["id"] == hist_id), None)
    if entry:
        fpath = os.path.join(GENERATED_DIR, entry["filename"])
        try:
            os.remove(fpath)
        except OSError:
            pass
    state["history"] = [h for h in state["history"] if h["id"] != hist_id]
    storage.save_state(state)
    return jsonify({"history": state["history"]})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)

"""Very simple JSON-file storage. No database needed — good for a single-user
daily-report tool, and easy to understand when you're learning."""
import copy
import json
import os
import threading
import uuid

from pptx_builder import DEFAULT_LAYOUT

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
STATE_FILE = os.path.join(DATA_DIR, "state.json")

_lock = threading.Lock()

DEFAULT_STATE = {
    "categories": [],  # each: {id, name, subtitle}
    "slides": [],       # each: {id, category, subtitle, date, font_size, layout, images:[path,path]}
    "history": [],       # each: {id, filename, created_at, slide_count}
    "templates": [],     # each: {id, name, file, src_file} -- uploaded design library
    "active_template_id": None,  # which design (from templates) is currently applied to ALL slides; None = the built-in default design
    "layout_settings": copy.deepcopy(DEFAULT_LAYOUT),  # admin-panel-editable header/box positions, border, image fit
    "footer": {"name": "", "title": "", "email": "", "phone": "", "address": "", "website": "", "image": None},  # site-wide footer contact info, admin-editable
}


def _ensure_file():
    os.makedirs(DATA_DIR, exist_ok=True)
    if not os.path.exists(STATE_FILE):
        with open(STATE_FILE, "w") as f:
            json.dump(DEFAULT_STATE, f, indent=2)


def _default_image_settings():
    return {"fit": None, "zoom": 1.0, "pos_x": 50.0, "pos_y": 50.0}


def _migrate(state):
    """Keep old data files working after format upgrades."""
    changed = False

    # categories: plain strings -> {id, name, subtitle}; also add ids to older
    # entries and drop exact (name+subtitle) duplicates left over from before
    fixed_categories = []
    seen = set()
    for c in state.get("categories", []):
        if isinstance(c, str):
            c = {"name": c, "subtitle": ""}
            changed = True
        name = (c.get("name", "") or "").strip()
        subtitle = (c.get("subtitle", "") or "").strip()
        if not name:
            changed = True
            continue
        key = (name.lower(), subtitle.lower())
        if key in seen:
            changed = True  # drop duplicate
            continue
        seen.add(key)
        cid = c.get("id") or uuid.uuid4().hex
        if not c.get("id"):
            changed = True
        fixed_categories.append({"id": cid, "name": name, "subtitle": subtitle})
    state["categories"] = fixed_categories

    # slides: ensure layout field exists (older per-slide background_id field,
    # if present from a previous version, is simply ignored now -- design is
    # a single global choice that applies to every slide)
    for s in state.get("slides", []):
        if "layout" not in s:
            s["layout"] = "2"
            changed = True
        # image_settings: per-image fit/zoom/position override (fit: None
        # means "use the admin panel's global default"). Keep it the same
        # length as images so index i always lines up with images[i].
        n = len(s.get("images", []))
        cur = s.get("image_settings")
        if not isinstance(cur, list):
            cur = []
            changed = True
        if len(cur) < n:
            cur = cur + [_default_image_settings() for _ in range(n - len(cur))]
            changed = True
        for entry in cur:
            if not isinstance(entry, dict):
                changed = True
        s["image_settings"] = cur[:n] if len(cur) != n else cur

    if "history" not in state:
        state["history"] = []
        changed = True
    else:
        for h in state["history"]:
            if "format" not in h:
                # older entries were always .pptx, before PDF export existed
                h["format"] = "pdf" if h.get("filename", "").endswith(".pdf") else "pptx"
                changed = True

    if "templates" not in state:
        state["templates"] = []
        changed = True

    if "layout_settings" not in state or not isinstance(state.get("layout_settings"), dict):
        state["layout_settings"] = copy.deepcopy(DEFAULT_LAYOUT)
        changed = True
    else:
        # fill in any keys missing from an older save (format upgrades)
        merged = copy.deepcopy(DEFAULT_LAYOUT)
        for k, v in state["layout_settings"].items():
            if k in merged and isinstance(merged[k], dict) and isinstance(v, dict):
                merged[k].update(v)
            else:
                merged[k] = v
        if merged != state["layout_settings"]:
            changed = True
        state["layout_settings"] = merged

    if "footer" not in state or not isinstance(state.get("footer"), dict):
        state["footer"] = {"name": "", "title": "", "email": "", "phone": "", "address": "", "website": "", "image": None}
        changed = True
    else:
        for k, v in {"name": "", "title": "", "email": "", "phone": "", "address": "", "website": "", "image": None}.items():
            if k not in state["footer"]:
                state["footer"][k] = v
                changed = True

    if "active_template_id" not in state:
        # migrate: if an old per-slide background_id was set anywhere, carry
        # the first one forward as the new global choice
        legacy = next((s.get("background_id") for s in state.get("slides", []) if s.get("background_id")), None)
        state["active_template_id"] = legacy
        changed = True

    # the active design must actually exist -- if it was deleted, fall back
    # to the default built-in design instead of pointing at nothing
    if state["active_template_id"] and not any(t["id"] == state["active_template_id"] for t in state["templates"]):
        state["active_template_id"] = None
        changed = True

    return state, changed


def load_state():
    _ensure_file()
    with _lock:
        with open(STATE_FILE, "r") as f:
            state = json.load(f)
    state, changed = _migrate(state)
    if changed:
        save_state(state)
    return state


def save_state(state):
    _ensure_file()
    with _lock:
        with open(STATE_FILE, "w") as f:
            json.dump(state, f, indent=2)

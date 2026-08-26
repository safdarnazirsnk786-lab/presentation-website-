const el = (id) => document.getElementById(id);

let currentState = { categories: [], slides: [], counts: { slides: 0, images: 0 }, history: [], templates: [], active_template_id: null, layout_settings: null };

async function api(path, options = {}) {
  const res = await fetch(path, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    alert(data.error || "Kuch ghalat ho gaya");
    throw new Error(data.error || "request failed");
  }
  return data;
}

function todayStr() {
  const d = new Date();
  return d.toISOString().slice(0, 10);
}

// ---------- Tabs ----------

document.querySelectorAll(".tab-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    document.querySelectorAll(".tab-panel").forEach(p => p.style.display = "none");
    el(btn.dataset.tab).style.display = "";
    if (btn.dataset.tab === "historyTab") renderHistory();
  });
});

// ---------- Render: Categories ----------

function escapeHtml(s) {
  const d = document.createElement("div");
  d.textContent = s ?? "";
  return d.innerHTML;
}

function selectSavedTitle(cat) {
  const select = el("uploadCategory");
  select.value = cat.name;
  el("uploadSubtitle").value = cat.subtitle || "";
  el("uploadPanel").scrollIntoView({ behavior: "smooth", block: "nearest" });
  el("uploadPanel").classList.remove("flash");
  void el("uploadPanel").offsetWidth; // restart animation
  el("uploadPanel").classList.add("flash");
}

function renderCategories(filter = "") {
  const list = el("categoryList");
  list.innerHTML = "";
  const q = filter.trim().toLowerCase();
  const filtered = currentState.categories.filter(c =>
    c.name.toLowerCase().includes(q) || (c.subtitle || "").toLowerCase().includes(q)
  );

  if (filtered.length === 0) {
    list.innerHTML = `<li class="empty-row">Koi saved title nahi mila</li>`;
  }

  filtered.forEach((cat, idx) => {
    const li = document.createElement("li");
    li.className = "title-row";
    li.innerHTML = `
      <span class="row-num">${idx + 1}.</span>
      <span class="cat-name" data-select="${cat.id}">
        <strong>${escapeHtml(cat.name)}</strong>
        ${cat.subtitle ? `<small>${escapeHtml(cat.subtitle)}</small>` : ""}
      </span>
      <span class="row-actions">
        <button class="icon-btn" data-edit="${cat.id}" title="Edit">✏️</button>
        <button class="icon-btn danger" data-del="${cat.id}" title="Delete">🗑</button>
      </span>`;
    list.appendChild(li);
  });

  list.querySelectorAll("[data-select]").forEach(elm => {
    elm.addEventListener("click", () => {
      const cat = currentState.categories.find(c => c.id === elm.dataset.select);
      if (cat) selectSavedTitle(cat);
    });
  });

  list.querySelectorAll("[data-del]").forEach(btn => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const cat = currentState.categories.find(c => c.id === btn.dataset.del);
      if (!cat || !confirm(`"${cat.name}" delete karein?`)) return;
      const data = await api(`/api/categories/${btn.dataset.del}`, { method: "DELETE" });
      currentState.categories = data.categories;
      renderCategories(el("categorySearch").value);
      renderUploadCategoryOptions();
    });
  });

  list.querySelectorAll("[data-edit]").forEach(btn => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const cat = currentState.categories.find(c => c.id === btn.dataset.edit);
      if (!cat) return;
      startEditRow(cat);
    });
  });

  el("categoryLimitHint").textContent = `${currentState.categories.length} saved titles`;
}

function startEditRow(cat) {
  const list = el("categoryList");
  const rows = list.querySelectorAll(".title-row");
  rows.forEach(row => {
    const sel = row.querySelector("[data-select]");
    if (sel && sel.dataset.select === cat.id) {
      row.innerHTML = `
        <span class="edit-row">
          <input type="text" class="edit-title" value="${escapeHtml(cat.name)}" placeholder="Title">
          <input type="text" class="edit-subtitle" value="${escapeHtml(cat.subtitle || "")}" placeholder="Subtitle">
          <button class="icon-btn" data-save="${cat.id}" title="Save">✅</button>
          <button class="icon-btn danger" data-cancel title="Cancel">✖️</button>
        </span>`;
      row.querySelector("[data-save]").addEventListener("click", async () => {
        const name = row.querySelector(".edit-title").value.trim();
        const subtitle = row.querySelector(".edit-subtitle").value.trim();
        if (!name) { alert("Title khali nahi ho sakta"); return; }
        const data = await api(`/api/categories/${cat.id}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name, subtitle }),
        });
        currentState.categories = data.categories;
        renderCategories(el("categorySearch").value);
        renderUploadCategoryOptions();
      });
      row.querySelector("[data-cancel]").addEventListener("click", () => {
        renderCategories(el("categorySearch").value);
      });
    }
  });
}

function renderUploadCategoryOptions() {
  const select = el("uploadCategory");
  const prev = select.value;
  select.innerHTML = "";
  const seen = new Set();
  currentState.categories.forEach(cat => {
    if (seen.has(cat.name.toLowerCase())) return;
    seen.add(cat.name.toLowerCase());
    const opt = document.createElement("option");
    opt.value = cat.name;
    opt.textContent = cat.name;
    select.appendChild(opt);
  });
  if (currentState.categories.some(c => c.name === prev)) select.value = prev;
}

function applyCategorySubtitleDefault(force = false) {
  const select = el("uploadCategory");
  const match = currentState.categories.find(c => c.name === select.value && c.subtitle);
  const subtitleBox = el("uploadSubtitle");
  if (match && (force || !subtitleBox.value.trim())) {
    subtitleBox.value = match.subtitle;
  }
}

function renderCounts() {
  el("slideCount").textContent = `${currentState.counts.slides} Slides`;
  el("imageCount").textContent = `${currentState.counts.images} Images`;
}

function effectiveImgSettings(slide, boxIndex) {
  const s = (slide.image_settings && slide.image_settings[boxIndex]) || {};
  const globalFit = (currentState.layout_settings && currentState.layout_settings.image_fit) || "stretch";
  return {
    fit: s.fit || globalFit,
    rawFit: s.fit || "",
    zoom: s.zoom || 1.0,
    pos_x: s.pos_x != null ? s.pos_x : 50,
    pos_y: s.pos_y != null ? s.pos_y : 50,
  };
}

function applyImgPreviewStyle(imgEl, eff) {
  const box = imgEl.closest(".img-box");
  const bg = box && box.querySelector(".img-blur-bg");
  if (eff.fit === "stretch") {
    if (bg) bg.style.display = "none";
    imgEl.style.objectFit = "fill"; // exactly matches server-side non-uniform scale
    imgEl.style.objectPosition = "center";
    imgEl.style.transform = "none";
    imgEl.style.filter = "none";
    imgEl.style.background = "";
  } else if (eff.fit === "cover") {
    if (bg) bg.style.display = "none";
    imgEl.style.objectFit = "cover";
    imgEl.style.objectPosition = `${eff.pos_x}% ${eff.pos_y}%`;
    imgEl.style.transform = eff.zoom > 1 ? `scale(${eff.zoom})` : "none";
    imgEl.style.filter = "none";
    imgEl.style.background = "";
  } else if (eff.fit === "blur_fill") {
    // approximate preview only -- the real blurred backdrop is baked in
    // server-side at download time (see pptx_builder.py, mode="blur_fill").
    // Here: sharp photo on top (never cropped, object-fit: contain), and a
    // separate blurred layer behind it (added/found by imgBoxHTML) fills
    // any leftover space in the box instead of empty background.
    imgEl.style.objectFit = "contain";
    imgEl.style.objectPosition = "center";
    imgEl.style.transform = "none";
    imgEl.style.background = "transparent";
    if (box) {
      let bgEl = bg;
      if (!bgEl) {
        bgEl = document.createElement("div");
        bgEl.className = "img-blur-bg";
        box.insertBefore(bgEl, box.firstChild);
      }
      bgEl.style.backgroundImage = `url("${imgEl.getAttribute("src")}")`;
      bgEl.style.display = "block";
    }
  } else {
    if (bg) bg.style.display = "none";
    imgEl.style.objectFit = "contain";
    imgEl.style.objectPosition = "center";
    imgEl.style.transform = "none";
    imgEl.style.filter = "none";
    imgEl.style.background = "#ffffff";
  }
}

function imgBoxHTML(slide, boxIndex, path, wide) {
  const src = path ? `/static/${path}` : "";
  return `
    <div class="img-box ${wide ? "wide" : ""}" data-slide="${slide.id}" data-box="${boxIndex}">
      ${path ? `<img src="${src}">` : ""}
      ${path ? `<button type="button" class="adjust-btn" data-adjust-open="${slide.id}:${boxIndex}" title="Zoom/position adjust karein">⚙</button>` : ""}
      <span class="replace-label">${path ? "Replace" : "Add image"}</span>
      <input type="file" accept="image/*">
    </div>`;
}

function adjustPanelHTML(slide, boxIndex, path) {
  if (!path) return "";
  const eff = effectiveImgSettings(slide, boxIndex);
  const key = `${slide.id}:${boxIndex}`;
  return `
    <div class="adjust-panel" id="panel-${key}" style="display:none" data-slide="${slide.id}" data-box="${boxIndex}">
      <div class="adj-row">
        <label>Fit</label>
        <select class="adj-fit">
          <option value="" ${eff.rawFit === "" ? "selected" : ""}>Auto (Admin default: ${(currentState.layout_settings && currentState.layout_settings.image_fit) || "stretch"})</option>
          <option value="stretch" ${eff.rawFit === "stretch" ? "selected" : ""}>Stretch to Fill — box 100% bhare, kuch cut nahi (thora squeeze ho sakta hai)</option>
          <option value="cover" ${eff.rawFit === "cover" ? "selected" : ""}>Cover — box poora bhare, professional look (white/blur nahi, zoom/position khud set karein)</option>
          <option value="blur_fill" ${eff.rawFit === "blur_fill" ? "selected" : ""}>Blur Fill — poori image nazar aaye AUR box bhi poora bhare (gap ek halke blur se bharta hai)</option>
          <option value="contain" ${eff.rawFit === "contain" ? "selected" : ""}>Contain — poori image, kabhi cut nahi</option>
        </select>
      </div>
      <div class="adj-row">
        <label>Zoom</label>
        <input type="range" class="adj-zoom" min="100" max="400" step="5" value="${Math.round(eff.zoom * 100)}">
        <span class="adj-val adj-zoom-val">${Math.round(eff.zoom * 100)}%</span>
      </div>
      <div class="adj-row">
        <label>Position X</label>
        <input type="range" class="adj-posx" min="0" max="100" step="1" value="${eff.pos_x}">
        <span class="adj-val adj-posx-val">${Math.round(eff.pos_x)}</span>
      </div>
      <div class="adj-row">
        <label>Position Y</label>
        <input type="range" class="adj-posy" min="0" max="100" step="1" value="${eff.pos_y}">
        <span class="adj-val adj-posy-val">${Math.round(eff.pos_y)}</span>
      </div>
      <div class="adj-btns">
        <button type="button" class="adj-save primary">💾 Save</button>
        <button type="button" class="adj-reset">↺ Reset</button>
        <button type="button" class="adj-close">Close</button>
      </div>
    </div>`;
}

function renderSlides() {
  const grid = el("slidesGrid");
  if (!grid) return;
  grid.innerHTML = "";
  if (currentState.slides.length === 0) {
    grid.innerHTML = `<div class="empty-state">Abhi koi slide nahi bani — category select karke images upload karein.</div>`;
    return;
  }
  currentState.slides.forEach((slide, i) => {
    const card = document.createElement("div");
    card.className = "slide-card";
    card.style.animationDelay = `${Math.min(i, 12) * 0.04}s`;
    const isSingle = String(slide.layout) === "1";
    const imagesHTML = isSingle
      ? imgBoxHTML(slide, 0, slide.images[0], true)
      : `${imgBoxHTML(slide, 0, slide.images[0])}${imgBoxHTML(slide, 1, slide.images[1])}`;
    const panelsHTML = isSingle
      ? adjustPanelHTML(slide, 0, slide.images[0])
      : `${adjustPanelHTML(slide, 0, slide.images[0])}${adjustPanelHTML(slide, 1, slide.images[1])}`;

    card.innerHTML = `
      <div class="header">
        <div class="title">${slide.category || ""}</div>
        <div class="subtitle">${slide.subtitle || ""}</div>
      </div>
      <div class="images">
        ${imagesHTML}
      </div>
      ${panelsHTML}
      <div class="footer">
        <span>${slide.date || ""}</span>
        <button data-delete="${slide.id}">Delete slide</button>
      </div>
    `;
    grid.appendChild(card);
  });

  grid.querySelectorAll(".img-box img").forEach(imgEl => {
    const box = imgEl.closest(".img-box");
    const slide = currentState.slides.find(s => s.id === box.dataset.slide);
    if (!slide) return;
    applyImgPreviewStyle(imgEl, effectiveImgSettings(slide, Number(box.dataset.box)));
  });

  grid.querySelectorAll(".img-box").forEach(box => {
    box.addEventListener("click", (e) => {
      if (e.target.closest(".adjust-btn")) return;
      box.querySelector("input[type=file]").click();
    });
    box.querySelector("input[type=file]").addEventListener("change", async (e) => {
      const file = e.target.files[0];
      if (!file) return;
      const fd = new FormData();
      fd.append("box", box.dataset.box);
      fd.append("file", file);
      const data = await api(`/api/slides/${box.dataset.slide}/replace`, { method: "POST", body: fd });
      currentState.slides = data.slides;
      currentState.counts = data.counts;
      renderSlides();
      renderCounts();
    });
  });

  grid.querySelectorAll("[data-adjust-open]").forEach(btn => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const key = btn.dataset.adjustOpen;
      const panel = el(`panel-${key}`);
      const isOpen = panel.style.display !== "none";
      document.querySelectorAll(".adjust-panel").forEach(p => p.style.display = "none");
      panel.style.display = isOpen ? "none" : "";
    });
  });

  grid.querySelectorAll(".adjust-panel").forEach(panel => {
    const slideId = panel.dataset.slide;
    const boxIndex = Number(panel.dataset.box);
    const fitSel = panel.querySelector(".adj-fit");
    const zoomEl = panel.querySelector(".adj-zoom");
    const zoomVal = panel.querySelector(".adj-zoom-val");
    const posxEl = panel.querySelector(".adj-posx");
    const posxVal = panel.querySelector(".adj-posx-val");
    const posyEl = panel.querySelector(".adj-posy");
    const posyVal = panel.querySelector(".adj-posy-val");

    const imgEl = grid.querySelector(`.img-box[data-slide="${slideId}"][data-box="${boxIndex}"] img`);

    function liveUpdate() {
      const fit = fitSel.value || ((currentState.layout_settings && currentState.layout_settings.image_fit) || "contain");
      zoomEl.disabled = fit !== "cover";
      posxEl.disabled = fit !== "cover";
      posyEl.disabled = fit !== "cover";
      zoomVal.textContent = `${zoomEl.value}%`;
      posxVal.textContent = posxEl.value;
      posyVal.textContent = posyEl.value;
      if (imgEl) {
        applyImgPreviewStyle(imgEl, {
          fit, zoom: Number(zoomEl.value) / 100, pos_x: Number(posxEl.value), pos_y: Number(posyEl.value),
        });
      }
    }
    [fitSel, zoomEl, posxEl, posyEl].forEach(elm => elm.addEventListener("input", liveUpdate));
    fitSel.addEventListener("change", liveUpdate);
    liveUpdate();

    panel.querySelector(".adj-close").addEventListener("click", () => { panel.style.display = "none"; });

    panel.querySelector(".adj-save").addEventListener("click", async () => {
      const payload = {
        box: boxIndex,
        fit: fitSel.value || null,
        zoom: Number(zoomEl.value) / 100,
        pos_x: Number(posxEl.value),
        pos_y: Number(posyEl.value),
      };
      const data = await api(`/api/slides/${slideId}/image_settings`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
      });
      currentState.slides = data.slides;
      renderSlides();
    });

    panel.querySelector(".adj-reset").addEventListener("click", async () => {
      const payload = { box: boxIndex, fit: null, zoom: 1.0, pos_x: 50, pos_y: 50 };
      const data = await api(`/api/slides/${slideId}/image_settings`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
      });
      currentState.slides = data.slides;
      renderSlides();
    });
  });

  grid.querySelectorAll("[data-delete]").forEach(btn => {
    btn.addEventListener("click", async () => {
      if (!confirm("Ye slide delete karni hai?")) return;
      const data = await api(`/api/slides/${btn.dataset.delete}`, { method: "DELETE" });
      currentState.slides = data.slides;
      currentState.counts = data.counts;
      renderSlides();
      renderCounts();
    });
  });
}

// ---------- Render: Design Templates (FIXED) ----------

function renderTemplates() {
  const grid = el("templatesGrid");
  if (!grid) return;
  grid.innerHTML = "";

  const isDefaultActive = !currentState.active_template_id;
  const defaultCard = document.createElement("div");
  defaultCard.className = "template-card" + (isDefaultActive ? " active" : "");
  defaultCard.innerHTML = `
    <div class="template-thumb template-thumb-default">Default</div>
    <div class="template-name">Default Design</div>
    <div class="template-actions">
      ${isDefaultActive
        ? `<span class="active-label">✓ Active hai</span>`
        : `<button class="secondary-btn" data-use-template="">Ye Design Use Karein</button>`}
    </div>`;
  grid.appendChild(defaultCard);

  currentState.templates.forEach(t => {
    const isActive = currentState.active_template_id === t.id;
    const card = document.createElement("div");
    card.className = "template-card" + (isActive ? " active" : "");
    card.innerHTML = `
      <div class="template-thumb" style="background-image:url('/static/templates/${t.file}')"></div>
      <div class="template-name">${escapeHtml(t.name)}</div>
      <div class="template-actions">
        ${isActive
          ? `<span class="active-label">✓ Active hai</span>`
          : `<button class="secondary-btn" data-use-template="${t.id}">Ye Design Use Karein</button>`}
        <button class="danger-btn" data-delete-template="${t.id}" title="Delete design">🗑</button>
      </div>`;
    grid.appendChild(card);
  });

  if (currentState.templates.length >= 10) {
    el("addTemplateBtn").disabled = true;
    el("addTemplateBtn").title = "Zyada se zyada 10 designs allowed hain";
  } else {
    el("addTemplateBtn").disabled = false;
    el("addTemplateBtn").title = "";
  }

  // Handle template selection on card / button click
  grid.querySelectorAll(".template-card").forEach((card, index) => {
    card.addEventListener("click", async (e) => {
      if (e.target.closest("[data-delete-template]")) return;

      let templateId = null;
      if (index > 0 && currentState.templates[index - 1]) {
        templateId = currentState.templates[index - 1].id;
      }

      try {
        const data = await api("/api/templates/activate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ template_id: templateId }),
        });
        currentState.active_template_id = data.active_template_id;
        renderTemplates();
        renderSlides();
      } catch (err) {
        console.error("Design selection failed:", err);
      }
    });
  });

  // Handle template deletion
  grid.querySelectorAll("[data-delete-template]").forEach(btn => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const t = currentState.templates.find(t => t.id === btn.dataset.deleteTemplate);
      if (!t || !confirm(`"${t.name}" design delete karein?`)) return;
      const data = await api(`/api/templates/${btn.dataset.deleteTemplate}`, { method: "DELETE" });
      currentState.templates = data.templates;
      currentState.active_template_id = data.active_template_id;
      renderTemplates();
      renderSlides();
    });
  });
}

// ---------- Render: History ----------

function renderHistory() {
  const box = el("historyList");
  if (!box) return;
  box.innerHTML = "";
  if (!currentState.history || currentState.history.length === 0) {
    box.innerHTML = `<div class="empty-state">Abhi tak koi presentation download nahi hui.</div>`;
    return;
  }
  currentState.history.forEach(h => {
    const row = document.createElement("div");
    row.className = "history-row";
    const fmt = h.format || "pptx";
    const icon = fmt === "pdf" ? "📕" : "📄";
    row.innerHTML = `
      <div class="history-info">
        <span class="history-name">${icon} presentation.${fmt}</span>
        <span class="history-meta">${h.created_at} • ${h.slide_count} slides</span>
      </div>
      <div class="history-actions">
        <button class="secondary-btn" data-redownload="${h.id}" data-fmt="${fmt}">⬇ Download</button>
        <button class="danger-btn" data-hdelete="${h.id}">✕</button>
      </div>
    `;
    box.appendChild(row);
  });

  box.querySelectorAll("[data-redownload]").forEach(btn => {
    btn.addEventListener("click", () => {
      downloadBlobFrom(`/api/history/${btn.dataset.redownload}/download`, `presentation.${btn.dataset.fmt}`);
    });
  });
  box.querySelectorAll("[data-hdelete]").forEach(btn => {
    btn.addEventListener("click", async () => {
      const data = await api(`/api/history/${btn.dataset.hdelete}`, { method: "DELETE" });
      currentState.history = data.history;
      renderHistory();
    });
  });
}

// ---------- Init / events ----------

function renderFooter() {
  const footer = currentState.footer;
  if (!footer) return;
  const bar = el("siteFooter");
  if (!bar) return;
  const hasContent = footer.name || footer.title || footer.email || footer.phone ||
                      footer.address || footer.website || footer.image;
  if (!hasContent) { bar.style.display = "none"; return; }
  bar.style.display = "flex";

  const img = el("footerImg");
  const placeholder = el("footerImgPlaceholder");
  if (footer.image) {
    img.src = "/static/" + footer.image;
    img.style.display = "block";
    placeholder.style.display = "none";
  } else {
    img.style.display = "none";
    placeholder.style.display = "flex";
  }

  el("footerName").textContent = footer.name || "";
  el("footerTitle").textContent = footer.title || "";
  el("footerAddress").textContent = footer.address || "";
  el("footerAddress").style.display = footer.address ? "block" : "none";

  const emailEl = el("footerEmail");
  if (footer.email) {
    emailEl.textContent = footer.email;
    emailEl.href = "mailto:" + footer.email;
    emailEl.style.display = "inline";
  } else {
    emailEl.style.display = "none";
  }

  const phoneEl = el("footerPhone");
  if (footer.phone) {
    phoneEl.textContent = footer.phone;
    phoneEl.href = "tel:" + footer.phone.replace(/[^+\d]/g, "");
    phoneEl.style.display = "inline";
  } else {
    phoneEl.style.display = "none";
  }

  const websiteEl = el("footerWebsite");
  if (footer.website) {
    websiteEl.textContent = footer.website;
    const href = /^https?:\/\//i.test(footer.website) ? footer.website : "https://" + footer.website;
    websiteEl.href = href;
    websiteEl.style.display = "inline";
  } else {
    websiteEl.style.display = "none";
  }
}

async function loadState() {
  currentState = await api("/api/state");
  renderCategories(el("categorySearch") ? el("categorySearch").value : "");
  renderUploadCategoryOptions();
  renderCounts();
  renderTemplates();
  renderSlides();
  renderFooter();
}

if (el("categorySearch")) {
  el("categorySearch").addEventListener("input", (e) => renderCategories(e.target.value));
}

if (el("addCategoryBtn")) {
  el("addCategoryBtn").addEventListener("click", async () => {
    const titleInput = el("newCategoryTitle");
    const subtitleInput = el("newCategorySubtitle");
    const name = titleInput.value.trim();
    const subtitle = subtitleInput.value.trim();
    if (!name) { alert("Pehle title likhein"); return; }
    const data = await api("/api/categories", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, subtitle }),
    });
    currentState.categories = data.categories;
    titleInput.value = "";
    subtitleInput.value = "";
    renderCategories(el("categorySearch").value);
    renderUploadCategoryOptions();
  });
}

if (el("uploadCategory")) {
  el("uploadCategory").addEventListener("change", applyCategorySubtitleDefault);
}

if (el("fontSize")) {
  el("fontSize").addEventListener("input", (e) => {
    el("fontSizeVal").textContent = e.target.value;
  });
}

function stepFontSize(delta) {
  const slider = el("fontSize");
  if (!slider) return;
  const min = Number(slider.min), max = Number(slider.max);
  const next = Math.min(max, Math.max(min, Number(slider.value) + delta));
  slider.value = next;
  el("fontSizeVal").textContent = next;
}
if (el("fontSizeMinus")) el("fontSizeMinus").addEventListener("click", () => stepFontSize(-1));
if (el("fontSizePlus")) el("fontSizePlus").addEventListener("click", () => stepFontSize(1));

if (el("uploadBtn")) {
  el("uploadBtn").addEventListener("click", async () => {
    const category = el("uploadCategory").value;
    const files = el("uploadFiles").files;
    if (!category) { alert("Pehle category add/select karein"); return; }
    if (!files.length) { alert("Images select karein"); return; }

    const fd = new FormData();
    fd.append("category", category);
    fd.append("subtitle", el("uploadSubtitle").value);
    fd.append("date", el("uploadDate").value || todayStr());
    fd.append("font_size", el("fontSize").value);
    fd.append("per_slide", el("perSlide").value);
    for (const f of files) fd.append("files", f);

    el("uploadBtn").disabled = true;
    el("uploadBtn").textContent = "Uploading...";
    try {
      const data = await api("/api/upload", { method: "POST", body: fd });
      currentState.slides = data.slides;
      currentState.counts = data.counts;
      renderSlides();
      renderCounts();
      el("uploadFiles").value = "";
    } finally {
      el("uploadBtn").disabled = false;
      el("uploadBtn").textContent = "Upload & Generate Slides";
    }
  });
}

if (el("removeAllBtn")) {
  el("removeAllBtn").addEventListener("click", async () => {
    if (!currentState.slides.length) return;
    if (!confirm(`Sabhi ${currentState.slides.length} slides remove karein? Ye wapas nahi ho sakta.`)) return;
    const data = await api("/api/slides", { method: "DELETE" });
    currentState.slides = data.slides;
    currentState.counts = data.counts;
    renderSlides();
    renderCounts();
  });
}

async function downloadBlobFrom(url, filename) {
  const res = await fetch(url);
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    alert(data.error || "Download nahi ho saka. Dobara koshish karein.");
    return false;
  }
  const blob = await res.blob();
  const objUrl = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = objUrl;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(objUrl);
  return true;
}

if (el("downloadBtn")) {
  el("downloadBtn").addEventListener("click", async () => {
    el("downloadBtn").disabled = true;
    const original = el("downloadBtn").textContent;
    el("downloadBtn").textContent = "Generating...";
    try {
      const ok = await downloadBlobFrom("/api/download", "presentation.pptx");
      if (ok) currentState.history = (await api("/api/history")).history;
    } catch (err) {
      alert("Download nahi ho saka. Dobara koshish karein.");
    } finally {
      el("downloadBtn").disabled = false;
      el("downloadBtn").textContent = original;
    }
  });
}

if (el("downloadPdfBtn")) {
  el("downloadPdfBtn").addEventListener("click", async () => {
    el("downloadPdfBtn").disabled = true;
    const original = el("downloadPdfBtn").textContent;
    el("downloadPdfBtn").textContent = "Generating...";
    try {
      const ok = await downloadBlobFrom("/api/download/pdf", "presentation.pdf");
      if (ok) currentState.history = (await api("/api/history")).history;
    } catch (err) {
      alert("PDF download nahi ho saka. Dobara koshish karein.");
    } finally {
      el("downloadPdfBtn").disabled = false;
      el("downloadPdfBtn").textContent = original;
    }
  });
}

// ---------- Design template upload ----------

if (el("addTemplateBtn")) {
  el("addTemplateBtn").addEventListener("click", () => el("templateFileInput").click());
}

if (el("templateFileInput")) {
  el("templateFileInput").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const name = prompt("Is design ka naam (optional):", "") || "";
    const fd = new FormData();
    fd.append("file", file);
    fd.append("name", name.trim());
    el("addTemplateBtn").disabled = true;
    try {
      const data = await api("/api/templates", { method: "POST", body: fd });
      currentState.templates = data.templates;
      renderTemplates();
    } finally {
      el("addTemplateBtn").disabled = false;
      el("templateFileInput").value = "";
    }
  });
}

if (el("uploadDate")) {
  el("uploadDate").value = todayStr();
}

loadState();
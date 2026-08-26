(() => {
  const $ = (id) => document.getElementById(id);

  const fields = {
    headerY1: $("headerY1"),
    box1X0: $("box1X0"), box1Y0: $("box1Y0"), box1X1: $("box1X1"), box1Y1: $("box1Y1"),
    box2X0: $("box2X0"), box2Y0: $("box2Y0"), box2X1: $("box2X1"), box2Y1: $("box2Y1"),
    dateY0: $("dateY0"), dateY1: $("dateY1"),
    borderWeight: $("borderWeight"),
    imagePadding: $("imagePadding"),
  };

  const prevHeader = $("prevHeader");
  const prevBox1 = $("prevBox1");
  const prevBox2 = $("prevBox2");
  const prevDate = $("prevDate");
  const msg = $("adminMsg");

  function getImageFit() {
    const r = document.querySelector('input[name="imageFit"]:checked');
    return r ? r.value : "stretch";
  }
  function setImageFit(val) {
    const safe = ["stretch", "blur_fill", "contain", "cover"].includes(val) ? val : "stretch";
    const r = document.querySelector(`input[name="imageFit"][value="${safe}"]`);
    if (r) r.checked = true;
  }

  function num(el) {
    const v = parseFloat(el.value);
    return Number.isFinite(v) ? v : 0;
  }

  function currentLayout() {
    return {
      header: { x0: 0, y0: 0, x1: 100, y1: num(fields.headerY1) },
      box1: { x0: num(fields.box1X0), y0: num(fields.box1Y0), x1: num(fields.box1X1), y1: num(fields.box1Y1) },
      box2: { x0: num(fields.box2X0), y0: num(fields.box2Y0), x1: num(fields.box2X1), y1: num(fields.box2Y1) },
      date: { y0: num(fields.dateY0), y1: num(fields.dateY1) },
      border_weight_pt: num(fields.borderWeight),
      image_fit: getImageFit(),
      image_padding_pct: num(fields.imagePadding),
    };
  }

  function applyToFields(layout) {
    fields.headerY1.value = layout.header.y1;
    fields.box1X0.value = layout.box1.x0;
    fields.box1Y0.value = layout.box1.y0;
    fields.box1X1.value = layout.box1.x1;
    fields.box1Y1.value = layout.box1.y1;
    fields.box2X0.value = layout.box2.x0;
    fields.box2Y0.value = layout.box2.y0;
    fields.box2X1.value = layout.box2.x1;
    fields.box2Y1.value = layout.box2.y1;
    fields.dateY0.value = layout.date.y0;
    fields.dateY1.value = layout.date.y1;
    fields.borderWeight.value = layout.border_weight_pt;
    setImageFit(layout.image_fit);
    fields.imagePadding.value = layout.image_padding_pct || 0;
    updatePreview();
  }

  function place(el, box) {
    el.style.left = box.x0 + "%";
    el.style.top = box.y0 + "%";
    el.style.width = Math.max(box.x1 - box.x0, 0) + "%";
    el.style.height = Math.max(box.y1 - box.y0, 0) + "%";
  }

  function updatePreview() {
    const L = currentLayout();
    place(prevHeader, L.header);
    place(prevBox1, L.box1);
    place(prevBox2, L.box2);
    place(prevDate, { x0: 35, y0: L.date.y0, x1: 65, y1: L.date.y1 });

    // Visual hint of the padding "mat" gap (cover mode only) -- an inset
    // dashed rectangle showing roughly where the photo will actually sit.
    const showPad = L.image_fit === "cover" && L.image_padding_pct > 0;
    [prevBox1, prevBox2].forEach((el) => {
      el.style.boxShadow = showPad
        ? `inset 0 0 0 ${Math.min(L.image_padding_pct, 15) * 2}px rgba(255,255,255,0.55)`
        : "";
    });
  }

  Object.values(fields).forEach((el) => el.addEventListener("input", updatePreview));
  document.querySelectorAll('input[name="imageFit"]').forEach((r) => r.addEventListener("change", updatePreview));

  function showMsg(text, ok) {
    msg.textContent = text;
    msg.className = ok ? "ok" : "err";
    setTimeout(() => { msg.textContent = ""; msg.className = ""; }, 3500);
  }

  async function loadLayout() {
    try {
      const res = await fetch("/api/layout");
      const data = await res.json();
      applyToFields(data.layout_settings);
    } catch (e) {
      showMsg("Layout load nahi ho saka.", false);
    }
  }

  $("saveLayoutBtn").addEventListener("click", async () => {
    try {
      const res = await fetch("/api/layout", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(currentLayout()),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Save failed");
      applyToFields(data.layout_settings);
      showMsg("✔ Save ho gaya — ab har naya PPTX isi layout se banega.", true);
    } catch (e) {
      showMsg("Save nahi ho saka: " + e.message, false);
    }
  });

  $("resetLayoutBtn").addEventListener("click", async () => {
    try {
      const res = await fetch("/api/layout/reset", { method: "POST" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Reset failed");
      applyToFields(data.layout_settings);
      showMsg("↺ Default layout wapas aa gaya.", true);
    } catch (e) {
      showMsg("Reset nahi ho saka: " + e.message, false);
    }
  });

  loadLayout();

  // ---- Footer settings ----
  const footerNameInput = $("footerName");
  const footerTitleInput = $("footerTitle");
  const footerAddressInput = $("footerAddress");
  const footerEmailInput = $("footerEmail");
  const footerPhoneInput = $("footerPhone");
  const footerWebsiteInput = $("footerWebsite");
  const footerImageInput = $("footerImageInput");
  const footerImgPreviewWrap = $("footerImgPreviewWrap");
  const footerImgPreview = $("footerImgPreview");
  const removeFooterImgBtn = $("removeFooterImgBtn");
  const footerMsg = $("footerMsg");
  let footerRemoveFlag = false;

  function showFooterMsg(text, ok) {
    footerMsg.textContent = text;
    footerMsg.className = ok ? "ok" : "err";
    setTimeout(() => { footerMsg.textContent = ""; footerMsg.className = ""; }, 3500);
  }

  function applyFooterImage(path) {
    if (path) {
      footerImgPreview.src = "/static/" + path;
      footerImgPreviewWrap.style.display = "block";
    } else {
      footerImgPreviewWrap.style.display = "none";
    }
  }

  async function loadFooter() {
    try {
      const res = await fetch("/api/footer");
      const data = await res.json();
      footerNameInput.value = data.footer.name || "";
      footerTitleInput.value = data.footer.title || "";
      footerAddressInput.value = data.footer.address || "";
      footerEmailInput.value = data.footer.email || "";
      footerPhoneInput.value = data.footer.phone || "";
      footerWebsiteInput.value = data.footer.website || "";
      applyFooterImage(data.footer.image);
    } catch (e) {
      showFooterMsg("Footer load nahi ho saka.", false);
    }
  }

  removeFooterImgBtn.addEventListener("click", () => {
    footerRemoveFlag = true;
    footerImageInput.value = "";
    applyFooterImage(null);
  });

  footerImageInput.addEventListener("change", () => {
    if (footerImageInput.files && footerImageInput.files[0]) {
      footerRemoveFlag = false;
      footerImgPreview.src = URL.createObjectURL(footerImageInput.files[0]);
      footerImgPreviewWrap.style.display = "block";
    }
  });

  $("saveFooterBtn").addEventListener("click", async () => {
    try {
      const fd = new FormData();
      fd.append("name", footerNameInput.value.trim());
      fd.append("title", footerTitleInput.value.trim());
      fd.append("address", footerAddressInput.value.trim());
      fd.append("email", footerEmailInput.value.trim());
      fd.append("phone", footerPhoneInput.value.trim());
      fd.append("website", footerWebsiteInput.value.trim());
      if (footerImageInput.files && footerImageInput.files[0]) {
        fd.append("image", footerImageInput.files[0]);
      }
      if (footerRemoveFlag) fd.append("remove_image", "1");

      const res = await fetch("/api/footer", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Save failed");
      footerRemoveFlag = false;
      footerImageInput.value = "";
      applyFooterImage(data.footer.image);
      showFooterMsg("✔ Footer save ho gaya — poori website par apply ho gaya.", true);
    } catch (e) {
      showFooterMsg("Save nahi ho saka: " + e.message, false);
    }
  });

  loadFooter();
})();

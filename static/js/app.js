document.addEventListener("DOMContentLoaded", () => {
  // ── Textarea auto-resize ──
  document.querySelectorAll("[data-autosize]").forEach((el) => {
    const resize = () => {
      el.style.height = "auto";
      el.style.height = `${el.scrollHeight}px`;
    };
    resize();
    el.addEventListener("input", resize);
  });

  // ── Flash message close & auto-dismiss ──
  document.querySelectorAll(".flash").forEach((flash) => {
    const close = flash.querySelector(".flash-close");
    if (close) {
      close.addEventListener("click", () => dismissFlash(flash));
    }
    if (flash.classList.contains("success")) {
      setTimeout(() => dismissFlash(flash), 8000);
    }
  });

  function dismissFlash(el) {
    el.style.opacity = "0";
    el.style.transform = "translateY(-8px)";
    setTimeout(() => el.remove(), 300);
  }

  // ── HTMX loading states ──
  document.body.addEventListener("htmx:beforeRequest", (evt) => {
    const btn = evt.detail.elt.querySelector("button[type=submit]") || evt.detail.elt;
    if (btn.tagName === "BUTTON") {
      btn._originalText = btn.textContent;
      btn.disabled = true;
      btn.classList.add("loading");
      btn.innerHTML = '<span class="spinner"></span> Working\u2026';
    }
  });

  document.body.addEventListener("htmx:afterRequest", (evt) => {
    const btn = evt.detail.elt.querySelector("button[type=submit]") || evt.detail.elt;
    if (btn.tagName === "BUTTON" && btn._originalText) {
      btn.disabled = false;
      btn.classList.remove("loading");
      btn.textContent = btn._originalText;
      delete btn._originalText;
    }
  });

  // ── Confirmation dialogs ──
  document.body.addEventListener("htmx:confirm", (evt) => {
    const trigger = evt.detail.elt.querySelector("[data-confirm]") || evt.detail.elt;
    const msg = trigger.getAttribute("data-confirm");
    if (!msg) return;

    evt.preventDefault();
    showModal(msg, () => evt.detail.issueRequest());
  });

  function showModal(message, onConfirm) {
    const overlay = document.createElement("div");
    overlay.className = "modal-overlay";
    overlay.innerHTML = `
      <div class="modal">
        <p class="modal-message">${message}</p>
        <div class="modal-actions">
          <button class="button button-muted modal-cancel">Cancel</button>
          <button class="button modal-confirm">Confirm</button>
        </div>
      </div>`;
    document.body.appendChild(overlay);
    requestAnimationFrame(() => overlay.classList.add("visible"));

    const cancel = overlay.querySelector(".modal-cancel");
    const confirm = overlay.querySelector(".modal-confirm");

    function close() {
      overlay.classList.remove("visible");
      setTimeout(() => overlay.remove(), 200);
    }

    cancel.addEventListener("click", close);
    overlay.addEventListener("click", (e) => {
      if (e.target === overlay) close();
    });
    confirm.addEventListener("click", () => {
      close();
      onConfirm();
    });
    confirm.focus();
  }

  // ── File editor: Tab key inserts spaces ──
  document.addEventListener("keydown", (e) => {
    if (e.key === "Tab" && e.target.classList.contains("editor-textarea")) {
      e.preventDefault();
      const ta = e.target;
      const start = ta.selectionStart;
      const end = ta.selectionEnd;
      ta.value = ta.value.substring(0, start) + "  " + ta.value.substring(end);
      ta.selectionStart = ta.selectionEnd = start + 2;
      ta.dispatchEvent(new Event("input"));
    }
  });

  // ── File editor: Ctrl+S / Cmd+S saves ──
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "s") {
      const ta = e.target;
      if (ta.classList.contains("editor-textarea")) {
        e.preventDefault();
        const form = ta.closest("form");
        if (form) htmx.trigger(form, "submit");
      }
    }
  });

  // ── File editor: unsaved-change indicator ──
  document.addEventListener("input", (e) => {
    if (e.target.classList.contains("editor-textarea")) {
      const panel = e.target.closest(".file-panel");
      if (panel) panel.classList.add("unsaved");
    }
  });
  document.body.addEventListener("htmx:afterSwap", (evt) => {
    const panel = evt.detail.elt;
    if (panel && panel.classList) panel.classList.remove("unsaved");
    // Re-init autosize on swapped textareas
    panel.querySelectorAll?.("[data-autosize]")?.forEach((el) => {
      const resize = () => {
        el.style.height = "auto";
        el.style.height = `${el.scrollHeight}px`;
      };
      resize();
      el.addEventListener("input", resize);
    });
  });

  // ── Keyboard navigation ──
  let chordKey = null;
  let chordTimer = null;

  const NAV_CHORDS = {
    d: "/",
    n: "/jobs/new",
    a: "/artists",
    v: "/vault",
    c: "/compare",
    p: "/producers",
  };

  document.addEventListener("keydown", (e) => {
    // Skip if user is typing in an input
    const tag = e.target.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
    if (e.ctrlKey || e.metaKey || e.altKey) return;

    // "?" opens help overlay
    if (e.key === "?") {
      e.preventDefault();
      toggleHelp();
      return;
    }

    // Escape closes help
    if (e.key === "Escape") {
      const help = document.querySelector(".help-overlay");
      if (help) { help.remove(); return; }
      // Also close modals
      const modal = document.querySelector(".modal-overlay");
      if (modal) { modal.remove(); return; }
    }

    // Two-key chord: g + <key>
    if (chordKey === "g" && NAV_CHORDS[e.key]) {
      e.preventDefault();
      window.location.href = NAV_CHORDS[e.key];
      chordKey = null;
      clearTimeout(chordTimer);
      return;
    }

    if (e.key === "g") {
      chordKey = "g";
      clearTimeout(chordTimer);
      chordTimer = setTimeout(() => (chordKey = null), 600);
      return;
    }

    // j/k navigate file panels on detail page
    if (e.key === "j" || e.key === "k") {
      const panels = [...document.querySelectorAll(".file-panel")];
      if (!panels.length) return;
      const current = document.querySelector(".file-panel.focused");
      let idx = current ? panels.indexOf(current) : -1;
      idx = e.key === "j" ? Math.min(idx + 1, panels.length - 1) : Math.max(idx - 1, 0);
      panels.forEach((p) => p.classList.remove("focused"));
      panels[idx].classList.add("focused");
      panels[idx].scrollIntoView({ behavior: "smooth", block: "nearest" });
    }

    chordKey = null;
  });

  // ── Template loader on new job form ──
  const tplSelect = document.getElementById("template-select");
  if (tplSelect) {
    tplSelect.addEventListener("change", async () => {
      const id = tplSelect.value;
      if (!id) return;
      try {
        const resp = await fetch(`/api/templates/${id}`);
        const tpl = await resp.json();
        const set = (name, val) => {
          const el = document.querySelector(`[name="${name}"]`);
          if (el && val) el.value = val;
        };
        set("artist", tpl.artist);
        set("title_seed", tpl.title_seed);
        set("song_type", tpl.song_type);
        set("emotional_target", tpl.emotional_target);
        set("posture", tpl.posture);
        set("sonic_lane_override", tpl.sonic_lane);
        set("request_text", tpl.request_text);
        // Trigger autosize on textarea
        const ta = document.querySelector("[name=request_text]");
        if (ta) ta.dispatchEvent(new Event("input"));
      } catch (e) {
        console.error("Failed to load template", e);
      }
    });
  }

  // ── Batch checkboxes on dashboard ──
  function initBatch() {
    const bar = document.getElementById("batch-bar");
    const idsContainer = document.getElementById("batch-ids");
    const countEl = document.getElementById("batch-count");
    if (!bar) return;

    document.addEventListener("change", (e) => {
      if (!e.target.classList.contains("batch-check")) return;
      const checked = [...document.querySelectorAll(".batch-check:checked")];
      countEl.textContent = checked.length;
      idsContainer.innerHTML = "";
      checked.forEach((cb) => {
        const input = document.createElement("input");
        input.type = "hidden";
        input.name = "job_ids";
        input.value = cb.value;
        idsContainer.appendChild(input);
      });
      bar.classList.toggle("visible", checked.length > 0);
    });
  }
  initBatch();

  function toggleHelp() {
    const existing = document.querySelector(".help-overlay");
    if (existing) { existing.remove(); return; }

    const overlay = document.createElement("div");
    overlay.className = "help-overlay";
    overlay.innerHTML = `
      <div class="help-modal">
        <div class="help-header">
          <h2>Keyboard Shortcuts</h2>
          <button class="button button-muted help-close">&times;</button>
        </div>
        <div class="help-grid">
          <div class="help-section">
            <h3>Navigation</h3>
            <dl class="shortcut-list">
              <dt><kbd>g</kbd> <kbd>d</kbd></dt><dd>Dashboard</dd>
              <dt><kbd>g</kbd> <kbd>n</kbd></dt><dd>New Job</dd>
              <dt><kbd>g</kbd> <kbd>a</kbd></dt><dd>Artists</dd>
              <dt><kbd>g</kbd> <kbd>v</kbd></dt><dd>Vault</dd>
              <dt><kbd>g</kbd> <kbd>c</kbd></dt><dd>Compare</dd>
              <dt><kbd>g</kbd> <kbd>p</kbd></dt><dd>Producers</dd>
            </dl>
          </div>
          <div class="help-section">
            <h3>Job Detail</h3>
            <dl class="shortcut-list">
              <dt><kbd>j</kbd> / <kbd>k</kbd></dt><dd>Navigate file panels</dd>
              <dt><kbd>Ctrl+S</kbd></dt><dd>Save editor</dd>
              <dt><kbd>Tab</kbd></dt><dd>Insert spaces (in editor)</dd>
            </dl>
          </div>
          <div class="help-section">
            <h3>General</h3>
            <dl class="shortcut-list">
              <dt><kbd>?</kbd></dt><dd>Toggle this help</dd>
              <dt><kbd>Esc</kbd></dt><dd>Close overlay</dd>
            </dl>
          </div>
        </div>
      </div>`;
    document.body.appendChild(overlay);
    requestAnimationFrame(() => overlay.classList.add("visible"));

    overlay.querySelector(".help-close").addEventListener("click", () => overlay.remove());
    overlay.addEventListener("click", (e) => {
      if (e.target === overlay) overlay.remove();
    });
  }
});

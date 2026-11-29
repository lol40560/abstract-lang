export function configureLab(lab) {
  const outputViews = [...lab.querySelectorAll("[data-view]")];
  const title = lab.querySelector("#view-title");
  const pane = lab.querySelector(".pane-scroll");
  const status = lab.querySelector("#status");

  function showView(view) {
    if (!title) return;
    lab.dataset.resultView = view;
    for (const button of outputViews) {
      const active = button.dataset.view === view;
      button.setAttribute("aria-pressed", String(active));
      if (active) title.textContent = button.textContent;
    }
    pane.scrollTop = 0;
  }

  lab.querySelector('button[data-view="output"]')?.addEventListener("click", () => showView("output"));

  const more = lab.querySelector(".more-menu");
  if (more) {
    const summary = more.querySelector("summary");
    document.addEventListener("click", (event) => {
      if (!more.open) return;
      if (event.target.closest(".more-actions button")) {
        more.open = false;
        summary.focus();
      } else if (!more.contains(event.target)) {
        more.open = false;
      }
    });
    more.addEventListener("keydown", (event) => {
      if (event.key !== "Escape" || !more.open) return;
      event.preventDefault();
      more.open = false;
      summary.focus();
    });
  }

  const keyHint = lab.querySelector(".shortcut span");
  if (keyHint && /Mac|iPhone|iPad/.test(navigator.platform)) keyHint.textContent = "⌘";

  const workspace = lab.querySelector(".workspace");
  const divider = lab.querySelector("#pane-divider");
  if (divider) {
    const min = Number(divider.getAttribute("aria-valuemin"));
    const max = Number(divider.getAttribute("aria-valuemax"));
    const setWidth = (value) => {
      const width = Math.max(min, Math.min(max, Math.round(value)));
      workspace.style.setProperty("--editor-share", width + "%");
      divider.setAttribute("aria-valuenow", width);
      divider.setAttribute("aria-valuetext", width + "%");
    };
    const position = (event) => {
      const bounds = workspace.getBoundingClientRect();
      setWidth((event.clientX - bounds.left - divider.offsetWidth / 2) * 100 / bounds.width);
    };
    divider.addEventListener("pointerdown", (event) => {
      if (event.button !== 0 || divider.hasAttribute("data-dragging")) return;
      divider.setPointerCapture(event.pointerId);
      divider.dataset.dragging = "";
      position(event);
    });
    divider.addEventListener("pointermove", (event) => {
      if (divider.hasPointerCapture(event.pointerId)) position(event);
    });
    divider.addEventListener("lostpointercapture", () => delete divider.dataset.dragging);
    divider.addEventListener("keydown", (event) => {
      const current = Number(divider.getAttribute("aria-valuenow"));
      const widths = { ArrowLeft: current - 3, ArrowRight: current + 3, Home: min, End: max };
      if (!Object.hasOwn(widths, event.key)) return;
      event.preventDefault();
      setWidth(widths[event.key]);
    });
  }

  return {
    showView,
    showStatus(message, phase) {
      status.textContent = phase === "running" ? (message.includes("載入") ? "研墨中…" : "閱卷中…") : message;
      status.dataset.original = status.textContent;
      window.translateAbstractUI?.();
      lab.dataset.state = phase;
    }
  };
}

(() => {
  const key = "abstract-theme";
  const system = matchMedia("(prefers-color-scheme: dark)");
  let preference;
  try {
    preference = localStorage.getItem(key);
  } catch {
    // The theme still works for this page when storage is unavailable.
  }

  const theme = () => ["light", "dark"].includes(preference) ? preference : "light";
  document.documentElement.dataset.theme = theme();
  document.documentElement.classList.add("has-js");
  if (typeof window.HTMLDialogElement?.prototype.showModal === "function") {
    document.documentElement.classList.add("has-dialog");
  }

  document.addEventListener("DOMContentLoaded", () => {
    const toggle = document.querySelector(".theme-toggle");
    const apply = () => {
      const mode = theme();
      document.documentElement.dataset.theme = mode;
      toggle.setAttribute("aria-pressed", String(mode === "dark"));
    };
    apply();
    toggle.addEventListener("click", () => {
      preference = theme() === "dark" ? "light" : "dark";
      try {
        localStorage.setItem(key, preference);
      } catch {
        // Keep the user's choice in memory for this page.
      }
      apply();
    });
    system.addEventListener("change", apply);
    window.addEventListener("storage", (event) => {
      if (event.key === key || event.key === null) {
        preference = event.newValue;
        apply();
      }
    });
  });
})();

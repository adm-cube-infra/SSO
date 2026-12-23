"use strict";
customElements.define(
  "cube-appearance",
  class extends HTMLElement {
    connectedCallback() {
      if (this.children.length) return;
      this.setAttribute("role", "group");
      this.setAttribute("aria-label", "外观");
      const root = document.documentElement;
      restoreCubeTheme();
      const buttons = [
        ["auto", "跟随系统", "M3 4h18v13H3zM8 21h8m-4-4v4"],
        [
          "light",
          "浅色",
          "M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1",
        ],
        ["dark", "深色", "M21 13A9 9 0 0 1 11 3a9 9 0 1 0 10 10Z"],
      ];
      const mark = () => {
        for (const b of this.children)
          b.setAttribute(
            "aria-pressed",
            String(b.value === (root.dataset.themeChoice || "auto")),
          );
      };
      for (const [v, label, path] of buttons) {
        const b = document.createElement("button");
        b.type = "button";
        b.value = v;
        b.title = label;
        b.setAttribute("aria-label", label);
        b.innerHTML =
          '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="' +
          path +
          '"/></svg>';
        b.onclick = () => {
          root.dataset.themeChoice = v;
          mark();
          try {
            localStorage.setItem("theme", v);
            localStorage.setItem("cube-theme", v === "auto" ? "system" : v);
          } catch {}
        };
        this.append(b);
      }
      mark();
      this.observer = new MutationObserver(mark);
      this.observer.observe(root, {
        attributes: true,
        attributeFilter: ["data-theme-choice"],
      });
    }
    disconnectedCallback() {
      this.observer?.disconnect();
    }
  },
);

// authentik initializes each interface with its own default theme choice.
// Reuse the preference saved by the Cube ID portal on the same origin.
function restoreCubeTheme() {
  const root = document.documentElement;
  try {
    const mode = localStorage.getItem("cube-theme");
    if (!["system", "light", "dark"].includes(mode)) return;
    const choice = mode === "system" ? "auto" : mode;
    if (root.dataset.themeChoice !== choice) root.dataset.themeChoice = choice;
  } catch {}
}
window.addEventListener("pageshow", restoreCubeTheme);
window.addEventListener("storage", (e) => {
  if (e.key === "cube-theme") restoreCubeTheme();
});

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

// Capture only the authentication flow, never later application authorizations.
// No URL, OAuth state, authorization code or raw user agent is sent in the body.
(() => {
  if (location.pathname !== "/if/flow/default-authentication-flow/") return;
  const params = new URLSearchParams(location.search);
  let client = params.get("client_id");
  try {
    const next = new URL(params.get("next") || "/", location.origin);
    if (!client && next.origin === location.origin && next.pathname === "/application/o/authorize/")
      client = next.searchParams.get("client_id");
  } catch { /* Direct login */ }
  const info = {client: client || ""};
  const ua = navigator.userAgentData;
  ua?.getHighEntropyValues?.(["platformVersion", "fullVersionList"]).then(h => {
    if (["macOS", "Windows", "Android"].includes(ua.platform)) info.platform = h.platformVersion;
    const brand = h.fullVersionList?.find(x => x.brand === "Microsoft Edge")
      || h.fullVersionList?.find(x => x.brand === "Google Chrome")
      || h.fullVersionList?.find(x => x.brand === "Chromium");
    if (brand) info.browser = brand.version;
  }).catch(() => {});
  window.addEventListener("pagehide", () => {
    fetch("/cube-login-device", {
      method: "POST", keepalive: true, redirect: "error", referrerPolicy: "origin",
      headers: {"Content-Type": "application/json"}, body: JSON.stringify(info),
    }).catch(() => {});
  }, {once: true});
})();

// Keep authentik in charge of the recovery URL, stage navigation and validation.
(async () => {
  if (!/^zh/i.test(document.documentElement.lang)) return;
  const flow = document.querySelector("ak-flow-executor");
  if (!flow) return;
  await customElements.whenDefined(flow.localName);
  await flow.updateComplete;
  const seen = new WeakSet();
  async function attach() {
    const stage = flow.shadowRoot?.querySelector("ak-stage-identification, ak-stage-authenticator-totp, ak-stage-authenticator-validate");
    if (!stage || seen.has(stage)) return;
    seen.add(stage);
    await customElements.whenDefined(stage.localName);
    await stage.updateComplete;
    const tree = stage.shadowRoot;
    if (!tree) return;
    function label() {
      if (stage.localName === "ak-stage-authenticator-validate") {
        if (!/^zh-hans$/i.test(document.documentElement.lang)) return;
        const methods = new Map([
          ["恢复密钥", "一次性恢复码"],
          ["传统身份验证器", "动态验证码"],
          ["安全密钥", "通行密钥或安全密钥"],
        ]);
        for (const title of tree.querySelectorAll("button.authenticator-button h1")) {
          for (const node of title.childNodes) {
            if (node.nodeType !== Node.TEXT_NODE) continue;
            const name = node.data.trim();
            if (methods.has(name)) node.data = node.data.replace(name, methods.get(name));
          }
        }
        return;
      }
      if (stage.localName === "ak-stage-authenticator-totp") {
        if (!/^zh-hans$/i.test(document.documentElement.lang)) return;
        for (const button of tree.querySelectorAll("button")) {
          for (const node of button.childNodes) {
            if (node.nodeType === Node.TEXT_NODE && node.data.trim() === "Copy Secret") {
              node.data = node.data.replace("Copy Secret", "复制密钥");
              button.setAttribute("aria-label", "复制密钥");
            }
          }
        }
        return;
      }
      const link = tree.querySelector('a[data-ouia-component-id="recovery"][href^="/if/flow/cube-recovery/"]');
      if (link && link.textContent !== "忘记密码") link.textContent = "忘记密码";
      const form = tree.querySelector("form");
      if (location.pathname === "/if/flow/cube-recovery/" && form && !tree.querySelector(".cube-mail-help")) {
        const note = document.createElement("p");
        note.className = "cube-mail-help";
        note.textContent = "如果登记的邮箱有误或无法收信，请联系管理员。";
        form.after(note);
      }
    }
    new MutationObserver(label).observe(tree, {childList:true, subtree:true});
    label();
  }
  new MutationObserver(attach).observe(flow.shadowRoot, {childList:true, subtree:true});
  attach();
})();

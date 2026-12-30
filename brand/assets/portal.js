"use strict";
(() => {
  const root = document.querySelector("ak-interface-user");
  if (!root) return;
  const home = location.origin.replace("://id-", "://portal-") + "/";
  const isLibrary = () =>
    /^\/if\/user(?:\/library)?\/?$/.test(location.pathname);
  // The portal is hidden in authentik. Its own authorization decides access.
  function redirectHome() {
    if (!home || !isLibrary()) return false;
    location.replace(home);
    return true;
  }
  if (redirectHome()) return;
  // The settings flow validates these values on submit. Keep them in the
  // form and selectable for copying, including after a prompt is re-rendered.
  const watched = new WeakSet();
  async function watchSettings(host, children) {
    if (!host || watched.has(host)) return;
    watched.add(host);
    await customElements.whenDefined(host.localName);
    await host.updateComplete;
    const tree = host.shadowRoot;
    if (!tree) return;
    function sync() {
      if (host.localName === "ak-user-settings" && /^zh-hans$/i.test(document.documentElement.lang))
        localizeMfa(tree.querySelector("ak-user-settings-mfa"));
      if (children.length) {
        for (const child of tree.querySelectorAll(children[0]))
          watchSettings(child, children.slice(1));
        return;
      }
      for (const field of tree.querySelectorAll('input[name="username"], input[name="email"]')) {
        field.readOnly = true;
        field.style.backgroundColor = "color-mix(in srgb, currentColor 7%, transparent)";
      }
    }
    new MutationObserver(sync).observe(tree, { childList: true, subtree: true });
    sync();
  }
  // Scope substitutions to authentik-owned labels. Device names are user data.
  const mfaLabels = new Map([
    ["Static tokens", "一次性恢复码"],
    ["静态令牌", "一次性恢复码"],
    ["TOTP Device", "动态验证码"],
    ["TOTP 设备", "动态验证码"],
    ["WebAuthn device", "通行密钥"],
    ["WebAuthn 设备", "通行密钥"],
  ]);
  async function localizeMfa(page) {
    if (!page || watched.has(page)) return;
    watched.add(page);
    await customElements.whenDefined(page.localName);
    await page.updateComplete;
    const tree = page.shadowRoot;
    if (!tree) return;
    function sync() {
      for (const label of tree.querySelectorAll('#add-mfa-menu a[role="menuitem"], td[headers="类型"] > div')) {
        for (const node of label.childNodes) {
          if (node.nodeType !== Node.TEXT_NODE) continue;
          const name = node.data.trim();
          if (mfaLabels.has(name)) node.data = node.data.replace(name, mfaLabels.get(name));
        }
      }
    }
    new MutationObserver(sync).observe(tree, {childList: true, subtree: true, characterData: true});
    sync();
  }
  // authentik 2026.11 has no Simplified Chinese translation for this
  // generic table message. Use its native empty-state property.
  async function localizeSettings(settings) {
    if (!settings || !/^zh-hans$/i.test(document.documentElement.lang)) return;
    await customElements.whenDefined("ak-user-settings");
    await settings.updateComplete;
    const consents = settings.shadowRoot?.querySelector("ak-user-consent-list");
    if (!consents) return;
    await customElements.whenDefined("ak-user-consent-list");
    if (!consents.emptyStateMessage) {
      consents.emptyStateMessage = "暂无已授权的应用。";
      consents.requestUpdate();
    }
  }
  function update() {
    if (redirectHome()) return;
    const settings = root.shadowRoot.querySelector("ak-user-settings");
    watchSettings(settings, ["ak-user-settings-flow-executor", "ak-user-stage-prompt"]);
    localizeSettings(settings);
    const header = root.shadowRoot.querySelector("header.pf-c-page__header");
    if (
      header?.querySelector("ak-nav-buttons") &&
      !header.querySelector(".cube-home")
    ) {
      const back = document.createElement("a");
      back.className = "cube-home";
      back.href = home || "/if/user/";
      back.textContent = "返回首页";
      header.querySelector("ak-nav-buttons")?.before(back);
      header
        .querySelector("ak-nav-buttons")
        ?.before(document.createElement("cube-appearance"));
    }
  }
  customElements.whenDefined("ak-interface-user").then(async () => {
    await root.updateComplete;
    if (!root.shadowRoot) return;
    const observe = new MutationObserver(update);
    observe.observe(root.shadowRoot, { childList: true, subtree: true });
    update();
    window.addEventListener("pageshow", update);
  });
})();

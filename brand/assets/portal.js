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
  function update() {
    if (redirectHome()) return;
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

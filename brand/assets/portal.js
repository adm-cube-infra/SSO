"use strict";
(() => {
  const root = document.querySelector("ak-interface-user");
  if (!root) return;
  const home = location.origin.replace("://id-", "://portal-") + "/";
  const isLibrary = () =>
    /^\/if\/user(?:\/library)?\/?$/.test(location.pathname);
  // Wait for the full, policy-filtered native launcher list. The external
  // gateway also filters it before the browser sees any entries.
  async function update() {
    const header = root.shadowRoot.querySelector("header.pf-c-page__header");
    if (
      header?.querySelector("ak-nav-buttons") &&
      !header.querySelector(".cube-home")
    ) {
      const back = document.createElement("a");
      back.className = "cube-home";
      back.href = "/if/user/";
      back.textContent = "返回首页";
      header.querySelector("ak-nav-buttons")?.before(back);
      header
        .querySelector("ak-nav-buttons")
        ?.before(document.createElement("cube-appearance"));
    }
    const lib = root.shadowRoot.querySelector("ak-library-impl");
    if (!lib || !isLibrary()) return;
    await customElements.whenDefined("ak-library-impl");
    await lib.updateComplete;
    if (!lib.isConnected || !isLibrary() || !Array.isArray(lib.apps)) return;
    if (lib.apps.some((app) => app.slug === "cube-sessions" && app.launchUrl)) {
      location.replace(home);
      return;
    }
    const heading = lib.shadowRoot?.querySelector(".pf-c-page__title");
    if (heading) heading.textContent = "应用中心";
    const search = lib.shadowRoot?.querySelector("#application-search-input");
    if (search) search.placeholder = "搜索应用";
    lib.setAttribute("data-cube-ready", "");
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

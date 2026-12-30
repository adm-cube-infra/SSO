"use strict";
(() => {
  // A tab may have missed single sign-out while hidden or in the back/forward cache.
  function watchCubeSession(check) {
    let timer, generation = 0;
    function schedule(event) {
      if (event.type === "pageshow" && !event.persisted) return;
      clearTimeout(timer);
      const current = ++generation;
      if (document.hidden) return;
      timer = setTimeout(async () => {
        try {
          const expired = await check();
          if (expired && current === generation && !document.hidden) {
            if (location.pathname === "/if/flow/default-password-change/") {
              location.replace("/if/user/settings");
            } else {
              location.reload();
            }
          }
        } catch {
          // A network failure is not proof of logout. Retry on the next activation.
        }
      }, 100);
    }
    window.addEventListener("focus", schedule);
    window.addEventListener("pageshow", schedule);
    document.addEventListener("visibilitychange", schedule);
  }
  let activeUser;
  async function changed() {
    const response = await fetch("/api/v3/core/users/me/", {cache: "no-store", redirect: "manual"});
    if (response.status === 401) return true;
    if (!response.headers.get("content-type")?.includes("application/json")) return false;
    if (response.status === 403) return true;
    if (!response.ok) return false;
    const id = (await response.json()).user?.pk;
    activeUser ??= id;
    return id != null && activeUser !== id;
  }
  changed().catch(() => {});
  watchCubeSession(changed);
})();

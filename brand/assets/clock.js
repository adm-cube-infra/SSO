"use strict";
// authentik formats timestamps in its shadow DOM via Date.toLocale*.
// Override only the display default in these documents. Keep explicit zones,
// epoch arithmetic, ISO serialization and the browser's clock untouched.
(() => {
  for (const name of ["toLocaleString", "toLocaleDateString", "toLocaleTimeString"]) {
    const original = Date.prototype[name];
    Object.defineProperty(Date.prototype, name, {
      configurable: true,
      writable: true,
      value(locales, options) {
        if (options === null || options?.timeZone !== undefined)
          return original.call(this, locales, options);
        const display = Object.create(options === undefined ? null : Object(options));
        Object.defineProperty(display, "timeZone", {value: "Asia/Shanghai"});
        return original.call(this, locales, display);
      },
    });
  }
})();

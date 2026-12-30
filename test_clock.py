from pathlib import Path
import subprocess
import unittest


class DisplayClock(unittest.TestCase):
    def test_display_does_not_change_the_instant(self):
        brand = Path(__file__).parent / "brand"
        for template in ("user", "admin", "flow"):
            self.assertIn("/static/cube/clock.js", (brand / (template + ".html")).read_text())
        subprocess.run(["node", "-e", """
const assert = require("node:assert/strict");
process.env.TZ = "America/Los_Angeles";
const d = new Date("2026-01-31T16:05:00.000Z");
const stamp = d.getTime();
const utc = d.toLocaleString("en-GB", { timeZone: "UTC" });
require(process.argv[1]);
assert.equal(d.toLocaleDateString("en-GB"), "01/02/2026");
assert.equal(d.toLocaleTimeString("en-GB"), "00:05:00");
assert.equal(d.toLocaleString("en-GB", {timeZone: "UTC"}), utc);
assert.equal(d.getTime(), stamp);
assert.equal(d.toISOString(), "2026-01-31T16:05:00.000Z");
""", str(brand.resolve() / "assets/clock.js")], check=True)

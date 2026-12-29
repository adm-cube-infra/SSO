import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent


class ConfigTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.target = self.root / "release"
        self.config = self.root / "config.yaml"
        self.data = yaml.safe_load((ROOT / "config.example.yaml").read_text())
        self.data["site"].update(
            internal_domain="campus.example.net",
            external_domain="outside.example.net",
            host_suffix="",
            management_ip="198.51.100.9",
        )

    def render(self, success=True, extra=""):
        self.config.write_text(yaml.safe_dump(self.data) + extra)
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "configure.py"),
                "--config",
                str(self.config),
                "--output",
                str(self.target),
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode == 0, success, result.stderr)

    def test_service_name(self):
        self.data["ldap"]["reader"] = "CUBE_DIRECTORY_2"
        self.render()
        for f in ['bootstrap/directory.py']:
            self.assertIn("CUBE_DIRECTORY_2", (self.target / f).read_text())

    def test_reject_invalid_service_names(self):
        for name in ("CUBE_Lower", "CUBE@LDAP", "CUBE_", "CUBE_WEB_LOGOUT", "CUBE__X"):
            with self.subTest(name=name):
                self.data["ldap"]["reader"] = name
                self.render(False)

    def test_authentication_host(self):
        self.data["site"]["host_suffix"] = "-val9"
        self.render()
        text = (self.target / ".env").read_text()
        self.assertIn("AUTHENTIK_WEB__BASE_URL", text)
        self.assertIn("https://id-val9.campus.example.net", text)

    @unittest.skipUnless(shutil.which("node"), "browser routing requires Node.js")
    def test_home_routes(self):
        # An existing config predating portal_home must also redirect.
        del self.data["authentik"]["portal_home"]
        self.data["site"]["host_suffix"] = "-lab"
        self.render()
        self.check_routes(True)

    @unittest.skipUnless(shutil.which("node"), "browser routing requires Node.js")
    def test_standalone_home(self):
        self.data["authentik"]["portal_home"] = False
        self.render()
        self.check_routes(False)

    def check_routes(self, enabled):
        script = self.target / "brand/assets/portal.js"
        subprocess.run(["node", "-e", """
const vm = require("node:vm"), assert = require("node:assert/strict");
const script = require("node:fs").readFileSync(process.argv[1], "utf8");
for (const domain of ["campus", "outside", "unknown"]) {
  for (const path of ["/if/user", "/if/user/", "/if/user/library", "/if/user/library/",
                      "/if/user/settings", "/if/admin/", "/application/o/authorize/",
                      "/if/flow/default-password-change/", "/if/user/library/detail"]) {
    const redirects = [];
    const origin = "https://id-lab." + domain + ".example.net";
    vm.runInNewContext(script, {
      document: {querySelector: () => ({})},
      customElements: {whenDefined: () => new Promise(() => {})},
      location: {origin, pathname: path, replace: url => redirects.push(url)}
    });
    const redirect = process.argv[2] === "True" && domain !== "unknown" &&
      ["/if/user", "/if/user/", "/if/user/library", "/if/user/library/"].includes(path);
    assert.deepEqual(redirects, redirect ? [origin.replace("://id-", "://portal-") + "/"] : []);
  }
}
""", str(script), str(enabled)], check=True)

    def test_supplied_sso_uuid(self):
        uid = "814bed52-6e02-450f-836b-17d55a8e22e1"
        self.data["instances"]["sso"] = uid
        self.render()
        for name in ("auth", "ldap"):
            services = yaml.safe_load((self.target / (name + ".yml")).read_text())["services"]
            for role, service in services.items():
                self.assertEqual(service["container_name"], f"cube-sso-{uid}-{role}")

    def test_directory_standalone(self):
        self.render()
        tree = self.target
        auth = yaml.safe_load((tree / "auth.yml").read_text())["services"]
        uid = json.loads((tree / "instance.json").read_text())["sso"]
        self.assertTrue(uid)
        ldap = yaml.safe_load((tree / "ldap.yml").read_text())["services"]
        for role, service in {**auth, **ldap}.items():
            self.assertEqual(service["container_name"], f"cube-sso-{uid}-{role}")
        self.assertEqual(set(auth), {"postgresql", "server", "worker"})
        for service in ("server", "worker"):
            self.assertIn("./blueprints:/blueprints/cube", auth[service]["volumes"])
        for name in ("identity.py", "directory.py"):
            code = (tree / "bootstrap" / name).read_text()
            self.assertNotIn("cube-portal", code)
            self.assertNotIn("cube-compute", code)
        self.assertNotIn("import engine", code)
        self.assertIn("CUBE_LDAP_READER", code)
        self.assertNotIn("ak_is_group_member", code)

    def test_invalid(self):
        self.render(False, "site: {}\n")
        self.render(False, "typo: true\n")
        self.data["site"]["host_suffix"] = "; bad"
        self.render(False)
        self.assertFalse(self.target.exists())

    def test_output(self):
        self.render()
        self.assertEqual(self.target.stat().st_mode & 0o077, 0)
        self.assertFalse((self.target / "config.yaml").exists())
        self.render(False)
        for p in self.target.rglob("*"):
            if p.is_file() and "vendor" not in p.parts:
                text = p.read_text()
                for old in (
                    "192.0.2.229",
                    "internal.example.org",
                    "external.example.org",
                ):
                    self.assertNotIn(old, text, str(p))
                if p.suffix == ".py":
                    compile(text, str(p), "exec")
                if p.suffix in (".yml", ".yaml"):
                    yaml.safe_load(text)

    def test_component(self):
        file = self.root / "db"
        file.write_text("example-only\n")
        self.data["authentik"]["db_password_file"] = str(file)
        self.data["ldap"]["port"] = 1636
        self.render()
        self.assertIn("example-only", (self.target / ".env").read_text())
        self.assertNotIn("example-only", (self.target / "ldap.env").read_text())
        self.assertIn("198.51.100.9:1636:6636", (self.target / "ldap.yml").read_text())
        self.assertIn(
            "https://portal.campus.example.net/",
            (self.target / "brand/assets/portal.js").read_text(),
        )

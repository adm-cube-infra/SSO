"""Install the Cube ID theme on the reference SSO host."""

import os
import re
import subprocess
import time
from pathlib import Path

from identity import H, json, requests, rows

BRAND = Path(__file__).resolve().parents[1] / "brand"
INCLUDE = Path("/etc/nginx/cube-brand.inc")
TITLES = {
    "default-authentication-flow": "登录 Cube ID",
    "default-password-change": "修改密码",
    "default-invalidation-flow": "正在退出 Cube ID",
    "default-user-settings-flow": "账号设置",
}


def install(path, data):
    if path.exists() and path.read_bytes() == data:
        path.chmod(0o644)
        return False
    path.write_bytes(data)
    path.chmod(0o644)
    return True


def nginx():
    changes = {}
    for name in ("cube", "public"):
        path = Path("/etc/nginx/conf.d") / (name + ".conf")
        if name == "public" and not path.exists():
            continue
        old = path.read_text()
        first = old.split("server {", 2)[1]
        domain = re.search(r"server_name\s+([^;]+);", first)
        if not domain or domain[1].split(".")[0] != os.environ["ID"].split(".")[0]:
            raise ValueError(f"首个站点不是 ID 域名，请检查 {path}")
        if str(INCLUDE) not in first:
            changes[path] = (
                old,
                old.replace(domain[0], domain[0] + f"\n include {INCLUDE};", 1),
            )
    install(
        INCLUDE,
        b"""location ^~ /static/cube/ {
    alias /usr/local/share/cube-brand/;
    add_header X-Content-Type-Options nosniff always;
    add_header Cache-Control "no-cache" always;
}
""",
    )
    try:
        for path, (_, new) in changes.items():
            path.write_text(new)
        subprocess.run(["nginx", "-t"], check=True)
        subprocess.run(["systemctl", "reload", "nginx"], check=True)
    except Exception:
        for path, (old, _) in changes.items():
            path.write_text(old)
        raise


def main():
    os.umask(0o077)
    (brand,) = [b for b in rows("core/brands") if b["default"]]
    flows = {f["slug"]: f for f in rows("flows/instances")}
    if "default-authentication-flow" not in flows:
        raise SystemExit("等待默认登录流程初始化后重试")
    updates = {
        "core/brands/" + brand["brand_uuid"] + "/": (
            brand,
            dict(
                branding_title="Cube ID",
                branding_logo="/static/cube/logo-%(theme)s.svg",
                branding_favicon="/static/cube/cube.svg",
                branding_custom_css=(BRAND / "brand.css").read_text().strip(),
            ),
        )
    }
    for slug, title in TITLES.items():
        if slug in flows:
            updates[f"flows/instances/{slug}/"] = flows[slug], {"title": title}
    backup = H / "brand-before.json"
    if not backup.exists():
        backup.write_text(
            json.dumps(
                {k: {i: obj[i] for i in data} for k, (obj, data) in updates.items()}
            )
        )
    assets = Path("/usr/local/share/cube-brand")
    templates = H / "auth/custom-templates/if"
    for directory in (assets, templates):
        directory.mkdir(exist_ok=True)
        directory.chmod(0o755)
    for file in (BRAND / "assets").iterdir():
        if file.suffix in (".svg", ".js"):
            install(assets / file.name, file.read_bytes())
    nginx()
    for path, (old, data) in updates.items():
        if any(old[k] != v for k, v in data.items()):
            response = requests.patch(
                "https://" + os.environ["ID"] + "/api/v3/" + path,
                headers={
                    "Authorization": "Bearer " + os.environ["AUTHENTIK_BOOTSTRAP_TOKEN"]
                },
                json=data,
                timeout=30,
                allow_redirects=False,
            )
            response.raise_for_status()
            if response.status_code != 200:
                raise RuntimeError(path)
    changed = False
    for name in ("flow.html", "user.html"):
        changed |= install(templates / name, (BRAND / name).read_bytes())
    if changed:
        subprocess.run(
            ["docker", "compose", "-p", "auth", "restart", "server"],
            cwd=H / "auth",
            check=True,
        )
    for _ in range(60):
        try:
            r = requests.get(
                "https://" + os.environ["ID"] + "/if/flow/default-authentication-flow/",
                timeout=4,
            )
            if r.status_code == 200 and "/static/cube/appearance.js" in r.text:
                return
        except requests.RequestException:
            pass
        time.sleep(2)
    raise SystemExit("登录模板未生效，请检查 auth server 和 nginx")


if __name__ == "__main__":
    main()

"""Render a private, self-contained deployment tree without editing the checkout."""

import argparse
from uuid import UUID, uuid4
import ipaddress
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent


class Strict(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep)
        if len(result) != len(node.value):
            raise ValueError("duplicate YAML key")
        return result


def read(path):
    return yaml.load(path.read_text(), Loader=Strict)


def check(ok, key):
    if not ok:
        raise ValueError("Invalid setting: " + key)


def shape(cfg, example, key="config"):
    if type(example) is float:
        check(type(cfg) in (int, float), key)
        return
    check(type(cfg) is type(example), key)
    if isinstance(cfg, dict):
        check(cfg.keys() == example.keys(), key + " (missing or unknown fields)")
        for k, v in example.items():
            shape(cfg[k], v, key + "." + k)
    elif isinstance(cfg, str):
        check(not any(ord(x) < 32 for x in cfg), key)
        if key.endswith("_file") and cfg:
            check(Path(cfg).is_absolute(), key)
    elif type(cfg) is int:
        check(1 <= cfg <= 65535, key)


def word(value):
    check(re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", value), "identifier")
    return value


def path(value):
    check(
        re.fullmatch(r"(/[a-zA-Z0-9_.-]+)+", value) and ".." not in Path(value).parts,
        "absolute path",
    )
    return value


def domain(value):
    check(
        len(value) <= 235
        and all(
            re.fullmatch("[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x)
            for x in value.split(".")
        ),
        "hostname",
    )
    return value


def secret(filename):
    if not filename:
        return ""
    value = Path(filename).read_text().rstrip("\r\n")
    check(value and all(c.isprintable() for c in value), "secret file")
    return value


def write(name, text):
    target = OUT / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    target.chmod(0o600)


def edit(name, pairs):
    target = OUT / name
    data = target.read_text()
    for old in pairs:
        check(old in data, "template " + str(name) + " " + old)
    pattern = "|".join(re.escape(x) for x in sorted(pairs, key=len, reverse=True))
    target.write_text(re.sub(pattern, lambda m: str(pairs[m.group()]), data))


def envfile(name, values):
    def quote(v):
        s = str(v)
        check("'" not in s and "\\" not in s and "\n" not in s, "env file value")
        return "'" + s + "'"

    write(name, "".join(k + "=" + quote(v) + "\n" for k, v in values.items()))


def generate(cfg):
    requested = {}
    for name, value in cfg["instances"].items():
        if value:
            uid = UUID(value)
            check(str(uid) == value.lower() and uid.int not in (0, 2**128-1)
                  and str(uid) not in requested.values(), "instances." + name)
        requested[name] = value.lower()
    requested["sso"] = requested["sso"] or str(uuid4())
    write("instance.json", json.dumps(requested))
    site = cfg["site"]
    # The first render needs an address for local listeners and source ACLs.
    endpoint = site["management_ip"]
    if endpoint == "management" + site["host_suffix"] + "." + site["internal_domain"]:
        import socket
        try:
            ips = {row[4][0] for row in socket.getaddrinfo(domain(endpoint), None, socket.AF_INET)}
        except socket.gaierror as exc:
            raise ValueError("cannot resolve management hostname") from exc
        check(len(ips) == 1, "management hostname must resolve to one IPv4")
        endpoint = ips.pop()
    addr = str(ipaddress.IPv4Address(endpoint))
    suffix = site["host_suffix"]
    check(re.fullmatch("(?:-[a-z0-9-]{1,24})?", suffix), "host_suffix")
    internal = domain(site["internal_domain"])
    external = domain(site["external_domain"])
    check(internal != external, "distinct domains")
    names = {
        "-test.internal.example.org": suffix + "." + internal,
        "-test.external.example.org": suffix + "." + external,
        "internal.example.org": internal,
        "external.example.org": external,
        "192.0.2.229": addr,
    }
    for item in INPUTS:
        src = ROOT / item
        check(
            not src.is_symlink() and not any(x.is_symlink() for x in src.rglob("*")),
            item,
        )
        if src.is_file():
            shutil.copy2(src, OUT / item)
        else:
            shutil.copytree(
                src,
                OUT / item,
                ignore=shutil.ignore_patterns(
                    "__pycache__",
                    ".DS_Store",
                    ".ruff_cache",
                    ".pytest_cache",
                    "*.pyc",
                    "*.key",
                    "*.pem",
                    ".env*",
                    "secrets",
                    "*.whl",
                    "*.asc",
                    "id_ed25519*",
                    "variables.env",
                ),
            )
    from bootstrap.web_listeners import listeners
    for name, text in listeners(OUT / "bootstrap").items():
        write("bootstrap/" + name, text)
    for f in OUT.rglob("*"):
        check(not f.is_symlink(), str(f))
        if f.is_file() and "vendor" not in f.parts:
            text = f.read_text()
            pairs = {k: v for k, v in names.items() if k in text}
            if pairs:
                edit(f, pairs)
    a = cfg["authentik"]
    ldap = cfg["ldap"]
    reader = ldap["reader"]
    check(
        isinstance(reader, str) and len(reader) <= 31
        and re.fullmatch(r"CUBE_[A-Z0-9]+(?:_[A-Z0-9]+)*", reader)
        and reader not in {"CUBE_STATUS_READER", "CUBE_POSIX_ROLES", "CUBE_WEB_LOGOUT"},
        "invalid Cube LDAP service name",
    )
    edit("bootstrap/directory.py", {"CUBE_LDAP_READER": reader})
    slo = cfg["slo"]
    mapping = {
        "https://id" + suffix + "." + d: "https://portal" + suffix + "." + d + "/"
        for d in (internal, external)
    }
    edit(
        "brand/assets/portal.js",
        {
            'const home = location.origin.replace("://id-", "://portal-") + "/";': "const home = "
            + json.dumps(mapping if a["portal_home"] else {})
            + "[location.origin];"
        },
    )
    edit(
        "brand/denied.html",
        {
            f'client_id == "{k}"': f'client_id == "{word(a[k + "_client"])}"'
            for k in ("ai", "usage", "overleaf")
        },
    )
    auth = read(OUT / "auth.yml")
    services = auth["services"]
    bind = str(ipaddress.IPv4Address(a["listen_ip"]))
    services["server"]["ports"] = [f"{bind}:{a['port']}:9000"]
    for key, image in [
        ("postgresql", a["postgres_image"]),
        ("server", a["image"]),
        ("worker", a["image"]),
    ]:
        if image:
            services[key]["image"] = image
    for component in ("server", "worker"):
        services[component]["volumes"].append("./blueprints:/blueprints/cube")
    services["postgresql"].pop("env_file")
    services["postgresql"]["environment"]["TZ"] = a["timezone"]
    services["postgresql"]["command"] = [
        "postgres", "-c", "timezone=" + a["timezone"], "-c", "log_timezone=" + a["timezone"]
    ]
    values = dict(
        PG_DB=word(a["db_name"]), PG_USER=word(a["db_user"]), TZ=a["timezone"],
        AUTHENTIK_WEB__BASE_URL=f"https://id{suffix}.{internal}",
    )
    for k, filename in {
        "PG_PASS": a["db_password_file"],
        "AUTHENTIK_SECRET_KEY": a["secret_key_file"],
    }.items():
        if filename:
            values[k] = secret(filename)
    envfile(".env", values)
    for role, service in auth["services"].items():
        service["container_name"] = f"cube-sso-{requested['sso']}-{role}"
    write("auth.yml", yaml.safe_dump(auth, sort_keys=False))
    outpost = read(OUT / "ldap.yml")
    svc = outpost["services"]["ldap"]
    svc["env_file"] = ["ldap.env"]
    svc["environment"]["TZ"] = a["timezone"]
    svc["ports"] = [
        f"{ipaddress.IPv4Address(ldap['listen_ip'] or addr)}:{ldap['port']}:6636"
    ]
    if ldap["image"]:
        svc["image"] = ldap["image"]
    ca = ldap["ca_path"]
    if ca != "../ca.crt":
        path(ca)
    svc["volumes"] = [ca + ":/cube.crt:ro"]
    outpost["services"]["ldap"]["container_name"] = f"cube-sso-{requested['sso']}-ldap"
    write("ldap.yml", yaml.safe_dump(outpost, sort_keys=False))
    envfile(
        "ldap.env",
        {"AUTHENTIK_TOKEN": secret(ldap["token_file"])} if ldap["token_file"] else {},
    )
    edit("slo/cube-slo.service", {"/root/lab/guard": path(slo["credential_directory"])})
    clients = {
        k: secret(slo[k + "_token_file"])
        for k in ("console", "ai", "usage", "overleaf")
        if slo[k + "_token_file"]
    }
    if clients:
        check(
            "console" in clients and len(set(clients.values())) == len(clients),
            "distinct SLO clients including console",
        )
        write("credentials/slo-clients", json.dumps(clients))
    if slo["api_token_file"]:
        write("credentials/slo", secret(slo["api_token_file"]))


INPUTS = ["bootstrap", "wait_ready.py", "brand", "slo", "static-rotation.py", "auth.yml", "ldap.yml"]


def main():
    global OUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    target = (args.output or ROOT / "build").absolute()
    if any(target.resolve().is_relative_to((ROOT / item).resolve()) for item in INPUTS):
        parser.error("output in source tree")
    if not args.check and (target.exists() or target.is_symlink()):
        parser.error("choose a new output directory")
    try:
        cfg = read(args.config)
        cfg.setdefault("instances", {'sso': ''})
        if isinstance(cfg.get("authentik"), dict):
            cfg["authentik"].setdefault("portal_home", True)
        shape(cfg, read(ROOT / "config.example.yaml"))
        with tempfile.TemporaryDirectory(
            dir=None if args.check else target.parent
        ) as tmp:
            OUT = Path(tmp) / "release"
            OUT.mkdir()
            generate(cfg)
            if not args.check:
                OUT.rename(target)
    except (
        ValueError,
        TypeError,
        KeyError,
        OSError,
        yaml.YAMLError,
        RecursionError,
    ) as exc:
        parser.error(
            str(exc)
            if isinstance(exc, (ValueError, OSError))
            else "invalid YAML or configuration"
        )
    print("configuration OK" if args.check else target)


if __name__ == "__main__":
    main()

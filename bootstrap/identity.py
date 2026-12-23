import json
import os
import secrets
import subprocess
from pathlib import Path

import requests

H = Path(__file__).resolve().parents[2]


def api(path):
    r = requests.get(
        "https://" + os.environ["ID"] + "/api/v3/" + path,
        headers={"Authorization": "Bearer " + os.environ["AUTHENTIK_BOOTSTRAP_TOKEN"]},
        timeout=35,
        allow_redirects=False,
    )
    r.raise_for_status()
    return r.json()


def rows(path):
    return api(path + "/?page_size=200")["results"]


def sec(name):
    p = H / (name + ".secret")
    if not p.exists():
        p.write_text(secrets.token_hex(32))
    return p.read_text().strip()


def apply(name, entries):
    data = json.dumps(
        dict(version=1, metadata=dict(name="Cube " + name), entries=entries)
    )
    p = H / (name + ".log")
    with p.open("w") as f:
        subprocess.run(
            [
                "docker",
                "compose",
                "-p",
                "auth",
                "exec",
                "-T",
                "server",
                "sh",
                "-c",
                """set -e;umask 077; f=$(mktemp /blueprints/cube/init.XXXXXXXX.yaml);cat >"$f";rc=0; ak apply_blueprint "$f" || rc=$?;rm -f "$f";exit $rc""",
            ],
            cwd=H / "auth",
            input=data,
            text=True,
            stdout=f,
            stderr=f,
            check=True,
        )


def entry(model, lookup, attrs, **kw):
    return dict(model="authentik_" + model, identifiers=lookup, attrs=attrs, **kw)


def find(path, name):
    return next(r for r in rows(path) if r.get("name") == name)

"""Upgrade known Cube virtual hosts without copying any internal server onto wildcard 443."""
import argparse
from ipaddress import IPv4Address
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

INCLUDE = "include /etc/nginx/cube-web.inc;"


def update(text, names, address):
    parts = re.split(r"(?m)(?=^server\s*\{)", text)
    count = 0
    for i, part in enumerate(parts):
        host = re.search(r"(?m)^\s*server_name\s+(\S+);", part)
        if not host or host[1] not in names:
            continue
        count += 1
        match = re.search(r"(?m)^ listen "+re.escape(address)+r":443 ssl(?: default_server)?;$", part)
        if not match:
            raise ValueError("unexpected listener for "+host[1])
        marker = " set $cube_lan_address "+address+";\n "+INCLUDE
        if INCLUDE not in part:
            parts[i] = part[:match.end()]+"\n"+marker+part[match.end():]
        elif marker not in part:
            raise ValueError("check existing listener "+host[1])
    if count != 1:
        raise ValueError("expected one business host: "+str(names))
    return "".join(parts)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("address", type=IPv4Address)
    parser.add_argument("--id")
    parser.add_argument("--portal")
    parser.add_argument("--app", action="append", default=[])
    args = parser.parse_args()
    lab = Path("/root/lab")
    nginx = Path("/etc/nginx")
    conf = nginx/"conf.d"
    base = Path(__file__).parent
    edits = {nginx/"cube-web.inc":(base/"web.inc").read_text(),
             conf/"00-cube-web.conf":(base/"web-default.conf").read_text()}
    def include(path, name, template=False):
        edits[path] = update(path.read_text(), {name}, "@M@" if template else str(args.address))
    if args.id:
        include(conf/"cube.conf", args.id)
    if (lab/"id.template").exists():
        include(lab/"id.template","@ID@",True)
    if args.portal:
        include(conf/"internal.conf",args.portal)
        include(lab/"guard/internal.conf",args.portal)
        include(lab/"internal.template","@PORTAL@",True)
    for name in args.app:
        if not re.fullmatch("[a-z0-9-]+",name):
            parser.error("expected app folder name")
        include(conf/(name+".conf"),(lab/name/"host").read_text().strip())
    backup = Path(tempfile.mkdtemp(prefix="listeners-",dir=lab))
    print("Backup:",backup)
    saved = {}
    try:
        for path, text in edits.items():
            if path.is_symlink():
                raise ValueError("symlink: "+str(path))
            old = None
            if path.exists():
                old = backup/str(path).lstrip("/")
                old.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(path,old)
            saved[path] = old
            path.write_text(text)
        subprocess.run(["nginx","-t"],check=True)
        subprocess.run(["systemctl","restart","nginx"],check=True)
    except BaseException:
        for path, old in saved.items():
            if old:
                shutil.copy2(old,path)
            else:
                path.unlink(missing_ok=True)
        subprocess.run(["systemctl","start","nginx"])
        raise


if __name__ == "__main__":
    main()

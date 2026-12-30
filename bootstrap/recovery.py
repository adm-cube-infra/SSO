"""Install native recovery. Pass SMTP credentials on stdin, never in argv."""
import ipaddress
import json
import subprocess
import sys
from pathlib import Path


def configure(path, gateway=None):
    smtp = json.loads(Path(path).read_text())
    if smtp["mode"] == "sink":
        if not gateway or smtp.get("user") or smtp.get("password"):
            raise ValueError("测试收件箱需要指定内部网关且不得带凭据")
        smtp["host"] = str(ipaddress.IPv4Address(gateway))
    elif smtp["mode"] != "starttls" or gateway:
        raise ValueError("正式邮件服务需要使用 STARTTLS")
    code = Path(__file__).with_name("recovery_stage.py").read_text()
    subprocess.run(
        ["docker", "compose", "-p", "auth", "exec", "-T", "server", "python", "-c", code],
        cwd=Path(__file__).resolve().parents[2] / "auth",
        input=json.dumps(smtp), text=True, check=True,
    )


if __name__ == "__main__":
    configure(*sys.argv[1:])

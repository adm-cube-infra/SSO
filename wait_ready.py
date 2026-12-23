"""Check an authentik installation before directing users to it."""
import http.client
import json
import os
import sys
import time
from urllib.parse import urlsplit


def ready(origin, token):
    base = urlsplit(origin)
    if base.scheme != "https" or not base.hostname or base.username or base.path not in ("", "/"):
        raise ValueError("Expected an HTTPS origin")

    def get(path, authenticated=False):
        conn = http.client.HTTPSConnection(base.hostname, base.port, timeout=5)
        try:
            headers = {"Authorization": "Bearer " + token} if authenticated else {}
            conn.request("GET", path, headers=headers)
            response = conn.getresponse()
            return response.status, response.getheader("Location", ""), response.read()
        finally:
            conn.close()

    if get("/-/health/ready/")[0] != 200:
        return False
    code, target, _ = get("/flows/-/default/authentication/")
    flow = urlsplit(target)
    if code not in (302, 303, 307, 308) or not flow.path.startswith("/if/flow/"):
        return False
    if flow.netloc and flow.netloc != base.netloc:
        return False
    if get(flow.path)[0] != 200:
        return False
    if token:
        code, _, body = get("/api/v3/core/users/?username=akadmin", True)
        if code != 200 or not any(
            u.get("username") == "akadmin" and u.get("is_active") and u.get("is_superuser")
            for u in json.loads(body)["results"]
        ):
            return False
    return True


if __name__ == "__main__":
    origin = os.environ["AUTHENTIK_WEB__BASE_URL"]
    token = os.environ.get("AUTHENTIK_BOOTSTRAP_TOKEN")
    deadline = time.monotonic() + 360
    while time.monotonic() < deadline:
        try:
            if ready(origin, token):
                print("SSO login ready")
                sys.exit(0)
        except (OSError, http.client.HTTPException, json.JSONDecodeError):
            pass
        time.sleep(3)
    sys.exit("SSO login unavailable after 360s. Check the worker, default flow and bootstrap credentials.")

"""Private back channel for checking or ending one authenticated Cube ID session."""

import hmac, threading, time, socket, struct
import http.client
import json
import os
import socketserver
import ssl
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from uuid import UUID

credentials = Path(os.environ["CREDENTIALS_DIRECTORY"])
key = (credentials / "slo").read_text().strip()
clients = json.loads((credentials / "clients").read_text())


def api(method, path):
    conn = http.client.HTTPSConnection("192.0.2.229", context=ssl.create_default_context(), timeout=3)
    try:
        conn.request(
            method, "/api/v3/core/" + path, headers={"Authorization": "Bearer " + key}
        )
        response = conn.getresponse()
        if response.status == 404:
            return None
        if response.status != (204 if method == "DELETE" else 200):
            raise RuntimeError(response.status)
        return True if method == "DELETE" else json.load(response)
    finally:
        conn.close()


cache = Path("/var/lib/cube-check/sessions.json")
sessions = json.loads(cache.read_text()) if cache.exists() else {}
wake = threading.Event()
refresh_lock = threading.Lock()
ready = threading.Condition()


def publish(records):
    global sessions
    tmp = cache.with_suffix(".tmp")
    with tmp.open("w") as f:
        os.fchmod(f.fileno(), 0o600)
        json.dump(records, f)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(cache)
    with ready:
        sessions = records
        ready.notify_all()


def refresh():
    with refresh_lock:
        principals = json.loads(cache.with_name("grants.json").read_text())[
            "principals"
        ]
        records = {}
        page = 1
        while True:
            data = api("GET", f"authenticated_sessions/?page_size=200&page={page}")
            for entry in data["results"]:
                uid = principals.get(str(entry["user"]))
                if uid:
                    records[entry["uuid"]] = [
                        uid,
                        datetime.fromisoformat(entry["expires"]).timestamp(),
                    ]
            if page >= data["pagination"]["total_pages"]:
                break
            page += 1
        if records != sessions:
            publish(records)


def synchronize():
    delay = 30
    while True:
        wake.clear()
        try:
            refresh()
            delay = 30
        except Exception as exc:
            print("session sync pending", type(exc).__name__, flush=True)
            delay = 3
        wake.wait(delay)


def process(subject, sid, logout):
    if logout:
        with refresh_lock:
            path = f"authenticated_sessions/{sid}/"
            info = api("GET", path)
            if info is not None:
                user = api("GET", f"users/{int(info['user'])}/")
                if not user or user["uuid"] != subject or info["uuid"] != sid:
                    return 403
                api("DELETE", path)
            if sid in sessions:
                publish({k: v for k, v in sessions.items() if k != sid})
        return 204
    with ready:
        ready.wait_for(lambda: sid in sessions, timeout=1.5)
        row = sessions.get(sid)
        return 204 if row and row[0] == subject and row[1] > time.time() else 401


def instance_token(auth):
    import hashlib
    try:
        key=(credentials/"modules").read_bytes().strip()
        if len(key)<32:
            return False
        snapshot=json.loads(Path("/var/lib/cube-check/grants.json").read_bytes())
        return any(hmac.compare_digest(auth.encode(),("Bearer "+hmac.new(key,(app.get("keyRef",app["instance"])+":slo").encode(),hashlib.sha256).hexdigest()).encode()) for app in snapshot.get("instances",[]) if app["phase"]=="active")
    except (ValueError,OSError,KeyError):
        return False


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if (
            self.path == "/_refresh"
            and struct.unpack(
                "3i",
                self.connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12),
            )[1]
            == 0
        ):
            wake.set()
            self.send_response(202)
            self.end_headers()
            return
        code = 403
        token = self.headers.get("Authorization", "")
        if self.path == "/slo/list" and hmac.compare_digest(
            token.encode(), ("Bearer " + clients["console"]).encode()
        ):
            from urllib.parse import urlencode

            try:
                pk = int(self.headers["X-Cube-User"])
                page = int(self.headers["X-Cube-Page"])
                user = api("GET", f"users/{pk}/")
                if user and user["uuid"] == self.headers["X-Cube-Subject"]:
                    query = urlencode(
                        dict(user__username=user["username"], page=page, page_size=100)
                    )
                    result = api("GET", "authenticated_sessions/?" + query)
                    result["results"] = [
                        x for x in result["results"] if x["user"] == pk
                    ]
                    body = json.dumps(result).encode()
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
            except Exception:
                code = 503
        if self.path in ("/slo/check", "/slo/logout") and (instance_token(token) or any(
            hmac.compare_digest(token.encode(), ("Bearer " + v).encode())
            for v in clients.values()
            if v
        )):
            try:
                sub, sid = (
                    str(UUID(self.headers.get(k, "")))
                    for k in ("X-Cube-Subject", "X-Cube-Session")
                )
                code = process(sub, sid, self.path == "/slo/logout")
            except (ValueError, TypeError):
                code = 400
            except Exception as e:
                print("Session service error", type(e).__name__, flush=True)
                code = 503
        self.send_response(code)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    request_queue_size = 128


sock = Path("/var/lib/cube-check/slo.sock")
sock.unlink(missing_ok=True)
with Server(str(sock), Handler) as server:
    sock.chmod(0o666)
    threading.Thread(target=synchronize, daemon=True).start()
    server.serve_forever()

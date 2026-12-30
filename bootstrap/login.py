"""Show the existing password stage inside Cube ID's login form."""

import os

from identity import H, api, find, requests

FLOW = "default-authentication-flow"
IDENT = "default-authentication-identification"
PASSWORD = "default-authentication-password"


def bindings(path):
    page = 1
    while page:
        result = api(f"{path}/bindings/?page_size=200&page={page}")
        yield from result["results"]
        page = result["pagination"]["next"]


def request(method, path, status, **kwargs):
    response = requests.request(
        method, "https://" + os.environ["ID"] + "/api/v3/" + path,
        headers={"Authorization": "Bearer " + os.environ["AUTHENTIK_BOOTSTRAP_TOKEN"]},
        timeout=30, allow_redirects=False, **kwargs,
    )
    if response.status_code != status:
        raise RuntimeError(f"登录流程 {method} {path} 返回 {response.status_code}")
    return response


def configure_login(flow):
    target = flow["pk"]
    ident = find("stages/identification", IDENT)
    password = find("stages/password", PASSWORD)["pk"]
    active = [b for b in bindings("flows") if b["target"] == target]
    separate = [b for b in active if b["stage"] == password]
    inline = ident["password_stage"]
    if inline == password and not separate:
        return
    if (inline not in (None, password)
            or [f["pk"] for f in ident["flow_set"]] != [target]
            or [b["order"] for b in active if b["stage"] == ident["pk"]] != [10]
            or len(separate) != 1 or separate[0]["order"] != 20
            or any(10 < b["order"] < 20 for b in active)):
        raise ValueError("登录流程已自定义，请在 authentik 中核对识别和密码阶段")
    binding = separate[0]["pk"]
    for policy in bindings("policies"):
        if policy["target"] == binding and (
            (policy.get("policy_obj") or {}).get("name") != FLOW + "-password-stage"
            or policy["negate"] or not policy["enabled"]
        ):
            raise ValueError("独立密码阶段存在自定义策略，保留原绑定")
    backup = H / "login-before.yaml"
    if not backup.exists():
        export = request("GET", f"flows/instances/{FLOW}/export/", 200)
        if PASSWORD not in export.text or "entries:" not in export.text:
            raise RuntimeError("无法导出原登录流程")
        tmp = backup.with_suffix(".tmp")
        tmp.write_bytes(export.content)
        tmp.replace(backup)

    # Keep the original binding until the embedded password is confirmed.
    # An interrupted run can safely resume with both present.
    if inline is None:
        request("PATCH", f"stages/identification/{ident['pk']}/", 200,
                json={"user_fields": ident["user_fields"], "password_stage": password})
    if find("stages/identification", IDENT)["password_stage"] != password:
        raise RuntimeError("同页密码尚未生效，已保留独立密码阶段")
    request("DELETE", f"flows/bindings/{binding}/", 204)
    if any(b["target"] == target and b["stage"] == password for b in bindings("flows")):
        raise RuntimeError("独立密码阶段仍存在，请重新执行登录配置")

# Cube SSO 首次部署

从这里开始。SSO 和 Portal 共用管理主机，Portal 的目录服务调用 `auth-server-1`。Compute 仓库也提供管理机本身的 SSH 组件。此时无需在门户登记任何计算节点或 Web 应用。已有 authentik 实例先做备份并核对现有用户、组和 Provider，以下首装流程会配置 akadmin 的 POSIX 属性。

## 1. 管理机与域名

在管理节点 M 上以 root 使用 Bash。以下是一套从空白 Debian 13 amd64 开始的参考配置。示例保留端口、路径、LDAP 基准 DN 和服务名，替换地址及域名。先确认本地维护账号 `user` 可用。所有代码块按顺序在同一终端执行，断线后重新加载 `/root/lab/site`。文件和容器名与应用代码有关，首装完成后不要再次生成密钥或重建数据库。

```bash
set -euo pipefail
umask 022
apt-get update
apt-get install -y --no-install-recommends docker.io docker-cli docker-compose nginx postgresql python3-psycopg python3-venv python3-requests python3-yaml python3-jwt python3-cryptography python3-pil libnss-db libpam-sss libnss-sss sssd-ldap sssd-tools ldap-utils curl git ca-certificates openssl openssh-server sudo
systemctl enable --now docker postgresql nginx
umask 077
install -d -m700 /root/lab/{src,guard,auth,ldap}
cd /root/lab
cat >site <<'ENV'
export M=192.0.2.10 LAN=192.0.2.0/24
export IN=internal.example.org OUT=external.example.org SUFFIX=-demo
export ID=id${SUFFIX}.${IN} PORTAL=portal${SUFFIX}.${IN}
export BASE=/root/lab
ENV
# 先编辑 site，再加载
editor site
source ./site
for name in SSO Portal Compute; do
  git clone "https://github.com/adm-cube-infra/$name.git" "src/$name"
  cp "src/$name/config.example.yaml" "src/$name/config.yaml"
done
python3 - <<'PY'
import yaml,os
from pathlib import Path
for f in Path('src').glob('*/config.yaml'):
    cfg=yaml.safe_load(f.read_text())
    cfg['site'].update(management_ip=os.environ['M'], internal_domain=os.environ['IN'],
        external_domain=os.environ['OUT'], host_suffix=os.environ['SUFFIX'])
    if 'portal' in cfg:
        cfg['portal']['enrollment_network']=os.environ['LAN']
    f.write_text(yaml.safe_dump(cfg,allow_unicode=True))
PY
editor src/Portal/config.yaml
editor src/Compute/config.yaml
for name in SSO Portal Compute; do
  python3 "src/$name/configure.py" --config "$BASE/src/$name/config.yaml" --output "$BASE/cube-${name,,}"
done
```

在编辑器中把 Portal 的 `smtp` 填成可用的 SMTP 服务器、发信地址和密码文件的绝对路径，`portal.admin_email` 填管理员可收信地址。Compute 的 `ssh.recovery_user` 要与本地应急账号一致。留空初次引导使用的密钥路径，后面在机器上生成。只启用内网时也要填写不同的外网域名占位，不需要发布 DNS。使用无后缀的正式站点可设 `SUFFIX=''`。

先让 M、计算节点、浏览器及需要登录的容器解析内网域名。管理端和浏览器必须信任站点证书。把站点完整证书链和私钥放入 `/root/lab/web.crt`、`web.key`，覆盖 ID、Portal 及同机业务域名。另准备 `tls.crt`、`tls.key`、`ca.crt` 给管理 IP、LDAPS 和回环接收端使用，证书 SAN 应含 M 的 IP、ID 域名和 127.0.0.1。`ca.crt` 只放签发 CA 的公开证书。私钥只允许 root 读取，勿放在 Git 工作树。

## 2. 启动身份服务

```bash
cd /root/lab
chmod 600 web.key tls.key
chmod 644 ca.crt
install -m644 ca.crt /usr/local/share/ca-certificates/cube.crt
update-ca-certificates
cat >/root/lab/id.template <<'NGINX'
map $http_upgrade $cube_connection { default upgrade; "" close; }
server {
 listen @M@:443 ssl default_server;
 server_name @ID@;
 if ($host != @ID@) { return 421; }
 ssl_certificate /root/lab/web.crt;
 ssl_certificate_key /root/lab/web.key;
 access_log off;
 client_max_body_size 32m;
 location / {
 proxy_pass http://127.0.0.1:9000;
 proxy_http_version 1.1;
 proxy_set_header Host $http_host;
 proxy_set_header X-Forwarded-Proto https;
 proxy_set_header X-Forwarded-For $remote_addr;
 proxy_set_header Upgrade $http_upgrade;
 proxy_set_header Connection $cube_connection;
 proxy_buffer_size 32k;
 proxy_buffers 8 32k;
 }
}
NGINX
sed "s/@M@/$M/g;s/@ID@/$ID/g" id.template >/etc/nginx/conf.d/cube.conf
nginx -t && systemctl reload nginx
cd auth
test ! -e .env
mkdir -p blueprints data custom-templates certs
chown 1000:1000 blueprints data custom-templates
chmod 700 blueprints
cp ../cube-sso/auth.yml compose.yaml
sed -i '/^    - .\/data:/a\    - ./blueprints:/blueprints/cube' compose.yaml
cp ../cube-sso/.env .env
for k in PG_PASS AUTHENTIK_SECRET_KEY AUTHENTIK_BOOTSTRAP_PASSWORD AUTHENTIK_BOOTSTRAP_TOKEN; do
  grep -q "^$k=" .env || echo "$k=$(openssl rand -hex 32)" >>.env
done
chmod 600 .env
docker compose -p auth config --quiet
docker compose -p auth up -d
( set -a; source .env; set +a; python3 ../cube-sso/wait_ready.py )
cd ..
```

检查 `https://id<后缀>.<内网域名>/if/admin/`。首个用户名为 `akadmin`，密码在 `auth/.env` 的 `AUTHENTIK_BOOTSTRAP_PASSWORD`。若健康探针已通过但默认登录仍为 404，等待 worker 完成默认流程初始化。超时检查 `docker compose -p auth -f auth/compose.yaml logs --tail=100 worker server`。确认 UID/GID 21030 和门户管理的组号在目标主机上未被其他本地身份使用。

## 3. 注册门户、目录和会话管理

将下段保存到管理机。它使用运行中版本自带的 Blueprint 命令创建授权码客户端、会话声明、服务账号、组和 LDAP Outpost。从 Portal 渲染目录读取组清单。仅针对初始目录，已有同名资源时先核对归属。临时蓝图和日志含敏感内容，只能由受信任的管理员读取。

```bash
cd /root/lab
umask 077
cat >identity-init.py <<'PYCODE'
import json, os, sys, secrets, subprocess, requests
from pathlib import Path

H = Path("/root/lab")
sys.path.insert(0, str(H / "cube-portal/policy"))
import engine as e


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
                "bash",
                "-c",
                """cd /root/lab/auth && docker compose exec -T server sh -c 'set -e;umask 077; f=$(mktemp /blueprints/cube/init.XXXXXXXX.yaml);cat >"$f";ak apply_blueprint "$f"; rc=$?;rm -f "$f";exit $rc'""",
            ],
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


def build():
    owner = next(u for u in rows("core/users") if u["username"] == "akadmin")
    assert owner["is_superuser"]
    (H / "owner").write_text(owner["uuid"])
    flows = {r["slug"]: r["pk"] for r in rows("flows/instances")}
    shared = dict(invalidation_flow=flows["default-provider-invalidation-flow"])
    sign = next(
        r["pk"]
        for r in rows("crypto/certificatekeypairs")
        if "Self-signed" in r["name"]
    )
    scopes = [
        r["pk"]
        for r in rows("propertymappings/provider/scope")
        if r["scope_name"] in ("openid", "email", "profile")
    ]
    assert len(scopes) == 3
    urls = ["https://" + os.environ["PORTAL"] + "/oidc/callback"]
    roles = ["Cube status reader", "Cube POSIX membership bridge", "LDAP Search"]
    a = [
        entry(
            "rbac.role",
            dict(name=name),
            dict(
                permissions=["authentik_core.view_user", "authentik_core.view_group"]
                if i < 2
                else []
            ),
        )
        for i, name in enumerate(roles)
    ]
    a += [
        entry(
            "providers_oauth2.oauth2provider",
            dict(name="portal"),
            dict(
                authorization_flow=flows[
                    "default-provider-authorization-implicit-consent"
                ],
                grant_types=["authorization_code"],
                client_id="portal",
                client_secret=sec("portal"),
                redirect_uris=[
                    dict(
                        matching_mode="strict",
                        url=url,
                        redirect_uri_type="authorization",
                    )
                    for url in urls
                ],
                sub_mode="user_uuid",
                include_claims_in_id_token=True,
                signing_key=sign,
                property_mappings=scopes,
                **shared,
            ),
        ),
        entry(
            "crypto.certificatekeypair",
            dict(name="Cube TLS"),
            dict(
                certificate_data=(H / "tls.crt").read_text().strip() + "\n",
                key_data=(H / "tls.key").read_text().strip() + "\n",
            ),
        ),
    ]
    apply("providers", a)
    print("providers ready")
    roleids = [find("rbac/roles", r)["pk"] for r in roles]
    group_names = sorted(e.MANAGED - e.LOCAL_GROUPS)
    a = []
    for name in group_names:
        gid = e.GIDS.get(name, 31000 if name == "cube-compute" else None)
        a.append(
            entry(
                "core.group",
                dict(name=name),
                dict(attributes={"gidNumber": gid} if gid else {}),
                permissions=[
                    dict(permission="authentik_core." + p, role=roleids[1])
                    for p in ["add_user_to_group", "remove_user_from_group"]
                ],
            )
        )
    a.extend(
        [
            entry("core.group", dict(name=e.NATIVE), dict(is_superuser=True)),
            entry(
                "core.group",
                dict(name="primary-akadmin"),
                dict(attributes={"gidNumber": 21030}),
            ),
            entry(
                "core.user",
                dict(username="akadmin"),
                dict(
                    attributes={
                        **owner["attributes"],
                        "uidNumber": 21030,
                        "gidNumber": 21030,
                        "loginShell": "/bin/bash",
                    }
                ),
            ),
        ]
    )
    for i, u in enumerate(["cube-status-reader", "cube-posix-roles", "ldap-reader"]):
        a.append(
            entry(
                "core.user",
                dict(username=u),
                dict(
                    name=roles[i],
                    type="service_account",
                    roles=[roleids[i]],
                    **(dict(password=sec("reader")) if i == 2 else {}),
                ),
            )
        )
    a.append(
        entry(
            "core.application",
            dict(slug="portal"),
            dict(
                name="Cube Portal",
                meta_hide=True,
                provider=find("providers/oauth2", "portal")["pk"],
            ),
        )
    )
    a.append(
        entry(
            "providers_ldap.ldapprovider",
            dict(name="Lab LDAP"),
            dict(
                authorization_flow=flows["default-authentication-flow"],
                base_dn="dc=cube,dc=test",
                certificate=find("crypto/certificatekeypairs", "Cube TLS")["pk"],
                tls_server_name=os.environ["ID"],
                search_mode="direct",
                bind_mode="direct",
                **shared,
            ),
            permissions=[
                dict(
                    permission="authentik_providers_ldap.search_full_directory",
                    role=roleids[2],
                )
            ],
        )
    )
    apply(
        "directory-base",
        [{k: v for k, v in x.items() if k != "permissions"} for x in a],
    )
    apply("directory", a)
    print("directory ready")
    lp = find("providers/ldap", "Lab LDAP")["pk"]
    users = {r["username"]: r for r in rows("core/users")}
    a = [
        entry(
            "core.token",
            dict(identifier=u),
            dict(user=users[u]["pk"], expiring=False, intent="api"),
        )
        for u in ["cube-status-reader", "cube-posix-roles"]
    ]
    a += [
        entry(
            "core.application",
            dict(slug="ldap"),
            dict(name="Lab LDAP", provider=lp, meta_hide=True),
        ),
        entry(
            "policies_expression.expressionpolicy",
            dict(name="ldap access"),
            dict(
                expression='return request.user.username == "ldap-reader" or ak_is_group_member(request.user, name="cube-compute")'
            ),
        ),
    ]
    apply("apps", a)
    app = find("core/applications", "Lab LDAP")
    expr = find("policies/expression", "ldap access")
    apply(
        "outpost",
        [
            entry(
                "policies.policybinding",
                dict(target=app["pk"], order=0),
                dict(policy=expr["pk"]),
            ),
            entry(
                "outposts.outpost",
                dict(name="Lab LDAP"),
                dict(
                    type="ldap",
                    providers=[lp],
                    config=api("outposts/instances/default_settings/")["config"],
                ),
            ),
        ],
    )
    print("outpost ready")

    def token(u):
        return api("core/tokens/" + u + "/view_key/")["key"]

    groups = {
        g["name"]: g["pk"] for g in rows("core/groups") if g["name"] in group_names
    }
    assert len(groups) == len(group_names)
    (H / "posix").write_text(
        json.dumps(dict(groups=groups, token=token("cube-posix-roles")))
    )
    (H / "config").write_text(json.dumps(dict(token=token("cube-status-reader"))))
    (H / "ldap.env").write_text(
        "AUTHENTIK_TOKEN="
        + token(find("outposts/instances", "Lab LDAP")["token_identifier"])
        + "\n"
    )


build()
(H / "guard/owner").write_text((H / "owner").read_text())
(H / "native-group").write_text(find("core/groups", e.NATIVE)["pk"])
(H / "owner-email").write_text(
    next(u for u in rows("core/users") if u["username"] == "akadmin")["email"]
)

role = "Cube web session logout"
name = "cube-web-logout"
apply(
    "session-role",
    [
        entry(
            "rbac.role",
            dict(name=role),
            dict(
                permissions=[
                    "authentik_core.view_authenticatedsession",
                    "authentik_core.delete_authenticatedsession",
                    "authentik_core.view_user",
                ]
            ),
        ),
        entry(
            "providers_oauth2.scopemapping",
            dict(name="Cube web session"),
            dict(
                scope_name="openid",
                expression='return {"cube_session": str(token.session.uuid)} if token.session else {}',
            ),
        ),
    ],
)
scope = find("propertymappings/provider/scope", "Cube web session")
p = find("providers/oauth2", "portal")
apply(
    "session-user",
    [
        entry(
            "core.user",
            dict(username=name),
            dict(
                name=role,
                type="service_account",
                roles=[find("rbac/roles", role)["pk"]],
            ),
        ),
        entry(
            "providers_oauth2.oauth2provider",
            dict(name="portal"),
            dict(
                property_mappings=list(set(p["property_mappings"] + [scope["pk"]])),
                client_secret=sec("portal"),
            ),
        ),
    ],
)
u = next(r for r in rows("core/users") if r["username"] == name)
apply(
    "session-token",
    [
        entry(
            "core.token",
            dict(identifier=name),
            dict(user=u["pk"], intent="api", expiring=False),
        )
    ],
)

(H / "guard/slo").write_text(api("core/tokens/" + name + "/view_key/")["key"])

PYCODE
( set -a; source auth/.env; set +a; python3 identity-init.py )
install -m600 posix config guard/
install -m600 portal.secret guard/portal
install -m600 reader.secret reader
install -m600 ldap.env ldap/ldap.env
cp cube-sso/ldap.yml ldap/compose.yaml
cd ldap
docker compose -p ldap config --quiet
docker compose -p ldap create
cd ..
```

这里仅创建容器和网络。Portal 第二节配置管理 IP 的 HTTPS 入口后再启动 LDAP。核对 `guard/config`、`guard/posix`、`guard/slo`、`guard/portal` 和 `reader` 均非空。初始化完成后妥善保管启动令牌，切勿发送到应用主机。

## 4. 启动门户

继续 [Portal 安装](https://github.com/adm-cube-infra/Portal/blob/main/Deploy.md)，其中包含单点退出服务和完整反向代理。先通过内网完成网页登录、退出与邮箱验证，再配置可选公网。认证数据库在 auth 项目的 database 卷上，应用数据在 auth/data。更新时保留这些数据、密钥和原项目名，先备份，再执行 `cd /root/lab/auth && docker compose -p auth up -d`。不要重跑目录初始化。

## 5. 可选公网身份源

完成内网登录后，在 authentik 核对 akadmin 的真实邮箱并通过门户的邮箱验证流程更新，避免把默认占位邮箱用于 Access。需要外网的 Web 应用应在登记时填公网地址。先登记至少一个带公网地址的 AI 或 Usage，确保 `Cube Cloudflare lab grants` 已由应用注册创建。仅使用 SSH 时，先在 authentik 后台创建同名 OAuth2 Scope Mapping，Scope 为 `profile`，Expression 填两行 `return {` 和 `}`。

站点管理员将 Cloudflare 团队短名、独立的 OIDC client_id 和 client_secret_file 绝对路径写入 `src/Portal/config.yaml` 的 cloudflare 部分。用下列命令更新门户回调和创建 Access 客户端，只在此部署创建的目录上执行。保持原有 portal.secret 和身份初始化文件，脚本仅加载函数定义。

```bash
cd /root/lab
source site
umask 077
test -s guard/cloud-oidc || openssl rand -hex 32 >guard/cloud-oidc
# client_secret_file 填 /root/lab/guard/cloud-oidc
editor src/Portal/config.yaml
sed '/^build()$/,$d' identity-init.py >access-init.py
cat >>access-init.py <<'PY'
import yaml

cfg = yaml.safe_load((H / "src/Portal/config.yaml").read_text())["cloudflare"]
slug = cfg["client_id"]
team = cfg["team"]
f = Path(cfg["client_secret_file"])
assert f.is_file() and len(f.read_text().strip()) >= 32
a = []
for name in ["portal"]:
    p = find("providers/oauth2", name)
    uris = {r["url"] for r in p["redirect_uris"]}
    uris.update([u.replace(os.environ["IN"], os.environ["OUT"]) for u in uris])
    attrs = {
        k: p[k]
        for k in [
            "authorization_flow",
            "invalidation_flow",
            "signing_key",
            "grant_types",
            "property_mappings",
            "sub_mode",
            "include_claims_in_id_token",
        ]
    }
    attrs.update(
        client_id=name,
        client_secret=sec(name),
        redirect_uris=[
            dict(url=u, matching_mode="strict", redirect_uri_type="authorization")
            for u in sorted(uris)
        ],
    )
    a.append(entry("providers_oauth2.oauth2provider", dict(name=name), attrs))
rootcheck = 'request.user.is_active and request.user.is_superuser and request.user.type=="internal"'
expr = (
    "return {\n"
    + "".join(
        f'    "{k}": "allow" if ({rootcheck}) or (request.user.is_active and ak_is_group_member(request.user, name="cube-external-{n}")) else "deny",\n'
        for k, n in [("external_iam", "iam"), ("ssh_external_m", "m")]
    )
    + f'    "cube_native_admin": "allow" if {rootcheck} else "deny",\n'
    + "}"
)
expr = (
    expr[:-1]
    + "".join(
        "    " + l.strip() + "\n"
        for l in find("propertymappings/provider/scope", "Cube Cloudflare lab grants")[
            "expression"
        ].splitlines()
        if "external_" in l
    )
    + "}"
)
email = 'return {"email":request.user.email} if request.user.is_active and request.user.type=="internal" else {}'
for k, s, t in [("email", "email", email), ("grants", "profile", expr)]:
    a.append(
        entry(
            "providers_oauth2.scopemapping",
            dict(name="Cube Cloudflare lab " + k),
            dict(scope_name=s, expression=t),
        )
    )
apply("cfscopes", a)
attrs.update(
    client_id=slug,
    client_secret=f.read_text(),
    property_mappings=[
        r["pk"]
        for r in rows("propertymappings/provider/scope")
        if (r["scope_name"] == "openid" and r["name"] != "Cube web session")
        or r["name"].startswith("Cube Cloudflare lab ")
    ],
    redirect_uris=[
        dict(
            url="https://" + team + ".cloudflareaccess.com/cdn-cgi/access/callback",
            matching_mode="strict",
            redirect_uri_type="authorization",
        )
    ],
)
apply("cfauth", [entry("providers_oauth2.oauth2provider", dict(name=slug), attrs)])
apply(
    "cfapp",
    [
        entry(
            "core.application",
            dict(slug=slug),
            dict(
                name="Cube Access",
                provider=find("providers/oauth2", slug)["pk"],
                meta_hide=True,
            ),
        )
    ],
)

PY
( set -a;source auth/.env;set +a;python3 access-init.py )
```

确认授权回调只包含自己的团队 URL，OIDC 客户端使用授权码、签名和 PKCE。保留 `Cube Cloudflare lab grants` 的名称和字典结构，后续节点外网开关会更新它。继续 [Portal 公网配置](https://github.com/adm-cube-infra/Portal/blob/main/Deploy.md)。

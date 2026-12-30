# Cube SSO 首次部署

SSO 可独立运行，只需要本仓库。第一、二节提供 authentik、原生管理后台和 OIDC。第三节单独启用 LDAPS。计划部署 Cube 管理平台时，请在同一台 M 上完成三节并保留工作目录，然后进入 [Portal](https://github.com/adm-cube-infra/Portal/blob/main/Deploy.md)。

首装时确认 `ldap.reader` 与 SSO、Portal、Compute 三端一致，默认为 `CUBE_LDAP_READER`。自定义名称用 `CUBE_` 开头，后接大写英文字母或数字，允许用单个下划线分段，总长不超过 31。其余三个内置服务账号名称不可复用。旧环境的账号、策略和节点绑定不会随配置文件自动迁移。

## 1. 管理机与域名

提前添加内网管理名和 ID 名的 A 记录，每个名称指向管理机同一个内网 IPv4。下方示例对应 management-demo.internal.example.org 和 id-demo.internal.example.org。开发时可在 hosts 中配置。下方脚本使用已解析的管理名生成监听配置。只安装 SSO 且没有管理名解析时，将 site.management_ip 填为实际 IPv4 即可，脚本中相应使用 os.environ["M"]。内部证书包含管理名，无需为此添加公网解析。

在管理节点 M 上以 root 使用 Bash。以下是一套从空白 Debian 13（amd64 或 arm64）开始的参考配置。示例保留端口、路径、LDAP 基准 DN 和服务名，替换地址及域名。所有代码块按顺序在同一终端执行，断线后重新加载 `/root/lab/site`。文件和容器名与应用代码有关，首装完成后不要再次生成密钥或重建数据库。

```bash
set -euo pipefail
umask 022
apt-get update
apt-get install -y --no-install-recommends docker.io docker-cli docker-compose nginx python3-cryptography python3-requests python3-yaml ldap-utils curl git ca-certificates openssl
systemctl enable --now docker nginx
umask 077
install -d -m700 /root/lab/{src,auth,ldap}
cd /root/lab
cat >site <<'ENV'
export M=192.0.2.10 LAN=192.0.2.0/24
export IN=internal.example.org OUT=external.example.org SUFFIX=-demo
export MGMT=management${SUFFIX}.${IN} ID=id${SUFFIX}.${IN} PORTAL=portal${SUFFIX}.${IN}
export BASE=/root/lab
ENV
# 先编辑 site，再加载
editor site
source ./site
git clone https://github.com/adm-cube-infra/SSO.git src/SSO
cp src/SSO/config.example.yaml src/SSO/config.yaml
python3 - <<'PY'
from pathlib import Path
import os,yaml
f = Path("src/SSO/config.yaml")
cfg = yaml.safe_load(f.read_text())
cfg["site"].update(management_ip=os.environ.get("MGMT",os.environ["M"]), internal_domain=os.environ["IN"],
                   external_domain=os.environ["OUT"], host_suffix=os.environ["SUFFIX"])
f.write_text(yaml.safe_dump(cfg,allow_unicode=True))
PY
editor src/SSO/config.yaml
python3 src/SSO/configure.py --config "$BASE/src/SSO/config.yaml" --output "$BASE/cube-sso"
```

只安装 SSO 时，在渲染前设置 `authentik.portal_home: false`，登录后保留原生应用中心。接入门户后改为 `true`，重新渲染并更新品牌资源。默认直接从认证域名登录时进入同一网络的门户，应用发起的认证仍按原回调返回。

参考流程保留默认端口、数据库名和路径，站点参数在 `site` 中统一设置。只用内网时外网域名填写不同的占位值即可，正式站点允许 `SUFFIX=''`。初始化凭据路径留空时在 M 上生成。让主机和客户端能解析 ID 域名，把域名证书完整链和私钥分别放到 `/root/lab/web.crt`、`web.key`。浏览器和主机须信任签发 CA。后续安装门户时同一证书还需覆盖对应域名。

## 2. 启动身份服务

```bash
cd /root/lab
chmod 600 web.key
install -m644 cube-sso/bootstrap/web.inc /etc/nginx/cube-web.inc
install -m644 cube-sso/bootstrap/web-default.conf /etc/nginx/conf.d/00-cube-web.conf
cat >/root/lab/id.template <<'NGINX'
map $http_upgrade $cube_connection { default upgrade; "" close; }
server {
 listen @M@:443 ssl default_server;
 set $cube_lan_address @M@;
 include /etc/nginx/cube-web.inc;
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
cp ../cube-sso/.env .env
for k in PG_PASS AUTHENTIK_SECRET_KEY AUTHENTIK_BOOTSTRAP_PASSWORD AUTHENTIK_BOOTSTRAP_TOKEN; do
  grep -q "^$k=" .env || echo "$k=$(openssl rand -hex 32)" >>.env
done
chmod 600 .env
docker compose -p auth config --quiet
docker compose -p auth up -d
( set -a; source .env; set +a; python3 ../cube-sso/wait_ready.py )
cd /root/lab/auth
python3 ../cube-sso/bootstrap/instance.py --init
python3 ../cube-sso/bootstrap/pki.py signing
cd ..
( set -a; source auth/.env; set +a; python3 cube-sso/bootstrap/brand.py )
```

登录页应显示 Cube ID 标识和跟随系统、浅色、深色按钮。独立 SSO 也执行这一步。脚本更新默认品牌和流程标题，首次将原字段保存在 /root/lab/brand-before.json。已有自定义模板的站点请先备份 auth/custom-templates 和 nginx 配置。模板变化时会短暂重启 server。

默认登录页同时显示「邮箱或用户名」和「密码」。脚本先将原登录流程导出到 `/root/lab/login-before.yaml`，复用现有密码阶段及其认证后端，确认绑定生效后移除独立密码步骤。MFA 验证和用户登录阶段保留。若中途断开，重新执行品牌配置命令。若提示存在自定义策略或阶段，请在 authentik 管理后台复核原有条件，避免丢失自定义限制。

验收时分别用用户名和邮箱登录，确认一次提交即可进入目标应用或原有 MFA 挑战。需要恢复分步登录时，先恢复密码阶段及其原策略绑定，确认生效后再清空身份识别阶段的内嵌密码选项。再次运行本版本的品牌脚本会合并原厂分步流程。

品牌语言留空时，脚本将默认语言设为简体中文，保留已配置的品牌语言和个人偏好。登录页可手动切换语言。账号设置和修改密码的六个内置字段独立于翻译目录，脚本将原厂英文标签改为中文，清除与原标签重复的占位文字。这些字段和流程标题是固定文案，切换语言时仍显示中文。已有 `brand-before.json` 不会被覆盖，升级前请另外备份当前品牌、流程和提示字段。

用英文浏览器新建无痕窗口，首次加载和刷新均应直接显示 Cube ID 背景并默认使用简体中文。手动选择英语后检查登录控件语言。另用未指定个人语言的账号检查账号设置及修改密码表单，确认新密码和确认新密码两个字段可见，页面无流程检视器入口。

已有部署补装时更新源码并按第一节使用原配置重新渲染，保留原凭据。从 /root/lab 加载 `source ./site`，再执行上面最后一行。参考部署的内外网 ID 站点都会加载 /etc/nginx/cube-brand.inc。自定义反代需在对应 ID 站点包含该文件，确认 /static/cube/appearance.js 返回 JavaScript。

检查 `https://id<后缀>.<内网域名>/if/admin/`。首个用户名为 `akadmin`，密码在 `auth/.env` 的 `AUTHENTIK_BOOTSTRAP_PASSWORD`。若健康探针已通过但默认登录仍为 404，等待 worker 完成默认流程初始化。超时检查 `docker compose -p auth -f auth/compose.yaml logs --tail=100 worker server`。

用 akadmin 在原生后台创建 OAuth2/OIDC Provider 与应用，指定客户端、签名密钥、授权码流程、精确回调 URL 和 openid、email、profile 范围。访问 `https://ID域名/application/o/应用slug/.well-known/openid-configuration`，核对 issuer 与客户端配置，再从客户端发起登录。仅使用原生认证可在此结束。后续部署 Portal 时为它预留 `portal` 客户端和应用标识。

## 3. 独立启用 LDAPS

本节只适用于全新目录，创建独立读取账号 `CUBE_LDAP_READER`、证书、提供方、应用与 Outpost。默认仅允许读取账号绑定。单独使用时，在 authentik 中调整 `ldap access` 表达式以限定允许绑定的组。接入门户时 Portal 会接管该表达式，按节点授权同步成员。已有目录应先核对同名对象，勿覆盖自定义规则。

在管理机首次执行下方 init 命令生成 20 年根 CA 和 10 年 TLS。已有完整四个文件时只校验，缺件则停止。单独加密备份 ca.key、ca.crt、tls.crt 和 tls.key。证书 SAN 覆盖管理 IP、管理内网域名 MGMT、ID 域名及后续接收端使用的 127.0.0.1。`ca.crt` 仅含签发 CA 公钥证书。签发 CA 需声明关键扩展 `basicConstraints=CA:TRUE` 和 `keyUsage=keyCertSign,cRLSign`，部署前运行 `openssl verify -x509_strict -CAfile ca.crt tls.crt`，避免 Python 严格校验拒绝连接。管理 IP 的 HTTPS 入口仅放行本机和实际 LDAP 容器网段。对外只给受信任客户端开放 LDAPS 636。

```bash
set -euo pipefail
umask 077
cd /root/lab
source ./site
python3 /root/lab/cube-sso/bootstrap/pki.py init
chmod 600 tls.key
chmod 644 ca.crt
install -m644 ca.crt /usr/local/share/ca-certificates/cube.crt
update-ca-certificates
( set -a; source auth/.env; set +a; python3 cube-sso/bootstrap/directory.py )
install -m600 ldap.env ldap/ldap.env
cp cube-sso/ldap.yml ldap/compose.yaml
cd ldap
docker compose -p ldap config --quiet
docker compose -p ldap create
cd ..
cat >directory.template <<'NGINX'
server {
 listen @M@:443 ssl default_server;
 server_name @M@;
 allow @LDAP@;
 allow @M@; deny all;
 if ($host != @M@) { return 421; }
 ssl_certificate /root/lab/tls.crt;
 ssl_certificate_key /root/lab/tls.key;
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
ldapnet=$(docker network inspect ldap_default --format '{{(index .IPAM.Config 0).Subnet}}')
test -n "$ldapnet"
sed "s|@LDAP@|$ldapnet|g;s/@M@/$M/g" directory.template >/etc/nginx/conf.d/internal.conf
sed -i 's/443 ssl default_server;/443 ssl;/' /etc/nginx/conf.d/cube.conf
nginx -t
systemctl reload nginx
(cd ldap && docker compose -p ldap up -d)
for i in {1..60};do
  if timeout 5 openssl s_client -connect "$M:636" -verify_ip "$M" -verify_return_error </dev/null >/dev/null 2>&1;then break;fi
  sleep 2
done
timeout 5 openssl s_client -connect "$M:636" -verify_ip "$M" -verify_return_error </dev/null
ldapsearch -LLL -x -H "ldaps://$ID:636" -D 'cn=CUBE_LDAP_READER,ou=users,dc=cube,dc=test' -y reader.secret -b 'dc=cube,dc=test' '(cn=akadmin)' cn | grep -i '^cn: akadmin'
```

若启动失败，检查 `docker compose -p ldap -f ldap/compose.yaml logs --tail=80`、管理 IP 的 HTTPS 证书和 Docker 网段。网络重建后同步更新 internal.conf。不要重复执行初始化。备份 auth 的 PostgreSQL database 卷、data 目录、启动凭据和证书。升级先备份，保留同一 Compose 项目名。已完成的身份服务可以直接运行，也可以继续 [Portal 部署](https://github.com/adm-cube-infra/Portal/blob/main/Deploy.md)。

## 运行身份

初始化阶段使用 authentik 自带的 akadmin 和引导令牌。完成后，LDAP 使用 CUBE_LDAP_READER，Portal 读取目录使用 CUBE_STATUS_READER，组同步使用 CUBE_POSIX_ROLES，统一退出使用 CUBE_WEB_LOGOUT。后三个账号由 Portal 接入时创建。保留 authentik 自管的 outpost 身份。人员账号不承担运行凭据的职责。

若安装 Portal，先给另一名人员授予 IAM 超级管理员并在独立浏览器核对权限，再考虑停用引导账号。统一退出服务需要与 Portal 同版的 slo/server.py，以识别各实例的新密钥版本。安装后在门户的证书管理中轮换，勿单独重置一端的令牌。仅部署 SSO 时请自行管理 LDAP 绑定账号和各客户端。

## 实例身份与升级

独立 SSO 可在首次运行 configure.py 前填写 `instances.sso`。只接受完整 UUID，留空在首次渲染时生成。渲染结果 cube-sso/instance.json 保存期望值，运行时的真实 UUID 与安装密钥在 auth/cube-instance.json。文件只允许 root 读取，单独加密备份。数据库 cube_sso_identity 只保存 UUID 和校验值。Portal 首装时读取同一个身份。

全新安装已包含初始化步骤。旧版升级时先备份数据库，核对 Compose 项目和数据卷，按第一节重新渲染并更新 cube-sso。下面第一条命令仅用于首次登记这套已核实的旧库。日常升级和恢复只执行第二条。

```bash
cd /root/lab/auth
python3 ../cube-sso/bootstrap/instance.py --init
python3 ../cube-sso/bootstrap/instance.py
```

恢复时保留原数据库、auth/.env 和 auth/cube-instance.json。验证失败应检查备份配对，不能用新密钥覆盖旧标记。部署管理门户时另为 Portal 和管理节点各分配一个 UUID。

## 多网卡入口

首次启用前确认防火墙仅允许受信任的内网和虚拟网络访问 TCP 443。Web 站点同时监听管理地址及所有 IPv4 接口。在目标主机运行 configure.py 时，如内核启用 IPv6 且能绑定 IPv6 套接字，会额外生成 `[::]:443` 的站点和拒绝未知域名的默认监听。按需发布 ID、门户的 AAAA 记录，管理名仍只需内网 A 记录。IPv6 防火墙也应只允许目标网段。用 `curl -4`、`curl -6` 和浏览器分别确认登录回跳。额外网卡沿用内网域名、证书和回调，拒绝未知 SNI。LDAP、管理 IP 虚拟主机、节点接口和 Tunnel 不使用这个通配监听。客户端若通过 EasyTier 直连，使用内网登录规则，不能依赖公网 Access 拦截直连请求。不要在服务器上将管理域名改为客户端虚拟网地址。

已有独立 SSO 可以在加载站点环境后执行以下升级。脚本备份参考配置，执行 nginx -t 并重启 Nginx，适合维护窗口。已安装 Portal 的主机使用 Portal 手册中的完整命令。

```bash
cd /root/lab
source ./site
python3 cube-sso/bootstrap/web_listeners.py "$M" --id "$ID"
```

认证容器按 `cube-sso-<SSO UUID>-<组件>` 命名，四个组件为 `postgresql`、`server`、`worker` 和 `ldap`。重新渲染已有站点时须在 `instances.sso` 填入原 UUID。保留原 Compose 项目名 `auth` 和 `ldap`。

### 邮件找回密码

部署统一认证并完成品牌配置后，在管理机准备仅 root 可读的 SMTP JSON 文件。使用专用发件账号，保证 authentik 容器可以连接邮件服务器。以下内容为格式示例。

```json
{"mode":"starttls","host":"smtp.example.org","port":587,"sender":"cube@example.org","user":"cube@example.org","password":"REPLACE_ME"}
```

在运行目录执行，替换为实际文件路径。若已有相同格式的门户 SMTP 配置，可直接复用该文件。

```bash
cd /root/lab
python3 cube-sso/bootstrap/recovery.py /root/cube-smtp.json
```

脚本在 authentik 内部署原生流程 `cube-recovery`，更新登录入口。SMTP 数据由标准输入传入并保存在 authentik 邮件阶段，数据库与备份均须妥善保管。更换 SMTP 后重新执行。已有其他恢复流程时脚本停止，避免覆盖原配置。

用独立浏览器从登录页点击「忘记密码」，填写用户名或登记邮箱。确认一次性邮件链接后，已配置第二因素的账号仍须通过验证。新密码为 12 至 128 位，不能与用户名相同。成功后重新登录，原有 Cube ID 网页会话失效，SSH 连接与任务保留。邮箱填错或不可访问时联系管理员核实身份并更正邮箱。请在创建账号时核对收件地址，尤其是管理员账号。

### 禁止用户注册一次性恢复码

在 authentik 原生后台完成以下配置。此项不依赖全局自定义权限检查，不需要修改 authentik 源码。新装及升级后请核对。

1. 停用蓝图 `Default - Static MFA setup flow`，防止自动重新配置。
2. 将流程 `default-authenticator-static-setup` 的身份验证要求改为需要流程令牌（`require_token`），阻止从普通网页登录会话直接进入流程。
3. 在同名静态验证器阶段清空配置流程（`configure_flow`），使凭据注册菜单只提供动态验证码和通行密钥。
4. 用普通用户和超级管理员分别打开「账号设置 → 凭据 → 注册」，核对两项。访问旧配置链接应返回 404，直接访问旧流程应提示请求被拒绝。

以上配置只禁止新增。切换前请核查有无仅绑定恢复码的用户，先引导他们绑定其他验证方式。不要直接删除存量验证设备。

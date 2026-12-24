# Cube SSO

[使用 Cube Toolkit 部署](https://github.com/adm-cube-infra/Toolkit/blob/main/Management.md) · [门户接入与移除](https://github.com/adm-cube-infra/Docs/blob/main/deployment/toolkit.md)

Cube 使用独立服务账号完成目录查询、授权投影和统一退出。安装 Portal 后，可从门户轮换这些凭据。 详见[部署和维护指南](Deploy.md)。

[部署指南](Deploy.md) · SSO 可以独立提供认证与 LDAP。

## Cube 版本说明

成员从内网或外网进入应用时，浏览器会前往对应的 Cube ID 登录入口，认证成功后返回原应用。配合单点退出服务，在电脑上退出一个已接入的网页应用，可结束同一浏览器的关联登录，手机上的独立会话仍然保留。

[Cube Portal](https://github.com/adm-cube-infra/Portal) 管理角色与应用权限。部署时请核对两端的域名、主机名后缀和 OIDC 客户端配置。各应用使用各自的退出令牌。

## 组件概览

基于 authentik 的 Cube ID 认证配置、登录界面和浏览器单点退出服务。

- [auth.yml](auth.yml) 定义认证服务和 PostgreSQL，[ldap.yml](ldap.yml) 配置 LDAP Outpost。
- [brand](brand/) 保存登录流程、用户设置、拒绝访问页面和图标。
- [slo](slo/) 保存浏览器会话复核与单点退出服务，以及接入补丁。

## 部署配置

使用 Python 3.11 或更高版本和 PyYAML 6。首次配置时在当前仓库运行以下命令。

```sh
python3 -m pip install 'PyYAML>=6,<7'
install -m 600 config.example.yaml config.yaml
```

编辑 [示例](config.example.yaml) 的本地副本 `config.yaml`，然后执行以下检查和生成命令。

```sh
python3 configure.py --check
python3 configure.py
python3 -m unittest test_config
```

配置必须保留示例中的字段。重复键、未知键和非法端口会导致检查失败。生成器读取当前仓库的模板，输出到全新的 `build/`。后续发布可用 `--config 文件路径 --output 新目录`。输出包含部署所需的文件，生成操作不会安装软件、改动在线服务或覆盖旧目录。请使用生成目录中的配置和代码部署。带有密钥的输出目录仅限管理员读取，禁止提交到 Git。

### 认证服务部署

先在管理节点部署 SSO 和 Portal，其他应用可后续接入。`AUTHENTIK_WEB__BASE_URL` 从内网域名和后缀生成，首次启动前核对其与实际认证入口一致。

在生成目录中分别运行 `docker compose -p auth -f auth.yml config --quiet` 和 `docker compose -p ldap -f ldap.yml config --quiet`，确认后分别使用对应项目名和文件启动。首次启动前需要提供数据库密码、authentik 密钥和 LDAP Outpost 令牌。配置的密钥路径在生成机读取，空路径表示由部署环境另外提供。Auth 服务使用 `.env`，LDAP 单独使用 `ldap.env`。

品牌页面按内外域名生成门户跳转，拒绝页使用各服务的客户端 ID。将 `credentials/` 下生成的 slo、slo-clients 安装到 `slo.credential_directory`，按生成的 systemd 单元部署 SLO 服务。各应用需使用各自匹配的令牌。SSO 客户端、用户和登录流程仍在 authentik 管理。

## 集成环境

部署前请替换示例地址、域名和节点配置，单独提供密钥、证书与环境变量。跨服务安装脚本和现场运维资料由部署环境单独管理。

相关组件包括 [Usage](https://github.com/adm-cube-infra/Usage)、[Portal](https://github.com/adm-cube-infra/Portal)、[Compute](https://github.com/adm-cube-infra/Compute)。

### 首次启动检查

在管理节点上加载由部署生成的认证环境变量后，执行 `python3 wait_ready.py`。脚本按 `AUTHENTIK_WEB__BASE_URL` 检查健康端点、默认登录跳转和登录页面。提供 `AUTHENTIK_BOOTSTRAP_TOKEN` 时还会确认初始管理员已启用。首次启动期间，数据库迁移和默认登录流程可能在不同时间完成。检查成功后再开放门户和配置应用。

### 交给门户前的验收

1. 安装 Cube 登录主题，等待身份服务重启并完成就绪检查。用浏览器登录一次，确认能进入 authentik 用户界面。
2. 部署 LDAPS 时检查证书的 SAN 和签发 CA 的关键扩展。按 [部署指南](Deploy.md) 运行严格证书校验，再通过受信任的目录连接查询管理员。
3. 需要应用授权和会话管理时，在同一台管理机继续安装 [Portal](https://github.com/adm-cube-infra/Portal/blob/main/Deploy.md)。计算节点和业务应用可以随后按需接入。

### 内部证书

按 [Deploy.md](Deploy.md) 首装时生成 20 年内部 CA 和 10 年服务器证书。authentik 两张内置签名证书在初始化阶段沿用原密钥和数据库标识重新签发十年，避免改动 Provider 引用。Web 域名证书由 Nginx 单独维护。Portal 可选接入证书管理，独立 SSO 无需安装 Portal。

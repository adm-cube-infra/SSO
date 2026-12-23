# Cube SSO

基于 authentik 的 Cube ID 认证配置、登录界面和浏览器单点退出服务。

- [auth.yml](auth.yml) 定义认证服务和 PostgreSQL，[ldap.yml](ldap.yml) 配置 LDAP Outpost。
- [brand](brand/) 保存登录流程、用户设置、拒绝访问页面和图标。
- [slo](slo/) 保存浏览器会话复核与单点退出服务，以及接入补丁。

## 集成环境

部署前请替换示例地址、域名和节点配置，单独提供密钥、证书与环境变量。跨服务安装脚本和现场运维资料由部署环境单独管理。

相关组件包括 [Usage](https://github.com/adm-cube-infra/Usage)、[Portal](https://github.com/adm-cube-infra/Portal)、[Compute](https://github.com/adm-cube-infra/Compute)。

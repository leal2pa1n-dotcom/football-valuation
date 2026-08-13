# 部署到腾讯云轻量服务器（国内可直连）

把 Football Valuation 部署成**国内可访问的活数据库 + 完整前端**（不再只是快照）。

## 前提

- 一台腾讯云轻量应用服务器（Ubuntu 22.04 / Debian 11+，2核2G 起步即可）
- 服务器 80 端口已放行（轻量服务器防火墙 + 云安全组都要开 80）
- 有 root/sudo 权限

## 三步部署

### 1. 把代码传到服务器

```bash
# 服务器上执行（国内访问 GitHub 慢，建议用代理或 scp）
git clone https://github.com/leal2pa1n-dotcom/football-valuation.git
cd football-valuation
```

> 如果 git clone 太慢/失败，用本机 `scp -r` 或宝塔面板把项目整个上传到 `/opt/football-valuation`。

### 2. 一键部署

```bash
sudo bash deploy/deploy.sh
```

脚本自动完成：装依赖 → 建 PostgreSQL 库 → 装 Python 依赖 → 迁移建表 → 配 systemd 开机自启 → 配 Nginx 反向代理。

### 3. 访问

```
http://<服务器公网IP>/             # 活数据 + 完整前端
http://<服务器公网IP>/export.html  # 静态快照
```

## 部署后

### 导入数据（可选，需要配 API key）

```bash
cd /opt/football-valuation
# 把 API key 填进 .env，然后：
.venv/bin/python -m etl.import_leagues --priority A --season 2024 --limit 4 --skip-imported
.venv/bin/python -m etl.export_static   # 更新静态快照
```

### 常用运维命令

```bash
systemctl status football-valuation     # 看服务状态
journalctl -u football-valuation -f     # 看日志
systemctl restart football-valuation    # 重启
```

### 数据迁移到服务器

本地 PostgreSQL 的数据想搬上服务器：

```bash
# 本地导出
pg_dump -h localhost -U postgres football_valuation > backup.sql

# 服务器导入
.venv/bin/python -m db.migrate
sudo -u postgres psql football_valuation < backup.sql
```

## 备注

- 数据源 API（API-Football / Sportmonks）在服务器上导入时也可能需要代理（国内访问不稳），但**浏览已导入的数据不需要任何外网**。
- 生产环境建议加 HTTPS（certbot 免费证书，或腾讯云 CDN 套 https）。

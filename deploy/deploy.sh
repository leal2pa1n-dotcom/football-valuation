#!/usr/bin/env bash
# =============================================================================
# Football Valuation —— 一键部署到腾讯云轻量服务器 (Ubuntu 22.04+ / Debian 11+)
#
# 用法：把项目传到服务器后，在项目根目录执行：
#     sudo bash deploy/deploy.sh
#
# 部署内容：
#   1) 系统依赖 (Python 3.11+ / PostgreSQL / Nginx)
#   2) 项目 + 虚拟环境 + 依赖
#   3) PostgreSQL 数据库 + 用户 + 迁移
#   4) systemd 开机自启服务 (uvicorn 绑定 0.0.0.0:8000)
#   5) Nginx 反向代理 (80 → 8000)
#
# 完成后：http://<服务器公网IP>/ 即可访问（国内直连，无需 VPN）
# =============================================================================

set -euo pipefail

APP_DIR="/opt/football-valuation"
REPO_URL="https://github.com/leal2pa1n-dotcom/football-valuation.git"
DB_NAME="football_valuation"
DB_USER="football"
DB_PASSWORD="$(openssl rand -hex 16)"
PYTHON_BIN="python3"

log() { echo -e "\n\033[1;32m[+] $1\033[0m"; }
warn() { echo -e "\033[1;33m[!] $1\033[0m"; }

# ── 0. 必须在 root 下运行 ─────────────────────────────────────────────────────
if [[ $EUID -ne 0 ]]; then
    echo "请用 sudo bash deploy/deploy.sh 运行"
    exit 1
fi

# ── 1. 系统依赖 ──────────────────────────────────────────────────────────────
log "1/6 安装系统依赖 (Python / PostgreSQL / Nginx) ..."
apt-get update -y
apt-get install -y python3 python3-venv python3-pip python3-dev \
                   postgresql postgresql-contrib git nginx curl

# ── 2. 拉取项目 ──────────────────────────────────────────────────────────────
log "2/6 拉取项目代码 ..."
if [[ -f "$APP_DIR/config/leagues.json" ]]; then
    echo "  代码已存在，跳过 clone ..."
elif [[ -d "$APP_DIR/.git" ]]; then
    echo "  已存在，执行 git pull ..."
    (cd "$APP_DIR" && git pull || true)
else
    # 国内访问 GitHub 慢：若克隆失败，改用手动 scp 上传项目到 $APP_DIR
    if ! git clone "$REPO_URL" "$APP_DIR"; then
        warn "git clone 失败（国内访问 GitHub 慢）。请手动把项目上传到 $APP_DIR 后重新运行本脚本。"
        exit 1
    fi
fi
cd "$APP_DIR"

# ── 3. 虚拟环境 + 依赖 ───────────────────────────────────────────────────────
log "3/6 创建虚拟环境并安装依赖 ..."
$PYTHON_BIN -m venv .venv
# 国内服务器用清华镜像，避免直连 PyPI 超时
PIP_MIRROR="https://pypi.tuna.tsinghua.edu.cn/simple"
.venv/bin/pip install -i "$PIP_MIRROR" --upgrade pip
.venv/bin/pip install -i "$PIP_MIRROR" -r requirements.txt

# ── 4. PostgreSQL 数据库 + 用户 ──────────────────────────────────────────────
log "4/6 配置 PostgreSQL 数据库 ..."
sudo -u postgres psql -tc "SELECT 1 FROM pg_roles WHERE rolname='$DB_USER'" | grep -q 1 || \
    sudo -u postgres psql -c "CREATE USER $DB_USER WITH PASSWORD '$DB_PASSWORD';"
sudo -u postgres psql -tc "SELECT 1 FROM pg_database WHERE datname='$DB_NAME'" | grep -q 1 || \
    sudo -u postgres createdb -O "$DB_USER" "$DB_NAME"

# ── 5. 生成 .env ─────────────────────────────────────────────────────────────
log "5/6 生成 .env 配置 ..."
cat > .env <<EOF
# Database
DB_HOST=localhost
DB_PORT=5432
DB_NAME=$DB_NAME
DB_USER=$DB_USER
DB_PASSWORD=$DB_PASSWORD

# Data sources (填你自己的 key；不填也能浏览已导入的数据)
API_FOOTBALL_KEY=
SPORTMONKS_API_TOKEN=
FOOTBALL_DATA_TOKEN=
DEEPSEEK_API_KEY=
DEEPSEEK_MODEL=deepseek-v4-pro
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_THINKING=disabled

# API server
API_HOST=0.0.0.0
API_PORT=8000
EOF
chmod 600 .env
echo "  数据库密码已写入 .env（如需修改：$DB_PASSWORD）"

# ── 6. 迁移 + 生成静态快照 ───────────────────────────────────────────────────
log "6/6 初始化数据库表 + 生成静态快照 ..."
.venv/bin/python -m db.migrate
.venv/bin/python -m etl.export_static || warn "export_static 失败（可能无数据，忽略）"

# ── systemd 服务 ─────────────────────────────────────────────────────────────
log "配置 systemd 开机自启服务 ..."
cat > /etc/systemd/system/football-valuation.service <<EOF
[Unit]
Description=Football Valuation API
After=network.target postgresql.service

[Service]
WorkingDirectory=$APP_DIR
ExecStart=$APP_DIR/.venv/bin/uvicorn api.main:app --host 0.0.0.0 --port 8000
Restart=always
RestartSec=3
Environment=PATH=$APP_DIR/.venv/bin:/usr/local/bin:/usr/bin:/bin

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now football-valuation.service

# ── Nginx 反向代理 ───────────────────────────────────────────────────────────
log "配置 Nginx 反向代理 (80 → 8000) ..."
cat > /etc/nginx/sites-available/football-valuation <<'EOF'
server {
    listen 80;
    server_name _;

    client_max_body_size 20m;

    # 静态快照（数据内嵌版，可单独访问/下载）
    location = /export.html {
        root /opt/football-valuation;
    }

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
EOF
ln -sf /etc/nginx/sites-available/football-valuation /etc/nginx/sites-enabled/
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx

# ── 完成 ─────────────────────────────────────────────────────────────────────
IP=$(curl -s ifconfig.me || echo "<你的公网IP>")
log "部署完成！"
echo "  访问地址：  http://$IP/             （活数据 + 完整前端）"
echo "  静态快照：  http://$IP/export.html  （数据内嵌版）"
echo "  数据库密码： $DB_PASSWORD（已存在 .env）"
echo "  查看服务：  systemctl status football-valuation"
echo "  查看日志：  journalctl -u football-valuation -f"
echo ""
warn "下一步（可选）："
echo "  1. 导入数据： cd $APP_DIR && .venv/bin/python -m etl.import_leagues --priority A --season 2024 --limit 4 --skip-imported"
echo "  2. 重新生成快照： .venv/bin/python -m etl.export_static"
echo "  3. 配置 HTTPS：可申请免费证书（certbot）或直接用腾讯云 CDN 套 https"

#!/bin/bash
# DeployHub Setup Script
# Installs and configures our self-hosted Vercel/Railway alternative
# Run this on your VPS or home server

set -e

echo "=== DeployHub Setup ==="
echo "Setting up self-hosted deployment platform..."

# --- Install dependencies ---
echo ""
echo "[1/6] Installing system dependencies..."

# Detect package manager
if command -v apt-get &> /dev/null; then
    sudo apt-get update
    sudo apt-get install -y nginx docker.io docker-compose python3 python3-pip python3-venv git curl
elif command -v dnf &> /dev/null; then
    sudo dnf install -y nginx docker docker-compose python3 python3-pip git curl
elif command -v pacman &> /dev/null; then
    sudo pacman -S --noconfirm nginx docker docker-compose python python-pip git curl
elif command -v apk &> /dev/null; then
    sudo apk add nginx docker docker-compose python3 py3-pip git curl
else
    echo "Unknown package manager. Install manually: nginx docker python3 python3-pip git"
    exit 1
fi

# --- Create directories ---
echo ""
echo "[2/6] Creating directories..."
sudo mkdir -p /var/deployhub/{deployments,projects,logs}
sudo mkdir -p /etc/deployhub
sudo mkdir -p /var/log/deployhub

# --- Install Python deps ---
echo ""
echo "[3/6] Installing Python dependencies..."
python3 -m venv /opt/deployhub/venv
/opt/deployhub/venv/bin/pip install fastapi uvicorn pydantic

# --- Create systemd service ---
echo ""
echo "[4/6] Creating systemd service..."
sudo tee /etc/systemd/system/deployhub.service > /dev/null << 'EOF'
[Unit]
Description=DeployHub - Self-hosted deployment platform
After=network.target docker.service

[Service]
Type=simple
User=root
WorkingDirectory=/opt/deployhub
ExecStart=/opt/deployhub/venv/bin/uvicorn server:app --host 0.0.0.0 --port 8000
Restart=always
RestartSec=5
Environment=DEPLOYMENTS_DIR=/var/deployhub/deployments
Environment=PROJECTS_DIR=/var/deployhub/projects
Environment=DOMAIN_BASE=localhost
Environment=SERVER_IP=localhost
Environment=GITHUB_WEBHOOK_SECRET=

[Install]
WantedBy=multi-user.target
EOF

# --- Configure Nginx ---
echo ""
echo "[5/6] Configuring Nginx..."
sudo tee /etc/nginx/sites-available/deployhub > /dev/null << 'EOF'
server {
    listen 80;
    server_name deploy.localhost;

    # Dashboard UI
    location / {
        root /opt/deployhub/frontend/dist;
        try_files $uri $uri/ /index.html;
    }

    # API proxy
    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_cache_bypass $http_upgrade;
    }
}
EOF

sudo ln -sf /etc/nginx/sites-available/deployhub /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx || true

# --- Start services ---
echo ""
echo "[6/6] Starting services..."
sudo systemctl daemon-reload
sudo systemctl enable deployhub
sudo systemctl start deployhub
sudo systemctl enable docker
sudo systemctl start docker
sudo systemctl enable nginx
sudo systemctl start nginx

echo ""
echo "=== DeployHub is running! ==="
echo ""
echo "Dashboard: http://YOUR_SERVER_IP:8000"
echo "API:       http://YOUR_SERVER_IP:8000/api/health"
echo ""
echo "Next steps:"
echo "1. Point your domain DNS to this server"
echo "2. Set GITHUB_WEBHOOK_SECRET in /etc/systemd/system/deployhub.service"
echo "3. Configure GitHub webhooks to http://YOUR_SERVER_IP:8000/api/webhook/github"
echo "4. Run: sudo systemctl restart deployhub"

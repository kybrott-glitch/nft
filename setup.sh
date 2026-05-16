#!/bin/bash
# setup.sh — Run this on your VPS to install and start the bot as a service

set -e

BOT_DIR="$(cd "$(dirname "$0")" && pwd)"
SERVICE_NAME="ton-nft-bot"
PYTHON=$(which python3)

echo "=== TON NFT Bot Setup ==="
echo "Bot directory: $BOT_DIR"

# 1. Install dependencies
echo ""
echo "[1/4] Installing Python dependencies..."
pip3 install -r "$BOT_DIR/requirements.txt" --quiet

# 2. Check .env
if [ ! -f "$BOT_DIR/.env" ]; then
  cp "$BOT_DIR/.env.example" "$BOT_DIR/.env"
  echo ""
  echo "⚠️  Created .env from template. EDIT IT NOW before continuing:"
  echo "    nano $BOT_DIR/.env"
  echo ""
  echo "Then re-run this script."
  exit 1
fi

# 3. Install systemd service
echo "[2/4] Installing systemd service..."
cat > /etc/systemd/system/${SERVICE_NAME}.service << EOF
[Unit]
Description=TON NFT Telegram Bot
After=network.target

[Service]
Type=simple
User=$(whoami)
WorkingDirectory=${BOT_DIR}
ExecStart=${PYTHON} ${BOT_DIR}/bot.py
Restart=always
RestartSec=10
EnvironmentFile=${BOT_DIR}/.env
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF

# 4. Enable and start
echo "[3/4] Enabling service..."
systemctl daemon-reload
systemctl enable ${SERVICE_NAME}
systemctl restart ${SERVICE_NAME}

echo ""
echo "[4/4] Done!"
echo ""
echo "=== Bot Status ==="
systemctl status ${SERVICE_NAME} --no-pager -l

echo ""
echo "Useful commands:"
echo "  View logs:    journalctl -u ${SERVICE_NAME} -f"
echo "  Stop bot:     systemctl stop ${SERVICE_NAME}"
echo "  Restart bot:  systemctl restart ${SERVICE_NAME}"
echo "  Status:       systemctl status ${SERVICE_NAME}"

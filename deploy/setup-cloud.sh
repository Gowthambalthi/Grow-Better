#!/usr/bin/env bash
# ==============================================================================
# deploy/setup-cloud.sh — 1-Click Cloud VPS Setup for Grow-Better / OpenAlgo
#
# Supported OS: Ubuntu 22.04 LTS / 24.04 LTS, Debian 12
# Recommended: Oracle Cloud Free Tier (Mumbai) or AWS EC2 (Mumbai ap-south-1)
# ==============================================================================

set -e

echo "=========================================================="
echo "🚀 Setting up Grow-Better Live Trading Server (24/7 PM2)"
echo "=========================================================="

# 1. Update OS packages
sudo apt update -y && sudo apt upgrade -y
sudo apt install -y curl git build-essential ufw python3 python3-pip

# 2. Install Node.js 22.x LTS
if ! command -v node &> /dev/null || [[ $(node -v) != v22* ]]; then
    echo "📦 Installing Node.js 22 LTS..."
    curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
    sudo apt install -y nodejs
fi

echo "✅ Node.js version: $(node -v)"
echo "✅ NPM version: $(npm -v)"

# 3. Install PM2 process manager globally
sudo npm install -g pm2

# 4. Navigate to application directory
REPO_DIR="$HOME/openalgo"
if [ ! -d "$REPO_DIR" ]; then
    echo "📥 Cloning Grow-Better repository..."
    git clone https://github.com/Gowthambalthi/Grow-Better.git "$REPO_DIR"
fi

cd "$REPO_DIR"

# 5. Install application dependencies
echo "📦 Installing dependencies..."
npm install

# 6. Check .env configuration
if [ ! -f ".env" ]; then
    echo "⚠️ .env file not found. Creating placeholder..."
    cat << 'EOF' > .env
PORT=4000
NODE_ENV=production
GB_TICK_CAPTURE=1
GB03_SIDES=short

ANGEL_ENABLED=true
ANGEL_API_KEY=YOUR_ANGEL_API_KEY
ANGEL_CLIENT_CODE=YOUR_ANGEL_CLIENT_CODE
ANGEL_PASSWORD=YOUR_ANGEL_PASSWORD_OR_PIN
ANGEL_TOTP_SECRET=YOUR_ANGEL_TOTP_SECRET
ANGEL_BASE_URL=https://apiconnect.angelone.in
EOF
    echo "❗ IMPORTANT: Please edit $REPO_DIR/.env with your real Angel One credentials."
fi

# 7. Configure firewall
sudo ufw allow 22/tcp || true
sudo ufw allow 4000/tcp || true
sudo ufw --force enable || true

# 8. Start with PM2
echo "🚀 Starting 24/7 trading daemon..."
pm2 delete growbetter-live || true
pm2 start ecosystem.config.js
pm2 save

# 9. Configure auto-start on reboot
sudo env PATH=$PATH:/usr/bin pm2 startup systemd -u $USER --hp $HOME || true

# 10. Fetch Public IP
PUBLIC_IP=$(curl -s https://api.ipify.org || echo "Could not determine public IP")

echo "=========================================================="
echo "🎉 SUCCESS: Grow-Better is running 24/7 in the background!"
echo "=========================================================="
echo "📍 Server Public IP: $PUBLIC_IP"
echo "🌐 Live Dashboard:  http://$PUBLIC_IP:4000"
echo "⚙️ PM2 Status:      pm2 status"
echo "📜 Live Logs:       pm2 logs growbetter-live"
echo ""
echo "👉 NEXT STEP FOR ANGEL ONE:"
echo "   Go to https://smartapi.angelbroking.com"
echo "   Open your App settings, and set the Server IP to: $PUBLIC_IP"
echo "=========================================================="

#!/usr/bin/env bash
# ==============================================================================
# Grow Better / OpenAlgo — 24/7 Cloud VPS Auto-Deploy Script
# Designed for Ubuntu 22.04 / 24.04 LTS (AWS Mumbai, DigitalOcean, Hetzner, etc.)
# ==============================================================================

set -e

echo "=============================================================================="
echo "🚀 Starting Grow Better 24/7 Cloud VPS Deployment..."
echo "=============================================================================="

# 1. Update system packages
echo "📦 Updating system packages..."
sudo apt-get update -y
sudo apt-get install -y curl git build-essential python3 ufw

# 2. Install Node.js 20 LTS
if ! command -v node &> /dev/null || [[ $(node -v | cut -d'.' -f1) != "v20" ]]; then
    echo "📦 Installing Node.js 20 LTS..."
    curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
    sudo apt-get install -y nodejs
fi

echo "✅ Node.js $(node -v) and npm $(npm -v) are ready."

# 3. Install PM2 globally
echo "📦 Installing PM2 process manager..."
sudo npm install -g pm2

# 4. Install Project Dependencies
echo "📦 Installing npm dependencies..."
npm install --omit=dev

# 5. Check or create .env file
if [ ! -f .env ]; then
    echo "⚠️  No .env file found. Creating template .env..."
    cat << 'EOF' > .env
PORT=4000
NODE_ENV=production
GB_TICK_CAPTURE=1
GB03_SIDES=short

# Angel One Credentials
ANGEL_ENABLED=true
ANGEL_API_KEY=your_api_key_here
ANGEL_CLIENT_CODE=your_client_code_here
ANGEL_PASSWORD=your_pin_here
ANGEL_TOTP_SECRET=your_totp_secret_here

# Telegram Alerts (Optional)
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
EOF
    echo "❗ Created .env template. Please edit with your Angel One credentials: nano .env"
fi

# 6. Configure Firewall (allow SSH, HTTP, HTTPS, Port 4000)
echo "🔒 Configuring UFW Firewall..."
sudo ufw allow 22/tcp
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw allow 4000/tcp
sudo ufw --force enable

# 7. Start the Trading Engine with PM2
echo "⚙️ Starting Grow Better 24/7 Engine via PM2..."
pm2 delete growbetter-live 2>/dev/null || true
pm2 start ecosystem.config.js
pm2 save

echo ""
echo "=============================================================================="
echo "🎉 SUCCESS! Grow Better is now running 24/7 in the cloud with PM2!"
echo "=============================================================================="
echo "👉 Check live status:  pm2 status"
echo "👉 Check live logs:    pm2 logs growbetter-live"
echo "👉 Restart server:     pm2 restart growbetter-live"
echo "👉 Stop server:        pm2 stop growbetter-live"
echo "👉 Enable boot start:  sudo env PATH=\$PATH:/usr/bin pm2 startup systemd -u \$USER --hp \$HOME && pm2 save"
echo "=============================================================================="

/**
 * scripts/watch-telegram.js
 * 
 * Listens for the user's /start message on @GBTerminalAlertsBot.
 * Automatically saves the chat ID and sends a confirmation test message!
 */
const axios = require('axios');
const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..');
const ENV_PATH = path.join(ROOT, '.env');
const SETTINGS_PATH = path.join(ROOT, 'data', 'notification_settings.json');

const BOT_TOKEN = '8886769745:AAFE2sx7vv-peheZJBxxjlyMfG-rVv5c0nA';

async function watch() {
  console.log('🤖 Waiting for you to send /start or any message to @GBTerminalAlertsBot on Telegram...');
  console.log('👉 Open Telegram and click: https://t.me/GBTerminalAlertsBot\n');

  let attempts = 0;
  const maxAttempts = 600; // 30 minutes (every 3 seconds)

  while (attempts < maxAttempts) {
    attempts++;
    try {
      const res = await axios.get(`https://api.telegram.org/bot${BOT_TOKEN}/getUpdates?offset=-5`, { timeout: 4000 });
      if (res.data && res.data.ok && Array.isArray(res.data.result) && res.data.result.length > 0) {
        const last = res.data.result[res.data.result.length - 1];
        const chatId = last.message?.chat?.id || last.my_chat_member?.chat?.id;
        const senderName = last.message?.from?.first_name || 'Trader';

        if (chatId) {
          console.log(`\n🎉 DETECTED! Chat ID: ${chatId} (${senderName})`);

          // 1. Update .env
          let envContent = fs.readFileSync(ENV_PATH, 'utf8');
          if (envContent.includes('TELEGRAM_CHAT_ID=')) {
            envContent = envContent.replace(/TELEGRAM_CHAT_ID=.*/, `TELEGRAM_CHAT_ID=${chatId}`);
          } else {
            envContent += `\nTELEGRAM_CHAT_ID=${chatId}\n`;
          }
          fs.writeFileSync(ENV_PATH, envContent, 'utf8');
          console.log('✅ Updated .env with TELEGRAM_CHAT_ID');

          // 2. Update data/notification_settings.json
          let settings = {};
          if (fs.existsSync(SETTINGS_PATH)) {
            settings = JSON.parse(fs.readFileSync(SETTINGS_PATH, 'utf8'));
          }
          settings.botToken = BOT_TOKEN;
          settings.chatId = String(chatId);
          settings.enabled = true;
          fs.writeFileSync(SETTINGS_PATH, JSON.stringify(settings, null, 2), 'utf8');
          console.log('✅ Updated notification_settings.json');

          // 3. Send immediate welcome test alert
          const welcomeMsg = `🚀 <b>GB Terminal Live Alert Connected!</b>\n\n` +
            `Hello ${senderName}! Your automated trading alerts are now linked.\n\n` +
            `✅ <b>Strategy 1:</b> GB01 (5m MTF FVG Retest)\n` +
            `✅ <b>Strategy 2:</b> GB03a (1m Order Flow Exhaustion Shorts)\n` +
            `⚡ <b>Mode:</b> 1-Second Live Execution\n` +
            `🕒 <b>Market Open:</b> 09:15 AM IST Tomorrow\n\n` +
            `All live Buy/Sell signals, targets, and stop-loss updates will arrive here instantly!`;

          await axios.post(`https://api.telegram.org/bot${BOT_TOKEN}/sendMessage`, {
            chat_id: chatId,
            text: welcomeMsg,
            parse_mode: 'HTML'
          });

          console.log('📨 Test welcome message sent to your Telegram successfully!\n');
          process.exit(0);
        }
      }
    } catch (e) {
      // ignore network blips
    }
    await new Promise((r) => setTimeout(r, 3000));
  }

  console.log('⏱️ Timeout waiting for message. You can run this again or enter your Telegram Chat ID directly.');
}

watch();

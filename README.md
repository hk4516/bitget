# Bithumb AI Trading Bot with Discord

This is an automated trading bot for Bithumb using:
- **Google Gemini Pro**: For trading decisions and strategy self-optimization.
- **Brave Search API**: For news sentiment analysis.
- **Discord Bot**: For real-time notifications and commands.

## Features

- **Automated Trading**: Buys and sells KRW-BTC based on AI analysis.
- **Self-Optimizing Strategy**: The bot tunes its own parameters (Confidence, RSI, Stop Loss) hourly based on performance.
- **Discord Integration**:
  - Receive trade alerts and daily summaries.
  - Commands: `!상태` (Status), `!기록` (History), `!전략` (Strategy).
- **Safety**: Minimal stop-loss protection.

## Prerequisites

- Python 3.12+
- Bithumb Account & API Keys
- Google Gemini API Key
- Brave Search API Key
- Discord Bot Token & Channel ID

## Installation

1. Clone the repository.
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

## Configuration

1. Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```
2. Edit `.env` and fill in your API keys:
   ```ini
   ACCESS_KEY=your_bithumb_access_key
   SECRET_KEY=your_bithumb_secret_key
   GEMINI_API_KEY=your_gemini_api_key
   BRAVE_API_KEY=your_brave_api_key
   DISCORD_BOT_TOKEN=your_discord_bot_token
   DISCORD_CHANNEL_ID=123456789012345678  # Must be an integer
   ```

## Usage

Run the bot:
```bash
python main.py
```

## Discord Commands

- `!상태`: Check current balance, asset value, and open position return.
- `!기록`: View trade history and win rate.
- `!전략`: View the current AI-optimized strategy parameters.

## Disclaimer

This software is for educational purposes only. Use it at your own risk. The authors are not responsible for any financial losses.

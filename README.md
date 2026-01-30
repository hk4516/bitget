# Bithumb AI Trading Bot

This is an automated trading bot for Bithumb using the Gemini API for decision making and Brave Search API for news sentiment analysis.

## Features

- **Automated Trading**: Buys and sells KRW-BTC based on AI analysis.
- **AI Decision Making**: Uses Google Gemini Pro to analyze market data (OHLCV, Technical Indicators, Orderbook) and News.
- **News Sentiment**: Fetches crypto news using Brave Search API.
- **Performance Tracking**: Tracks win rate, PnL, and ROI.

## Prerequisites

- Python 3.12+
- Bithumb Account & API Keys
- Google Gemini API Key
- Brave Search API Key

## Installation

1. Clone the repository (or download the files).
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
   ```

## Usage

Run the bot:
```bash
python main.py
```

The bot will:
- Check orderbook every 10 seconds.
- Make trading decisions every 60 seconds.
- Update news and print statistics every hour.

## Disclaimer

This software is for educational purposes only. Use it at your own risk. The authors are not responsible for any financial losses.

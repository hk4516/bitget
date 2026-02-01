import discord
from discord.ext import tasks, commands
import jwt
import uuid
import time
import requests
import json
import os
import ta
import pandas as pd
import hashlib
import asyncio
import threading
from urllib.parse import urlencode
from flask import Flask, render_template
from google import genai
from google.genai import types

# ==========================================
# [사용자 설정] (보안상 키는 환경 변수에서 로드)
# ==========================================
ACCESS_KEY = os.getenv("ACCESS_KEY")
SECRET_KEY = os.getenv("SECRET_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
BRAVE_API_KEY = os.getenv("BRAVE_API_KEY")

# 디스코드 설정
DISCORD_BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN")
try:
    DISCORD_CHANNEL_ID = int(os.getenv("DISCORD_CHANNEL_ID", "0"))
except ValueError:
    DISCORD_CHANNEL_ID = 0

TARGET_MARKET = "KRW-BTC"
API_URL = 'https://api.bithumb.com'
HISTORY_FILE = "trade_history.json"

client_gemini = genai.Client(api_key=GEMINI_API_KEY)

# ==========================================
# [디스코드 봇 설정]
# ==========================================
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix='!', intents=intents)

# ==========================================
# [전역 상태 & 전략]
# ==========================================
GLOBAL_STATE = {
    "orderbook": None,
    "news": "뉴스 수집 대기 중",
    "learning": "기록 없음",
    "last_buy_time": 0
}

GLOBAL_STRATEGY = {
    "min_confidence": 0.70,
    "rsi_buy_std": 30,
    "vol_ratio_std": 1.0,
    "target_profit": 1.5,
    "stop_loss": -3.0,
    "min_holding_time": 300
}

# ==========================================
# [1] 빗썸 API 매니저
# ==========================================
class BithumbManager:
    def __init__(self, access_key, secret_key):
        self.access_key = access_key
        self.secret_key = secret_key

    def _get_headers(self, query_params=None):
        payload = {
            'access_key': self.access_key,
            'nonce': str(uuid.uuid4()),
            'timestamp': round(time.time() * 1000)
        }
        if query_params:
            query_string = urlencode(query_params)
            m = hashlib.sha512()
            m.update(query_string.encode('utf-8'))
            query_hash = m.hexdigest()
            payload['query_hash'] = query_hash
            payload['query_hash_alg'] = 'SHA512'

        jwt_token = jwt.encode(payload, self.secret_key)
        return {'Authorization': f'Bearer {jwt_token}'}

    def get_balance(self):
        try:
            headers = self._get_headers()
            res = requests.get(f"{API_URL}/v1/accounts", headers=headers)
            if res.status_code != 200: return 0, 0
            data = res.json()
            krw, coin = 0.0, 0.0
            for item in data:
                if item['currency'] == 'KRW': krw = float(item['balance'])
                elif item['currency'] == TARGET_MARKET.split('-')[1]: coin = float(item['balance'])
            return krw, coin
        except: return 0, 0

    def get_current_price(self):
        try:
            res = requests.get(f"{API_URL}/v1/ticker?markets={TARGET_MARKET}")
            return float(res.json()[0]['trade_price'])
        except: return 0

    def get_ohlcv(self, interval="1"):
        try:
            res = requests.get(f"{API_URL}/v1/candles/minutes/{interval}?market={TARGET_MARKET}&count=60")
            df = pd.DataFrame(res.json())
            df = df.iloc[::-1].reset_index(drop=True)
            df['close'] = df['trade_price'].astype(float)
            df['high'] = df['high_price'].astype(float)
            df['low'] = df['low_price'].astype(float)
            df['volume'] = df['candle_acc_trade_volume'].astype(float)
            return df
        except: return pd.DataFrame()

    def get_orderbook(self):
        try:
            res = requests.get(f"{API_URL}/v1/orderbook?markets={TARGET_MARKET}")
            return res.json()[0]['orderbook_units']
        except: return []

    def buy_market(self, price_krw):
        try:
            params = {'market': TARGET_MARKET, 'side': 'bid', 'price': str(int(price_krw)), 'ord_type': 'price'}
            headers = self._get_headers(params)
            res = requests.post(f"{API_URL}/v1/orders", headers=headers, json=params)
            return res.status_code == 201
        except: return False

    def sell_market(self, volume_coin):
        try:
            params = {'market': TARGET_MARKET, 'side': 'ask', 'volume': "{:.8f}".format(volume_coin), 'ord_type': 'market'}
            headers = self._get_headers(params)
            res = requests.post(f"{API_URL}/v1/orders", headers=headers, json=params)
            return res.status_code == 201
        except: return False

bithumb = BithumbManager(ACCESS_KEY, SECRET_KEY)

# ==========================================
# [2] 유틸리티
# ==========================================
async def send_discord(message):
    try:
        channel = bot.get_channel(DISCORD_CHANNEL_ID)
        if channel: await channel.send(message)
    except: pass

def load_history():
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, 'r') as f: return json.load(f)
        except: return []
    return []

def save_history(history):
    with open(HISTORY_FILE, 'w') as f: json.dump(history, f, indent=4)

def log_trade(action, price, reason, amount):
    entry = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "action": action,
        "price": price,
        "amount": amount,
        "reason": reason,
        "result": "pending"
    }
    history = load_history()
    history.append(entry)
    save_history(history)
    asyncio.run_coroutine_threadsafe(
        send_discord(f"🚨 **{action.upper()} 체결**\n가격: {price:,.0f}원\n이유: {reason}"), bot.loop
    )

def update_trade_result(sell_price, sell_volume):
    history = load_history()
    for i in range(len(history) - 1, -1, -1):
        record = history[i]
        if record['action'] == 'buy' and record['result'] == 'pending':
            buy_price = float(record['price'])
            total_sell = sell_price * sell_volume
            total_buy = buy_price * sell_volume
            fee = (total_buy + total_sell) * 0.0025
            pnl = total_sell - total_buy - fee
            profit_rate = (pnl / total_buy) * 100

            record['result'] = 'win' if pnl > 0 else 'loss'
            record['pnl'] = round(pnl, 2)
            record['profit_rate'] = round(profit_rate, 2)

            msg = f"🎉 **정산 완료**\n수익금: {pnl:,.0f}원\n수익률: {profit_rate:.2f}%"
            asyncio.run_coroutine_threadsafe(send_discord(msg), bot.loop)
            break
    save_history(history)

# ==========================================
# [3] AI 자동매매 루프 (매도 판단 자율화 적용)
# ==========================================
@tasks.loop(seconds=60)
async def trading_loop():
    print(f"\n[{time.strftime('%H:%M:%S')}] 🤖 AI 루프 (기준: 확신 {GLOBAL_STRATEGY['min_confidence']*100:.0f}%)...")

    # 1. 1시간마다 전략 최적화 (AI가 스스로 기준 수정)
    if int(time.time()) % 3600 < 65:
        await optimize_strategy()

    # 2. 데이터 조회
    krw, coin = bithumb.get_balance()
    current_price = bithumb.get_current_price()
    coin_val = coin * current_price

    # 3. 상태 파악 (수익률 계산)
    my_status = "관망"
    current_profit_rate = 0.0

    if coin_val >= 5000: # 코인 보유 중
        history = load_history()
        last_buy = next((h for h in reversed(history) if h['action'] == 'buy' and h['result'] == 'pending'), None)
        if last_buy:
            buy_price = float(last_buy['price'])
            current_profit_rate = ((current_price - buy_price) / buy_price) * 100
            my_status = f"보유 중 (현재 수익률: {current_profit_rate:.2f}%)"
        else:
            my_status = "보유 중 (평단가 불명)"

    # 4. 차트 분석
    df_1m = bithumb.get_ohlcv("1")
    df_15m = bithumb.get_ohlcv("15")

    indicators = {}
    if len(df_15m) > 20:
        ema_20 = ta.trend.ema_indicator(df_15m['close'], 20).iloc[-1]
        indicators['Trend_15m'] = "상승" if current_price > ema_20 else "하락"
        # 거래량 분석
        vol_ma = df_15m['volume'].rolling(20).mean().iloc[-1]
        curr_vol = df_15m['volume'].iloc[-1]
        indicators['Vol_Ratio'] = round(curr_vol / vol_ma, 2) if vol_ma > 0 else 1.0

    if len(df_1m) > 20:
        indicators['RSI'] = round(ta.momentum.rsi(df_1m['close'], 14).iloc[-1], 2)
        bb = ta.volatility.BollingerBands(df_1m['close'])
        indicators['BB_Position'] = "상단터치" if current_price >= bb.bollinger_hband().iloc[-1] else "밴드내부"

    # 5. [중요] 안전장치 (최소한의 손절 라인만 유지, 익절 강제 로직 삭제)
    strat_sl = GLOBAL_STRATEGY['stop_loss']

    # 보유 중일 때만 체크
    if coin_val >= 5000:
        elapsed = time.time() - GLOBAL_STATE['last_buy_time']

        # A. 손절 라인은 '생명선'이므로 기계적으로 작동 (안전 제일)
        if current_profit_rate <= strat_sl:
            print(f"   >>> 🚨 손절 라인({strat_sl}%) 이탈! AI 판단 없이 긴급 매도 진행.")
            # 긴급 매도 로직 바로 실행
            if bithumb.sell_market(coin):
                update_trade_result(current_price, coin)
                log_trade("sell", current_price, f"손절 라인 이탈 ({current_profit_rate:.2f}%)", coin)
            return

        # B. 최소 보유 시간 체크 (단, 수익률이 좋으면 무시하고 AI에게 물어봄)
        strat_time = GLOBAL_STRATEGY['min_holding_time']
        if elapsed < strat_time and current_profit_rate < 0.5:
             # 수익도 별로 없는데 시간도 안 지났으면 그냥 홀딩 (API 절약)
            print(f"   >>> ⏳ 보유 시간 미달 ({int(elapsed)}/{strat_time}초). 홀딩.")
            return

    # 6. AI 판단 요청 (매도 결정권 부여)
    prompt = f"""
    당신은 비트코인 트레이딩 전문가입니다.
    현재 상황을 분석하여 **매수(진입)** 또는 **매도(청산)** 여부를 스스로 결정하세요.

    # 1. 내 자산 상태 (가장 중요):
    - 상태: {my_status}
    - 현재 수익률: {current_profit_rate:.2f}%
    - 보유 자산: 현금 {krw:,.0f}원 / 코인평가 {coin_val:,.0f}원

    # 2. 시장 데이터:
    - 15분 추세: {indicators.get('Trend_15m', 'Unknown')}
    - 거래량 강도: {indicators.get('Vol_Ratio', 1.0)} (1.5 이상이면 변동성 확대)
    - 1분 RSI: {indicators.get('RSI', 0)} (70이상 과매수, 30이하 과매도)
    - 볼린저밴드: {indicators.get('BB_Position', 'Unknown')}
    - 뉴스: {GLOBAL_STATE['news']}
    - 과거 성적: {GLOBAL_STATE['learning']}

    # 3. 매도(청산) 전략 가이드:
    - **수익 중일 때**: 추세가 꺾이거나(15분 하락전환), RSI가 과매수(70+)에서 내려오거나, 볼린저 상단을 찍고 밀릴 때 **'sell'** 하세요.
    - **상승세가 강력하면**: 수익이 2~3%여도 팔지 말고 **'wait'** 하여 수익을 극대화(Trailing Stop) 하세요.
    - **손실 중일 때**: 반등 가능성이 없으면 과감히 자르세요.

    # 4. 매수(진입) 전략 가이드:
    - 현금 보유 중일 때만 유효합니다.
    - 확신도 {GLOBAL_STRATEGY['min_confidence']} 이상일 때만 진입하세요.

    # 결정:
    JSON Only: {{"decision": "buy/sell/wait", "percent": 0-100, "reason": "구체적인 판단 근거(한글)", "confidence": 0.0-1.0}}
    """

    try:
        response = client_gemini.models.generate_content(
            model='gemini-2.0-flash',
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json")
        )
        res_json = json.loads(response.text)
        decision = res_json['decision']
        percent = int(res_json.get('percent', 50))
        conf = res_json['confidence']
        reason = res_json['reason']

        print(f"🤖 AI: {decision.upper()} (확신 {int(conf*100)}%) - {reason}")

        # AI 확신도가 설정값보다 낮으면 무시 (단, 매도 판단은 좀 더 관대하게 수용)
        min_conf = GLOBAL_STRATEGY['min_confidence']
        if decision == 'buy' and conf < min_conf:
            print(f"   >>> ✋ 매수 확신 부족 ({conf:.2f} < {min_conf}). 대기.")
            return

        # === 매수 로직 ===
        if decision == 'buy' and krw >= 5000:
            if coin_val >= 5000: return # 이미 보유 중
            amount = int(krw * (percent/100))
            if amount >= 1000:
                if bithumb.buy_market(amount):
                    GLOBAL_STATE['last_buy_time'] = time.time()
                    log_trade("buy", current_price, reason, amount)

        # === 매도 로직 (AI가 판단) ===
        elif decision == 'sell' and coin_val >= 1000:
            # AI가 팔라고 하면 팝니다 (수익률 상관없이)
            vol = coin * (percent/100)
            if vol * current_price >= 1000:
                print(f"   >>> 📉 AI 판단에 의한 매도 실행 (수익률: {current_profit_rate:.2f}%)")
                if bithumb.sell_market(vol):
                    update_trade_result(current_price, vol)
                    log_trade("sell", current_price, reason, vol)

    except Exception as e:
        print(f"에러: {e}")
# ==========================================
# [4] AI 전략 최적화
# ==========================================
async def optimize_strategy():
    print("   >>> 🧠 AI 전략 스스로 튜닝 중...")

    try:
        url = "https://api.search.brave.com/res/v1/news/search"
        headers = {"X-Subscription-Token": BRAVE_API_KEY}
        res = requests.get(url, headers=headers, params={"q": "Bitcoin", "count": 2}).json()
        titles = [i['title'] for i in res.get('results', [])]
        if titles: GLOBAL_STATE['news'] = " / ".join(titles)
    except: pass

    history = load_history()
    closed = [h for h in history if h.get('result') in ['win', 'loss']]
    stats_text = "기록 없음"
    if closed:
        wins = [h for h in closed if h['result'] == 'win']
        losses = [h for h in closed if h['result'] == 'loss']
        win_rate = (len(wins) / len(closed)) * 100
        stats_text = f"승률 {win_rate:.1f}% ({len(wins)}승 {len(losses)}패)"
    GLOBAL_STATE['learning'] = stats_text

    prompt = f"""
    당신은 트레이딩 봇의 '전략가'입니다. 현재 성적을 분석하여 매매 기준값을 수정하세요.

    # 현재 성적: {stats_text}
    # 현재 기준값:
    - 최소확신도: {GLOBAL_STRATEGY['min_confidence']}
    - RSI매수기준: {GLOBAL_STRATEGY['rsi_buy_std']}
    - 손절라인: {GLOBAL_STRATEGY['stop_loss']}%

    # 가이드:
    승률이 낮으면 기준을 엄격하게(확신도 UP, RSI DOWN), 높으면 완화하세요.

    # 출력 JSON:
    {{"min_confidence": float, "rsi_buy_std": int, "vol_ratio_std": float, "target_profit": float, "stop_loss": float, "min_holding_time": int, "reason": "str"}}
    """

    try:
        response = client_gemini.models.generate_content(
            model='gemini-2.0-flash',
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json")
        )
        new_set = json.loads(response.text)

        GLOBAL_STRATEGY['min_confidence'] = max(0.6, min(0.95, float(new_set['min_confidence'])))
        GLOBAL_STRATEGY['rsi_buy_std'] = max(20, min(45, int(new_set['rsi_buy_std'])))
        GLOBAL_STRATEGY['vol_ratio_std'] = max(0.5, min(3.0, float(new_set['vol_ratio_std'])))
        GLOBAL_STRATEGY['target_profit'] = max(0.5, float(new_set['target_profit']))
        GLOBAL_STRATEGY['stop_loss'] = min(-1.0, float(new_set['stop_loss']))
        GLOBAL_STRATEGY['min_holding_time'] = max(300, int(new_set['min_holding_time']))

        msg = (f"🔧 **전략 튜닝 완료**\n"
               f"성적: {stats_text}\n"
               f"확신도기준: {GLOBAL_STRATEGY['min_confidence']}\n"
               f"손절라인: {GLOBAL_STRATEGY['stop_loss']}%\n"
               f"이유: {new_set['reason']}")
        print(msg)
        await send_discord(msg)
    except Exception as e:
        print(f"전략 튜닝 실패: {e}")

# ==========================================
# [5] 웹 서버 (Flask)
# ==========================================
app = Flask(__name__)

@app.route("/")
def index():
    krw, coin = bithumb.get_balance()
    current_price = bithumb.get_current_price()
    history = load_history()

    return render_template(
        "dashboard.html",
        current_time=time.strftime("%Y-%m-%d %H:%M:%S"),
        krw_balance=krw,
        btc_balance=coin,
        current_price=current_price,
        strategy=GLOBAL_STRATEGY,
        learning_status=GLOBAL_STATE['learning'],
        news_summary=GLOBAL_STATE['news'],
        history=history
    )

def run_flask():
    app.run(host='0.0.0.0', port=5000, debug=False, use_reloader=False)

# ==========================================
# [6] 디스코드 명령어 및 실행
# ==========================================

# 1. 봇 준비 이벤트
@bot.event
async def on_ready():
    print(f"로그인 성공: {bot.user}")
    if not trading_loop.is_running():
        trading_loop.start()
        await send_discord("🤖 **AI 자동매매 (자율 튜닝 모드) 가동**")

# 2. 명령어 정의 (들여쓰기 없이 전역 범위에 위치해야 함)
@bot.command()
async def 상태(ctx):
    try:
        krw, coin = bithumb.get_balance()
        current_price = bithumb.get_current_price()
        total_val = krw + (coin * current_price)

        profit_text = ""
        if coin * current_price >= 5000:
            history = load_history()
            last_buy = next((h for h in reversed(history) if h['action'] == 'buy' and h['result'] == 'pending'), None)
            if last_buy:
                buy_price = float(last_buy['price'])
                p_rate = ((current_price - buy_price) / buy_price) * 100
                profit_text = f"\n📉 **현재 수익률**: {p_rate:.2f}%"

        msg = (f"💰 **자산 현황**\n"
               f"------------------\n"
               f"💵 현금: {krw:,.0f} KRW\n"
               f"🪙 코인: {coin:.8f} BTC ({int(coin*current_price):,}원)\n"
               f"💎 총 자산: {total_val:,.0f} KRW"
               f"{profit_text}")
        await ctx.send(msg)
    except Exception as e:
        await ctx.send(f"오류 발생: {e}")

@bot.command()
async def 기록(ctx):
    history = load_history()
    closed = [h for h in history if h.get('result') in ['win', 'loss']]
    if not closed:
        await ctx.send("📊 아직 완료된 매매 기록이 없습니다.")
        return

    wins = [h for h in closed if h['result'] == 'win']
    total_pnl = sum([h.get('pnl', 0) for h in closed])
    win_rate = (len(wins) / len(closed)) * 100

    msg = (f"📊 **매매 성적표**\n"
           f"------------------\n"
           f"전적: {len(closed)}전 {len(wins)}승\n"
           f"승률: {win_rate:.1f}%\n"
           f"누적 수익: {total_pnl:,.0f} KRW")
    await ctx.send(msg)

@bot.command()
async def 전략(ctx):
    strat = GLOBAL_STRATEGY
    msg = (f"🧠 **현재 AI 전략 (Self-Optimized)**\n"
           f"------------------\n"
           f"🎯 진입 확신도: {strat['min_confidence']*100:.0f}% 이상\n"
           f"📉 RSI 매수기준: {strat['rsi_buy_std']} 이하\n"
           f"📊 거래량 기준: {strat['vol_ratio_std']}배 이상\n"
           f"------------------\n"
           f"💰 익절 목표: +{strat['target_profit']}%\n"
           f"🚨 손절 라인: {strat['stop_loss']}%\n"
           f"⏳ 최소 보유: {strat['min_holding_time']}초")
    await ctx.send(msg)

# 3. 메인 실행 (봇 토큰을 여기에 넣으세요!)
if __name__ == "__main__":
    # 웹 서버 스레드 시작
    t = threading.Thread(target=run_flask)
    t.daemon = True
    t.start()

    if DISCORD_BOT_TOKEN:
        try:
            bot.run(DISCORD_BOT_TOKEN)
        except Exception as e:
            print(f"❌ Discord bot failed to start: {e}")
            print("⚠️ Running in Dashboard-only mode.")
            while True:
                time.sleep(60)
    else:
        print("❌ Discord Bot Token not found. Running in Dashboard-only mode.")
        while True:
            time.sleep(60)

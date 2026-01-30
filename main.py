import jwt
import uuid
import time
import requests
import json
import os
import ta
import pandas as pd
import hashlib
import threading
from urllib.parse import urlencode
from flask import Flask, render_template
from google import genai
from google.genai import types

# ==========================================
# [사용자 설정]
# ==========================================
# 환경 변수에서 키 로드
ACCESS_KEY = os.getenv("ACCESS_KEY")
SECRET_KEY = os.getenv("SECRET_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
BRAVE_API_KEY = os.getenv("BRAVE_API_KEY")

TARGET_MARKET = "KRW-BTC"
API_URL = 'https://api.bithumb.com'
HISTORY_FILE = "trade_history.json"
MIN_ORDER_KRW = 1000
FEE_RATE = 0.0025  # 빗썸 수수료 0.25% (쿠폰 미사용 시)

client = genai.Client(api_key=GEMINI_API_KEY)

# ==========================================
# [전역 상태]
# ==========================================
GLOBAL_STATE = {
    "orderbook": None,
    "news": "뉴스 수집 대기 중",
    "learning": "기록 없음"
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
            if res.status_code == 201:
                print(f"   >>> 📨 매수 주문 접수 (ID: {res.json().get('uuid')})")
                return True
            else:
                print(f"   >>> ❌ 매수 실패: {res.json().get('error', {}).get('message')}")
                return False
        except Exception as e:
            print(f"   >>> ❌ 매수 에러: {e}")
            return False

    def sell_market(self, volume_coin):
        try:
            params = {'market': TARGET_MARKET, 'side': 'ask', 'volume': "{:.8f}".format(volume_coin), 'ord_type': 'market'}
            headers = self._get_headers(params)
            res = requests.post(f"{API_URL}/v1/orders", headers=headers, json=params)
            if res.status_code == 201:
                print(f"   >>> 📨 매도 주문 접수 (ID: {res.json().get('uuid')})")
                return True
            else:
                print(f"   >>> ❌ 매도 실패: {res.json().get('error', {}).get('message')}")
                return False
        except Exception as e:
            print(f"   >>> ❌ 매도 에러: {e}")
            return False

bithumb = BithumbManager(ACCESS_KEY, SECRET_KEY)

# ==========================================
# [2] 주기별 작업
# ==========================================

def task_10s_orderbook():
    units = bithumb.get_orderbook()
    if not units: return
    bids, asks = units[:5], units[:5]
    total_bid = sum([float(u['bid_size']) for u in bids])
    total_ask = sum([float(u['ask_size']) for u in asks])
    ratio = total_bid / total_ask if total_ask > 0 else 0
    GLOBAL_STATE['orderbook'] = {"ratio": round(ratio, 2)}

def task_hourly_news_and_learning():
    print("\n[1H Task] 데이터 갱신 및 성적표 출력...")

    # 뉴스 갱신
    try:
        url = "https://api.search.brave.com/res/v1/news/search"
        headers = {"X-Subscription-Token": BRAVE_API_KEY}
        params = {"q": "Bitcoin crypto market sentiment", "count": 10, "freshness": "pd"}
        res = requests.get(url, headers=headers, params=params).json()
        titles = [item['title'] for item in res.get('results', [])]
        if titles: GLOBAL_STATE['news'] = " / ".join(titles)
    except: pass

    # 성적표 출력 및 학습 데이터 생성
    print_statistics()

# --- [60초] AI 매매 판단 ---
def task_60s_ai_decision():
    print("\n[60s Task] 자산 재조회 및 AI 판단...")

    krw, coin = bithumb.get_balance()
    current_price = bithumb.get_current_price()
    coin_val = coin * current_price

    # 포지션 상태 정의
    if coin_val >= 5000:
        pos_status = f"보유 중 ({int(coin_val):,}원)"
        target_action = "매도(Sell) 또는 홀딩"
    elif krw >= 5000:
        pos_status = f"현금 대기 ({int(krw):,}원)"
        target_action = "매수(Buy) 또는 관망"
    else:
        pos_status = "자산 부족"
        target_action = "관망"

    # 차트 데이터
    df_1m = bithumb.get_ohlcv("1")
    df_15m = bithumb.get_ohlcv("15")

    indicators = {}
    if len(df_15m) > 20:
        ema = ta.trend.ema_indicator(df_15m['close'], 20).iloc[-1]
        indicators['Trend_15m'] = "상승" if current_price > ema else "하락"
        indicators['Supp'] = df_15m['low'].rolling(20).min().iloc[-1]
        indicators['Res'] = df_15m['high'].rolling(20).max().iloc[-1]
    if len(df_1m) > 20:
        indicators['RSI'] = round(ta.momentum.rsi(df_1m['close'], 14).iloc[-1], 2)
        bb = ta.volatility.BollingerBands(df_1m['close'])
        indicators['BB_L'] = round(bb.bollinger_lband().iloc[-1], 0)
        indicators['BB_H'] = round(bb.bollinger_hband().iloc[-1], 0)

    # 프롬프트
    prompt = f"""
    당신은 비트코인 AI 트레이더입니다.

    # [내 상태]
    - 포지션: {pos_status}
    - 목표: {target_action}
    - 자가학습: {GLOBAL_STATE['learning']}

    # [시장 데이터]
    - 현재가: {current_price:,.0f}
    - 15분 추세: {indicators.get('Trend_15m')} (지지:{indicators.get('Supp',0):,.0f}, 저항:{indicators.get('Res',0):,.0f})
    - 1분 RSI: {indicators.get('RSI', 0)}
    - 1분 볼린저: {indicators.get('BB_L',0):,.0f} ~ {indicators.get('BB_H',0):,.0f}
    - 호가창비율: {GLOBAL_STATE['orderbook']['ratio'] if GLOBAL_STATE['orderbook'] else 0}
    - 뉴스: {GLOBAL_STATE['news']}

    # 명령:
    매매 결정을 내리세요.
    JSON Only: {{"decision": "buy/sell/wait", "percent": 0-100, "reason": "한글 이유", "confidence": 0.0-1.0}}
    """

    try:
        response = client.models.generate_content(
            model='gemini-2.0-flash',
            contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json")
        )
        res_json = json.loads(response.text)
        decision = res_json['decision']
        percent = int(res_json.get('percent', 50))
        conf = res_json['confidence']
        reason = res_json['reason']

        print(f"🤖 AI 판단: {decision.upper()} ({percent}%, 확신 {int(conf*100)}%)")
        print(f"📝 이유: {reason}")

        if conf >= 0.6:
            if decision == 'buy':
                if coin_val >= 5000:
                    print("   >>> 🚫 이미 보유 중이라 매수 패스")
                    return

                buy_amount = int(krw * 0.995 * (percent/100))
                if buy_amount >= MIN_ORDER_KRW:
                    print(f"   >>> 🚀 매수 시도: {buy_amount:,}원")
                    if bithumb.buy_market(buy_amount):
                        # 매수 기록 (수량은 추정치로 저장하지 않고 KRW 금액 저장)
                        log_trade("buy", current_price, reason, amount=buy_amount)
                        print("   >>> ✅ 매수 성공")
                else: print("   >>> 🚫 잔액 부족")

            elif decision == 'sell':
                if krw >= 5000 and coin_val < 1000:
                    print("   >>> 🚫 보유 코인 없음")
                    return

                sell_vol = coin * (percent/100)
                if (sell_vol * current_price) >= MIN_ORDER_KRW:
                    print(f"   >>> 📉 매도 시도: {sell_vol:.8f} BTC")
                    if bithumb.sell_market(sell_vol):
                        # 수익금 계산 및 기록 업데이트
                        update_trade_result(current_price, sell_vol)
                        log_trade("sell", current_price, reason, amount=sell_vol)
                        print("   >>> ✅ 매도 성공")
                        print_statistics() # 매도 직후 성적표 출력
                else: print("   >>> 🚫 수량 부족")
        else:
            print("   >>> ✋ 관망 (확신 부족)")

    except Exception as e:
        print(f"AI Error: {e}")

# ==========================================
# [3] 통계 및 로그 관리 (핵심 기능)
# ==========================================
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
        "amount": amount, # 매수 시 KRW, 매도 시 Coin 수량
        "reason": reason,
        "result": "pending"
    }
    history = load_history()
    history.append(entry)
    save_history(history)

def update_trade_result(sell_price, sell_volume):
    """매도 시 수익금 계산 (PnL)"""
    history = load_history()

    for i in range(len(history) - 1, -1, -1):
        record = history[i]
        if record['action'] == 'buy' and record['result'] == 'pending':
            buy_price = float(record['price']) # 안전하게 float 변환

            total_sell_krw = sell_price * sell_volume
            total_buy_krw = buy_price * sell_volume

            fees = (total_buy_krw * FEE_RATE) + (total_sell_krw * FEE_RATE)

            pnl = total_sell_krw - total_buy_krw - fees
            profit_rate = (pnl / total_buy_krw) * 100

            record['result'] = 'win' if pnl > 0 else 'loss'
            record['pnl'] = round(pnl, 2)
            record['profit_rate'] = round(profit_rate, 2) # [수정] "%" 없이 숫자만 저장
            record['exit_price'] = sell_price

            print(f"\n🎉 [정산 완료] PnL: {pnl:,.0f}원 | 수익률: {profit_rate:.2f}%")
            break

    save_history(history)

def print_statistics():
    """누적 수익률, 승률 등 성적표 출력"""
    history = load_history()
    closed = [h for h in history if h.get('result') in ['win', 'loss']]

    if not closed:
        print("\n📊 [성적표] 아직 완료된 매매 기록이 없습니다.")
        GLOBAL_STATE['learning'] = "매매 기록 없음. 신중하게 시작하세요."
        return

    wins = [h for h in closed if h['result'] == 'win']
    losses = [h for h in closed if h['result'] == 'loss']

    total_trades = len(closed)
    win_rate = (len(wins) / total_trades) * 100

    # [수정] PnL 안전 계산 (혹시 문자열이면 float로 변환)
    total_pnl = 0
    profit_rates = []

    for h in closed:
        try:
            pnl = h.get('pnl', 0)
            rate = h.get('profit_rate', 0)

            # 만약 문자열(예: "1.2%")이면 숫자(1.2)로 변환
            if isinstance(rate, str):
                rate = float(rate.replace('%', ''))
            if isinstance(pnl, str):
                pnl = float(pnl.replace(',', ''))

            total_pnl += pnl
            profit_rates.append(rate)
        except:
            continue # 변환 에러 시 해당 기록 건너뜀

    avg_profit = sum(profit_rates) / total_trades if total_trades > 0 else 0

    print("\n" + "="*40)
    print(f"📊 [AI 트레이딩 성적표]")
    print(f"총 매매 횟수 : {total_trades}회")
    print(f"승률 (Win Rate): {win_rate:.1f}% ({len(wins)}승 {len(losses)}패)")
    print(f"누적 수익금 (PnL): {total_pnl:,.0f} KRW")
    print(f"평균 수익률 (ROI): {avg_profit:.2f}%")
    print("="*40 + "\n")

    GLOBAL_STATE['learning'] = (
        f"총 {total_trades}전 {len(wins)}승 {len(losses)}패 (승률 {win_rate:.0f}%). "
        f"누적 손익 {total_pnl:,.0f}원. "
        f"최근 성적을 바탕으로 매매 빈도와 비중을 조절하세요."
    )

# ==========================================
# [4] 웹 서버 (Flask)
# ==========================================
app = Flask(__name__)

@app.route("/")
def index():
    krw, coin = bithumb.get_balance()
    current_price = bithumb.get_current_price()
    history = load_history()

    orderbook_ratio = 0
    if GLOBAL_STATE['orderbook']:
        orderbook_ratio = GLOBAL_STATE['orderbook'].get('ratio', 0)

    return render_template(
        "dashboard.html",
        current_time=time.strftime("%Y-%m-%d %H:%M:%S"),
        krw_balance=krw,
        btc_balance=coin,
        current_price=current_price,
        orderbook_ratio=orderbook_ratio,
        learning_status=GLOBAL_STATE['learning'],
        news_summary=GLOBAL_STATE['news'],
        history=history
    )

def run_flask():
    app.run(host='0.0.0.0', port=5000, debug=False, use_reloader=False)

# ==========================================
# [5] 실행
# ==========================================
def run_scheduler():
    print("=== 빗썸 AI 자동매매 (성적표 기능 탑재) ===")
    k, c = bithumb.get_balance()
    print(f"💰 초기 자산: {k:,.0f}원 / {c:.8f} BTC")

    last_10s = 0; last_60s = 0; last_1h = 0
    while True:
        now = time.time()
        if now - last_10s > 10: task_10s_orderbook(); last_10s = now
        if now - last_60s > 60: task_60s_ai_decision(); last_60s = now
        if now - last_1h > 3600: task_hourly_news_and_learning(); last_1h = now
        time.sleep(1)

if __name__ == "__main__":
    # 웹 서버 스레드 시작
    t = threading.Thread(target=run_flask)
    t.daemon = True
    t.start()

    run_scheduler()
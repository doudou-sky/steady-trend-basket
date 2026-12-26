import os
import json
import time
import decimal
import urllib.request
import urllib.error
from datetime import datetime, time as dt_time
from zoneinfo import ZoneInfo

# 配置参数
CONFIG = {
    "SYMBOLS": {
        "SPY": 0.20,
        "QQQ": 0.20,
        "NVDA": 0.10,
        "AAPL": 0.10,
        "MSFT": 0.10
    },
    "TOTAL_CAP": 0.70,
    "REBALANCE_THRESHOLD": 0.008, # 2% 净值调仓阈值
    "STOP_LOSS_INTRADAY": 0.025,  # 标的日高回撤 2.5%
    "STOP_LOSS_TOTAL": 0.03,      # 标的相对昨收跌 3% 或账户净值跌 3%
    "INTERVAL": 300,              # 5分钟
    "BASE_URL": "https://predicted.gg",
    "TZ": ZoneInfo("America/New_York")
}

# 状态管理
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json")
def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r") as f:
            return json.load(f)
    return {"counter": 0, "last_date": "", "stopped_tickers": [], "global_stop": False, "first_batch_done": {}}

def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f)

def api_request(path, method="GET", data=None):
    api_key = os.getenv("CT_API_KEY")
    url = f"{CONFIG['BASE_URL']}{path}"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 Bot/1.0"
    }
    req = urllib.request.Request(url, headers=headers, method=method)
    if data:
        req.data = json.dumps(data).encode("utf-8")
    
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
        if e.code == 429:
            retry_after = int(e.headers.get("Retry-After", 5))
            print(f"Rate limited, waiting {retry_after}s")
            time.sleep(retry_after)
            return None
        print(f"API Error {e.code}: {body}")
        return None
    except Exception as e:
        print(f"Request Exception: {e}")
        return None

def get_price_data(symbol):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=5m&range=5d"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0"}
    for _ in range(2):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                res = data["chart"]["result"][0]
                meta = res["meta"]
                quotes = res["indicators"]["quote"][0]
                stamps = res["timestamp"]
                by_day = {}
                for i, ts in enumerate(stamps):
                    if quotes["close"][i] is None:
                        continue
                    day = datetime.fromtimestamp(ts, CONFIG["TZ"]).strftime("%Y-%m-%d")
                    by_day.setdefault(day, []).append(i)
                days = sorted(by_day)
                today_idx = by_day[days[-1]]
                prev_close = meta.get("previousClose")
                if prev_close is None and len(days) >= 2:
                    prev_close = quotes["close"][by_day[days[-2]][-1]]
                if prev_close is None:
                    prev_close = meta["chartPreviousClose"]
                closes = [quotes["close"][i] for i in today_idx]
                highs = [quotes["high"][i] for i in today_idx]
                lows = [quotes["low"][i] for i in today_idx]
                volumes = [quotes["volume"][i] or 0 for i in today_idx]
                return {
                    "price": meta["regularMarketPrice"],
                    "prev_close": prev_close,
                    "closes": closes, "highs": highs, "lows": lows,
                    "volumes": volumes,
                    "day_high": max(highs) if highs else meta["regularMarketPrice"],
                }
        except Exception as e:
            print(f"Yahoo Error {symbol}: {e}", flush=True)
            time.sleep(1)
    return None

def get_vwap(prices):
    # 近似当日VWAP: sum(TP*V)/sum(V)
    if not prices["closes"]: return 0
    tp_v_sum = 0
    v_sum = 0
    # 仅取最近78个点(约1个交易日)
    for i in range(len(prices["closes"])):
        tp = (prices["highs"][i] + prices["lows"][i] + prices["closes"][i]) / 3
        v = prices["volumes"][i]
        tp_v_sum += tp * v
        v_sum += v
    return tp_v_sum / v_sum if v_sum > 0 else prices["closes"][-1]

def run_trading_cycle():
    state = load_state()
    now = datetime.now(CONFIG["TZ"])
    today_str = now.strftime("%Y-%m-%d")
    
    # 跨日重置
    if state["last_date"] != today_str:
        state["last_date"] = today_str
        state["stopped_tickers"] = []
        state["first_batch_done"] = {}
        save_state(state)

    # 检查开盘时间
    is_market_open = now.weekday() < 5 and dt_time(9, 30) <= now.time() <= dt_time(15, 59)
    if not is_market_open:
        return 60

    # 获取账户
    acc_data = api_request("/v1/account")
    if not acc_data: return CONFIG["INTERVAL"]
    # 防御性解析账户
    equity = None
    for src in (acc_data, acc_data.get("account", {}), acc_data.get("data", {})):
        if isinstance(src, dict):
            for k in ("equity", "total_equity", "net_liquidation", "portfolio_value"):
                if src.get(k) is not None:
                    equity = float(src[k]); break
        if equity is not None:
            break
    if equity is None:
        print(f"Cannot parse equity from account response keys={list(acc_data)[:10]}", flush=True)
        return CONFIG["INTERVAL"]
    if equity < 100000 * (1 - CONFIG["STOP_LOSS_TOTAL"]):
        state["global_stop"] = True
    
    # 获取持仓
    pos_data = api_request("/v1/positions")
    positions = {}
    pos_list = pos_data if isinstance(pos_data, list) else pos_data.get("positions", [])
    for p in pos_list:
        symbol = p.get("symbol")
        qty = float(p.get("qty", p.get("quantity", p.get("position", 0))) or 0)
        positions[symbol] = qty

    # 最后一天 15:45 清仓
    is_final_day = today_str == os.getenv("FINAL_DAY", "")
    if is_final_day and now.time() >= dt_time(15, 45):
        for sym, q in positions.items():
            if q != 0:
                place_order(sym, "sell", qty=abs(q), state=state)
        return CONFIG["INTERVAL"]

    # 计算信号
    market_data = {}
    spy_trend = 1.0
    for sym in CONFIG["SYMBOLS"]:
        data = get_price_data(sym)
        if not data: continue
        market_data[sym] = data
        if sym == "SPY":
            vwap = get_vwap(data)
            if data["price"] < vwap and data["price"] < data["prev_close"]:
                spy_trend = 0.5

    order_count = 0
    for sym, weight_cap in CONFIG["SYMBOLS"].items():
        if order_count >= 5: break
        if sym not in market_data: continue
        
        data = market_data[sym]
        curr_price = data["price"]
        vwap = get_vwap(data)
        
        # 风控检查
        if sym in state["stopped_tickers"] or state["global_stop"]:
            if positions.get(sym, 0) > 0:
                place_order(sym, "sell", qty=positions[sym], state=state)
                order_count += 1
            continue

        # 标的风控: 回撤 > 2.5% 或 跌超 3%
        if curr_price < data["day_high"] * (1 - CONFIG["STOP_LOSS_INTRADAY"]) or \
           curr_price < data["prev_close"] * (1 - CONFIG["STOP_LOSS_TOTAL"]):
            state["stopped_tickers"].append(sym)
            save_state(state)
            if positions.get(sym, 0) > 0:
                place_order(sym, "sell", qty=positions[sym], state=state)
                order_count += 1
            continue

        # 趋势分
        score = 0.25
        if curr_price > vwap and curr_price > data["prev_close"]:
            score = 1.0
        elif curr_price > vwap or curr_price > data["prev_close"]:
            score = 0.6
        
        target_weight = weight_cap * score * spy_trend
        
        # 首次建仓拆分逻辑
        fb = state["first_batch_done"].get(sym)
        if target_weight > 0 and positions.get(sym, 0) == 0 and fb is None:
            target_weight *= 0.6
        
        target_val = equity * target_weight
        curr_val = positions.get(sym, 0) * curr_price
        diff_val = target_val - curr_val
        
        # 调仓执行
        if abs(diff_val) > equity * CONFIG["REBALANCE_THRESHOLD"]:
            if diff_val > 0 and not state["global_stop"]:
                buy_val = min(diff_val, equity * 0.2)
                if buy_val >= 100:
                    place_order(sym, "buy", notional=buy_val, state=state)
                    order_count += 1
                    if sym not in state["first_batch_done"]:
                        state["first_batch_done"][sym] = now.isoformat()
                        save_state(state)
            elif diff_val < 0:
                sell_qty = abs(diff_val) / curr_price
                actual_qty = min(sell_qty, positions.get(sym, 0))
                if actual_qty > 0:
                    place_order(sym, "sell", qty=actual_qty, state=state)
                    order_count += 1

    return CONFIG["INTERVAL"]

def place_order(symbol, side, notional=None, qty=None, state=None):
    state["counter"] += 1
    commit8 = os.getenv("COMMIT8", "dev00000")
    client_id = f"mf1.{commit8}.{state['counter']}"
    
    body = {
        "client_order_id": client_id,
        "symbol": symbol,
        "asset_class": "stock",
        "side": side,
        "type": "market",
        "time_in_force": "day"
    }
    if notional:
        body["notional"] = f"{notional:.2f}"
    else:
        body["qty"] = f"{qty:.4f}"
        
    print(f"[{datetime.now().isoformat()}] Order: {side} {symbol} | ID: {client_id}")
    save_state(state)
    
    if os.getenv("DRY_RUN") == "1":
        return
    
    api_request("/v1/orders", method="POST", data=body)
    time.sleep(2)

if __name__ == "__main__":
    print("Bot started...", flush=True)
    while True:
        try:
            wait_time = run_trading_cycle()
            time.sleep(wait_time)
        except KeyboardInterrupt:
            break
        except Exception as e:
            print(f"Main Loop Exception: {e}")
            time.sleep(30)

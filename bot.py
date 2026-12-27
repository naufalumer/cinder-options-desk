#!/usr/bin/env python3
"""Cinder Options Desk: defined-risk premium selling for a 5-session race.

Scoring is MPPM at gamma=10, which punishes variance hard, so the book
is built to harvest theta smoothly rather than chase direction:
far out-of-the-money credit spreads (short leg near 12 delta, wing near
4 delta) on Deribit BTC/ETH options (24/7) and US index options
(SPY/QQQ, regular session). Every spread has capped max loss, total
max-loss budget stays near 4% of the $100k paper equity, a hard equity
stop flattens everything, and the whole book is closed before the
race deadline so no expiry or assignment tail survives the window.
Only asset_class="option" orders are ever sent (the resting bind order
in PREDICTED.json is the single exception and never fills).
"""
import json, math, os, sys, time, urllib.request, urllib.error
from datetime import datetime, timezone, date, timedelta

API = os.environ.get("PREDICTED_API_URL", "https://predicted.gg").rstrip("/")
DERIBIT = "https://www.deribit.com/api/v2/public"
RACE_END = datetime(2027, 1, 4, 21, 30, tzinfo=timezone.utc)
FLAT_BY = datetime(2027, 1, 4, 20, 15, tzinfo=timezone.utc)
EQUITY_STOP = 97_500.0
SHORT_DELTA = 0.10  # analyze.py sweep: best median MPPM, contained p5
WING_DELTA = 0.04

def log(*a):
    print(datetime.now(timezone.utc).isoformat(), *a, flush=True)

def http_json(url, key=None, payload=None, timeout=30):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json", "User-Agent": "cinder-options-desk/1.0"}
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())

def load_key():
    path = os.environ.get("PREDICTED_CREDENTIALS_FILE", "")
    if path and os.path.exists(path):
        return json.load(open(path))["api_key"]
    return os.environ["CT_API_KEY"]

# --- Black-Scholes helpers (strike selection + US model quotes) ---
def ncdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))

def bs_price(spot, strike, years, vol, kind):
    if years <= 0 or vol <= 0:
        return max(0.0, spot - strike) if kind == "call" else max(0.0, strike - spot)
    d1 = (math.log(spot / strike) + 0.5 * vol * vol * years) / (vol * math.sqrt(years))
    d2 = d1 - vol * math.sqrt(years)
    if kind == "call":
        return spot * ncdf(d1) - strike * ncdf(d2)
    return strike * ncdf(-d2) - spot * ncdf(-d1)

def bs_delta(spot, strike, years, vol, kind):
    if years <= 0 or vol <= 0:
        return 0.0
    d1 = (math.log(spot / strike) + 0.5 * vol * vol * years) / (vol * math.sqrt(years))
    return ncdf(d1) if kind == "call" else ncdf(d1) - 1.0

def strike_for_delta(spot, years, vol, kind, target):
    """Strike whose |delta| is closest to target, searched on a log grid."""
    best, best_err = spot, 9e9
    for i in range(-400, 401):
        k = spot * math.exp(i * 0.0025)
        err = abs(abs(bs_delta(spot, k, years, vol, kind)) - target)
        if err < best_err:
            best, best_err = k, err
    return best

class Desk:
    def __init__(self):
        self.key = load_key()
        self.commit8 = os.environ.get("RACE_COMMIT8", "dev00000")
        self.state_path = os.environ.get("BOT_STATE_FILE", "bot-state.json")
        self.state = {"counter": 0, "spreads": [], "us_opened": False,
                      "crypto_opened": False, "flattened": False}
        if os.path.exists(self.state_path):
            try:
                self.state.update(json.load(open(self.state_path)))
            except Exception as e:
                log("state load failed", e)

    def save(self):
        tmp = self.state_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.state, f, indent=1)
        os.replace(tmp, self.state_path)

    def tag(self):
        self.state["counter"] += 1
        self.save()
        return f"mf1.{self.commit8}.{self.state['counter']}"

    def order(self, symbol, side, qty, tif="day"):
        payload = {"client_order_id": self.tag(), "symbol": symbol,
                   "asset_class": "option", "side": side, "type": "market",
                   "qty": str(qty), "time_in_force": tif}
        try:
            resp = http_json(API + "/v1/orders", self.key, payload)
            o = resp.get("order", resp)
            log("order", payload["client_order_id"], side, qty, symbol,
                o.get("status"), "filled", o.get("filled_qty"),
                "avg", o.get("avg_fill_price") or o.get("average_fill_price"))
            return o
        except urllib.error.HTTPError as e:
            log("order rejected", side, qty, symbol, e.code, e.read()[:300])
        except Exception as e:
            log("order error", side, qty, symbol, repr(e))
        return None

    def account(self):
        return http_json(API + "/v1/account", self.key)

    def positions(self):
        r = http_json(API + "/v1/positions", self.key)
        return r.get("positions", r if isinstance(r, list) else [])

    def equity(self):
        a = self.account()
        for k in ("equity", "total_equity", "net_liquidation"):
            if a.get(k) is not None:
                return float(a[k])
        return float(a.get("cash", 100000))

    # --- Deribit crypto options (linear USDC symbols on the venue) ---
    def deribit_chain(self, coin):
        url = f"{DERIBIT}/get_book_summary_by_currency?currency={coin}&kind=option"
        rows = http_json(url)["result"]
        out = []
        for r in rows:
            name = r["instrument_name"]  # BTC-29JAN27-50000-C (inverse quote)
            parts = name.split("-")
            if len(parts) != 4:
                continue
            out.append({"expiry": parts[1], "strike": float(parts[2]),
                        "kind": "call" if parts[3] == "C" else "put",
                        "iv": (r.get("mark_iv") or 70.0) / 100.0,
                        "spot": r.get("estimated_delivery_price") or r.get("underlying_price")})
        return out

    def open_crypto_spreads(self):
        # (coin, qty): BTC 0.2 / ETH 2.0 keeps each spread max loss ~$0.5-0.8k
        for coin, qty in (("BTC", "0.2"), ("ETH", "2")):
            chain = self.deribit_chain(coin)
            if not chain:
                log("no deribit chain", coin); continue
            spot = chain[0]["spot"]
            # nearest expiry at least 10 days out (theta without gamma cliff)
            expiries = sorted({c["expiry"] for c in chain},
                              key=lambda e: datetime.strptime(e, "%d%b%y"))
            chosen = None
            for e in expiries:
                d = datetime.strptime(e, "%d%b%y").replace(tzinfo=timezone.utc)
                if (d - datetime.now(timezone.utc)).days >= 10:
                    chosen = e; break
            if not chosen:
                continue
            exp_dt = datetime.strptime(chosen, "%d%b%y").replace(tzinfo=timezone.utc)
            years = max((exp_dt - datetime.now(timezone.utc)).days, 1) / 365.0
            ivs = sorted(c["iv"] for c in chain if c["expiry"] == chosen and c["iv"] > 0)
            iv = ivs[len(ivs) // 2] if ivs else 0.7
            for kind in ("put", "call"):
                legs = [c for c in chain if c["expiry"] == chosen and c["kind"] == kind]
                ks = strike_for_delta(spot, years, iv, kind, SHORT_DELTA)
                kw = strike_for_delta(spot, years, iv, kind, WING_DELTA)
                short = min(legs, key=lambda c: abs(c["strike"] - ks))
                wing = min(legs, key=lambda c: abs(c["strike"] - kw))
                if short["strike"] == wing["strike"]:
                    continue
                s_sym = f"{coin}_USDC-{chosen}-{int(short['strike'])}-{'C' if kind=='call' else 'P'}"
                w_sym = f"{coin}_USDC-{chosen}-{int(wing['strike'])}-{'C' if kind=='call' else 'P'}"
                log("crypto spread", coin, kind, "spot", spot, "iv", round(iv, 3),
                    "short", s_sym, "wing", w_sym, "qty", qty)
                self.order(w_sym, "buy", qty, tif="gtc")    # wing first: never naked
                self.order(s_sym, "sell", qty, tif="gtc")
                self.state["spreads"].append({"venue": "deribit", "short": s_sym,
                                              "wing": w_sym, "qty": qty})
                self.save()
        self.state["crypto_opened"] = True
        self.save()

    # --- US listed index options ---
    def us_spot(self, symbol):
        # Yahoo chart last close; Stooq CSV fallback. Model quotes only
        # pick strikes: fills happen at the venue's real OPRA touch.
        try:
            u = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=5d&interval=1d"
            j = http_json(u)
            closes = j["chart"]["result"][0]["indicators"]["quote"][0]["close"]
            return float([c for c in closes if c][-1])
        except Exception as e:
            log("yahoo spot failed", symbol, repr(e))
        import urllib.request as uq
        raw = uq.urlopen(f"https://stooq.com/q/l/?s={symbol.lower()}.us&f=sd2t2ohlcv&h&e=csv",
                         timeout=20).read().decode()
        return float(raw.strip().splitlines()[-1].split(",")[6])

    def us_instruments(self, underlying):
        items, cursor = [], None
        for _ in range(30):
            url = f"{API}/v1/instruments?asset_class=option&underlying={underlying}"
            if cursor:
                url += "&cursor=" + cursor
            j = http_json(url, self.key)
            items += j.get("items", [])
            cursor = j.get("next_cursor")
            if not cursor or not j.get("has_more"):
                break
        return items

    def open_us_spreads(self):
        today = datetime.now(timezone.utc).date()
        for symbol, vol in (("SPY", 0.15), ("QQQ", 0.19)):
            spot = self.us_spot(symbol)
            chain = [i for i in self.us_instruments(symbol) if i.get("tradable")]
            # expiry 7-21 days out, after race end so theta accrues all week
            cand = [i for i in chain
                    if 7 <= (date.fromisoformat(i["expiration"]) - today).days <= 21]
            if not cand:
                log("no US chain in window", symbol, "spot", spot); continue
            expiry = min({i["expiration"] for i in cand})
            years = max((date.fromisoformat(expiry) - today).days, 1) / 365.0
            for kind in ("put", "call"):
                legs = [i for i in cand if i["expiration"] == expiry
                        and i["option_type"] == kind]
                ks = strike_for_delta(spot, years, vol, kind, SHORT_DELTA)
                kw = strike_for_delta(spot, years, vol, kind, WING_DELTA)
                short = min(legs, key=lambda i: abs(float(i["strike"]) - ks))
                wing = min(legs, key=lambda i: abs(float(i["strike"]) - kw))
                if short["symbol"] == wing["symbol"]:
                    continue
                log("us spread", symbol, kind, "spot", spot, "expiry", expiry,
                    "short", short["symbol"], "wing", wing["symbol"])
                self.order(wing["symbol"], "buy", "1")
                self.order(short["symbol"], "sell", "1")
                self.state["spreads"].append({"venue": "us", "short": short["symbol"],
                                              "wing": wing["symbol"], "qty": "1"})
                self.save()
        self.state["us_opened"] = True
        self.save()

    def flatten(self, why):
        log("flatten", why)
        for p in self.positions():
            qty = float(p.get("qty") or p.get("quantity") or 0)
            if qty == 0:
                continue
            side = "sell" if qty > 0 else "buy"
            tif = "gtc" if "_USDC-" in p["symbol"] else "day"
            self.order(p["symbol"], side, str(abs(qty)).rstrip("0").rstrip(".") or "0", tif=tif)
        self.state["flattened"] = True
        self.save()

def nyse_open(now):
    # Regular session 14:30-21:00 UTC (EST), Mon-Fri, not Jan 1.
    if now.weekday() >= 5 or (now.month == 1 and now.day == 1):
        return False
    mins = now.hour * 60 + now.minute
    return 14 * 60 + 35 <= mins <= 20 * 60 + 45

def main():
    desk = Desk()
    poll = int(os.environ.get("BOT_POLL_SEC", "600"))
    log("start commit8", desk.commit8, "state", desk.state)
    while True:
        now = datetime.now(timezone.utc)
        try:
            eq = desk.equity()
            log("tick equity", eq, "positions", len(desk.positions()),
                "nyse_open", nyse_open(now))
            if now >= RACE_END + timedelta(hours=1):
                log("race over, exit"); return 0
            if not desk.state["flattened"] and (now >= FLAT_BY or eq < EQUITY_STOP):
                # US legs only fill in session; FLAT_BY is inside it, and a
                # late restart still closes the 24/7 crypto legs.
                if eq >= EQUITY_STOP and now < RACE_END and not nyse_open(now) \
                        and any(p["venue"] == "us" for p in desk.state["spreads"]):
                    log("waiting for NYSE session to flatten US legs")
                    time.sleep(poll); continue
                desk.flatten("deadline-or-stop")
            elif now < FLAT_BY:
                if not desk.state["crypto_opened"]:
                    desk.open_crypto_spreads()
                if not desk.state["us_opened"] and nyse_open(now):
                    desk.open_us_spreads()
        except Exception as e:
            log("tick error", repr(e))
        time.sleep(poll)

if __name__ == "__main__":
    sys.exit(main())

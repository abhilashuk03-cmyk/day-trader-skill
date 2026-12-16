"""Build a synthetic Yahoo v8 chart (5-minute bars, NSE hours) for offline India tests.
Not real prices: a seeded random walk on the NSE session grid (9:15 to 15:30 IST)."""
import datetime as dt
import gzip
import json
import random
import sys

HOL = {"2026-10-02", "2026-10-20", "2026-11-10", "2026-11-24", "2026-12-25"}


def sessions(last, n):
    out, d = [], last
    while len(out) < n:
        if d.weekday() < 5 and d.isoformat() not in HOL:
            out.append(d)
        d -= dt.timedelta(days=1)
    return sorted(out)


def build(symbol, last_day, n_days, start_price, seed, breakout_day=None):
    rng = random.Random(seed)
    ts, o, h, l, c, v = [], [], [], [], [], []
    p = start_price
    for day in sessions(last_day, n_days):
        open_utc = dt.datetime.combine(day, dt.time(3, 45))  # 9:15 IST
        for k in range(75):
            start = open_utc + dt.timedelta(minutes=5 * k)
            drift = 0.0
            if day == breakout_day and 3 <= k <= 6:
                drift = 0.0025     # a push up right after the opening range
            op = p
            cl = op * (1 + drift + rng.gauss(0, 0.0018))
            hi = max(op, cl) * (1 + abs(rng.gauss(0, 0.0007)))
            lo = min(op, cl) * (1 - abs(rng.gauss(0, 0.0007)))
            ts.append(int((start - dt.datetime(1970, 1, 1)).total_seconds()))
            o.append(round(op, 2)); h.append(round(hi, 2)); l.append(round(lo, 2)); c.append(round(cl, 2))
            v.append(rng.randint(20000, 90000) * (3 if k == 0 else 1))
            p = cl
    last_close = c[-1]
    meta = {"currency": "INR", "symbol": symbol, "exchangeName": "NSI", "fullExchangeName": "NSE",
            "instrumentType": "EQUITY", "regularMarketTime": ts[-1] + 300, "gmtoffset": 19800,
            "timezone": "IST", "exchangeTimezoneName": "Asia/Kolkata", "regularMarketPrice": last_close,
            "chartPreviousClose": c[-76] if len(c) > 76 else c[0], "previousClose": c[-76] if len(c) > 76 else c[0],
            "dataGranularity": "5m", "range": "60d"}
    return {"chart": {"result": [{"meta": meta, "timestamp": ts,
                                  "indicators": {"quote": [{"open": o, "high": h, "low": l, "close": c,
                                                            "volume": v}]}}], "error": None}}


if __name__ == "__main__":
    out = sys.argv[1]
    doc = build("RELIANCE.NS", dt.date(2026, 12, 15), 45, 1540.0, 7, breakout_day=dt.date(2026, 12, 15))
    with gzip.open(out, "wt", encoding="utf-8") as fh:
        json.dump(doc, fh, separators=(",", ":"))
    print("wrote", out, len(doc["chart"]["result"][0]["timestamp"]), "bars")

#!/usr/bin/env python3
"""
Daily picks: top 10 Indian stocks in each of Large, Mid and Small cap
=====================================================================
Independent of your watchlist. Works on the whole market:

    Large cap = Nifty 100            (the 100 biggest listed companies)
    Mid cap   = Nifty Midcap 150     (ranks 101-250)
    Small cap = Nifty Smallcap 250   (ranks 251-500)

How it works (a two-stage funnel, so it stays fast):
    Stage 1  Download ~500 price histories in bulk. Drop illiquid stocks, stocks in a downtrend and
             recent IPOs. Rank the rest on performance (3m / 6m / 1m returns, trend, 52-week position).
    Stage 2  Take the strongest ~25 per group and run the SAME full checks as your watchlist dashboard:
             technicals, latest quarter vs previous quarter and last year, news, upcoming events, valuation.
    Result   Top 10 per group by overall score. Only stocks that end up BUY or BUY ON DIPS qualify, so
             on a weak day you may see fewer than 10. Nothing is forced.

    python daily_picks.py            # live data -> output/picks.html
    python daily_picks.py --open     # ...and open it in the browser
    python daily_picks.py --shortlist 15   # faster, deep-checks fewer stocks
    python daily_picks.py --demo     # synthetic data to preview the layout (NOT real)

Needs stock_dashboard.py in the same folder (it reuses its data fetchers and scoring).
This is a rule-based screen of past performance, not investment advice.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import shutil
import sys
import time
import webbrowser
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import stock_dashboard as sd  # noqa: E402  (reuses fetchers, technicals, scoring)

OUT_DIR = HERE / "output"
TEMPLATE = HERE / "picks_template.html"

# --------------------------------------------------------------------------------------
# SETTINGS (edit freely)
# --------------------------------------------------------------------------------------
TOP_N = 10                      # picks shown per group
SHORTLIST = 25                  # stocks per group sent to the deep check
MIN_HISTORY_DAYS = 200          # skip recent IPOs: need this many trading days of prices
ALLOWED_VERDICTS = ("BUY", "BUY ON DIPS")
EXCLUDE_SYMBOLS = []            # NSE symbols you never want to see, e.g. ["YESBANK"]

_NSE = "https://nsearchives.nseindia.com/content/indices/"
_NIFTY = "https://www.niftyindices.com/IndexConstituent/"
BUCKETS = {
    "large": dict(label="Large cap", index="Nifty 100", file="ind_nifty100list.csv", min_turnover_cr=25),
    "mid": dict(label="Mid cap", index="Nifty Midcap 150", file="ind_niftymidcap150list.csv", min_turnover_cr=5),
    "small": dict(label="Small cap", index="Nifty Smallcap 250", file="ind_niftysmallcap250list.csv", min_turnover_cr=1),
}
for _b in BUCKETS.values():
    _b["urls"] = [_NSE + _b["file"], _NIFTY + _b["file"]]


# ======================================================================================
# 1. UNIVERSE (who is large / mid / small cap today)
# ======================================================================================
def parse_universe(text):
    df = pd.read_csv(StringIO(text))
    df.columns = [str(c).strip().lower() for c in df.columns]
    sym = next((c for c in df.columns if c == "symbol"), None)
    if sym is None:
        raise ValueError("no 'Symbol' column in the list")
    name = next((c for c in df.columns if "company" in c), sym)
    ind = next((c for c in df.columns if "industry" in c or "sector" in c), None)
    rows, seen = [], set()
    for _, r in df.iterrows():
        s = str(r[sym]).strip().upper()
        if not s or s == "NAN" or s.startswith("DUMMY") or s in seen:
            continue
        seen.add(s)
        rows.append({"symbol": s, "name": str(r[name]).strip(), "industry": str(r[ind]).strip() if ind else ""})
    if len(rows) < 20:
        raise ValueError(f"list looks too short ({len(rows)} rows)")
    return rows


def load_universe(key, cfg, cache):
    manual = HERE / f"universe_{key}.csv"
    if manual.exists():
        return parse_universe(manual.read_text(encoding="utf-8-sig")), f"your file {manual.name}"
    errors = []
    for url in cfg["urls"]:
        try:
            r = sd.retry(lambda: sd.requests.get(url, headers=sd.UA, timeout=25), tries=2)
            if r.status_code == 200:
                rows = parse_universe(r.text)
                cache[key] = {"saved": datetime.now().date().isoformat(), "rows": rows}
                return rows, url
            errors.append(f"{url} -> HTTP {r.status_code}")
        except Exception as e:  # noqa: BLE001
            errors.append(f"{url} -> {str(e)[:80]}")
    if key in cache:
        return cache[key]["rows"], f"saved copy from {cache[key]['saved']} (download failed)"
    raise RuntimeError(
        f"Could not get the {cfg['index']} list.\n  " + "\n  ".join(errors) +
        f"\nFix: download the list from niftyindices.com and save it next to this script as universe_{key}.csv "
        "(it needs a 'Symbol' column).")


# ======================================================================================
# 2. BULK PRICES
# ======================================================================================
def _extract(df, tick):
    if isinstance(df.columns, pd.MultiIndex):
        if tick in df.columns.get_level_values(0):
            sub = df[tick]
        elif tick in df.columns.get_level_values(1):
            sub = df.xs(tick, axis=1, level=1)
        else:
            return None
    else:
        sub = df
    need = ["Open", "High", "Low", "Close", "Volume"]
    if not all(c in sub.columns for c in need):
        return None
    sub = sub[need].dropna(subset=["Close"])
    if getattr(sub.index, "tz", None) is not None:
        sub.index = sub.index.tz_localize(None)
    return sub if len(sub) else None


def bulk_prices(symbols, now):
    if sd.yf is None:
        sys.exit("yfinance is not installed. Run:  pip install -r requirements.txt")
    start = (now - timedelta(days=430)).date().isoformat()
    out = {}
    for i in range(0, len(symbols), 50):
        batch = symbols[i:i + 50]
        ticks = [s + ".NS" for s in batch]
        print(f"   prices {i + 1}-{i + len(batch)} of {len(symbols)} ...", flush=True)
        try:
            df = sd.retry(lambda: sd.yf.download(ticks, start=start, group_by="ticker", auto_adjust=False,
                                                 threads=True, progress=False), tries=3, delay=3)
        except Exception as e:  # noqa: BLE001
            print(f"   ! batch failed: {str(e)[:100]}")
            continue
        for s, t in zip(batch, ticks):
            d = _extract(df, t)
            if d is not None:
                out[s] = d
    return out


# ======================================================================================
# 3. STAGE 1 - fast performance screen
# ======================================================================================
def _rank(vals):
    return pd.Series(vals, dtype="float64").rank(pct=True).fillna(0).tolist()


def stage1(rows, cfg, prices, nifty, now):
    stats = {"size": len(rows), "with_data": 0, "liquid": 0, "uptrend": 0}
    recs = []
    for r in rows:
        df = prices.get(r["symbol"])
        if df is None or len(df) < MIN_HISTORY_DAYS:
            continue
        if (now.date() - df.index[-1].date()).days > 7:       # halted / delisted / stale
            continue
        try:
            t = sd.compute_technicals(df, nifty)
        except Exception:  # noqa: BLE001
            continue
        if t["ret_3m"] is None or t["ret_6m"] is None:
            continue
        stats["with_data"] += 1
        turnover = float((df["Close"] * df["Volume"]).iloc[-20:].mean()) / 1e7  # Rs crore per day
        if turnover < cfg["min_turnover_cr"] or (t["price"] or 0) < 10:
            continue
        recs.append({"row": r, "df": df, "t": t, "turnover_cr": turnover})
    stats["liquid"] = len(recs)
    if not recs:
        return [], stats
    # performance score, ranked within the group
    p3, p6, p1 = _rank([x["t"]["ret_3m"] for x in recs]), _rank([x["t"]["ret_6m"] for x in recs]), \
        _rank([x["t"]["ret_1m"] if x["t"]["ret_1m"] is not None else np.nan for x in recs])
    pp = _rank([x["t"]["pos_52w"] if x["t"]["pos_52w"] is not None else np.nan for x in recs])
    for i, x in enumerate(recs):
        t = x["t"]
        trend = ((t["price"] > t["sma50"]) + (t["sma50"] > t["sma200"]) + (t["price"] > t["sma200"])) / 3 \
            if t["sma50"] and t["sma200"] else 0
        x["mom"] = round(100 * (0.30 * p3[i] + 0.25 * p6[i] + 0.15 * p1[i] + 0.15 * trend + 0.15 * pp[i]), 1)
    recs.sort(key=lambda x: -x["mom"])
    for i, x in enumerate(recs, 1):
        x["mom_rank"] = i
    up = [x for x in recs if x["t"]["sma200"] and x["t"]["price"] > x["t"]["sma200"]]
    stats["uptrend"] = len(up)
    return up, stats


# ======================================================================================
# 4. DEMO DATA
# ======================================================================================
def demo_universe(key, n):
    rnd = random.Random(key)
    inds = ["Capital Goods", "Information Technology", "Healthcare", "Financial Services", "Automobile",
            "Fast Moving Consumer Goods", "Chemicals", "Power", "Metals & Mining", "Realty"]
    return [{"symbol": f"{key[0].upper()}DEMO{i:03d}", "name": f"Demo {key.title()} Cap Company {i:03d}",
             "industry": rnd.choice(inds)} for i in range(1, n + 1)]


# ======================================================================================
# 5. MAIN
# ======================================================================================
def fmt_pct(v):
    return "n/a" if v is None else f"{v:+.0f}%"


def main():
    global OUT_DIR
    ap = argparse.ArgumentParser(description="Build the daily top-10 picks dashboard")
    ap.add_argument("--demo", action="store_true", help="synthetic data to preview the layout (not real)")
    ap.add_argument("--open", action="store_true", help="open the page when done")
    ap.add_argument("--shortlist", type=int, default=SHORTLIST, help="stocks per group sent to the deep check")
    ap.add_argument("--top", type=int, default=TOP_N, help="picks per group")
    ap.add_argument("--out", default=str(OUT_DIR))
    args = ap.parse_args()
    OUT_DIR = Path(args.out)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if not args.demo and (sd.yf is None or sd.requests is None):
        sys.exit("Missing packages. Run:  pip install -r requirements.txt")

    now = datetime.now(sd.IST)
    cache_path = OUT_DIR / "universe_cache.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}

    # --- universe
    print("Step 1/4  Getting the large, mid and small cap lists ...")
    universe, sources, seen = {}, {}, set()
    for key, cfg in BUCKETS.items():
        if args.demo:
            rows, src = demo_universe(key, {"large": 100, "mid": 150, "small": 250}[key]), "demo"
        else:
            rows, src = load_universe(key, cfg, cache)
        rows = [r for r in rows if r["symbol"] not in seen and r["symbol"] not in EXCLUDE_SYMBOLS]
        seen.update(r["symbol"] for r in rows)
        universe[key], sources[key] = rows, src
        print(f"   {cfg['label']:<10} {len(rows)} stocks  <- {src}")
    if not args.demo:
        cache_path.write_text(json.dumps(cache), encoding="utf-8")

    # --- prices
    print("Step 2/4  Downloading prices and ranking by performance ...")
    if args.demo:
        nifty = sd.demo_nifty(now)
        prices = {r["symbol"]: sd.demo_bundle({"name": r["name"], "nse": r["symbol"]}, now)[0]
                  for rows in universe.values() for r in rows}
    else:
        try:
            nifty = sd.fetch_prices("^NSEI")["Close"]
        except Exception as e:  # noqa: BLE001
            nifty = None
            print(f"   ! Could not fetch Nifty ({e}); relative-strength checks skipped")
        prices = bulk_prices([r["symbol"] for rows in universe.values() for r in rows], now)
        total = sum(len(v) for v in universe.values())
        if len(prices) < 0.5 * total:
            sys.exit(f"Only {len(prices)} of {total} price histories downloaded. Check your internet and try again.")
    market = None
    if nifty is not None and len(nifty) > 200:
        market = {"nifty": float(nifty.iloc[-1]), "change_pct": float((nifty.iloc[-1] / nifty.iloc[-2] - 1) * 100),
                  "above_200dma": bool(nifty.iloc[-1] > nifty.rolling(200).mean().iloc[-1]),
                  "ret_3m": float((nifty.iloc[-1] / nifty.iloc[-64] - 1) * 100)}

    short, stats = {}, {}
    for key, cfg in BUCKETS.items():
        up, st = stage1(universe[key], cfg, prices, nifty, now)
        short[key] = up[:args.shortlist]
        st.update(label=cfg["label"], index=cfg["index"], source=sources[key], min_turnover_cr=cfg["min_turnover_cr"],
                  shortlisted=len(short[key]), liquid_n=st["liquid"])
        stats[key] = st
        print(f"   {cfg['label']:<10} {st['size']} listed -> {st['with_data']} with {MIN_HISTORY_DAYS}+ days of prices "
              f"-> {st['liquid']} liquid -> {st['uptrend']} in an uptrend -> {len(short[key])} shortlisted")

    # --- previous run, for NEW / up / down markers
    cur, prev = OUT_DIR / "picks_data.json", OUT_DIR / "picks_prev.json"
    if cur.exists():
        try:
            if json.loads(cur.read_text(encoding="utf-8")).get("generated_at", "")[:10] != now.date().isoformat():
                shutil.copy(cur, prev)
        except Exception:  # noqa: BLE001
            pass
    prev_rank = {}
    if prev.exists():
        try:
            for s in json.loads(prev.read_text(encoding="utf-8"))["stocks"]:
                prev_rank[(s["bucket"], s["nse"])] = s["rank"]
        except Exception:  # noqa: BLE001
            prev_rank = {}

    # --- stage 2: deep check, same engine as the watchlist dashboard
    total_deep = sum(len(v) for v in short.values())
    print(f"Step 3/4  Deep-checking {total_deep} shortlisted stocks (results, news, events) ...")
    picks, done = [], 0
    for key, cfg in BUCKETS.items():
        graded = []
        for rec in short[key]:
            done += 1
            r = rec["row"]
            print(f"   [{done}/{total_deep}] {r['name']} ({r['symbol']})", flush=True)
            s = sd.build_stock({"name": r["name"], "nse": r["symbol"], "news": r["name"]}, nifty, now,
                               demo=args.demo, manual_events={}, prices_override=rec["df"])
            t = rec["t"]
            s.update(bucket=key, industry=r["industry"], sector=r["industry"] or s.get("sector"),
                     mom_score=rec["mom"], turnover_cr=rec["turnover_cr"])
            s["notes"].insert(0, (f"Screen: ranked #{rec['mom_rank']} of {stats[key]['liquid']} liquid {cfg['label'].lower()} "
                                  f"stocks on performance (1 month {fmt_pct(t['ret_1m'])}, 3 months {fmt_pct(t['ret_3m'])}, "
                                  f"6 months {fmt_pct(t['ret_6m'])}). Average daily traded value about ₹{rec['turnover_cr']:.0f} crore."))
            graded.append(s)
            if not args.demo:
                time.sleep(1.0)
        ok = [s for s in graded if s["verdict"] in ALLOWED_VERDICTS and s["score"] is not None]
        ok.sort(key=lambda s: -s["score"])
        shown = ok[:args.top]
        for i, s in enumerate(shown, 1):
            s["rank"] = i
            if prev_rank:
                pr = prev_rank.get((key, s["nse"]))
                s["is_new"] = pr is None
                s["rank_change"] = None if pr is None else pr - i
            else:
                s["is_new"], s["rank_change"] = None, None
        stats[key].update(passed=len(ok), shown=len(shown), checked=len(graded))
        picks += shown

    # --- write outputs
    print("Step 4/4  Writing the dashboard ...")
    payload = sd.clean({
        "generated_at": now.isoformat(), "generated_human": now.strftime("%d %b %Y, %I:%M %p IST"),
        "demo": args.demo, "market": market, "top_n": args.top, "stocks": picks, "universe": stats,
        "method": {"pillar_weights": sd.PILLAR_WEIGHTS, "cutoffs": sd.VERDICT_CUTOFFS,
                   "allowed": list(ALLOWED_VERDICTS)},
    })
    cur.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    blob = json.dumps(payload, allow_nan=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    out_html = OUT_DIR / "picks.html"
    out_html.write_text(TEMPLATE.read_text(encoding="utf-8").replace("__DATA_JSON__", blob), encoding="utf-8")

    if not args.demo:
        log = OUT_DIR / "picks_log.csv"
        have = set()
        if log.exists():
            with log.open(newline="", encoding="utf-8") as f:
                have = {(r["date"], r["group"], r["symbol"]) for r in csv.DictReader(f)}
        new = not log.exists()
        with log.open("a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["date", "group", "rank", "symbol", "name", "price", "score", "verdict", "confidence"])
            for s in picks:
                k = (now.date().isoformat(), BUCKETS[s["bucket"]]["label"], s["nse"])
                if k not in have:
                    w.writerow([k[0], k[1], s["rank"], s["nse"], s["name"], round(s["price"], 2) if s.get("price") else "",
                                s["score"], s["verdict"], s["confidence"]])

    print()
    for key, cfg in BUCKETS.items():
        print(f"{cfg['label']}:")
        for s in [p for p in picks if p["bucket"] == key]:
            print(f"   {s['rank']:>2}. {s['name'][:34]:<34} {s['verdict']:<12} score {s['score']:<5} {s['confidence']}")
        if stats[key]["shown"] < args.top:
            print(f"   (only {stats[key]['shown']} passed every check today)")
    print(f"\nDone. Dashboard: {out_html}")
    if args.open:
        webbrowser.open(out_html.as_uri())


if __name__ == "__main__":
    main()

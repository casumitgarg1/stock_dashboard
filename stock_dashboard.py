#!/usr/bin/env python3
"""
Watchlist dashboard builder
===========================
Pulls prices, quarterly/annual results, news and upcoming events for the stocks in
WATCHLIST, scores each one, and writes a self-contained dashboard.html.

    python stock_dashboard.py              # fetch live data, build output/dashboard.html
    python stock_dashboard.py --open       # ...and open it in your browser
    python stock_dashboard.py --only HAL,OFSS
    python stock_dashboard.py --demo       # synthetic data, to preview the layout (NOT real)

Sources (all free, no API keys):
    Prices, valuation, analyst targets ...... Yahoo Finance (yfinance)
    Quarterly / annual results .............. screener.in  (fallback: Yahoo Finance)
    News ..................................... Google News RSS + Yahoo Finance
    Events (results dates, dividends, etc.) .. NSE India event calendar + Yahoo Finance + events.csv

This is a rule-based screening tool, not investment advice.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import sys
import time
import webbrowser
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from io import StringIO
from pathlib import Path
from urllib.parse import quote

import numpy as np
import pandas as pd

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None
try:
    import yfinance as yf
except ImportError:  # pragma: no cover
    yf = None

HERE = Path(__file__).resolve().parent
OUT_DIR = HERE / "output"
TEMPLATE = HERE / "dashboard_template.html"
EVENTS_CSV = HERE / "events.csv"  # optional: your own dates -> symbol,date,event
IST = timezone(timedelta(hours=5, minutes=30))

# --------------------------------------------------------------------------------------
# 1. YOUR WATCHLIST  (edit freely)
#    nse      = NSE symbol. Yahoo ticker defaults to nse + ".NS", screener.in uses nse.
#    Override with yahoo= / screener= if a lookup fails. news= sets the news search phrase.
#    CHECK these map to the companies you mean (see README "Verify your tickers").
# --------------------------------------------------------------------------------------
WATCHLIST = [
    dict(name="Mahindra & Mahindra", nse="M&M", news="Mahindra & Mahindra M&M"),
    dict(name="Eternal (Zomato)", nse="ETERNAL", news="Eternal Zomato"),
    dict(name="Hindustan Aeronautics", nse="HAL", news="Hindustan Aeronautics HAL"),
    dict(name="Bosch Ltd", nse="BOSCHLTD", news="Bosch Limited India"),
    dict(name="Zen Technologies", nse="ZENTEC", news="Zen Technologies"),
    dict(name="Gujarat Mineral Development Corp", nse="GMDCLTD", news="GMDC Gujarat Mineral Development"),
    dict(name="Bharat Forge", nse="BHARATFORG", news="Bharat Forge"),
    dict(name="Hitachi Energy India", nse="POWERINDIA", news="Hitachi Energy India"),
    dict(name="Oracle Financial Services", nse="OFSS", news="Oracle Financial Services Software OFSS"),
    dict(name="Divi's Laboratories", nse="DIVISLAB", news="Divi's Laboratories"),
    dict(name="Laurus Labs", nse="LAURUSLABS", news="Laurus Labs"),
    dict(name="Kirloskar Oil Engines", nse="KIRLOSENG", news="Kirloskar Oil Engines"),
    dict(name="MTAR Technologies", nse="MTARTECH", news="MTAR Technologies"),
    dict(name="Apar Industries", nse="APARINDS", news="Apar Industries"),
    dict(name="Persistent Systems", nse="PERSISTENT", news="Persistent Systems"),
    dict(name="Data Patterns", nse="DATAPATTNS", news="Data Patterns India"),
    dict(name="ideaForge Technology", nse="IDEAFORGE", news="ideaForge Technology"),
    dict(name="Nykaa (FSN E-Commerce)", nse="NYKAA", news="Nykaa FSN E-Commerce"),
    # ---- added later ----
    dict(name="Adani Ports & SEZ", nse="ADANIPORTS", news="Adani Ports"),
    dict(name="Adani Power", nse="ADANIPOWER", news="Adani Power"),
    dict(name="Tata Power", nse="TATAPOWER", news="Tata Power"),
    dict(name="CG Power & Industrial", nse="CGPOWER", news="CG Power and Industrial Solutions"),
    dict(name="Valor Estate (DB Realty)", nse="DBREALTY", news="Valor Estate DB Realty",
         note="D B Realty is now called Valor Estate but still trades as DBREALTY. It has announced a hotel-business demerger (Advent Hotels), which can distort price history and year-on-year comparisons."),
    dict(name="Netweb Technologies", nse="NETWEB", news="Netweb Technologies India"),
    dict(name="HCL Technologies", nse="HCLTECH", news="HCL Technologies HCLTech"),
    dict(name="Infosys", nse="INFY", news="Infosys"),
    dict(name="CAMS", nse="CAMS", news="Computer Age Management Services CAMS"),
    dict(name="InterGlobe Aviation (IndiGo)", nse="INDIGO", news="IndiGo InterGlobe Aviation"),
    dict(name="Siemens Ltd", nse="SIEMENS", news="Siemens Limited India"),
    dict(name="Samvardhana Motherson", nse="MOTHERSON", news="Samvardhana Motherson"),
    dict(name="Radico Khaitan", nse="RADICO", news="Radico Khaitan"),
    dict(name="Polycab India", nse="POLYCAB", news="Polycab India"),
    dict(name="ABB India", nse="ABB", news="ABB India"),
    dict(name="Dixon Technologies", nse="DIXON", news="Dixon Technologies"),
    dict(name="BSE Ltd", nse="BSE", news="BSE Ltd stock exchange shares"),
    dict(name="National Stock Exchange (NSE)", nse="NSE", yahoo="544937.BO", screener="544937",
         nse_events=False, news="National Stock Exchange of India NSE shares",
         note="NSE listed on 24 Sep 2026 and trades only on BSE (code 544937), because it cannot list on its own platform. Prices come from BSE. It has very little history, so trend checks are limited."),
    dict(name="Cupid Ltd", nse="CUPID", news="Cupid Limited"),
    dict(name="Multi Commodity Exchange (MCX)", nse="MCX", news="Multi Commodity Exchange MCX"),
    dict(name="Eicher Motors", nse="EICHERMOT", news="Eicher Motors Royal Enfield"),
    dict(name="Deepak Fertilisers", nse="DEEPAKFERT", news="Deepak Fertilisers"),
    dict(name="Tata Silver ETF", nse="TATSILV", etf=True, news="Tata Silver ETF silver price",
         note="This is an ETF that tracks the silver price, not a company. It has no profits or results, so the score uses only price technicals and news, and confidence stays Low."),
    dict(name="Hindustan Zinc", nse="HINDZINC", news="Hindustan Zinc"),
    dict(name="Bharat Coking Coal", nse="BHARATCOAL", news="Bharat Coking Coal BCCL"),
    dict(name="Waaree Energies", nse="WAAREEENER", news="Waaree Energies"),
    dict(name="Bharti Airtel", nse="BHARTIARTL", news="Bharti Airtel"),
    dict(name="Wockhardt", nse="WOCKPHARMA", news="Wockhardt"),
    dict(name="RR Kabel", nse="RRKABEL", news="RR Kabel"),
    dict(name="LG Electronics India", nse="LGEINDIA", news="LG Electronics India"),
]

# --------------------------------------------------------------------------------------
# 2. SCORING SETTINGS  (edit to taste)
# --------------------------------------------------------------------------------------
PILLAR_WEIGHTS = {"technical": 0.35, "results": 0.35, "valuation": 0.15, "news": 0.15}
VERDICT_CUTOFFS = {"BUY": 70, "BUY ON DIPS": 58, "WAIT": 45}  # below 45 -> AVOID
NEWS_LOOKBACK_DAYS = 14
UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept-Language": "en-IN,en;q=0.9",
}


# ======================================================================================
# helpers
# ======================================================================================
def retry(fn, tries=3, delay=1.5):
    last = None
    for i in range(tries):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(delay * (i + 1))
    raise last


def num(x):
    """Best-effort float; None for NaN/inf/garbage."""
    try:
        f = float(x)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except (TypeError, ValueError):
        return None


def clean(obj):
    """Make anything JSON-safe (NaN -> None, numpy -> python)."""
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        return num(obj)
    if isinstance(obj, (pd.Timestamp, datetime, date)):
        return obj.isoformat()
    return obj


def parse_date(s):
    if isinstance(s, (datetime, pd.Timestamp)):
        return s.date()
    if isinstance(s, date):
        return s
    s = str(s).strip()
    for fmt in ("%d-%b-%Y", "%Y-%m-%d", "%d-%m-%Y", "%d %b %Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    try:
        return pd.to_datetime(s).date()
    except Exception:  # noqa: BLE001
        return None


def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


# ======================================================================================
# 3. FETCHERS  (each returns plain python / pandas; raise on failure)
# ======================================================================================
def fetch_prices(ysym):
    if yf is None:
        raise RuntimeError("yfinance not installed (pip install -r requirements.txt)")
    df = retry(lambda: yf.Ticker(ysym).history(period="2y", interval="1d", auto_adjust=False))
    if df is None or df.empty or len(df) < 30:
        raise ValueError(f"price history too short for {ysym} ({len(df)} days)")
    df.index = pd.to_datetime(df.index).tz_localize(None)
    return df[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])


INFO_KEYS = [
    "sector", "industry", "marketCap", "trailingPE", "forwardPE", "priceToBook",
    "dividendYield", "returnOnEquity", "debtToEquity", "targetMeanPrice",
    "targetHighPrice", "targetLowPrice", "recommendationMean", "numberOfAnalystOpinions",
]


def fetch_info(ysym):
    info = retry(lambda: yf.Ticker(ysym).info or {}, tries=2)
    return {k: info.get(k) for k in INFO_KEYS}


# ---- screener.in -------------------------------------------------------------------
_LABELS = [
    ("revenue", ("sales", "revenue")),
    ("op_profit", ("operating profit",)),
    ("net_profit", ("net profit",)),
    ("eps", ("eps in rs", "eps")),
]


def _norm_label(s):
    s = re.sub(r"[^a-z% ]+", " ", str(s).lower())
    return re.sub(r"\s+", " ", s).strip()


def _to_float(v):
    if v is None:
        return None
    s = str(v).replace(",", "").replace("%", "").strip()
    if s in ("", "nan", "-", "—"):
        return None
    return num(s)


def _screener_table(html, section_id):
    m = re.search(rf'<section[^>]*id="{section_id}"[\s\S]*?</section>', html)
    if not m:
        raise ValueError(f"section {section_id} not found")
    tbl = pd.read_html(StringIO(m.group(0)))[0]
    tbl = tbl.rename(columns={tbl.columns[0]: "label"})
    out = []
    cols = [c for c in tbl.columns if c != "label"]
    for c in cols:
        rec = {"label": str(c).strip()}
        for _, row in tbl.iterrows():
            key = _norm_label(row["label"])
            for field, starts in _LABELS:
                if any(key.startswith(st) for st in starts) and field not in rec:
                    rec[field] = _to_float(row[c])
        if rec.get("revenue") is not None or rec.get("net_profit") is not None:
            out.append(rec)
    return out  # oldest -> newest


def fetch_screener(sym):
    if requests is None:
        raise RuntimeError("requests not installed")
    base = f"https://www.screener.in/company/{quote(sym, safe='')}/"
    html = None
    for suffix in ("consolidated/", ""):
        r = retry(lambda: requests.get(base + suffix, headers=UA, timeout=25), tries=2)
        if r.status_code == 200 and 'id="quarters"' in r.text:
            html = r.text
            break
    if html is None:
        raise ValueError("screener.in page not found for " + sym)
    quarters = _screener_table(html, "quarters")
    try:
        annual = _screener_table(html, "profit-loss")
    except Exception:  # noqa: BLE001
        annual = []
    return quarters, annual


# ---- Yahoo fallback ----------------------------------------------------------------
def _yahoo_statement(df):
    """yfinance statement DataFrame -> list oldest->newest in Rs crore."""
    if df is None or df.empty:
        return []
    rows = {
        "revenue": ["Total Revenue", "Operating Revenue"],
        "op_profit": ["Operating Income", "EBITDA", "Normalized EBITDA"],
        "net_profit": ["Net Income", "Net Income Common Stockholders"],
        "eps": ["Diluted EPS", "Basic EPS"],
    }
    out = []
    for col in df.columns:
        rec = {"label": pd.Timestamp(col).strftime("%b %Y")}
        for field, names in rows.items():
            for n in names:
                if n in df.index and num(df.loc[n, col]) is not None:
                    v = num(df.loc[n, col])
                    rec[field] = v if field == "eps" else v / 1e7
                    break
        out.append(rec)
    return out[::-1]


def fetch_yahoo_results(ysym):
    t = yf.Ticker(ysym)
    q = _yahoo_statement(retry(lambda: t.quarterly_income_stmt, tries=2))
    a = _yahoo_statement(retry(lambda: t.income_stmt, tries=2))
    if not q:
        raise ValueError("no quarterly data from Yahoo")
    return q, a


# ---- news -------------------------------------------------------------------------
def fetch_google_news(query):
    q = quote(f'{query} stock when:{NEWS_LOOKBACK_DAYS}d')
    url = f"https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"
    r = retry(lambda: requests.get(url, headers=UA, timeout=20), tries=2)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        src = it.findtext("source") or ""
        if src and title.endswith(" - " + src):
            title = title[: -len(src) - 3]
        try:
            when = parsedate_to_datetime(it.findtext("pubDate")).astimezone(IST)
        except Exception:  # noqa: BLE001
            continue
        items.append({"title": title, "link": it.findtext("link") or "", "source": src or "Google News",
                      "published": when.isoformat()})
    return items


def fetch_yahoo_news(ysym):
    out = []
    for n in (retry(lambda: yf.Ticker(ysym).news, tries=2) or []):
        c = n.get("content", n)  # newer yfinance nests under "content"
        title = c.get("title")
        if not title:
            continue
        link = (c.get("canonicalUrl") or {}).get("url") or c.get("link") or ""
        src = (c.get("provider") or {}).get("displayName") or c.get("publisher") or "Yahoo Finance"
        ts = c.get("pubDate") or c.get("providerPublishTime")
        try:
            when = (datetime.fromtimestamp(ts, tz=IST) if isinstance(ts, (int, float))
                    else pd.to_datetime(ts, utc=True).tz_convert(IST).to_pydatetime())
        except Exception:  # noqa: BLE001
            continue
        out.append({"title": title, "link": link, "source": src, "published": when.isoformat()})
    return out


# ---- events -----------------------------------------------------------------------
def classify_event(text):
    t = text.lower()
    if "result" in t:
        return "Results"
    if "dividend" in t:
        return "Dividend"
    if "bonus" in t or "split" in t or "sub-division" in t:
        return "Bonus / split"
    if "buyback" in t or "buy back" in t:
        return "Buyback"
    if "agm" in t or "annual general" in t:
        return "AGM"
    if "fund" in t or "raising" in t or "qip" in t:
        return "Fund raise"
    return "Board meeting" if "board" in t else "Corporate action"


def fetch_yahoo_events(ysym):
    cal = retry(lambda: yf.Ticker(ysym).calendar, tries=2)
    out = []
    if isinstance(cal, pd.DataFrame):
        cal = {k: list(cal.loc[k].values) for k in cal.index}
    for key, typ in (("Earnings Date", "Results"), ("Ex-Dividend Date", "Ex-dividend"),
                     ("Dividend Date", "Dividend payout")):
        v = (cal or {}).get(key)
        for d in (v if isinstance(v, (list, tuple)) else [v]):
            d = parse_date(d) if d is not None else None
            if d:
                out.append({"date": d, "type": typ, "title": f"{typ} (Yahoo Finance)", "source": "Yahoo Finance"})
    return out


_nse_session = None


def _nse():
    global _nse_session
    if _nse_session is None:
        s = requests.Session()
        s.headers.update({**UA, "Accept": "application/json, text/plain, */*",
                          "Referer": "https://www.nseindia.com/"})
        s.get("https://www.nseindia.com", timeout=20)  # sets the cookies NSE expects
        _nse_session = s
    return _nse_session


def fetch_nse_events(sym):
    s = _nse()
    out = []
    r = s.get("https://www.nseindia.com/api/event-calendar", params={"index": "equities", "symbol": sym}, timeout=20)
    r.raise_for_status()
    for e in r.json() or []:
        d = parse_date(e.get("date"))
        if d:
            purpose = f"{e.get('purpose', '')} {e.get('bm_desc', '')}".strip()
            out.append({"date": d, "type": classify_event(purpose), "title": purpose[:140] or "Board meeting",
                        "source": "NSE"})
    r = s.get("https://www.nseindia.com/api/corporates-corporateActions", params={"index": "equities", "symbol": sym}, timeout=20)
    r.raise_for_status()
    for e in r.json() or []:
        d = parse_date(e.get("exDate"))
        if d:
            subj = str(e.get("subject", ""))
            out.append({"date": d, "type": classify_event(subj), "title": f"Ex-date: {subj}"[:140], "source": "NSE"})
    return out


def load_manual_events():
    """events.csv: symbol,date,event   (date as YYYY-MM-DD)"""
    out = {}
    if not EVENTS_CSV.exists():
        return out
    with EVENTS_CSV.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            d = parse_date(row.get("date", ""))
            if d and row.get("symbol"):
                out.setdefault(row["symbol"].strip().upper(), []).append(
                    {"date": d, "type": classify_event(row.get("event", "")), "title": row.get("event", ""),
                     "source": "events.csv"})
    return out


# ======================================================================================
# 4. TECHNICALS
# ======================================================================================
def rsi(close, n=14):
    d = close.diff()
    up, dn = d.clip(lower=0), -d.clip(upper=0)
    ru = up.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rd = dn.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    out = 100 - 100 / (1 + ru / rd.replace(0, np.nan))
    out[(rd == 0) & ru.notna()] = 100
    return out


def compute_technicals(df, nifty_close=None):
    c, h, l, v = df["Close"], df["High"], df["Low"], df["Volume"]
    sma20, sma50, sma200 = c.rolling(20).mean(), c.rolling(50).mean(), c.rolling(200).mean()
    macd = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    macd_sig = macd.ewm(span=9, adjust=False).mean()
    hist = macd - macd_sig
    sd20 = c.rolling(20).std()
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    r = rsi(c)

    def last(s):
        return num(s.iloc[-1]) if len(s) else None

    def ret(series, n):
        return (series.iloc[-1] / series.iloc[-1 - n] - 1) * 100 if len(series) > n else None

    price = last(c)
    hh, ll = num(h.iloc[-252:].max()), num(l.iloc[-252:].min())
    pos = (price - ll) / (hh - ll) if hh and ll is not None and hh > ll else None
    vol20, vol60 = num(v.iloc[-20:].mean()), num(v.iloc[-60:].mean())
    vol_ratio = vol20 / vol60 if vol20 and vol60 else None

    rs3m = None
    if nifty_close is not None and len(c) > 64:
        nf = nifty_close.reindex(c.index, method="ffill").dropna()
        if len(nf) > 64:
            rs3m = ret(c, 63) - ret(nf, 63)

    # nearest support / resistance from a handful of well-known levels
    lows = [x for x in (last(sma20), last(sma50), last(sma200), num(l.iloc[-20:].min()), num(l.iloc[-60:].min())) if x]
    highs = [x for x in (num(h.iloc[-20:].max()), num(h.iloc[-60:].max()), hh, last(sma50), last(sma200)) if x]
    support = max([x for x in lows if x < price * 0.999], default=None)
    resistance = min([x for x in highs if x > price * 1.001], default=None)

    n = 130
    tail = c.iloc[-n:]
    chart = {
        "dates": [d.strftime("%Y-%m-%d") for d in tail.index],
        "close": [round(x, 2) for x in tail.values],
        "sma50": [None if pd.isna(x) else round(x, 2) for x in sma50.iloc[-n:].values],
        "sma200": [None if pd.isna(x) else round(x, 2) for x in sma200.iloc[-n:].values],
    }
    return {
        "price": price, "prev_close": num(c.iloc[-2]) if len(c) > 1 else None,
        "as_of": c.index[-1].date().isoformat(), "history_days": int(len(c)),
        "rsi": last(r), "sma20": last(sma20), "sma50": last(sma50), "sma200": last(sma200),
        "macd": last(macd), "macd_signal": last(macd_sig), "macd_hist": last(hist),
        "macd_hist_prev": num(hist.iloc[-2]) if len(hist) > 1 else None,
        "bb_upper": last(sma20 + 2 * sd20), "bb_lower": last(sma20 - 2 * sd20),
        "atr": last(atr), "high_52w": hh, "low_52w": ll, "pos_52w": pos,
        "vol_ratio": vol_ratio, "ret_1m": ret(c, 21), "ret_3m": ret(c, 63), "ret_6m": ret(c, 126),
        "ret_1y": ret(c, 252), "rs_3m_vs_nifty": rs3m,
        "support": support, "resistance": resistance, "chart": chart,
    }


# ======================================================================================
# 5. RESULTS COMPARISON  (latest quarter vs previous quarter vs same quarter last year)
# ======================================================================================
def growth(cur, base):
    """Return {pct, state} describing the change from base to cur."""
    if cur is None or base is None:
        return {"pct": None, "state": "na"}
    if base > 0:
        p = (cur - base) / base * 100
        if cur < 0:
            return {"pct": p, "state": "swing_to_loss"}
        return {"pct": p, "state": "up" if p > 0.5 else "down" if p < -0.5 else "flat"}
    if cur > 0:
        return {"pct": None, "state": "turnaround"}
    if cur == base:
        return {"pct": None, "state": "flat"}
    return {"pct": None, "state": "loss_narrowed" if cur > base else "loss_widened"}


def _opm(rec):
    if rec and rec.get("revenue") and rec.get("op_profit") is not None and rec["revenue"] != 0:
        return rec["op_profit"] / rec["revenue"] * 100
    return None


def _find_year_ago(series, latest):
    m = re.match(r"([A-Za-z]{3})\w*\s+(\d{4})", latest["label"])
    if not m:
        return None
    target = f"{m.group(1).title()} {int(m.group(2)) - 1}"
    for rec in series:
        if rec["label"].startswith(target):
            return rec
    return None


def _metric_rows(cur, base_a, base_b):
    """Rows comparing cur against base_a (prev quarter / prev FY) and base_b (year-ago quarter)."""
    rows = []
    for key, label, unit in (("revenue", "Revenue", "₹ Cr"), ("op_profit", "Operating profit", "₹ Cr"),
                             ("opm", "Operating margin", "%"), ("net_profit", "Net profit", "₹ Cr"),
                             ("eps", "EPS", "₹")):
        def g(rec):
            if rec is None:
                return None
            return _opm(rec) if key == "opm" else rec.get(key)

        c, a, b = g(cur), g(base_a), g(base_b)
        if key == "opm":
            qoq = {"pct": None, "state": "na" if c is None or a is None else "up" if c > a else "down",
                   "bps": None if c is None or a is None else (c - a) * 100}
            yoy = {"pct": None, "state": "na" if c is None or b is None else "up" if c > b else "down",
                   "bps": None if c is None or b is None else (c - b) * 100}
        else:
            qoq, yoy = growth(c, a), growth(c, b)
        rows.append({"metric": label, "unit": unit, "key": key, "cur": c, "base_a": a, "base_b": b,
                     "vs_a": qoq, "vs_b": yoy})
    return rows


def analyze_results(quarters, annual):
    out = {"available": False}
    q = [r for r in (quarters or []) if r.get("label")]
    if len(q) >= 2:
        cur, prev = q[-1], q[-2]
        yoy = _find_year_ago(q, cur)
        out.update({
            "available": True, "latest_label": cur["label"], "prev_label": prev["label"],
            "yoy_label": yoy["label"] if yoy else None, "quarter_rows": _metric_rows(cur, prev, yoy),
            "has_yoy": yoy is not None,
        })
    fy = [r for r in (annual or []) if r.get("label") and r["label"].upper() != "TTM"]
    ttm = next((r for r in (annual or []) if r.get("label", "").upper() == "TTM"), None)
    if len(fy) >= 2:
        out["annual"] = {"cur_label": fy[-1]["label"], "prev_label": fy[-2]["label"],
                         "rows": _metric_rows(fy[-1], fy[-2], None), "ttm": ttm is not None}
        out["available"] = True
    return out


def results_summary(res):
    if not res.get("quarter_rows"):
        return None
    rows = {r["key"]: r for r in res["quarter_rows"]}
    parts = []
    np_ = rows["net_profit"]
    for lab, g in (("YoY", np_["vs_b"]), ("QoQ", np_["vs_a"])):
        if g["pct"] is not None:
            parts.append(f"net profit {g['pct']:+.0f}% {lab}")
        elif g["state"] in ("turnaround", "swing_to_loss", "loss_narrowed", "loss_widened"):
            parts.append("net profit " + g["state"].replace("_", " ") + f" {lab}")
    rv = rows["revenue"]["vs_b"]
    if rv["pct"] is not None:
        parts.append(f"revenue {rv['pct']:+.0f}% YoY")
    bps = rows["opm"]["vs_b"].get("bps")
    if bps is not None:
        parts.append(f"margin {bps:+.0f} bps YoY")
    return (res["latest_label"] + ": " + ", ".join(parts)) if parts else None


# ======================================================================================
# 6. NEWS SENTIMENT  (transparent keyword scoring - crude, read the headlines too)
# ======================================================================================
POS = ["surge", "surges", "jumps", "jump", "soars", "rallies", "rally", "gains", "rises", "climbs", "record",
       "beats", "beat estimates", "strong", "robust", "order win", "bags", "wins", "secures", "upgrade",
       "upgrades", "outperform", "buy rating", "raises target", "target raised", "profit jumps", "profit rises",
       "profit up", "growth", "expansion", "approval", "approved", "acquires", "acquisition", "dividend",
       "bonus", "breakout", "all-time high", "52-week high", "bullish", "boost", "orders worth",
       "order inflow", "partnership", "contract win", "positive"]
NEG = ["falls", "fall", "drops", "plunges", "slumps", "tumbles", "declines", "slides", "sinks", "misses",
       "missed", "weak", "downgrade", "downgrades", "sell rating", "cuts target", "target cut", "profit falls",
       "profit drops", "loss", "losses", "probe", "fraud", "penalty", "fined", "raid", "default", "resigns",
       "resignation", "recall", "ban", "tariff", "lawsuit", "investigation", "concern", "concerns", "bearish",
       "negative", "pressure", "selloff", "sell-off", "52-week low", "slowdown", "delay", "delays",
       "cancelled", "stake sale", "pledge", "plunge", "crash"]
_pos_re = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in POS) + r")\b", re.I)
_neg_re = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in NEG) + r")\b", re.I)


def headline_score(title):
    p, n = len(_pos_re.findall(title)), len(_neg_re.findall(title))
    return min(p, 2) - min(n, 2)


def analyze_news(items, now):
    seen, rows = set(), []
    for it in sorted(items, key=lambda x: x["published"], reverse=True):
        key = re.sub(r"\W+", "", it["title"].lower())[:60]
        if key in seen:
            continue
        seen.add(key)
        when = datetime.fromisoformat(it["published"])
        age = (now - when).total_seconds() / 86400
        if age > NEWS_LOOKBACK_DAYS or age < -1:
            continue
        s = headline_score(it["title"])
        rows.append({**it, "age_days": round(max(age, 0), 1), "score": s,
                     "tone": "positive" if s > 0 else "negative" if s < 0 else "neutral"})
    rows = rows[:15]
    avg = None
    if rows:
        w = [0.5 ** (r["age_days"] / 5) for r in rows]
        avg = sum(r["score"] * wi for r, wi in zip(rows, w)) / sum(w)
    return rows, avg


# ======================================================================================
# 7. SCORING
# ======================================================================================
def sig(key, label, frac, weight, reading, detail=""):
    return {"key": key, "label": label, "frac": None if frac is None else round(clamp(frac), 3),
            "weight": weight, "reading": reading, "detail": detail}


def pillar(signals):
    got = [s for s in signals if s["frac"] is not None]
    if not got:
        return {"score": None, "signals": signals}
    tw = sum(s["weight"] for s in got)
    return {"score": round(sum(s["frac"] * s["weight"] for s in got) / tw * 100, 1), "signals": signals}


def tech_pillar(t):
    s = []
    p, s20, s50, s200 = t["price"], t["sma20"], t["sma50"], t["sma200"]
    # 1 trend structure
    if p and s50 and s200:
        pts = (p > s200) + (p > s50) + (s50 > s200)
        txt = {3: "Price above 50 & 200-day averages, 50 above 200 (uptrend)",
               2: "Mixed trend: two of three trend checks pass",
               1: "Weak trend: only one of three trend checks passes",
               0: "Price below 50 & 200-day averages, 50 below 200 (downtrend)"}[int(pts)]
        s.append(sig("trend", "Trend", pts / 3, 25, txt, f"Price {p:.1f} | 50-DMA {s50:.1f} | 200-DMA {s200:.1f}"))
    elif p and s50:
        s.append(sig("trend", "Trend", 0.8 if p > s50 else 0.2, 25,
                     "Above 50-day average" if p > s50 else "Below 50-day average", "Not enough history for 200-DMA"))
    elif p and s20:
        s.append(sig("trend", "Trend (short history)", 0.7 if p > s20 else 0.3, 25,
                     "Above 20-day average" if p > s20 else "Below 20-day average",
                     "Too little history for 50/200-day averages"))
    # 2 RSI
    r = t["rsi"]
    if r is not None:
        bands = [(30, 0.35, "Oversold (<30): may bounce, but trend is weak"),
                 (40, 0.3, "Weak momentum"), (50, 0.55, "Neutral-to-soft momentum"),
                 (70, 1.0, "Healthy momentum"), (78, 0.5, "Strong but stretched"),
                 (101, 0.15, "Overbought (>78): chasing risk")]
        frac, txt = next((f, tx) for lim, f, tx in bands if r < lim)
        s.append(sig("rsi", "RSI (14)", frac, 15, txt, f"RSI {r:.0f}"))
    # 3 MACD
    if t["macd"] is not None and t["macd_signal"] is not None:
        above = t["macd"] > t["macd_signal"]
        rising = t["macd_hist"] is not None and t["macd_hist_prev"] is not None and t["macd_hist"] > t["macd_hist_prev"]
        frac = 1.0 if above and rising else 0.7 if above else 0.4 if rising else 0.0
        txt = ("Bullish and strengthening" if above and rising else "Bullish but fading" if above
               else "Bearish but improving" if rising else "Bearish and weakening")
        s.append(sig("macd", "MACD", frac, 15, txt, f"MACD {t['macd']:.2f} vs signal {t['macd_signal']:.2f}"))
    # 4 52-week position
    pos = t["pos_52w"]
    if pos is not None:
        frac = 0.8 if pos >= 0.85 else 1.0 if pos >= 0.5 else 0.5 if pos >= 0.3 else 0.2
        txt = ("Near 52-week high" if pos >= 0.85 else "Upper half of 52-week range" if pos >= 0.5
               else "Lower half of 52-week range" if pos >= 0.3 else "Near 52-week low")
        s.append(sig("range", "52-week position", frac, 15, txt, f"{pos * 100:.0f}% of range (low {t['low_52w']:.1f}, high {t['high_52w']:.1f})"))
    # 5 volume
    vr = t["vol_ratio"]
    if vr is not None and t["ret_1m"] is not None:
        up = t["ret_1m"] > 0
        frac = 1.0 if up and vr >= 1.15 else 0.6 if up else 0.0 if vr >= 1.15 else 0.4
        txt = ("Rising on above-average volume" if up and vr >= 1.15 else "Rising on normal volume" if up
               else "Falling on heavy volume (selling pressure)" if vr >= 1.15 else "Falling on normal volume")
        s.append(sig("volume", "Volume", frac, 10, txt, f"20-day volume is {vr:.2f}x the 60-day average"))
    # 6 relative strength vs Nifty
    rs = t["rs_3m_vs_nifty"]
    if rs is not None:
        frac = 1.0 if rs >= 10 else 0.75 if rs >= 3 else 0.5 if rs >= -3 else 0.25 if rs >= -10 else 0.0
        txt = (f"Beating Nifty by {rs:.0f} pts over 3 months" if rs >= 3 else
               f"Lagging Nifty by {abs(rs):.0f} pts over 3 months" if rs <= -3 else "In line with Nifty over 3 months")
        s.append(sig("rs", "Strength vs Nifty", frac, 20, txt, f"3-month return {t['ret_3m']:+.1f}%" if t["ret_3m"] is not None else ""))
    return pillar(s)


def _growth_frac(g, bands, turnaround=0.85):
    st = g["state"]
    if st == "turnaround":
        return turnaround
    if st in ("swing_to_loss", "loss_widened"):
        return 0.0
    if st == "loss_narrowed":
        return 0.3
    if g["pct"] is None:
        return None
    for lim, f in bands:
        if g["pct"] >= lim:
            return f
    return 0.0


BIG = [(25, 1.0), (10, 0.8), (0, 0.55), (-15, 0.25)]
MID = [(20, 1.0), (10, 0.8), (0, 0.55), (-10, 0.25)]
QOQ = [(10, 1.0), (0, 0.65), (-10, 0.35)]


def _gtxt(g, noun):
    st = g["state"]
    if g["pct"] is not None:
        return f"{noun} {g['pct']:+.1f}%"
    return {"turnaround": f"{noun}: turned profitable", "swing_to_loss": f"{noun}: swung to loss",
            "loss_narrowed": f"{noun}: loss narrowed", "loss_widened": f"{noun}: loss widened"}.get(st, f"{noun}: n/a")


def results_pillar(res):
    s = []
    if res.get("quarter_rows"):
        rows = {r["key"]: r for r in res["quarter_rows"]}
        yl = res.get("yoy_label") or "year-ago"
        f = _growth_frac(rows["net_profit"]["vs_b"], BIG)
        if f is not None:
            s.append(sig("np_yoy", "Net profit vs year-ago quarter", f, 25, _gtxt(rows["net_profit"]["vs_b"], "Net profit YoY"),
                         f"{res['latest_label']} vs {yl}"))
        f = _growth_frac(rows["revenue"]["vs_b"], MID)
        if f is not None:
            s.append(sig("rev_yoy", "Revenue vs year-ago quarter", f, 20, _gtxt(rows["revenue"]["vs_b"], "Revenue YoY"),
                         f"{res['latest_label']} vs {yl}"))
        bps = rows["opm"]["vs_b"].get("bps")
        if bps is not None:
            f = 1.0 if bps >= 100 else 0.7 if bps >= 0 else 0.4 if bps >= -100 else 0.0
            s.append(sig("opm_yoy", "Operating margin vs year-ago", f, 15, f"Margin {bps:+.0f} bps YoY",
                         f"{rows['opm']['cur']:.1f}% now vs {rows['opm']['base_b']:.1f}%"))
        f = _growth_frac(rows["eps"]["vs_b"], BIG)
        if f is not None:
            s.append(sig("eps_yoy", "EPS vs year-ago quarter", f, 10, _gtxt(rows["eps"]["vs_b"], "EPS YoY")))
        f = _growth_frac(rows["net_profit"]["vs_a"], QOQ)
        if f is not None:
            s.append(sig("np_qoq", "Net profit vs previous quarter", f, 10, _gtxt(rows["net_profit"]["vs_a"], "Net profit QoQ"),
                         f"{res['latest_label']} vs {res['prev_label']}"))
        f = _growth_frac(rows["revenue"]["vs_a"], QOQ)
        if f is not None:
            s.append(sig("rev_qoq", "Revenue vs previous quarter", f, 5, _gtxt(rows["revenue"]["vs_a"], "Revenue QoQ")))
    ann = res.get("annual")
    if ann:
        r = {x["key"]: x for x in ann["rows"]}["net_profit"]
        f = _growth_frac(r["vs_a"], BIG)
        if f is not None:
            s.append(sig("np_fy", "Net profit, latest year vs previous year", f, 15, _gtxt(r["vs_a"], "Net profit, full year"),
                         f"{ann['cur_label']} vs {ann['prev_label']}"))
    return pillar(s)


def valuation_pillar(info, res, price):
    s = []
    tgt, n = num(info.get("targetMeanPrice")), info.get("numberOfAnalystOpinions") or 0
    if tgt and price and n >= 3:
        up = (tgt / price - 1) * 100
        frac = 1.0 if up >= 20 else 0.8 if up >= 10 else 0.55 if up >= 0 else 0.25 if up >= -10 else 0.0
        s.append(sig("target", "Analyst target", frac, 40, f"Average target is {up:+.0f}% from price",
                     f"Target {tgt:.0f} from {int(n)} analysts"))
    rec = num(info.get("recommendationMean"))
    if rec is not None and n >= 3:
        frac = 1.0 if rec <= 2 else 0.75 if rec <= 2.5 else 0.5 if rec <= 3 else 0.25 if rec <= 3.5 else 0.0
        word = "Buy-leaning" if rec <= 2.5 else "Hold" if rec <= 3.5 else "Sell-leaning"
        s.append(sig("consensus", "Analyst consensus", frac, 30, f"{word} consensus", f"Score {rec:.1f} (1 = strong buy, 5 = sell)"))
    pe = num(info.get("trailingPE"))
    if pe is not None:
        g = None
        if res.get("annual"):
            g = {x["key"]: x for x in res["annual"]["rows"]}["net_profit"]["vs_a"].get("pct")
        if g is None and res.get("quarter_rows"):
            g = {x["key"]: x for x in res["quarter_rows"]}["net_profit"]["vs_b"].get("pct")
        if pe <= 0:
            s.append(sig("pe", "Valuation vs growth", 0.1, 30, "Loss-making: P/E not meaningful"))
        elif g is None or g <= 0:
            frac = 0.7 if pe < 15 else 0.3 if pe < 30 else 0.1
            s.append(sig("pe", "Valuation vs growth", frac, 30, f"P/E {pe:.0f} with no profit growth", f"Trailing P/E {pe:.1f}"))
        else:
            peg = pe / g
            frac = 1.0 if peg <= 1 else 0.8 if peg <= 1.5 else 0.5 if peg <= 2.5 else 0.25 if peg <= 4 else 0.0
            s.append(sig("pe", "Valuation vs growth", frac, 30, f"P/E {pe:.0f} vs profit growth {g:.0f}% (PEG {peg:.1f})",
                         f"Trailing P/E {pe:.1f}"))
    return pillar(s)


def news_pillar(rows, avg):
    if not rows:
        return {"score": None, "signals": []}
    pos = sum(r["tone"] == "positive" for r in rows)
    neg = sum(r["tone"] == "negative" for r in rows)
    frac = clamp(0.5 + 0.25 * (avg or 0))
    txt = "Headlines lean positive" if avg > 0.3 else "Headlines lean negative" if avg < -0.3 else "Headlines are mixed / neutral"
    return pillar([sig("tone", "Headline tone", frac, 100, txt, f"{len(rows)} headlines: {pos} positive, {neg} negative (keyword-based)")])


def decide(stock_out, now):
    P = stock_out["pillars"]
    avail = {k: v["score"] for k, v in P.items() if v["score"] is not None}
    if len(avail) < 2 or not ({"technical", "results"} & set(avail)):
        return None, "NO DATA", "Low", [], [], []
    tw = sum(PILLAR_WEIGHTS[k] for k in avail)
    score = sum(PILLAR_WEIGHTS[k] * v for k, v in avail.items()) / tw
    verdict = ("BUY" if score >= VERDICT_CUTOFFS["BUY"] else "BUY ON DIPS" if score >= VERDICT_CUTOFFS["BUY ON DIPS"]
               else "WAIT" if score >= VERDICT_CUTOFFS["WAIT"] else "AVOID")
    order = ["AVOID", "WAIT", "BUY ON DIPS", "BUY"]
    overrides = []
    t, res = stock_out["technicals"], stock_out["results"]

    def cap(to, why):
        nonlocal verdict
        if order.index(verdict) > order.index(to):
            overrides.append(f"Capped at {to}: {why}.")
            verdict = to

    if t and t.get("price") and t.get("sma200") and t.get("sma50") and t["price"] < t["sma200"] and t["sma50"] < t["sma200"]:
        cap("WAIT", "price is below the 200-day average and the trend is down; wait for it to turn")
    if t and t.get("rsi") and t["rsi"] > 78:
        cap("BUY ON DIPS", f"RSI {t['rsi']:.0f} is overbought; better entries usually come on pullbacks")
    if res.get("quarter_rows"):
        rows = {r["key"]: r for r in res["quarter_rows"]}
        npg, rvg = rows["net_profit"]["vs_b"], rows["revenue"]["vs_b"]
        bad_np = npg["state"] in ("swing_to_loss", "loss_widened") or (npg["pct"] is not None and npg["pct"] < -20)
        if bad_np and rvg["pct"] is not None and rvg["pct"] < 0:
            cap("WAIT", "profit and revenue both fell sharply versus a year ago")

    spread = max(avail.values()) - min(avail.values())
    stale = (stock_out.get("stale_days") or 0) > 5
    conf = ("High" if len(avail) == 4 and spread <= 35 and not stale else
            "Medium" if len(avail) >= 3 and spread <= 50 and not stale else "Low")

    hist = (t or {}).get("history_days")
    if hist is not None and hist < 120:
        conf = "Low"
    elif hist is not None and hist < 200 and conf == "High":
        conf = "Medium"

    flat = []
    for pk, pv in P.items():
        for sg in pv["signals"]:
            if sg["frac"] is not None:
                flat.append((sg["weight"] * PILLAR_WEIGHTS[pk], sg))
    flat.sort(key=lambda x: -x[0])
    strengths = [sg["reading"] for w, sg in flat if sg["frac"] >= 0.75][:4]
    concerns = [sg["reading"] for w, sg in flat if sg["frac"] <= 0.3][:4]
    return round(score, 1), verdict, conf, strengths, concerns, overrides


# ======================================================================================
# 8. PER-STOCK PIPELINE
# ======================================================================================
def build_stock(stock, nifty_close, now, demo=False, manual_events=None, prices_override=None):
    nse = stock["nse"]
    ysym = stock.get("yahoo", nse + ".NS")
    ssym = stock.get("screener", nse)
    health = {"errors": []}
    etf = bool(stock.get("etf"))
    out = {"name": stock["name"], "nse": nse, "yahoo": ysym, "is_etf": etf,
           "notes": [stock["note"]] if stock.get("note") else []}

    def attempt(label, fn):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            health["errors"].append(f"{label}: {str(e)[:120]}")
            return None

    if demo:
        prices, info, quarters, annual, news_raw, events_raw = demo_bundle(stock, now)
        health.update(prices="demo", info="demo", results="demo", news="demo", events="demo")
        if etf:
            quarters = annual = None
            info, events_raw = {}, []
            health["results"] = "n/a (ETF)"
    else:
        prices = prices_override if prices_override is not None else attempt("Prices", lambda: fetch_prices(ysym))
        health["prices"] = "ok" if prices is not None else "failed"
        info = attempt("Valuation", lambda: fetch_info(ysym)) or {}
        health["info"] = "ok" if info else "failed"
        quarters = annual = None
        if etf:
            health["results"] = "n/a (ETF)"
        else:
            got = attempt("Results (screener.in)", lambda: fetch_screener(ssym))
            if got:
                quarters, annual = got
                health["results"] = "screener.in"
            else:
                got = attempt("Results (Yahoo)", lambda: fetch_yahoo_results(ysym))
                if got:
                    quarters, annual = got
                    health["results"] = "yahoo (fewer quarters)"
                else:
                    health["results"] = "failed"
        news_raw = []
        for label, fn in (("News (Google)", lambda: fetch_google_news(stock.get("news", stock["name"]))),
                          ("News (Yahoo)", lambda: fetch_yahoo_news(ysym))):
            r = attempt(label, fn)
            news_raw += r or []
        events_raw = []
        ev_sources = []
        if not etf:
            if stock.get("nse_events", True):
                ev_sources.append(("Events (NSE)", lambda: fetch_nse_events(nse)))
            ev_sources.append(("Events (Yahoo)", lambda: fetch_yahoo_events(ysym)))
        for label, fn in ev_sources:
            events_raw += attempt(label, fn) or []
    events_raw += (manual_events or {}).get(nse.upper(), [])

    # ---- technicals
    tech = compute_technicals(prices, nifty_close) if prices is not None else None
    price = tech["price"] if tech else None
    if tech:
        out["price"] = price
        out["change_pct"] = (price / tech["prev_close"] - 1) * 100 if tech["prev_close"] else None
        out["as_of"] = tech["as_of"]
        out["stale_days"] = (now.date() - date.fromisoformat(tech["as_of"])).days
        if out["stale_days"] > 5:
            health["errors"].append(f"Price data is {out['stale_days']} days old")
        if tech["history_days"] < 200:
            out["notes"].append(f"Only {tech['history_days']} trading days of price history (recently listed), so long-term trend checks are limited and confidence is capped.")
    out["sector"] = (info or {}).get("sector")
    out["technicals"] = tech
    # ---- results
    res = analyze_results(quarters, annual)
    res["summary"] = results_summary(res)
    out["results"] = res
    # ---- events
    today = now.date()
    seen, evs = set(), []
    for e in sorted(events_raw, key=lambda e: e["date"]):
        k = (e["date"], e["type"])
        if k in seen or e["date"] < today - timedelta(days=1):
            continue
        seen.add(k)
        evs.append({**e, "date": e["date"].isoformat(), "days": (e["date"] - today).days})
    out["events"] = evs[:8]
    # ---- news
    news_rows, news_avg = analyze_news(news_raw, now)
    out["news"] = news_rows
    # ---- valuation block (for display)
    out["valuation"] = {k: (info or {}).get(k) for k in ("trailingPE", "forwardPE", "priceToBook", "marketCap",
                                                          "dividendYield", "returnOnEquity", "debtToEquity",
                                                          "targetMeanPrice", "targetLowPrice", "targetHighPrice",
                                                          "recommendationMean", "numberOfAnalystOpinions")}
    # ---- pillars + verdict
    out["pillars"] = {
        "technical": tech_pillar(tech) if tech else {"score": None, "signals": []},
        "results": results_pillar(res),
        "valuation": valuation_pillar(info or {}, res, price),
        "news": news_pillar(news_rows, news_avg),
    }
    score, verdict, conf, strengths, concerns, overrides = decide(out, now)
    out.update(score=score, verdict=verdict, confidence=conf, strengths=strengths, concerns=concerns,
               overrides=overrides)
    # event-risk flags (do not change the score)
    flags = []
    for e in out["events"]:
        if e["type"] == "Results" and 0 <= e["days"] <= 7:
            flags.append(f"Results due in {e['days']} day(s): expect a sharp move either way; many investors wait for the print.")
        if e["type"] in ("Ex-dividend", "Dividend") and 0 <= e["days"] <= 10:
            flags.append(f"Dividend ex-date in {e['days']} day(s).")
        if e["type"] in ("Bonus / split", "Buyback") and 0 <= e["days"] <= 14:
            flags.append(f"{e['type']} coming up in {e['days']} day(s).")
    out["event_flags"] = flags
    out["health"] = health
    return out


# ======================================================================================
# 9. DEMO DATA  (synthetic - only for previewing the layout; flagged on the page)
# ======================================================================================
def demo_bundle(stock, now):
    seed = int(hashlib.md5(stock["nse"].encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    n = 45 if str(stock.get("yahoo", "")).endswith(".BO") else 520
    idx = pd.bdate_range(end=pd.Timestamp(now.date()), periods=n)
    rets = rng.normal(rng.normal(0.0005, 0.0006), rng.uniform(0.014, 0.028), n)
    close = rng.uniform(300, 9000) * np.exp(np.cumsum(rets))
    df = pd.DataFrame({"Open": close * (1 + rng.normal(0, 0.004, n)), "High": close * (1 + rng.uniform(0, 0.02, n)),
                       "Low": close * (1 - rng.uniform(0, 0.02, n)), "Close": close,
                       "Volume": rng.integers(2e5, 3e6, n).astype(float)}, index=idx)
    info = {"sector": "Demo sector", "trailingPE": float(rng.uniform(12, 90)), "targetMeanPrice": float(close[-1] * rng.uniform(0.85, 1.3)),
            "recommendationMean": float(rng.uniform(1.6, 3.4)), "numberOfAnalystOpinions": int(rng.integers(3, 30)),
            "marketCap": float(rng.uniform(5e10, 8e11)), "dividendYield": 0.4}
    # 10 quarters, newest last, labels Mar/Jun/Sep/Dec style
    months = ["Mar", "Jun", "Sep", "Dec"]
    y, m = now.year, ((now.month - 1) // 3) * 3 - 3
    if m < 0:
        m += 12
        y -= 1
    labels = []
    for i in range(10):
        labels.append(f"{months[(m // 3) % 4]} {y}")
        m -= 3
        if m < 0:
            m += 12
            y -= 1
    labels = labels[::-1]
    base, g = rng.uniform(300, 6000), rng.normal(0.025, 0.03)
    quarters = []
    for i, lb in enumerate(labels):
        rev = base * (1 + g) ** i * rng.uniform(0.93, 1.07)
        opm = rng.uniform(0.1, 0.28) + 0.003 * i * np.sign(g)
        npf = rev * opm * rng.uniform(0.5, 0.75)
        quarters.append({"label": lb, "revenue": rev, "op_profit": rev * opm, "net_profit": npf, "eps": npf / rng.uniform(20, 80)})
    annual = []
    for i, lb in enumerate(["Mar 2023", "Mar 2024", "Mar 2025", "Mar 2026", "TTM"]):
        rev = base * 4 * (1 + g * 4) ** i
        annual.append({"label": lb, "revenue": rev, "op_profit": rev * 0.2, "net_profit": rev * 0.12 * rng.uniform(0.8, 1.25), "eps": rng.uniform(10, 90)})
    titles = [("{n} bags large order worth Rs {x} crore", 2), ("{n} shares surge after strong quarterly update", 2),
              ("Brokerage upgrades {n}, raises target price", 2), ("{n} shares fall as profit misses estimates", -2),
              ("{n} faces probe over disclosure lapses", -2), ("{n} to hold board meeting to consider results", 0),
              ("Analysts discuss outlook for {n} amid sector rotation", 0), ("{n} stock slides on weak guidance", -2)]
    news = []
    for i in range(int(rng.integers(5, 11))):
        tpl = titles[int(rng.integers(0, len(titles)))][0]
        news.append({"title": tpl.format(n=stock["name"], x=int(rng.integers(100, 2500))), "link": "https://example.com/demo",
                     "source": "Demo feed", "published": (now - timedelta(days=float(rng.uniform(0, 12)))).isoformat()})
    events = []
    if rng.random() < 0.7:
        d = now.date() + timedelta(days=int(rng.integers(2, 45)))
        events.append({"date": d, "type": "Results", "title": "Board meeting: quarterly results (demo)", "source": "demo"})
    if rng.random() < 0.4:
        d = now.date() + timedelta(days=int(rng.integers(5, 60)))
        events.append({"date": d, "type": "Ex-dividend", "title": "Ex-dividend date (demo)", "source": "demo"})
    return df, info, quarters, annual, news, events


def demo_nifty(now):
    rng = np.random.default_rng(7)
    idx = pd.bdate_range(end=pd.Timestamp(now.date()), periods=520)
    return pd.Series(22000 * np.exp(np.cumsum(rng.normal(0.0004, 0.008, 520))), index=idx)


# ======================================================================================
# 10. MAIN
# ======================================================================================
def write_log(stocks, now):
    path = OUT_DIR / "signals_log.csv"
    seen = set()
    if path.exists():
        with path.open(newline="", encoding="utf-8") as f:
            seen = {(r["date"], r["symbol"]) for r in csv.DictReader(f)}
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["date", "symbol", "price", "score", "verdict", "confidence"])
        for s in stocks:
            if (now.date().isoformat(), s["nse"]) not in seen:
                w.writerow([now.date().isoformat(), s["nse"], round(s["price"], 2) if s.get("price") else "",
                            s["score"] if s["score"] is not None else "", s["verdict"], s["confidence"]])


def main():
    global OUT_DIR
    ap = argparse.ArgumentParser(description="Build the stock watchlist dashboard")
    ap.add_argument("--demo", action="store_true", help="use synthetic data to preview the layout (not real)")
    ap.add_argument("--open", action="store_true", help="open the dashboard in your browser when done")
    ap.add_argument("--only", help="comma-separated NSE symbols to refresh, e.g. HAL,OFSS")
    ap.add_argument("--out", default=str(OUT_DIR), help="output folder")
    args = ap.parse_args()

    OUT_DIR = Path(args.out)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if not args.demo and (yf is None or requests is None):
        sys.exit("Missing packages. Run:  pip install -r requirements.txt")

    now = datetime.now(IST)
    wl = WATCHLIST
    if args.only:
        want = {s.strip().upper() for s in args.only.split(",")}
        wl = [s for s in WATCHLIST if s["nse"].upper() in want]
        if not wl:
            sys.exit("No watchlist symbols matched --only")

    # market backdrop
    nifty_close, market = None, None
    if args.demo:
        nifty_close = demo_nifty(now)
    else:
        try:
            nifty_close = fetch_prices("^NSEI")["Close"]
        except Exception as e:  # noqa: BLE001
            print(f"  ! Could not fetch Nifty ({e}); relative-strength checks will be skipped")
    if nifty_close is not None and len(nifty_close) > 200:
        nc = nifty_close
        market = {"nifty": float(nc.iloc[-1]), "change_pct": float((nc.iloc[-1] / nc.iloc[-2] - 1) * 100),
                  "above_200dma": bool(nc.iloc[-1] > nc.rolling(200).mean().iloc[-1]),
                  "ret_3m": float((nc.iloc[-1] / nc.iloc[-64] - 1) * 100)}

    manual = load_manual_events()
    stocks = []
    for i, st in enumerate(wl, 1):
        print(f"[{i}/{len(wl)}] {st['name']} ({st['nse']}) ...", flush=True)
        s = build_stock(st, nifty_close, now, demo=args.demo, manual_events=manual)
        stocks.append(s)
        print(f"      -> {s['verdict']:<12} score={s['score']}  {'; '.join(s['health']['errors'][:2])}")
        if not args.demo:
            time.sleep(1.0)

    stocks.sort(key=lambda s: (s["score"] is None, -(s["score"] or 0)))
    payload = clean({
        "generated_at": now.isoformat(), "generated_human": now.strftime("%d %b %Y, %I:%M %p IST"),
        "demo": args.demo, "market": market, "stocks": stocks,
        "method": {"pillar_weights": PILLAR_WEIGHTS, "cutoffs": VERDICT_CUTOFFS},
    })
    (OUT_DIR / "data.json").write_text(json.dumps(payload, indent=1), encoding="utf-8")
    blob = json.dumps(payload, allow_nan=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    html = TEMPLATE.read_text(encoding="utf-8").replace("__DATA_JSON__", blob)
    out_html = OUT_DIR / "dashboard.html"
    out_html.write_text(html, encoding="utf-8")
    if not args.demo:
        write_log(stocks, now)
    print(f"\nDone. Dashboard: {out_html}")
    if args.open:
        webbrowser.open(out_html.as_uri())


if __name__ == "__main__":
    main()

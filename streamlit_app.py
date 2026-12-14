"""
Streamlit front end for the two dashboards.

This file does NOT fetch any stock data itself. A GitHub Action runs
stock_dashboard.py and daily_picks.py on a schedule and commits their output
into the data/ folder; this app just reads those files and displays them.
That keeps the page fast to open on a phone and avoids every visitor's click
triggering a fresh 15-40 minute scrape.

To refresh the data on demand (instead of waiting for the schedule):
GitHub -> your repo -> Actions tab -> "Refresh dashboards" -> Run workflow.
"""
import json
from datetime import datetime
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

DATA_DIR = Path(__file__).parent / "data"

st.set_page_config(page_title="Stock dashboards", page_icon="📈", layout="wide")

# A small script appended to each dashboard's HTML so the embedding iframe below
# resizes itself to fit the content (otherwise you get a scroll box inside a
# scroll box, which is awkward on a phone). It posts the page's height to the
# Streamlit parent page whenever the content changes size (e.g. a row expands).
_AUTOSIZE_JS = """
<script>
(function () {
  function send() {
    var h = Math.max(document.documentElement.scrollHeight, document.body.scrollHeight) + 20;
    window.parent.postMessage({ type: "streamlit:setFrameHeight", height: h }, "*");
  }
  window.addEventListener("load", send);
  window.addEventListener("resize", send);
  if (window.MutationObserver) {
    new MutationObserver(send).observe(document.body, { childList: true, subtree: true, attributes: true });
  }
  setInterval(send, 400);
})();
</script>
"""


def load_text(name):
    p = DATA_DIR / name
    return p.read_text(encoding="utf-8") if p.exists() else None


def load_json(name):
    p = DATA_DIR / name
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def freshness_caption(meta, what):
    if not meta:
        st.warning(
            f"No {what} data yet. Either the daily GitHub Action hasn't run for the first time, "
            "or it hit a problem. Check the Actions tab in your GitHub repo, or run it manually "
            "from there (Run workflow button)."
        )
        return
    try:
        gen = datetime.fromisoformat(meta["generated_at"])
        hrs = (datetime.now(gen.tzinfo) - gen).total_seconds() / 3600
    except (KeyError, ValueError):
        hrs = None
    msg = f"Updated {meta.get('generated_human', 'unknown time')}"
    if meta.get("demo"):
        st.error("DEMO DATA: this is a preview build with made-up numbers, not real data.")
    if hrs is not None and hrs > 30:
        st.warning(msg + f" — that's {round(hrs)} hours ago. The scheduled refresh may have failed; "
                         "check the Actions tab on GitHub.")
    else:
        st.caption(msg)


def show_dashboard(html_name, json_name, what, empty_hint):
    meta = load_json(json_name)
    freshness_caption(meta, what)
    html = load_text(html_name)
    if html:
        components.html(html + _AUTOSIZE_JS, height=1400, scrolling=True)
    else:
        st.info(empty_hint)


st.title("📈 Stock dashboards")

tab1, tab2 = st.tabs(["Watchlist", "Daily picks"])

with tab1:
    show_dashboard(
        "dashboard.html", "data.json", "watchlist",
        "The watchlist dashboard hasn't been generated yet. It appears here after the first "
        "GitHub Action run finishes (stock_dashboard.py).",
    )

with tab2:
    show_dashboard(
        "picks.html", "picks_data.json", "daily picks",
        "The daily picks page hasn't been generated yet. It appears here after the first "
        "GitHub Action run finishes (daily_picks.py).",
    )

with st.expander("How this page stays up to date"):
    st.markdown(
        "- A scheduled **GitHub Action** runs both Python scripts on weekday evenings (IST) and "
        "commits their results into this repo's `data/` folder.\n"
        "- This app only reads those files — it does not fetch data itself, so opening it is instant.\n"
        "- To refresh sooner: on GitHub, open **Actions → Refresh dashboards → Run workflow**.\n"
        "- On your iPhone: open this app's link in Safari, tap the Share icon, then "
        "**Add to Home Screen** for an app-like icon.\n\n"
        "This is a rule-based screen built from public data. It is not investment advice."
    )

# Quick start (double-click, no commands)

1. Install Python from python.org. On the first screen, tick **"Add Python to PATH"**.
2. Unzip this folder anywhere (for example your Desktop).
3. **Windows:** double-click `run_demo.bat` to see a preview with made-up data, then `run_all.bat` for the real thing.
   **Mac / Linux:** run `run_demo.sh` and then `run_all.sh` (in Terminal: `bash run_all.sh`).
4. When it finishes, two pages open in your browser: `output/dashboard.html` (your watchlist) and
   `output/picks.html` (daily picks). Real runs take 25 to 40 minutes in total, so leave the black window open.

To refresh later, just double-click `run_all.bat` again.

---

# Watchlist dashboard

One Python script that pulls data for your 18 stocks, scores them, and writes a single
`output/dashboard.html` you open in any browser.

## Set up (once)
1. Install Python 3.9 or newer from python.org.
2. In this folder run: `pip install -r requirements.txt`
3. Run: `python stock_dashboard.py --open`

`python stock_dashboard.py --demo` builds the page from made-up numbers so you can preview the
layout without internet. Demo pages carry a red banner. Never use them for decisions.

## Run it every day automatically
NSE closes at 3:30 pm IST, so schedule it for the evening (for example 8:30 am, Monday to Friday).

- **Windows** (Command Prompt, edit the path):
  `schtasks /create /tn "StockDashboard" /sc weekly /d MON,TUE,WED,THU,FRI /st 18:30 /tr "python C:\path\to\stock_dashboard.py"`
- **Mac / Linux**: run `crontab -e` and add
  `30 18 * * 1-5 cd /path/to/folder && python3 stock_dashboard.py`

The page shows a yellow banner if it is more than 30 hours old, so you will notice if a run was missed.
Every run also appends one line per stock to `output/signals_log.csv`, so you can later check how
past verdicts played out.

## Verify your tickers (important)
I matched your short names to NSE symbols. Confirm each is the company you mean, and edit
`WATCHLIST` at the top of the script if not.

**Checked against current listings:** Bharat Coking Coal = BHARATCOAL, LG Electronics India = LGEINDIA,
Tata Silver = TATSILV (an ETF), D B Realty = DBREALTY.

**Worth a second look:**

| You wrote | Used | Company / note |
|---|---|---|
| powerindia | POWERINDIA | Hitachi Energy India (formerly ABB Power Products) |
| kirlosENG | KIRLOSENG | Kirloskar Oil Engines |
| Zentec | ZENTEC | Zen Technologies |
| db realty | DBREALTY | Now named Valor Estate Ltd; same trading symbol |
| nse | NSE (code 544937) | National Stock Exchange of India listed on 24 Sep 2026, **only on BSE**, so prices come from BSE. About 2 months of history, so trend checks are limited |
| tatsilv | TATSILV | Tata Silver ETF. No company results, so scored on technicals and news only |
| bse | BSE | BSE Ltd (the exchange) |
| motherson | MOTHERSON | Samvardhana Motherson International |
| indigo | INDIGO | InterGlobe Aviation |
| wockpharma | WOCKPHARMA | Wockhardt |

Recently listed stocks (NSE, Bharat Coking Coal, LG Electronics India, Waaree Energies and others) may have
fewer than four quarters of results or under 200 days of prices. The page says so on the stock, skips the
checks it cannot do, and lowers its confidence.

If a stock shows a ⚠ after a run, click it: the page lists which source failed and why. A wrong
ticker or a site that changed its layout is the usual cause. You can override per stock with
`yahoo="..."` or `screener="..."` in `WATCHLIST`.

With 48 stocks a full run takes roughly 10 to 15 minutes, because the script pauses between stocks to
avoid being blocked. To test one or two quickly, use `python stock_dashboard.py --only HAL,NSE`.

## Your own dates
Add known events (a results date you read in a filing, an AGM) to `events.csv` as
`symbol,date,event`. They appear on the Events tab alongside the automatic ones.

## How verdicts are made
Open "How the score and verdict are worked out" at the bottom of the page. All weights and cut-offs
are plain numbers at the top of the script (`PILLAR_WEIGHTS`, `VERDICT_CUTOFFS`).

This is a rule-based screen, not investment advice.

---

# Daily picks: top 10 large, mid and small cap

A second dashboard that ignores your watchlist and scans the whole market.

- **Large cap** = Nifty 100, **Mid cap** = Nifty Midcap 150, **Small cap** = Nifty Smallcap 250.
- **Step 1:** it downloads about 500 price histories, drops stocks that trade too little, are recent IPOs
  (under 200 days of prices) or sit below their 200-day average, and ranks the rest on performance.
- **Step 2:** the strongest 25 in each group get the same full checks as your watchlist (technicals, quarter
  against previous quarter and last year, news, events, valuation).
- **Result:** the 10 best per group by overall score. Only stocks that end up **BUY** or **BUY ON DIPS** qualify,
  so on a weak day a group may show fewer than 10. Nothing is added just to fill the list.
- Each pick shows **NEW** or **▲ / ▼** (places moved) compared with the previous run.

## Run it
Both `stock_dashboard.py` and `daily_picks.py` must sit in the **same folder**, along with
`dashboard_template.html` and `picks_template.html`. Setup (Python and `pip install -r requirements.txt`) is
the same as above. Then, in the command window opened in that folder:

1. Preview with made-up data: `python daily_picks.py --demo --open`
2. Real run: `python daily_picks.py --open`

A real run takes about 15 to 25 minutes. For a quicker run use `python daily_picks.py --shortlist 15`.
The page is saved as `output\picks.html`.

## Run it daily
Schedule it after the watchlist job so the two do not run at the same time (Windows, edit the path):
`schtasks /create /tn "DailyPicks" /sc weekly /d MON,TUE,WED,THU,FRI /st 19:15 /tr "python C:\path\to\daily_picks.py"`
Mac / Linux crontab: `15 19 * * 1-5 cd /path/to/folder && python3 daily_picks.py`

Every run appends the picks to `output/picks_log.csv`, so you can check later how earlier picks performed.

## If the stock lists do not download
The script gets the Nifty 100 / Midcap 150 / Smallcap 250 lists from NSE and keeps a saved copy. If both fail
and there is no saved copy, it tells you. Fix it by downloading the list from niftyindices.com and saving it next
to the script as `universe_large.csv`, `universe_mid.csv` or `universe_small.csv` (it only needs a `Symbol` column).
NSE reviews these lists twice a year, so the groups change slowly.

## Settings
At the top of `daily_picks.py`: `TOP_N` (picks per group), `SHORTLIST`, `MIN_HISTORY_DAYS`, the daily-turnover floor for each
group, and `EXCLUDE_SYMBOLS` if there are stocks you never want to see.

These picks are chosen for recent strength. Momentum can reverse quickly, especially in small caps. This is a
rule-based screen, not investment advice.

---

# Running this on GitHub + Streamlit (view it from your iPhone)

This turns the two dashboards into a website with its own link, so you open it in Safari
like any other site — no Python, no Terminal, nothing to run on the phone itself.

How the pieces fit together:
- **GitHub** stores the code and, once a day on a schedule, re-runs the two scripts for you
  (a free "GitHub Action" does this — not your computer).
- **Streamlit Community Cloud** hosts a small web page (`streamlit_app.py`) that just displays
  whatever the scripts last produced. It does not fetch data itself, so opening it is instant.

## Part 1: put the code on GitHub

1. Go to **github.com**, create a free account if you don't have one.
2. Click **New repository**. Name it anything (e.g. `stock-dashboards`). Leave it **Public**
   (a private repo also works, but GitHub's free "Action minutes" are unlimited only on public
   repos, and nothing private — like a password — lives in this project).
3. On the new repo's page, use **Add file → Upload files** and drag in every file from this
   project folder, keeping the folder structure (the `.github` folder must come along too —
   if your computer hides it, use **Add file → Upload files** and select "show hidden files" first,
   or see "if .github doesn't upload" below).
4. Click **Commit changes**.

**If the `.github` folder doesn't upload:** GitHub's drag-and-drop sometimes skips folders that
start with a dot. Instead: on the repo page, click **Add file → Create new file**, type
`.github/workflows/refresh.yml` as the file name (typing the slashes creates the folders), paste
in that file's contents, and commit. Do this once; the folder structure is then created.

5. **Let the Action write back to the repo:** go to your repo's **Settings → Actions → General**,
   scroll to **Workflow permissions**, select **Read and write permissions**, and click **Save**.
   Without this, the daily refresh will run but fail to save its results.

## Part 2: run it once manually (don't wait for the schedule)

1. On GitHub, open your repo's **Actions** tab. You'll see "Refresh dashboards" listed.
2. Click it, then click the **Run workflow** button, then the green **Run workflow** button that appears.
3. It takes roughly 25–40 minutes. You can close the page; check back later and it'll show a green tick.
   A red cross means it hit a problem — click into it to read which step failed.

## Part 3: deploy the viewer on Streamlit

1. Go to **share.streamlit.io** and sign in with your GitHub account.
2. Click **Create app**, choose **"Deploy a public app from GitHub"**, and pick your repository.
3. Set **Main file path** to `streamlit_app.py`. Leave branch as `main`.
4. Click **Deploy**. After a minute or two you'll get a link like
   `https://your-app-name.streamlit.app`.

## Part 4: open it on your iPhone

1. Open that link in **Safari** on your iPhone (Chrome won't offer the next step).
2. Tap the **Share** icon, then **Add to Home Screen**. You now have an app-style icon that
   opens straight to the dashboards.

## Refreshing after that

- It refreshes itself automatically on weekday evenings (6:30 PM IST) — no action needed.
- To refresh sooner, go to **Actions → Refresh dashboards → Run workflow** on GitHub.
- The Streamlit page always shows whichever data was last committed, with an "Updated ..." line
  at the top of each tab so you can see how fresh it is.

## Things worth knowing

- **I could not test the live run end-to-end.** My own setup has no internet access, so I
  could not confirm that NSE, screener.in or Yahoo Finance actually respond to requests coming
  from GitHub's servers — some sites block traffic from cloud data centres even though they
  allow it from a home connection. Run Part 2 and check the Actions log; if a step shows lots of
  "failed" lines, tell me which source failed and I'll adjust that fetcher.
- **If the market-cap lists can't be downloaded** the first time (daily_picks.py), there's no
  saved copy to fall back on yet. See "If the stock lists do not download" above — download the
  three CSVs yourself from niftyindices.com and upload them to the repo as `universe_large.csv`,
  `universe_mid.csv`, `universe_small.csv`.
- **This repo holds no passwords or API keys.** If you later connect something like a broker API
  that needs a secret key, do not put it in a file in this repo. Streamlit has its own
  **Settings → Secrets** box in its dashboard, and GitHub Actions has **Settings → Secrets and
  variables → Actions**, both encrypted and separate from the code — ask me and I'll show you
  exactly where it goes for whatever you're connecting.
- Still not investment advice — same as the rest of this project.

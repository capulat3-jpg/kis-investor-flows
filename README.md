# KIS Investor Flows Backfill

Paper-only, read-only backfill for Korean investor flows (retail / foreign / institutional net buying) via the Korea Investment & Securities (KIS) Open API — mock account domain only.

Built for the EV Desk v2 hypothesis test:
- H1: stocks with 3 consecutive days of foreign net buying → next 5-day return?
- H2: foreign + institutional net buying together → next 5-day return?
- H3: retail net selling into foreign buying (capitulation) → reversal?

No orders are placed. No live-trading code exists in this repo.

## What it does

For each ticker in `kr.csv` (90 KOSPI / KOSDAQ names), it calls
`inquire-investor` (TR `FHKST01010900`) on the **mock** domain
`openapivts.koreainvestment.com:29443` and saves one CSV:

`flows_kis_YYYYMMDD_HHMM.csv` — date, ticker, name, market, plus
foreign / institutional / retail net-buy quantity and amount.

## Run it

Requires: Python 3.9+, no third-party packages (stdlib only).

1. Get a mock-account app key + app secret at KIS Developers
   (https://apiportal.koreainvestment.com). The secret is shown once — save it.
2. Put this script and `kr.csv` in one folder.
3. PowerShell:

```powershell
$env:KIS_APPKEY="your-app-key"
$env:KIS_APPSECRET="your-app-secret"
python kis_flows_backfill.py --universe kr.csv
# test one ticker:
python kis_flows_backfill.py --universe kr.csv --test 005930
```

Keys are read from environment variables only. They are never written to a file, printed, or logged.

## Notes / limits

- Same-day data appears only after market close, so a morning run ends at the previous trading day.
- How many days come back per ticker varies by ticker — the summary at the end prints per-ticker row counts and date ranges. Short history = shorter backtest.
- Market codes: KOSPI=J, KOSDAQ=Q.

## Part of

EV Desk — a paper-trading desk (KRW 10,000,000 paper capital) validating
expected value of daily-bar swing setups across KR / US / crypto with
walk-forward backtests, Monte Carlo shuffles, and 7 kill gates.
See `../ev-desk-backtest/` for the backtest harness and its honest results:
12 strategy families tested over 4 years, 0 passed.

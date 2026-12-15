# Design Spec: US Growth Stock Screener (Minervini SEPA + O'Neil CAN SLIM)

**Date:** 2026-12-15  
**Repository:** `wuheqinli083-cmd/us-growth-screener`  
**Live Target:** `https://wuheqinli083-cmd.github.io/us-growth-screener/`  
**Data Classification:** Tier 1 Public Market Data Only (zero PII, zero API keys, zero brokerage/account data)

---

## 1. Intent & Why
A personal, phone-first daily US growth stock screener that runs unattended after the US market close and surfaces Stage 2 market leaders worth inspecting before buying. It faithfully applies **Mark Minervini's SEPA** (*Trade Like a Stock Market Wizard*, 2013; *Think & Trade Like a Champion*, 2017) and **William O'Neil's CAN SLIM** (*How to Make Money in Stocks*), while explicitly exposing where the two methodologies agree or contradict each other rather than hiding disagreements inside a single opaque number.

## 2. Goals, Non-Goals & Anti-Goals
- **Goals:**
  - Automated daily US stock scan running Monday–Friday at **06:30 HKT (22:30 UTC)** via GitHub Actions, plus manual on-demand dispatch.
  - Liquid NYSE/NASDAQ common stock universe (`Close > $10`, `50-day avg dollar volume > $20M`, `>= 220 trading days`).
  - Dual **Minervini SEPA** and **O'Neil CAN SLIM** scoring, recommendation badges (`Both Recommend`, `Minervini Pick`, `O'Neil Pick`, `Stage 2 Only`), and explicit `SPLIT` contradiction labels on both individual stocks and Market Status.
  - `New today` badges and `days_on_list` streak tracking across daily runs.
  - Collapsed `7/8` Near-Miss Watch list showing the exact rule missed.
  - Mobile-first dark UI styled with `uiuxpromax` design tokens (`Financial Dashboard` dark palette + `Dashboard Data` typography + mobile touch UX).
  - Strict Anti-Hallucination Gate: every numeric metric records `source` and `period`/`as_of`; missing values stay `None` in JSON and render as `—` / `[UNVERIFIED]` in UI—never fabricated or defaulted to zero.
- **Non-Goals:**
  - Intraday or real-time streaming quotes.
  - Automated order routing or trade execution.
  - Personalized investment advice (footer states: `"Screening tool only — not investment advice"`).
  - Storing personal, clinical, or financial account data.
- **Anti-Goals:**
  - Fabricated, interpolated, or zero-defaulted financial numbers when data is unavailable.
  - Noisy penny stocks, ETFs, warrants, units, or illiquid tickers polluting RS percentiles.
  - Hiding real Minervini vs O'Neil disagreements behind a blended score.
  - Desktop-first horizontal-scroll tables on a 390px phone screen.

## 3. Approaches Considered & Chosen

| Approach | Summary | Trade-offs | Decision |
| :--- | :--- | :--- | :--- |
| **A. Daily GitHub Actions + Free Official/Public Data + GitHub Pages** | Scheduled GitHub Actions Python pipeline pulls NASDAQ Trader universe, Yahoo Finance OHLCV, and SEC EDGAR XBRL facts; builds a single self-contained HTML page deployed to GitHub Pages. | **Pros:** Free, zero API keys, full 5+ year SEC GAAP quarterly history for Code 33 & 3-year EPS. **Cons:** Unofficial Yahoo Finance feed can occasionally require maintenance; public GitHub Pages URL (safe since Tier 1 public market data only). | **Chosen** |
| **B. Google Sheets (`GOOGLEFINANCE()`) + Apps Script** | Everything stays inside Google Workspace. | Lacks multi-quarter GAAP margins, ROE, and 7+ quarters of EPS/sales history required for Code 33 and CAN SLIM `A`. | Rejected |
| **C. Free API-Key Tiers (Finnhub / FMP)** | Official REST APIs using user-managed free keys. | Strict per-minute / daily request caps throttle scanning ~1,500–2,000 stocks and require secret key setup. | Rejected |

## 4. Two-Stage Data Architecture
1. **Stage 0 — Universe (`NASDAQ Trader`):**
   - Fetch `nasdaqlisted.txt` and `otherlisted.txt` daily.
   - Keep common stocks on NYSE (`N`), NYSE American (`A`), and NASDAQ (`Q`/`G`/`S`).
   - Strip ETFs, test issues, preferred shares (`$`), warrants, units, rights (`W`/`U`/`R` suffixes and security name markers), and `File Creation Time:` footer rows.
   - Normalize class shares for Yahoo Finance (`BRK.B` → `BRK-B`) and deduplicate.
2. **Stage 1 — Price & Liquidity (`yfinance`):**
   - Download `400d` daily OHLCV in chunks of `100` tickers (plus benchmark indices `^GSPC` and `^IXIC`).
   - Filter to liquid candidates: `Close > $10.00`, `50-day avg dollar volume > $20,000,000`, and `>= 220 trading days`.
   - Compute 50/150/200-day SMAs, 200-day SMA 1-month (`t-21`) and 4-month (`t-84`) slopes, 52-week high/low distances, 50-day Up/Down volume ratio, 10d/50d ATR & volume contraction proxy, and IBD-style weighted relative strength across the full liquid universe:
     $$\text{RawRS} = 0.40 \cdot R_{3\text{m}} + 0.20 \cdot R_{6\text{m}} + 0.20 \cdot R_{9\text{m}} + 0.20 \cdot R_{12\text{m}}$$
     percentile-ranked `1–99` and explicitly labelled **`RS (est.)`**.
3. **Stage 2 — Fundamentals (Only `8/8` Survivors + `7/8` Near-Misses):**
   - **Primary — SEC EDGAR Company Facts XBRL:** Map ticker → CIK via `https://www.sec.gov/files/company_tickers.json` and fetch `https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json` with compliant `User-Agent` header and `<= 8 req/s` pacing.
     - Extract standalone quarterly periods (`70 <= days <= 110`) for EPS, Revenue, Net Income, and Profit Margin.
     - Derive standalone Q4 when missing from 10-Q/10-K filings: `FY_10K - YTD_9M` (or `FY_10K - (Q1 + Q2 + Q3)`), never confusing 6M/9M cumulative figures with single quarters.
     - Compute YoY growth rates (handling turnarounds via `(curr - prev) / abs(prev)` when `prev < 0` and `curr > 0`, returning `None` when `abs(prev) < 0.01`), 3-quarter **Code 33** acceleration flags, 3-year annual EPS growth & consistency, and TTM ROE (`TTM Net Income / Stockholders' Equity`, returning `None` when `equity <= 0`).
   - **Supplement & ADR Fallback (`yfinance`):** Fill non-US 20-F filer fundamentals (labelled `source="Yahoo Finance"`), plus `sector`, `industry`, `market_cap`, `floatShares`, `heldPercentInstitutions` (labelled `Inst. % (snapshot)`), and upcoming earnings date.

## 5. Book-Faithful Screening, Dual Scoring & Contradiction Rules

### A. Market Direction ("M") — Dual Banner + Split Flag
Evaluated daily on **S&P 500 (`^GSPC`)**, **Nasdaq Composite (`^IXIC`)**, and scanned liquid-universe breadth:
- **O'Neil Market Pulse:**
  - Rolling 25-session **Distribution Day** count: index closes down `>= 0.2%` on volume strictly higher than prior session; expires after 25 sessions or a `>= +5%` rally above that distribution day's close.
  - **Follow-Through Day (FTD):** Day `4+` of a rally attempt with index up `>= +1.25%` on higher volume than the prior session.
  - Statuses: `Confirmed Uptrend`, `Uptrend Under Pressure`, `Market in Correction`.
- **Minervini Stage & Breadth:**
  - Index position vs 50/150/200-day SMAs and 200-day SMA slope, plus `% of liquid universe passing 8/8 Trend Template` and Net New 52-Week Highs vs Lows.
  - Statuses: `Risk-On`, `Selective`, `Defensive`.
- **`Market Split` Flag:** Shown with a 1-line explanation whenever O'Neil and Minervini disagree (for example, O'Neil flags `Uptrend Under Pressure` from distribution days while Minervini breadth is `Risk-On`, or vice versa). Banner only—picks still display with warnings during corrections.

### B. Main Gate — Minervini 8-Point Trend Template (2017) + O'Neil `L`
A stock enters the **Main List** only if it passes all **8/8**:
1. Price > 150-day SMA and > 200-day SMA
2. 150-day SMA > 200-day SMA
3. 200-day SMA trending up for >= 1 month (`SMA200[t] > SMA200[t-21]`; track 4-month bonus `SMA200[t] > SMA200[t-84]`)
4. 50-day SMA > 150-day SMA and > 200-day SMA
5. Price > 50-day SMA
6. Price >= 25% above 52-week low *(2017 rule; also track 2013 `>= 30%` bonus)*
7. Price within 25% of 52-week high *(track `<= 15%` bonus)*
8. `RS (est.)` >= 80 *(O'Neil L; note Minervini minimum is 70, elite preference 90+)*

Stocks passing **7/8** go into a collapsed **Near-Miss Watch** section showing the exact 1 rule missed.

### C. Dual Scoring (`0–100` Each) — Exposing Real System Differences
- **Minervini SEPA Score (`0–100`):**
  - Stage 2 trend velocity & RS strength (35 pts)
  - Recent quarterly EPS (>= 25%), Sales (>= 20%), and **3-quarter acceleration** in EPS + Sales + Profit Margin (**`CODE 33`** badge) (40 pts)
  - 50-day Up/Down volume accumulation + ATR/volume contraction tightness proxy + nimble growth cap bias (25 pts)
  - *Does not penalize turnarounds or young hyper-growers lacking 3-year annual EPS history.*
- **O'Neil CAN SLIM Score (`0–100`):**
  - **C** — Current quarterly EPS >= 25%, acceleration, quarterly Sales >= 25% (25 pts)
  - **A** — 3-year annual EPS growth >= 25% & consistency + **ROE >= 17%** (25 pts)
  - **N** — Proximity to 52-week high (10 pts; qualitative new product/catalyst marked `Manual check`)
  - **S** — 50-day Up/Down volume accumulation + share float demand (15 pts)
  - **L** — `RS (est.)` >= 80/90 + sector relative leadership (15 pts)
  - **I** — Institutional ownership in healthy `20%–85%` range (10 pts; labelled `Inst. % (snapshot)`)

### D. Recommendation Badges, Contradictions & Earnings Caution
- **`Both Recommend`**: `Minervini >= 75` and `O'Neil >= 75`
- **`Minervini Pick`**: `Minervini >= 75` and (`Minervini - O'Neil >= 15` or `O'Neil < 65`)
- **`O'Neil Pick`**: `O'Neil >= 75` and (`O'Neil - Minervini >= 15` or `Minervini < 65`)
- **`Stage 2 Only`**: Passes 8/8 Trend Template, both fundamental scores `< 75`
- **`SPLIT` Contradiction Tag**: Displayed whenever `|Minervini - O'Neil| >= 15` or one system passes a core rule the other fails, paired with a plain-English reason (e.g., *"Code 33 quarterly surge (Minervini ✓), fails 3-yr EPS/ROE ≥17% (O'Neil A ✗)"*).
- **`Earnings in Xd`**: Warning badge when upcoming earnings date is `0–14` days away.

## 6. UI Design (`uiuxpromax` + Phone-First Standard)
- **Palette (`uiuxpromax` Financial Dashboard Dark):**
  - Background `#020617`, Card `#0E1223`, Elevated Surface `#1A1E2F`, Border `#334155`
  - Text `#F8FAFC` / Muted `#94A3B8`
  - Bullish `#22C55E`, Bearish `#EF4444`, Minervini Accent `#38BDF8`, O'Neil Accent `#F59E0B`, Split Alert `#F97316`
- **Typography (`uiuxpromax` Dashboard Data):** Monospace `tabular-nums` (`Fira Code`, ui-monospace fallback) for prices, percentages, and scores; clean sans (`Fira Sans`, system-ui fallback) for labels.
- **Mobile Ergonomics:**
  - Single-column 390px layout with zero horizontal overflow, `viewport-fit=cover`, `env(safe-area-inset-*)`, `overscroll-behavior: contain`, `>= 44x44px` touch targets, `>= 8px` spacing between interactive controls.
  - Inline SVG icons only (no emoji UI icons).
  - Self-contained single HTML (`site/index.html`) with embedded daily JSON snapshot and zero external CDN `<script>` dependencies.
  - Slide-up Detail Sheet showing the 8-Rule Trend Template checklist, CAN SLIM C-A-N-S-L-I-M breakdown (`Manual check` for N, `Inst. % (snapshot)` for I), and Quarterly EPS/Sales/Margin table with SEC EDGAR / Yahoo Finance source & period tags (`—` for missing values).
  - Persistent disclaimer footer: `"Screening tool only — not investment advice"`.

## 7. Phased Delivery Scope
- **Phase 1 (Current Target):**
  - Public GitHub repo (`us-growth-screener`), daily GitHub Actions workflow (`30 22 * * 1-5` UTC), and GitHub Pages deploy.
  - Full 2-stage universe scan (NASDAQ Trader + `yfinance` + SEC EDGAR XBRL).
  - Dual Market Status banner + Market Split flag.
  - Main 8/8 list, Dual Minervini/O'Neil scores, Recommendation & `SPLIT` tags, `New today` & `days_on_list` tracker, collapsed `7/8 Near-Miss Watch` list, filter/sort pills, and interactive Detail Sheet (checklists + quarterly table).
  - First real scan built and deployed so the user can test on mobile.
- **Phase 2 (After Phase 1 Phone Review):**
  - Auto-detected setups (`auto, verify on chart`): Minervini VCP & O'Neil Cup / Cup-with-Handle / Flat Base, pivot price, and status tags (`In base`, `Near pivot <=5%`, `Breakout today >=40% vol`, `Extended >5%`).
  - Price + 50/150/200-day SMA + Volume candlestick chart (`#26A69A` / `#EF5350`) inside the Detail Sheet.
  - Phone-saved Watchlist (`localStorage`) + top in-app pivot/breakout alert banner.
  - Separate **Buzz** tab (ApeWisdom Reddit + StockTwits best-effort) with Trend Template / CAN SLIM pass-fail badges.

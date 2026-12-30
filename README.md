# Bank Liquidity & ALM Stress-Test Engine (Basel III)

[![Live Interactive Dashboard](https://img.shields.io/badge/Live%20Interactive%20Dashboard-Launch%20Stress%20Simulator-2563eb?style=for-the-badge)](https://prakharjaiswal1401-oss.github.io/bank-liquidity-alm-stress-test/dashboard/)

> **Try the live dashboard:** [Launch Interactive ALM Stress-Test Simulator →](https://prakharjaiswal1401-oss.github.io/bank-liquidity-alm-stress-test/dashboard/) *(GitHub's repo viewer shows raw HTML for `dashboard/index.html`; use the live GitHub Pages link above to drag sliders and test scenarios.)*

An end-to-end **Treasury / Asset-Liability Management (ALM) & Liquidity Risk** portfolio project analyzing a synthetic **$50.0B US regional bank** (*Meridian Commercial Bank*, FY2026 Q4).

Built to mirror real Business Analyst workflows at major financial institutions (**JPMorgan Chase, American Express, Citi, Goldman Sachs**): combining **SQL risk audits**, **econometric deposit-beta estimation**, **Basel III LCR/NSFR stress testing**, a **quantified balance-sheet Action Plan**, and an **interactive executive dashboard**.

> **Transparency Note:** Because banks do not publish account-level deposit tables, this project uses a deterministic, fully balanced synthetic dataset (`Assets $50.0B = Liabilities $45.5B + Equity $4.5B`) calibrated to Basel III rules and 2023 regional-bank dynamics.

---

## Key Finding (Why This Matters)

On a normal day, Meridian Commercial Bank **looks completely safe** with a **209.3% Regulatory LCR**. Yet hidden deposit concentration (`47.7%` uninsured; **Tech/VC + Fintech = 29.4%** of uninsured corporate balances) and long-duration HTM bond losses (`-$1,362M`) turn a severe rate + deposit-run shock into a solvency crisis:

| Scenario | Net 30d Outflow | Reg. LCR | AFS-Only LCR | NSFR | 12m NII | HTM Tainted? | Runway | Pro-Forma Equity |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline (`0 bps`)** | `$6.6B` | `209.3%` | `128.0%` | `118.6%` | `$1,538M` | No | `41.5d` | `$4,189M` (`8.38%`) |
| **Adverse (`+200 bps`)** | `$8.5B` | `151.1%` | **`96.0%`** | `118.6%` | `$1,436M` | No | `30.9d` | `$3,827M` (`7.65%`) |
| **Severe Run (`+300 bps`)** | **`$12.9B`** | **`96.4%`** | **`62.4%`** | `118.6%` | `$1,221M` | **Yes (`$4.3B`)** | **`20.0d`** | **`$921M` (`1.84%`)** |
| **Mitigated Action Plan** | `$10.2B` | **`131.9%`** | **`122.5%`** | **`134.7%`** | `$1,291M` | **No** | **`38.4d`** | **`$3,618M` (`7.24%`)** |

**Business Impact of the Recommended Action Plan** *(same `+300 bps` shock)*:
- **+$2.7B equity preserved** (avoids GAAP HTM tainting)
- **+35.5 pts Regulatory LCR** (`96.4% → 131.9%`) and **+60.1 pts AFS-Only LCR** (`62.4% → 122.5%`)
- **+18.4 days cash survival runway** (`20.0d → 38.4d`)

---

## Visual Highlights

### 1. Basel III Liquidity Ratios Across Scenarios
![Basel III Liquidity Ratios](outputs/02_lcr_and_nsfr_scenarios.png)

### 2. Severe Run (+300 bps) 30-Day Cash Liquidation Waterfall
![Liquidation Waterfall](outputs/03_liquidation_waterfall_severe.png)

### 3. Empirical Deposit Beta (OLS Regression, 2024–2026)
![Deposit Beta OLS](outputs/01_deposit_beta_ols.png)

### 4. Profitability (NII) vs. Solvency (Pro-Forma Equity)
![Equity and NII Impact](outputs/04_equity_and_nii_impact.png)

---

## Project Architecture

```text
bank-liquidity-alm-stress-test/
├── scripts/
│   ├── 01_generate_bank_data.py      # Balanced $50B synthetic bank + SQLite DB builder
│   ├── 02_run_sql_analysis.py        # Executes SQL risk audit & prints formatted tables
│   └── 03_alm_stress_engine.py       # OLS deposit beta, LCR/NSFR, waterfall, NII & charts
├── sql/
│   └── 01_liquidity_risk_analysis.sql # 6 interview-grade SQL queries (CTEs, window funcs)
├── data/                             # Generated CSVs + meridian_bank.db (SQLite)
├── outputs/                          # Stress-test CSVs, model_summary.json & 4 PNG charts
├── dashboard/
│   └── index.html                    # Interactive executive dashboard (live sliders!)
├── docs/
│   └── executive_memo.md             # 1-page ALCO Treasury Risk Briefing
└── requirements.txt
```

## Quick Start (Reproduce Everything)

```bash
pip install -r requirements.txt

# 1. Generate synthetic $50B balance sheet + SQLite database
python3 scripts/01_generate_bank_data.py

# 2. Run the 6-query SQL liquidity & concentration audit
python3 scripts/02_run_sql_analysis.py

# 3. Run the Python ALM stress-test engine (OLS + scenarios + charts)
python3 scripts/03_alm_stress_engine.py

# 4. Open interactive dashboard in any browser
open dashboard/index.html   # (or double-click dashboard/index.html)
```

---

## Analytical Techniques Demonstrated

- **SQL (SQLite / ANSI):** Multi-CTE pipelines, `RANK()` and running `SUM() OVER ()` concentration curves, `CROSS JOIN` share-of-total denominators, `UNION ALL` + `CASE WHEN` maturity gap ladders, weighted averages, and regulatory LCR computed directly in SQL.
- **Econometrics (Python / `statsmodels`):** OLS regression estimating empirical deposit pass-through betas (`β = 0.18` core retail vs. `β = 0.72` corporate non-op, all `R² > 0.96`).
- **Banking Finance & ALM:** Modified duration + convexity bond re-pricing, Basel III **Level 2A (40%) / 2B (15%) HQLA caps**, **LCR** vs. **AFS-Only LCR**, **NSFR**, **GAAP HTM tainting**, **12m NII/NIM sensitivity**, and cash liquidation waterfalls.
- **Executive Communication:** Interactive HTML stress simulator with live sliders, 1-page ALCO Risk Memo, and quantified mitigation recommendations.

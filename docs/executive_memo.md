# ALCO EXECUTIVE BRIEFING MEMO

**TO:** Asset-Liability Committee (ALCO), Chief Financial Officer, Chief Risk Officer  
**FROM:** Treasury & ALM Business Analytics  
**DATE:** December 31, 2026  
**SUBJECT:** Liquidity Stress-Test Findings & Pre-Emptive Balance Sheet Action Plan — Meridian Commercial Bank ($50.0B)  

> *Note: Illustrative case study using synthetic FY2026 Q4 balance sheet data modeled on US regional bank structures and Basel III LCR/NSFR mechanics.*

---

## 1. Executive Summary

At face value, Meridian Commercial Bank appears strongly capitalized and liquid, reporting a **209.3% Regulatory LCR**, **118.6% NSFR**, and **9.00% book equity-to-assets ($4,500M)**. However, our SQL concentration audit and Python stress-test engine expose a **structural illusion**:

- **Under a Severe Systemic Shock (`+300 bps` parallel rate hike + 2023-style uninsured deposit run)**, 30-day net cash outflows nearly double from **$6.6B to $12.9B**, driving headline **LCR below the 100% regulatory floor to 96.4%**.
- Cash (`$3.5B`) and the entire Available-for-Sale (AFS) bond portfolio (`$5.1B`) are exhausted within **20.0 days**, forcing a **$4.3B liquidation of Held-to-Maturity (HTM) securities**.
- Forced HTM sales trigger **GAAP tainting**, immediately recognizing all **-$3,579M** in unrealized bond losses against equity and slashing pro-forma capital from **$4,189M (8.38%) to $921M (1.84%)** — insolvency territory.

**Recommendation:** Execute the **4-part Treasury Action Plan** summarized in Section 4. Against the *identical* `+300 bps` severe shock, it restores **LCR to 131.9% (+35.5 pts)**, raises **AFS-Only LCR to 122.5%**, nearly doubles **cash runway to 38.4 days (+18.4 days)**, avoids HTM tainting entirely, and **preserves $2.7B in pro-forma equity**.

---

## 2. Root-Cause Risk Diagnostics (SQL Audit)

1. **Concentrated, Uninsured Deposit Base (`47.7%` Uninsured):**  
   Just **22.5% of deposits** (`corp_non_operational`, `$9.0B`) generate **54% of Basel deposit runoff** (`$3.6B`), with **99.7% uninsured** (`>$250k` FDIC limit).
2. **Single-Name & Sector Contagion:**  
   Meridian's **top 15 commercial clients hold $4.1B (10.3% of total bank deposits; 25.7% of commercial deposits)**. **Tech/VC and Fintech** represent **29.4% ($4.68B)** of uninsured commercial cash — historically correlated clients prone to synchronized outflows.
3. **Duration & HTM Accounting Trap:**  
   Of **$1,673M** in pre-existing unrealized bond losses, **81% ($1,362M)** sit inside **HTM** (`-16.4%` to `-16.7%` mark-to-market; weighted-average duration 6.5–6.8 yrs).
4. **High Deposit Pass-Through Sensitivity (OLS Regression, 2024–2026):**  
   Empirical regression of segment rates on Fed Funds (`R² > 0.96`, all `p < 1e-25`) shows **4× higher pass-through** for flighty corporate cash (`β = 0.72`) vs. core retail checking (`β = 0.18`).

---

## 3. Stress-Test Results Summary

| Scenario | Rate Shock | Net 30d Outflow | Reg. LCR | AFS-Only LCR | NSFR | 12m NII | Total Bond MTM | HTM Tainted? | Runway | Pro-Forma Equity |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline** | `0 bps` | `$6,649M` | `209.3%` | `128.0%` | `118.6%` | `$1,538M` | `-$1,673M` | No | `41.5d` | `$4,189M` (`8.38%`) |
| **Adverse** | `+200 bps` | `$8,547M` | `151.1%` | **`96.0%`** | `118.6%` | `$1,436M` | `-$2,965M` | No | `30.9d` | `$3,827M` (`7.65%`) |
| **Severe Run** | `+300 bps` | **`$12,903M`** | **`96.4%`** | **`62.4%`** | `118.6%` | `$1,221M` | `-$3,579M` | **Yes (`$4.3B`)** | **`20.0d`** | **`$921M` (`1.84%`)** |
| **Action Plan** | `+300 bps` | `$10,224M` | **`131.9%`** | **`122.5%`** | **`134.7%`** | `$1,291M` | `-$2,790M` | **No** | **`38.4d`** | **`$3,618M` (`7.24%`)** |

---

## 4. Prioritized Treasury Recommendations

| # | Action | Target Size | Risk Reduced | Real-World Execution Note |
| :---: | :--- | :---: | :--- | :--- |
| **1** | **Shorten Investment Duration** | `$2.5B` | Cuts HTM rate sensitivity & boosts AFS L1 buffer | Execute via **pay-fixed interest rate swaps** or reinvesting natural MBS runoff into 6M T-bills (avoids pre-crisis HTM tainting). |
| **2** | **De-Risk Uninsured Corporate Cash** | `$3.0B` | Caps Tech/VC sector concentration & cuts 30d runoff | Offer reciprocal **FDIC-insured sweep networks** and 1-year term CDs (`+65 bps` pricing incentive). |
| **3** | **Term Out Overnight Repo** | `$1.0B`–`$1.2B` | Eliminates acute short-term wholesale rollover risk | Replace overnight/1M repo with 2-year FHLB advances / senior term debt; lifts NSFR `+16.1 pts`. |
| **4** | **Pre-Position Committed Liquidity** | `$2.0B` | Extends day-1 liquidity runway without fire sales | Pledge performing mortgages/securities in advance to the **Fed Discount Window / FHLB** for instant operational readiness. |

---

## 5. Key Assumptions & Limitations

- Parallel yield-curve shocks modeled via first-order modified duration with simplified convexity adjustments (`0.25` MBS / `0.70` non-MBS proxy).
- Static 12-month balance sheet for NII sensitivity (ignores dynamic loan origination slowdown or credit-loss spillover).
- Deposit runoff rates reflect calibrated stress assumptions benchmarked to Basel III factors and March 2023 regional-bank experience.

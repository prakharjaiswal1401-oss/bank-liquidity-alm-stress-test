# Resume Bullets, Elevator Pitch & Interview Prep Kit
**Target Roles:** Business Analyst · Risk Analyst · Treasury / ALM Analyst · Credit & Portfolio Analytics (JPMorgan Chase, American Express, Citi, Goldman Sachs, Barclays)

---

## 1. Ready-to-Copy Resume Bullets

Pick the set that best matches the job description (each bullet follows **Action → Method/Tool → Quantified Impact**):

### Project Title on Resume
**Bank Liquidity & ALM Stress-Test Engine (Basel III)** | *SQL, Python (`pandas`, `statsmodels`), Interactive Dashboard* | `[GitHub Link]` · `[Live Dashboard Link]`

### Option A — Best for JPMC Treasury / Risk / Corporate BA
- **Modeled a $50.0B synthetic regional bank balance sheet** (1,200+ deposit records, 300 loan pools, 60 securities) in **SQLite & Python**, enforcing exact accounting parity and uncovering **47.7% uninsured deposit exposure** and **$1.67B** in pre-existing unrealized bond losses (81% locked in HTM).
- **Authored 6 SQL risk-audit queries** (CTEs, `RANK()`, running `SUM() OVER()`, maturity-gap ladders) identifying that **15 corporate clients held 10.3% of total deposits** and **Tech/VC + Fintech comprised 29.4%** of uninsured commercial balances.
- **Estimated empirical deposit betas via OLS regression** (`statsmodels`, `R² > 0.96`), quantifying **4× higher rate pass-through** on flighty corporate cash (`β = 0.72`) vs. core retail checking (`β = 0.18`).
- **Built a Basel III LCR/NSFR stress-test engine & interactive web simulator**, demonstrating that a `+300 bps` shock + deposit run breaks LCR (**209.3% → 96.4%**) and triggers HTM tainting (**-78% equity**); designed a **4-part mitigation plan preserving $2.7B in equity, +35.5 pts LCR, and +18.4 days cash runway**.

### Option B — Tight 3-Bullet Version (When Resume Space Is Tight)
- Built an end-to-end **Basel III Liquidity & ALM Stress Test** on a balanced **$50B** synthetic bank using **SQL** (CTEs, window functions, maturity ladders) and **Python** (`pandas`, `statsmodels`, `matplotlib`), flagging **29.4% Tech/VC + Fintech uninsured concentration** and **$1.36B** in hidden HTM bond losses.
- Ran **OLS deposit-beta regressions** (`R² > 0.96`) and simulated `+200/+300 bps` rate & deposit-run scenarios across **LCR, NSFR, NII, and cash liquidation waterfalls**, showing severe run breaches (**96.4% LCR, 20-day runway, GAAP HTM tainting**).
- Designed a **quantified Treasury Action Plan** (duration hedge, insured sweep migration, repo term-out, committed credit line) and an **interactive HTML dashboard**, improving severe-shock **LCR +35.5 pts**, **runway +18.4 days**, and saving **$2.7B in pro-forma equity**.

---

## 2. The 60-Second Elevator Pitch ("Walk Me Through This Project")

> *"I wanted to understand how banks actually survive interest-rate hikes and deposit runs — the exact dynamic behind 2023 regional bank failures — so I built a Basel III Liquidity and ALM stress test for a synthetic $50 billion bank.*
>
> *First, I audited the balance sheet in **SQL** using CTEs and window functions. On paper, the bank looked super healthy with a **209% LCR**. But SQL exposed the weak spot: nearly **48% of deposits were uninsured**, just **15 corporate clients held over 10% of the bank's deposits**, and **81% of its unrealized bond losses were trapped in Held-to-Maturity (HTM)**.*
>
> *Next, I applied my **economics background** in Python — running **OLS regressions** to estimate deposit betas, which showed flighty corporate cash repriced **4× faster** than sticky retail checking. Then I stress-tested a **+300 bps rate hike and deposit run**: LCR crashed to **96%**, cash and AFS bonds ran dry in **20 days**, forcing a **$4.3B HTM sale** that triggered GAAP tainting and wiped out **$3.3B of equity**.*
>
> *Finally, I built a live **interactive dashboard** and an **executive memo** proposing 4 pre-emptive fixes — shortening duration, converting flighty cash to insured sweeps/term CDs, terming out overnight repo, and pre-positioning a committed liquidity line. Under the exact same shock, those moves lifted **LCR back to 132%**, avoided HTM tainting, and **saved $2.7 billion in equity**."*

---

## 3. Top 8 JPMC / Amex Interview Questions & Model Answers

### Q1. "In plain English, what is the difference between LCR and NSFR?"
- **LCR (Liquidity Coverage Ratio)** is a **30-day survival test**: *Do you have enough cash and safe bonds (HQLA) to survive a 30-day panic?* (`HQLA ÷ Net 30d Outflows ≥ 100%`).
- **NSFR (Net Stable Funding Ratio)** is a **1-year structural test**: *Are your long-term loans backed by stable, sticky funding rather than shaky overnight cash?* (`Available Stable Funding ÷ Required Stable Funding ≥ 100%`).

### Q2. "What is deposit beta, and why does it matter for a bank's profit AND liquidity?"
- Deposit beta is **pass-through elasticity**: if the Fed raises rates by `1%` and the bank raises deposit rates by `0.72%`, its beta is `0.72`.
- It creates a classic **economics trade-off**: if you pay *too little*, rate-sensitive depositors pull cash out (liquidity risk). If you pay *too much*, your interest expense surges faster than fixed-rate loan yields, squeezing **Net Interest Income (NII)**.

### Q3. "Why did you calculate BOTH Regulatory LCR and AFS-Only LCR?"
- Standard Regulatory LCR counts **HTM bonds** as HQLA. Technically you can *pledge* them at the Fed, **but if you are forced to sell even one HTM bond**, US GAAP "taints" the entire bucket and forces you to recognize all paper losses immediately against equity.
- **AFS-Only LCR** asks the tougher executive question: *"Can we survive 30 days **without** triggering the HTM accounting bomb?"* In our `+200 bps` Adverse scenario, headline LCR looked safe (`151%`), while AFS-Only LCR silently breached (`96%`)!

### Q4. "Wait — in your Action Plan, wouldn't selling $2.5B of HTM MBS before a crisis taint HTM?" *(Classic senior-interviewer curveball!)*
- *"Great catch — selling HTM directly would trigger tainting! In the real world, Treasury cuts HTM duration without touching the accounting bucket by **(a) using pay-fixed interest rate swaps** as fair-value hedges, or **(b) letting natural MBS principal paydowns reinvest into 6-month T-bills** over time."*

### Q5. "Tell me about a tricky SQL bug or edge case you hit."
- *"When calculating top-15 corporate depositors' share of **total bank deposits**, I originally wrote `WHERE client_type = 'Commercial'` before `SUM(balance_m) OVER ()`. Because `WHERE` runs before window functions in SQL's order of execution, the denominator silently shrank from `$40B` to `$16B`, overstating concentration by 2.5×! Moving total deposits into a separate CTE fixed it cleanly."*

### Q6. "How does Basel III prevent banks from stuffing LCR with risky corporate bonds?"
- Through **haircuts and regulatory caps**: Level 1 (Cash/US Treasuries) gets **0% haircut**; Level 2A (Agency MBS) gets **15% haircut**; Level 2B (IG Corp) gets **50% haircut**. Plus **Level 2 combined is capped at 40% of total HQLA**, and **Level 2B at 15%**. My Python engine explicitly checks both caps.

### Q7. "How does your project connect to American Express / Credit Risk roles (not just Treasury)?"
- Same analytical DNA! Credit risk & card portfolios run **macro stress tests** (unemployment + rate hikes), **expected-loss waterfalls**, **segment-level behavioral elasticities**, **SQL cohort/concentration audits**, and **profit vs. risk trade-offs** (e.g., approval cutoff or APR pricing vs. charge-off & liquidity funding cost).

### Q8. "What are the biggest limitations of your model, and what would you add next?"
- **Realism limits:** Synthetic data; parallel-only yield curve shocks (real curves twist/steepen); static balance sheet for 12m NII; no credit-loss spillover (e.g., `+300 bps` also raises CRE/C&I defaults, which would double-hit equity!).
- **Next steps:** Add **key-rate duration shocks** (2Y vs 10Y steepening), **PD/LGD credit-loss integration** (`EL = PD × LGD × EAD`), and **Monte Carlo simulations** for joint rate + run-severity distributions.

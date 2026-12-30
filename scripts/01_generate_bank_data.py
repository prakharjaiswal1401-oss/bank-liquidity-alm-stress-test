"""
Step 1: Generate a realistic, synthetic mid-size US regional bank dataset
("Meridian Commercial Bank", $50.0B Total Assets) for Basel III Liquidity & ALM
stress testing.

Why synthetic?
  Real banks don't publish account-level deposit records. This script builds a
  realistic balance sheet whose accounting identity strictly holds:
      Total Assets ($50.0B) = Total Liabilities ($45.5B) + Equity ($4.5B)

Tables created (as CSVs + inside SQLite database data/meridian_bank.db):
  1. deposits             - 1,200 account/cohort records with FDIC insured vs uninsured splits
  2. securities           - 60 bond positions (Treasuries, Agency MBS, Corp/Muni) with AFS/HTM tags
  3. loans                - 300 loan pools across Mortgage, CRE, C&I, Consumer
  4. wholesale_funding    - 18 funding lines (FHLB advances, Repo, Senior Debt)
  5. macro_rates          - 36 monthly rows of Fed Funds & Treasury yields + deposit pricing
  6. balance_sheet_summary - Single-source-of-truth balance sheet check table
"""

from pathlib import Path
import sqlite3
import numpy as np
import pandas as pd

SEED = 42
rng = np.random.default_rng(SEED)

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

AS_OF_DATE = "2026-12-31"
FDIC_LIMIT_M = 0.25  # $250,000 = $0.25M per account


def scale_to_target(values: np.ndarray, target_sum: float) -> np.ndarray:
    """Scale positive values so their sum matches target_sum exactly."""
    scaled = values * (target_sum / values.sum())
    scaled = np.round(scaled, 4)
    # Fix tiny rounding residual on the largest element
    idx = int(np.argmax(scaled))
    scaled[idx] = np.round(scaled[idx] + (target_sum - scaled.sum()), 4)
    return scaled


def build_deposits() -> pd.DataFrame:
    """
    Total Deposits = $40,000.0M ($40.0B)
    Segments follow Basel III LCR terminology:
      - retail_stable:        Sticky insured checking/savings with direct deposit (3% base runoff)
      - retail_less_stable:   Rate-sensitive savings / money market (10% base runoff)
      - retail_term_cd:       Brokered / time CDs maturing across buckets (5% / 20% runoff)
      - corp_operational:     Business payroll & treasury operating cash (25% base runoff)
      - corp_non_operational: Uninsured excess corporate / VC / tech cash (40% base runoff)
    """
    segment_specs = [
        # (segment, n_accounts, target_bal_m, beta, base_rate_pct, basel_runoff_pct, sector_pool, avg_ins_share)
        ("retail_stable", 500, 12500.0, 0.18, 0.85, 0.03, ["Household"], 0.96),
        ("retail_less_stable", 280, 7500.0, 0.55, 3.10, 0.10, ["Household", "Affluent"], 0.72),
        ("retail_term_cd", 140, 4000.0, 0.78, 4.35, 0.05, ["Household", "Affluent"], 0.88),
        ("corp_operational", 160, 7000.0, 0.38, 1.95, 0.25,
         ["Healthcare", "Manufacturing", "Retail", "Logistics", "Education"], 0.22),
        ("corp_non_operational", 120, 9000.0, 0.72, 3.45, 0.40,
         ["Tech/VC", "Fintech", "Real Estate", "Energy", "Media"], 0.06),
    ]

    rows = []
    acct_id = 1
    for seg, n, target_m, beta, base_rate, runoff, sectors, ins_share in segment_specs:
        # Skew corporate non-operational heavily to create realistic top-depositor concentration
        if seg == "corp_non_operational":
            raw = rng.lognormal(mean=2.2, sigma=1.15, size=n)
            # Make top 15 Tech/VC & Fintech relationships noticeably large
            sector_choices = rng.choice(sectors, size=n, p=[0.42, 0.23, 0.15, 0.10, 0.10])
        elif seg == "corp_operational":
            raw = rng.lognormal(mean=1.6, sigma=0.75, size=n)
            sector_choices = rng.choice(sectors, size=n)
        elif seg == "retail_term_cd":
            raw = rng.lognormal(mean=0.9, sigma=0.55, size=n)
            sector_choices = rng.choice(sectors, size=n)
        else:
            raw = rng.lognormal(mean=0.7, sigma=0.60, size=n)
            sector_choices = rng.choice(sectors, size=n)

        balances = scale_to_target(raw, target_m)

        for i in range(n):
            bal = float(balances[i])
            # Represent retail pools as realistic household cohorts (~200-500 underlying accounts per row)
            # while corporate rows represent single commercial relationships.
            is_corp = seg.startswith("corp")
            if is_corp:
                underlying_accts = 1
                insured = round(min(bal, FDIC_LIMIT_M), 4)
            else:
                underlying_accts = int(np.ceil(bal / rng.uniform(0.08, 0.22)))
                noise = np.clip(rng.normal(ins_share, 0.04), 0.50, 0.995)
                insured = round(min(bal, bal * noise), 4)

            uninsured = round(max(0.0, bal - insured), 4)

            # Maturity days (0 = on-demand / instant withdrawal)
            if seg == "retail_term_cd":
                mat_days = int(rng.choice([25, 60, 120, 180, 365, 540], p=[0.18, 0.20, 0.22, 0.18, 0.14, 0.08]))
            else:
                mat_days = 0

            # Relationship tenure (longer tenure = slightly stickier)
            tenure_yrs = round(float(np.clip(rng.gamma(shape=3.0, scale=2.2), 0.3, 18.0)), 1)
            acct_beta = round(float(np.clip(rng.normal(beta, 0.05), 0.05, 0.98)), 3)
            rate_paid = round(float(np.clip(rng.normal(base_rate, 0.20), 0.05, 5.25)), 3)

            # NSFR Available Stable Funding (ASF) factor by Basel III rules
            if mat_days >= 365:
                nsfr_asf = 1.00
            elif seg == "retail_stable":
                nsfr_asf = 0.95
            elif seg in ("retail_less_stable", "retail_term_cd"):
                nsfr_asf = 0.90
            elif seg == "corp_operational":
                nsfr_asf = 0.50
            else:
                nsfr_asf = 0.00  # wholesale/non-op < 6m gets 0% or 50%; conservative 0% for large excess

            rows.append({
                "account_id": f"DEP-{acct_id:04d}",
                "as_of_date": AS_OF_DATE,
                "segment": seg,
                "client_type": "Commercial" if is_corp else "Retail",
                "sector": str(sector_choices[i]),
                "underlying_accounts": underlying_accts,
                "balance_m": round(bal, 4),
                "insured_balance_m": insured,
                "uninsured_balance_m": uninsured,
                "current_rate_pct": rate_paid,
                "deposit_beta": acct_beta,
                "basel_30d_runoff_factor": runoff,
                "nsfr_asf_factor": nsfr_asf,
                "maturity_days": mat_days,
                "tenure_years": tenure_yrs,
            })
            acct_id += 1

    df = pd.DataFrame(rows)
    # Assign exact concentration check on corporate non-operational Tech/VC sector
    assert abs(df["balance_m"].sum() - 40000.0) < 0.05, f"Deposits sum mismatch: {df['balance_m'].sum()}"
    return df


def build_securities() -> pd.DataFrame:
    """
    Total Investment Securities = $14,500.0M ($14.5B)
      - US Treasuries (Level 1 HQLA, 0% haircut):      $7,000.0M ($3.5B AFS, $3.5B HTM)
      - Agency MBS    (Level 2A HQLA, 15% haircut):    $5,000.0M ($1.5B AFS, $3.5B HTM)
      - Corp / Muni   (Level 2B / Non-HQLA):           $2,500.0M ($1.0B L2B AFS, $1.5B Non-HQLA HTM)

    Market price approximation uses modified duration against a current Treasury curve,
    giving realistic *already-existing* unrealized losses from 2020-2022 low-coupon purchases!
    """
    specs = [
        # (asset_class, hqla_level, haircut, acct_bucket, n, target_m, coupon_range, dur_range, mat_range_yrs, mkt_yield_pct, nsfr_rsf)
        ("US_Treasury_Short", "Level_1", 0.00, "AFS", 10, 2200.0, (3.90, 4.65), (0.4, 1.8), (0.4, 2.0), 4.35, 0.05),
        ("US_Treasury_Core", "Level_1", 0.00, "AFS", 8, 1300.0, (1.85, 3.10), (3.2, 5.4), (3.5, 6.0), 4.45, 0.05),
        ("US_Treasury_Long", "Level_1", 0.00, "HTM", 10, 3500.0, (1.65, 2.65), (5.5, 8.2), (6.0, 10.0), 4.65, 0.05),
        ("Agency_MBS", "Level_2A", 0.15, "AFS", 6, 1500.0, (2.35, 3.60), (4.5, 6.2), (6.5, 11.0), 5.15, 0.15),
        ("Agency_MBS", "Level_2A", 0.15, "HTM", 12, 3500.0, (2.05, 3.10), (5.8, 7.6), (8.0, 15.0), 5.20, 0.15),
        ("IG_Corporate_Bond", "Level_2B", 0.50, "AFS", 6, 1000.0, (3.10, 4.75), (3.0, 5.5), (3.5, 7.0), 5.55, 0.50),
        ("Muni_Bond", "Non_HQLA", 1.00, "HTM", 8, 1500.0, (2.60, 3.85), (5.0, 8.5), (7.0, 14.0), 5.10, 0.85),
    ]

    rows = []
    sec_id = 1
    for (cls, lvl, haircut, bucket, n, target_m, cpn_rng, dur_rng, mat_rng, mkt_yld, rsf) in specs:
        book_vals = scale_to_target(rng.uniform(0.6, 1.4, size=n), target_m)
        for i in range(n):
            bv = float(book_vals[i])
            cpn = round(float(rng.uniform(*cpn_rng)), 3)
            dur = round(float(rng.uniform(*dur_rng)), 2)
            mat_yrs = round(float(rng.uniform(*mat_rng)), 1)
            # First-order duration formula: dP/P ≈ -Duration * (MarketYield - BookCoupon)
            # (Assumes par purchase at issuance for clean, transparent math)
            yld_gap = (mkt_yld - cpn) / 100.0
            convexity_adj = 0.5 * (dur ** 2) * (yld_gap ** 2) * 0.65
            pct_chg = max(-0.35, min(0.10, -dur * yld_gap + convexity_adj))
            mv = round(bv * (1.0 + pct_chg), 4)
            unrealized = round(mv - bv, 4)
            # Current HQLA eligible value = Market Value * (1 - regulatory haircut)
            hqla_val = round(mv * (1.0 - haircut), 4) if lvl != "Non_HQLA" else 0.0

            rows.append({
                "security_id": f"SEC-{sec_id:03d}",
                "as_of_date": AS_OF_DATE,
                "asset_class": cls,
                "hqla_level": lvl,
                "accounting_bucket": bucket,  # AFS = flexible, HTM = locked unless tainted
                "book_value_m": round(bv, 4),
                "market_value_m": mv,
                "unrealized_pnl_m": unrealized,
                "hqla_haircut_pct": haircut,
                "hqla_eligible_value_m": hqla_val,
                "coupon_rate_pct": cpn,
                "current_market_yield_pct": mkt_yld,
                "effective_duration_yrs": dur,
                "remaining_maturity_yrs": mat_yrs,
                "nsfr_rsf_factor": rsf,
            })
            sec_id += 1

    df = pd.DataFrame(rows)
    assert abs(df["book_value_m"].sum() - 14500.0) < 0.05, f"Securities sum mismatch: {df['book_value_m'].sum()}"
    return df


def build_loans() -> pd.DataFrame:
    """
    Total Loans = $31,000.0M ($31.0B)
    Mix captures real ALM interest-rate sensitivity:
      - Residential Mortgages ($10.0B, mostly fixed low-rate)
      - Commercial Real Estate ($8.0B, mix of fixed & floating)
      - C&I Corporate Loans ($8.5B, mostly floating SOFR+spread)
      - Consumer / Auto / Card ($4.5B, mix)
    """
    specs = [
        # (loan_type, n, target_m, float_prob, fix_rate_rng, flt_spread_rng, mat_m_rng, dur_rng, pd_rng, lgd, rsf)
        ("Residential_Mortgage", 90, 10000.0, 0.08, (3.25, 6.40), (2.00, 2.75), (60, 340), (5.2, 7.8), (0.004, 0.015), 0.25, 0.65),
        ("Commercial_Real_Estate", 70, 8000.0, 0.45, (4.10, 6.80), (2.25, 3.30), (12, 108), (1.8, 4.8), (0.010, 0.032), 0.35, 0.85),
        ("CI_Corporate", 80, 8500.0, 0.78, (4.90, 7.20), (1.90, 3.15), (6, 72), (0.2, 2.6), (0.008, 0.028), 0.40, 0.85),
        ("Consumer_Auto_Card", 60, 4500.0, 0.35, (6.20, 16.50), (8.50, 14.00), (4, 60), (0.8, 2.4), (0.018, 0.055), 0.65, 0.85),
    ]

    SOFR_CURRENT = 4.55  # %
    rows = []
    loan_id = 1
    for (ltype, n, target_m, flt_p, fix_rng, spr_rng, mat_rng, dur_rng, pd_rng, lgd, rsf) in specs:
        bals = scale_to_target(rng.lognormal(mean=1.2, sigma=0.5, size=n), target_m)
        for i in range(n):
            bal = float(bals[i])
            is_flt = rng.random() < flt_p
            if is_flt:
                rate_type = "Floating"
                spread = round(float(rng.uniform(*spr_rng)), 3)
                yield_pct = round(SOFR_CURRENT + spread, 3)
                dur = round(float(rng.uniform(0.15, 0.45)), 2)  # resets quickly
            else:
                rate_type = "Fixed"
                spread = 0.0
                yield_pct = round(float(rng.uniform(*fix_rng)), 3)
                dur = round(float(rng.uniform(*dur_rng)), 2)

            mat_months = int(rng.integers(mat_rng[0], mat_rng[1] + 1))
            pd_pct = round(float(rng.uniform(*pd_rng)), 4)

            # Contractual 30-day principal inflow estimate (simplified amortization / maturing pool)
            monthly_sched_pct = min(1.0, 1.0 / max(1, mat_months))
            inflow_30d = round(bal * monthly_sched_pct * 0.50, 4)  # Basel III caps performing loan inflows at 50%

            rows.append({
                "loan_id": f"LN-{loan_id:04d}",
                "as_of_date": AS_OF_DATE,
                "loan_type": ltype,
                "rate_type": rate_type,
                "balance_m": round(bal, 4),
                "yield_pct": yield_pct,
                "floating_spread_pct": spread,
                "effective_duration_yrs": dur,
                "remaining_maturity_months": mat_months,
                "pd_annual_pct": round(pd_pct * 100, 3),
                "lgd_pct": round(lgd * 100, 1),
                "lcr_30d_inflow_m": inflow_30d,
                "nsfr_rsf_factor": rsf,
            })
            loan_id += 1

    df = pd.DataFrame(rows)
    assert abs(df["balance_m"].sum() - 31000.0) < 0.05, f"Loans sum mismatch: {df['balance_m'].sum()}"
    return df


def build_wholesale_funding() -> pd.DataFrame:
    """
    Total Wholesale Funding = $5,500.0M ($5.5B)
      - FHLB Advances:       $3,000.0M (secured against mortgages)
      - Repo / Fed Funds:    $1,500.0M (very short term - high rollover risk!)
      - Senior Unsecured:    $1,000.0M (long term - stable NSFR funding)
    """
    lines = [
        # (funding_type, balance_m, cost_pct, mat_days, basel_30d_runoff, nsfr_asf, collateralized)
        ("Repo_Overnight", 450.0, 4.70, 1, 0.25, 0.00, 1),
        ("Repo_Overnight", 350.0, 4.72, 7, 0.25, 0.00, 1),
        ("Repo_Term_1M", 400.0, 4.78, 28, 0.25, 0.00, 1),
        ("Repo_Term_3M", 300.0, 4.82, 85, 0.00, 0.50, 1),
        ("FHLB_Advance", 400.0, 4.65, 25, 0.25, 0.00, 1),
        ("FHLB_Advance", 500.0, 4.55, 90, 0.00, 0.50, 1),
        ("FHLB_Advance", 600.0, 4.40, 180, 0.00, 0.50, 1),
        ("FHLB_Advance", 500.0, 4.10, 365, 0.00, 1.00, 1),
        ("FHLB_Advance", 500.0, 3.85, 540, 0.00, 1.00, 1),
        ("FHLB_Advance", 500.0, 3.60, 730, 0.00, 1.00, 1),
        ("Senior_Debt", 300.0, 3.45, 760, 0.00, 1.00, 0),
        ("Senior_Debt", 350.0, 4.85, 1180, 0.00, 1.00, 0),
        ("Senior_Debt", 350.0, 5.15, 1650, 0.00, 1.00, 0),
    ]
    rows = []
    for i, (ftype, bal, cost, mat_d, runoff, asf, collat) in enumerate(lines, start=1):
        rows.append({
            "funding_id": f"WF-{i:02d}",
            "as_of_date": AS_OF_DATE,
            "funding_type": ftype,
            "balance_m": bal,
            "cost_rate_pct": cost,
            "remaining_maturity_days": mat_d,
            "basel_30d_runoff_factor": runoff,
            "nsfr_asf_factor": asf,
            "is_collateralized": collat,
        })
    df = pd.DataFrame(rows)
    assert abs(df["balance_m"].sum() - 5500.0) < 0.01
    return df


def build_macro_rates() -> pd.DataFrame:
    """
    36 monthly observations (2024-01 to 2026-12) showing a realistic rate cycle:
    tightening / high-for-longer -> brief easing -> renewed inflation spike to 4.75%.
    Lets the analyst estimate historical deposit beta via OLS regression in Python!
    """
    dates = pd.date_range("2024-01-31", "2026-12-31", freq="ME")
    fed_funds = np.array([
        2.50, 2.75, 2.75, 3.00, 3.25, 3.25, 3.50, 3.75, 3.75, 4.00, 4.25, 4.25,  # 2024 hike cycle
        4.50, 4.50, 4.75, 5.00, 5.00, 5.00, 4.75, 4.75, 4.50, 4.50, 4.25, 4.25,  # 2025 peak + mild cut
        4.25, 4.25, 4.50, 4.50, 4.50, 4.75, 4.75, 4.75, 4.75, 4.75, 4.75, 4.75,  # 2026 sticky rates
    ])
    # Realistic Treasury yields & bank deposit pass-through rates
    ust_2y = np.round(fed_funds + rng.normal(-0.20, 0.08, 36), 2)
    ust_10y = np.round(0.45 * fed_funds + 2.50 + rng.normal(0.0, 0.10, 36), 2)
    unemployment = np.round(np.linspace(3.7, 4.3, 36) + rng.normal(0.0, 0.07, 36), 2)

    # Historical average deposit rate paid by segment (true beta + modest lag/noise)
    retail_stable_rate = np.round(np.clip(0.35 + 0.18 * (fed_funds - 2.0) + rng.normal(0, 0.03, 36), 0.15, 2.0), 3)
    retail_hysa_rate = np.round(np.clip(1.60 + 0.55 * (fed_funds - 2.0) + rng.normal(0, 0.06, 36), 0.50, 4.8), 3)
    corp_op_rate = np.round(np.clip(0.90 + 0.38 * (fed_funds - 2.0) + rng.normal(0, 0.05, 36), 0.30, 3.5), 3)
    corp_nonop_rate = np.round(np.clip(1.50 + 0.72 * (fed_funds - 2.0) + rng.normal(0, 0.07, 36), 0.60, 5.0), 3)

    return pd.DataFrame({
        "month_end": dates.strftime("%Y-%m-%d"),
        "fed_funds_pct": fed_funds,
        "ust_2y_pct": ust_2y,
        "ust_10y_pct": ust_10y,
        "unemployment_pct": unemployment,
        "avg_retail_stable_rate_pct": retail_stable_rate,
        "avg_retail_less_stable_rate_pct": retail_hysa_rate,
        "avg_corp_op_rate_pct": corp_op_rate,
        "avg_corp_nonop_rate_pct": corp_nonop_rate,
    })


def build_balance_sheet_summary(deposits, securities, loans, wholesale) -> pd.DataFrame:
    """Single summary verifying Assets ($50B) = Liabilities ($45.5B) + Equity ($4.5B)."""
    rows = [
        ("Asset", "Cash & Central Bank Reserves", 3500.0, 4.75, "Level_1 HQLA (0% haircut, 0d duration)"),
        ("Asset", "Investment Securities (Book Value)", round(securities["book_value_m"].sum(), 2),
         round((securities["book_value_m"] * securities["coupon_rate_pct"]).sum() / securities["book_value_m"].sum(), 3),
         "Mix of US Treasuries, Agency MBS, Corp/Muni (AFS + HTM)"),
        ("Asset", "Loans & Leases (Gross)", round(loans["balance_m"].sum(), 2),
         round((loans["balance_m"] * loans["yield_pct"]).sum() / loans["balance_m"].sum(), 3),
         "Mortgage, CRE, C&I Floating, Consumer"),
        ("Asset", "Other Assets (PP&E, Intangibles)", 1000.0, 0.00, "Illiquid non-HQLA assets"),
        ("Liability", "Customer Deposits", round(deposits["balance_m"].sum(), 2),
         round((deposits["balance_m"] * deposits["current_rate_pct"]).sum() / deposits["balance_m"].sum(), 3),
         "Retail & Commercial (insured + uninsured)"),
        ("Liability", "Wholesale Funding (Repo, FHLB, Debt)", round(wholesale["balance_m"].sum(), 2),
         round((wholesale["balance_m"] * wholesale["cost_rate_pct"]).sum() / wholesale["balance_m"].sum(), 3),
         "Short-term Repo + Term FHLB + Senior Debt"),
        ("Equity", "Shareholders' Equity (Book CET1)", 4500.0, 0.00, "Loss-absorbing capital buffer (9.0% of Assets)"),
    ]
    df = pd.DataFrame(rows, columns=["category", "line_item", "amount_m", "weighted_avg_rate_pct", "notes"])
    assets = df.loc[df["category"] == "Asset", "amount_m"].sum()
    liab_eq = df.loc[df["category"].isin(["Liability", "Equity"]), "amount_m"].sum()
    assert abs(assets - liab_eq) < 0.05, f"Balance sheet does NOT balance! Assets={assets}, L+E={liab_eq}"
    return df


def main() -> None:
    deposits = build_deposits()
    securities = build_securities()
    loans = build_loans()
    wholesale = build_wholesale_funding()
    macro = build_macro_rates()
    bs = build_balance_sheet_summary(deposits, securities, loans, wholesale)

    tables = {
        "deposits": deposits,
        "securities": securities,
        "loans": loans,
        "wholesale_funding": wholesale,
        "macro_rates": macro,
        "balance_sheet_summary": bs,
    }

    db_path = DATA_DIR / "meridian_bank.db"
    if db_path.exists():
        db_path.unlink()

    with sqlite3.connect(db_path) as conn:
        for name, df in tables.items():
            df.to_csv(DATA_DIR / f"{name}.csv", index=False)
            df.to_sql(name, conn, index=False, if_exists="replace")

    # Quick teaching summary printed to console
    print("=== MERIDIAN COMMERCIAL BANK — DATA GENERATED ===")
    print(f"Total Assets:      ${bs.loc[bs.category=='Asset','amount_m'].sum():,.1f}M")
    print(f"Total Liabilities: ${bs.loc[bs.category=='Liability','amount_m'].sum():,.1f}M")
    print(f"Total Equity:      ${bs.loc[bs.category=='Equity','amount_m'].sum():,.1f}M")
    print(f"Balance Check:     $0.0M difference ✅")
    print(f"\nDeposits Uninsured Share: {deposits['uninsured_balance_m'].sum() / deposits['balance_m'].sum() * 100:.1f}%")
    print(f"Securities Book Value:    ${securities['book_value_m'].sum():,.1f}M")
    print(f"Securities Market Value:  ${securities['market_value_m'].sum():,.1f}M")
    print(f"Existing Unrealized P&L:  ${securities['unrealized_pnl_m'].sum():,.1f}M")
    print(f"  - AFS Unrealized P&L:   ${securities.loc[securities.accounting_bucket=='AFS','unrealized_pnl_m'].sum():,.1f}M")
    print(f"  - HTM Unrealized P&L:   ${securities.loc[securities.accounting_bucket=='HTM','unrealized_pnl_m'].sum():,.1f}M")
    print(f"HQLA (Cash + Eligible):   ${3500.0 + securities['hqla_eligible_value_m'].sum():,.1f}M")
    print(f"\nSaved {len(tables)} CSVs + SQLite DB to {DATA_DIR}")


if __name__ == "__main__":
    main()

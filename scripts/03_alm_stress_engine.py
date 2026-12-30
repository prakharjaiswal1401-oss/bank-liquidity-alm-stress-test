"""
Step 3: Python ALM & Liquidity Stress-Test Engine (Meridian Commercial Bank)

What this script does (and teaches):
  1. Estimates empirical Deposit Beta via OLS Regression (statsmodels) on 36 months
     of Fed Funds vs. bank deposit pricing history.
  2. Runs a full Basel III liquidity & ALM stress test across 4 scenarios:
       - Baseline (FY2026 Q4)
       - Adverse Rate Hike (+200 bps parallel shock)
       - Severe Deposit Run (+300 bps + 2023-style uninsured flight)
       - Recommended Mitigation Plan (same Severe shock after Treasury actions)
  3. Models:
       - HQLA with Basel III Level 2A (40%) & Level 2B (15%) regulatory caps
       - LCR (30-day liquidity survival ratio) & NSFR (1-year stable funding ratio)
       - 12-Month Net Interest Income (NII) & Net Interest Margin (NIM) sensitivity
       - Securities Mark-to-Market loss via modified duration + convexity
       - Cash Liquidation Waterfall (Cash -> AFS -> HTM breach & GAAP tainting!)
       - Stressed CET1 / Equity ratio & Days of Cash Runway
  4. Saves CSVs, JSON (for the Step 4 interactive dashboard), and 4 PNG charts.
"""

from pathlib import Path
import json
import numpy as np
import pandas as pd
import statsmodels.api as sm
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUT_DIR = ROOT / "outputs"
OUT_DIR.mkdir(parents=True, exist_ok=True)

CASH_RESERVES_M = 3500.0
OTHER_ASSETS_M = 1000.0
BOOK_EQUITY_M = 4500.0
TOTAL_ASSETS_M = 50000.0
FED_FUNDS_CURRENT_PCT = 4.75


def load_data():
    deposits = pd.read_csv(DATA_DIR / "deposits.csv")
    securities = pd.read_csv(DATA_DIR / "securities.csv")
    loans = pd.read_csv(DATA_DIR / "loans.csv")
    wholesale = pd.read_csv(DATA_DIR / "wholesale_funding.csv")
    macro = pd.read_csv(DATA_DIR / "macro_rates.csv")
    return deposits, securities, loans, wholesale, macro


def estimate_deposit_betas(macro: pd.DataFrame) -> pd.DataFrame:
    """
    Econ intuition:
      deposit_rate_t = alpha + beta * fed_funds_t + error_t
      beta tells us how many cents of each $1 Fed rate hike the bank passes on
      to depositors (0.18 = sticky checking; 0.72 = flighty corporate cash).
    """
    col_map = {
        "retail_stable": "avg_retail_stable_rate_pct",
        "retail_less_stable": "avg_retail_less_stable_rate_pct",
        "corp_operational": "avg_corp_op_rate_pct",
        "corp_non_operational": "avg_corp_nonop_rate_pct",
    }
    X = sm.add_constant(macro["fed_funds_pct"])
    results = []
    for seg, col in col_map.items():
        y = macro[col]
        model = sm.OLS(y, X).fit()
        results.append({
            "segment": seg,
            "alpha_intercept": round(float(model.params.iloc[0]), 4),
            "beta_ols": round(float(model.params.iloc[1]), 4),
            "std_error": round(float(model.bse.iloc[1]), 4),
            "r_squared": round(float(model.rsquared), 4),
            "p_value": float(model.pvalues.iloc[1]),
        })
    df_out = pd.DataFrame(results)
    df_out.to_csv(OUT_DIR / "deposit_beta_ols.csv", index=False)
    return df_out


def shock_bond_portfolio(securities: pd.DataFrame, rate_shock_bps: float) -> pd.DataFrame:
    """
    Re-price every bond for an incremental parallel rate shock using
    modified duration + convexity adjustment:
        dP / P  ≈  -Duration * dy  +  0.5 * convexity_proxy * dy^2
    Note: securities.csv already reflects unrealized losses at FY2026 Q4 yields.
    """
    sec = securities.copy()
    dy = rate_shock_bps / 10000.0
    # Convexity approximation (positive cushion for option-free bonds; muted for MBS negative convexity)
    is_mbs = sec["asset_class"].str.contains("MBS")
    conv_factor = np.where(is_mbs, 0.25, 0.70)
    pct_chg = -sec["effective_duration_yrs"] * dy + 0.5 * conv_factor * (sec["effective_duration_yrs"] ** 2) * (dy ** 2)
    pct_chg = np.clip(pct_chg, -0.45, 0.35)

    sec["stressed_mv_m"] = sec["market_value_m"] * (1.0 + pct_chg)
    sec["incremental_mtm_loss_m"] = sec["stressed_mv_m"] - sec["market_value_m"]
    sec["total_unrealized_pnl_m"] = sec["stressed_mv_m"] - sec["book_value_m"]
    sec["stressed_hqla_m"] = np.where(
        sec["hqla_level"] == "Non_HQLA",
        0.0,
        sec["stressed_mv_m"] * (1.0 - sec["hqla_haircut_pct"]),
    )
    return sec


def apply_basel_hqla_caps(cash_m: float, sec_df: pd.DataFrame, include_htm: bool = True) -> dict:
    """
    Basel III caps:
      - Level 2A + Level 2B cannot exceed 40% of total HQLA
      - Level 2B cannot exceed 15% of total HQLA
    Formula: L2_cap = (2/3) * L1, L2B_cap = (15/85) * (L1 + L2A_capped)
    """
    pool = sec_df if include_htm else sec_df[sec_df["accounting_bucket"] == "AFS"]
    l1 = cash_m + pool.loc[pool["hqla_level"] == "Level_1", "stressed_hqla_m"].sum()
    l2a_raw = pool.loc[pool["hqla_level"] == "Level_2A", "stressed_hqla_m"].sum()
    l2b_raw = pool.loc[pool["hqla_level"] == "Level_2B", "stressed_hqla_m"].sum()

    l2b_cap = min(l2b_raw, (15.0 / 85.0) * (l1 + l2a_raw))
    l2_total_raw = l2a_raw + l2b_cap
    max_l2 = (2.0 / 3.0) * l1
    cap_binding = l2_total_raw > max_l2

    if cap_binding:
        # Scale down Level 2B first, then Level 2A
        excess = l2_total_raw - max_l2
        l2b_used = max(0.0, l2b_cap - excess)
        rem_excess = max(0.0, excess - l2b_cap)
        l2a_used = max(0.0, l2a_raw - rem_excess)
    else:
        l2a_used = l2a_raw
        l2b_used = l2b_cap

    return {
        "hqla_level1_m": round(float(l1), 2),
        "hqla_level2a_m": round(float(l2a_used), 2),
        "hqla_level2b_m": round(float(l2b_used), 2),
        "total_hqla_m": round(float(l1 + l2a_used + l2b_used), 2),
        "cap_binding": bool(cap_binding),
    }


def run_liquidation_waterfall(cash_need_m: float, sec_df: pd.DataFrame, extra_facility_m: float = 0.0,
                              fire_sale_haircut_l2b: float = 0.05) -> dict:
    """
    Simulates selling assets in least-painful order to cover 30-day net cash outflows:
      1. Cash & Fed Reserves
      2. Committed FHLB / Discount Window facility (if pre-positioned in Action Plan)
      3. AFS US Treasuries (L1)
      4. AFS Agency MBS (L2A)
      5. AFS IG Corp (L2B, + fire-sale discount under panic)
      6. HTM US Treasuries & MBS -> TRIGGERS GAAP TAINTING (all remaining HTM losses hit equity!)
    """
    remaining = cash_need_m
    steps = {}
    realized_loss_m = 0.0
    htm_tainted = False

    def draw(name, available_cash, loss_ratio=0.0):
        nonlocal remaining, realized_loss_m
        used = min(remaining, max(0.0, available_cash))
        remaining -= used
        loss = used * loss_ratio
        realized_loss_m += loss
        steps[name] = round(float(used), 1)
        return used

    draw("Cash_Reserves", CASH_RESERVES_M, 0.0)
    if extra_facility_m > 0:
        draw("Committed_Credit_Facility", extra_facility_m, 0.0)

    # Helper to compute embedded book loss % per dollar of market value sold
    def bucket_stats(bucket, hqla_levels, extra_disc=0.0):
        sub = sec_df[(sec_df["accounting_bucket"] == bucket) & (sec_df["hqla_level"].isin(hqla_levels))]
        mv = float(sub["stressed_mv_m"].sum()) * (1.0 - extra_disc)
        bv = float(sub["book_value_m"].sum())
        loss_per_dollar = max(0.0, (bv - mv) / mv) if mv > 0 else 0.0
        return mv, bv, loss_per_dollar

    for step_name, bucket, lvl, disc in [
        ("AFS_Treasuries_L1", "AFS", ["Level_1"], 0.0),
        ("AFS_MBS_L2A", "AFS", ["Level_2A"], 0.0),
        ("AFS_Corp_L2B", "AFS", ["Level_2B"], fire_sale_haircut_l2b),
    ]:
        mv, _, lpd = bucket_stats(bucket, lvl, disc)
        draw(step_name, mv, lpd)

    # HTM step (breach triggers tainting of ALL HTM unrealized losses!)
    htm_mv, htm_bv, htm_lpd = bucket_stats("HTM", ["Level_1", "Level_2A"], fire_sale_haircut_l2b * 0.6)
    if remaining > 0.01:
        htm_tainted = True
        draw("HTM_Forced_Sale", htm_mv, htm_lpd)
        # Remaining HTM unrealized loss becomes recognized via GAAP tainting
        total_htm_loss = float(sec_df.loc[sec_df["accounting_bucket"] == "HTM", "total_unrealized_pnl_m"].sum())
        # Avoid double counting the sold slice
        realized_loss_m = max(realized_loss_m, abs(total_htm_loss) + sum(
            max(0.0, -float(sec_df.loc[(sec_df["accounting_bucket"] == "AFS") & (sec_df["hqla_level"] == lv), "total_unrealized_pnl_m"].sum()))
            for lv in ["Level_1", "Level_2A", "Level_2B"]
            if steps.get({"Level_1": "AFS_Treasuries_L1", "Level_2A": "AFS_MBS_L2A", "Level_2B": "AFS_Corp_L2B"}[lv], 0) > 0
        ))
    else:
        steps["HTM_Forced_Sale"] = 0.0

    steps["Unfunded_Shortfall"] = round(float(max(0.0, remaining)), 1)
    # Runway estimate (days until liquid cash + AFS + committed facility run dry at peak pace)
    liquid_buffer_m = (
        CASH_RESERVES_M
        + extra_facility_m
        + bucket_stats("AFS", ["Level_1"], 0.0)[0]
        + bucket_stats("AFS", ["Level_2A"], 0.0)[0]
        + bucket_stats("AFS", ["Level_2B"], fire_sale_haircut_l2b)[0]
    )
    daily_burn_m = max(1.0, cash_need_m / 30.0)
    runway_days = min(99.0, round(liquid_buffer_m / daily_burn_m, 1))

    return {
        "waterfall_m": steps,
        "liquid_afs_buffer_m": round(float(liquid_buffer_m), 1),
        "htm_tainted": htm_tainted,
        "realized_loss_m": round(float(realized_loss_m), 1),
        "survival_runway_days": runway_days,
    }


def compute_nii(deposits: pd.DataFrame, securities: pd.DataFrame, loans: pd.DataFrame,
                wholesale: pd.DataFrame, rate_shock_bps: float,
                extra_dep_rate_bps: float = 0.0, beta_uplift: float = 0.0) -> dict:
    """12-month annualized Net Interest Income sensitivity."""
    dy_pct = rate_shock_bps / 100.0  # in percentage points, e.g. 2.00 for +200 bps

    # Asset Interest Income
    cash_inc = CASH_RESERVES_M * (FED_FUNDS_CURRENT_PCT + dy_pct) / 100.0
    # ~15% of securities roll over in 12m at higher yield
    sec_avg_cpn = (securities["book_value_m"] * securities["coupon_rate_pct"]).sum() / securities["book_value_m"].sum()
    sec_inc = (securities["book_value_m"].sum() * (sec_avg_cpn + 0.15 * dy_pct)) / 100.0

    # Floating loans reprice 100%; fixed loans ~12% roll/repay in 12m
    flt = loans[loans["rate_type"] == "Floating"]
    fix = loans[loans["rate_type"] == "Fixed"]
    loan_inc = (
        (flt["balance_m"] * (flt["yield_pct"] + dy_pct)).sum()
        + (fix["balance_m"] * (fix["yield_pct"] + 0.12 * dy_pct)).sum()
    ) / 100.0
    total_inc = cash_inc + sec_inc + loan_inc

    # Liability Interest Expense
    eff_beta = np.clip(deposits["deposit_beta"] + beta_uplift, 0.05, 1.00)
    dep_rate_new = np.clip(deposits["current_rate_pct"] + eff_beta * dy_pct + extra_dep_rate_bps / 100.0, 0.05, 12.0)
    dep_exp = (deposits["balance_m"] * dep_rate_new).sum() / 100.0

    # Wholesale funding maturing within 365 days reprices 100%
    wf_reprice = np.where(wholesale["remaining_maturity_days"] <= 365, 1.0, 0.0)
    wf_rate_new = wholesale["cost_rate_pct"] + wf_reprice * dy_pct
    wf_exp = (wholesale["balance_m"] * wf_rate_new).sum() / 100.0

    total_exp = dep_exp + wf_exp
    nii = total_inc - total_exp
    earning_assets_m = CASH_RESERVES_M + securities["book_value_m"].sum() + loans["balance_m"].sum()
    nim_pct = (nii / earning_assets_m) * 100.0

    return {
        "interest_income_m": round(float(total_inc), 1),
        "interest_expense_m": round(float(total_exp), 1),
        "nii_m": round(float(nii), 1),
        "nim_pct": round(float(nim_pct), 2),
        "avg_deposit_cost_pct": round(float(dep_exp / deposits["balance_m"].sum() * 100.0), 2),
    }


def apply_mitigation_actions(deposits: pd.DataFrame, securities: pd.DataFrame, wholesale: pd.DataFrame):
    """
    BA Recommendation ("Action Plan") implemented BEFORE a stress event:
      1. De-risk $2.5B of long-duration HTM Agency MBS -> short 6M US T-Bills (AFS, Level 1).
      2. Convert $3.0B of flighty Tech/VC & corporate non-op deposits into insured sweep / term CDs.
      3. Replace $1.0B overnight Repo with 2-year Senior Debt / Term FHLB funding.
      4. Pre-position $2.0B committed Fed Discount Window / FHLB secured borrowing line.
    """
    dep = deposits.copy()
    sec = securities.copy()
    wf = wholesale.copy()

    # 1. Re-balance $2.5B HTM MBS -> AFS Short T-Bills
    mbs_htm_idx = sec[(sec["accounting_bucket"] == "HTM") & (sec["asset_class"] == "Agency_MBS")].index
    moved = 0.0
    for idx in mbs_htm_idx:
        if moved >= 2500.0:
            break
        take = min(sec.loc[idx, "book_value_m"], 2500.0 - moved)
        frac = take / sec.loc[idx, "book_value_m"]
        # Reduce HTM row
        sec.loc[idx, "book_value_m"] -= take
        sec.loc[idx, "market_value_m"] *= (1.0 - frac)
        sec.loc[idx, "unrealized_pnl_m"] = sec.loc[idx, "market_value_m"] - sec.loc[idx, "book_value_m"]
        sec.loc[idx, "hqla_eligible_value_m"] = sec.loc[idx, "market_value_m"] * (1.0 - sec.loc[idx, "hqla_haircut_pct"])
        moved += take
    # Add short T-Bill AFS row replacing the moved book value at par
    new_tbill = pd.DataFrame([{
        "security_id": "SEC-HEDGED",
        "as_of_date": sec["as_of_date"].iloc[0],
        "asset_class": "US_Treasury_Short",
        "hqla_level": "Level_1",
        "accounting_bucket": "AFS",
        "book_value_m": moved,
        "market_value_m": moved,
        "unrealized_pnl_m": 0.0,
        "hqla_haircut_pct": 0.0,
        "hqla_eligible_value_m": moved,
        "coupon_rate_pct": 4.45,
        "current_market_yield_pct": 4.45,
        "effective_duration_yrs": 0.45,
        "remaining_maturity_yrs": 0.5,
        "nsfr_rsf_factor": 0.05,
    }])
    sec = pd.concat([sec, new_tbill], ignore_index=True)

    # 2. Shift $3.0B of flighty corp_non_operational -> retail_term_cd (sticky 1Y+ funding / insured sweep)
    nonop_idx = dep[dep["segment"] == "corp_non_operational"].sort_values("balance_m", ascending=False).index
    shifted = 0.0
    for idx in nonop_idx:
        if shifted >= 3000.0:
            break
        bal = dep.loc[idx, "balance_m"]
        if shifted + bal <= 3250.0:
            dep.loc[idx, "segment"] = "retail_term_cd"
            dep.loc[idx, "client_type"] = "Retail"
            dep.loc[idx, "insured_balance_m"] = bal * 0.92
            dep.loc[idx, "uninsured_balance_m"] = bal * 0.08
            dep.loc[idx, "basel_30d_runoff_factor"] = 0.05
            dep.loc[idx, "nsfr_asf_factor"] = 0.95
            dep.loc[idx, "maturity_days"] = 365
            dep.loc[idx, "current_rate_pct"] += 0.65  # modest cost to lock in sticky term!
            shifted += bal

    # 3. Term out $1.0B Repo into 2Y Senior Debt / FHLB
    wf_idx = wf[wf["funding_type"].isin(["Repo_Overnight", "Repo_Term_1M"])].index
    for idx in wf_idx:
        wf.loc[idx, "funding_type"] = "FHLB_Term_2Y"
        wf.loc[idx, "remaining_maturity_days"] = 730
        wf.loc[idx, "basel_30d_runoff_factor"] = 0.00
        wf.loc[idx, "nsfr_asf_factor"] = 1.00
        wf.loc[idx, "cost_rate_pct"] -= 0.15

    return dep, sec, wf, 2000.0  # $2.0B committed secured liquidity facility


def evaluate_scenario(name: str, cfg: dict, deposits, securities, loans, wholesale) -> dict:
    dep_use, sec_use, wf_use = deposits, securities, wholesale
    facility_m = 0.0
    if cfg.get("apply_mitigation"):
        dep_use, sec_use, wf_use, facility_m = apply_mitigation_actions(deposits, securities, wholesale)

    # 1. Re-price securities for rate shock
    sec_shocked = shock_bond_portfolio(sec_use, cfg["rate_shock_bps"])

    # 2. HQLA (full Basel III regulatory view + AFS-only immediate cash view)
    hqla_full = apply_basel_hqla_caps(CASH_RESERVES_M, sec_shocked, include_htm=True)
    hqla_afs = apply_basel_hqla_caps(CASH_RESERVES_M, sec_shocked, include_htm=False)

    # 3. 30-day cash outflows using scenario runoff rates
    runoff_map = cfg["runoff_override"]
    if runoff_map is not None:
        dep_runoff = dep_use["segment"].map(runoff_map).fillna(dep_use["basel_30d_runoff_factor"])
    else:
        dep_runoff = dep_use["basel_30d_runoff_factor"]
    dep_outflows_m = float((dep_use["balance_m"] * dep_runoff).sum())
    wf_outflows_m = float((wf_use["balance_m"] * wf_use["basel_30d_runoff_factor"] * cfg["wf_runoff_mult"]).sum())
    gross_outflows_m = dep_outflows_m + wf_outflows_m

    raw_inflows_m = float(loans["lcr_30d_inflow_m"].sum()) * cfg["inflow_mult"]
    capped_inflows_m = min(raw_inflows_m, 0.75 * gross_outflows_m)
    net_outflows_m = max(1.0, gross_outflows_m - capped_inflows_m)

    # Regulatory LCR (includes Level 1/2 caps) vs. AFS-only LCR (no HTM touch!)
    lcr_pct = (hqla_full["total_hqla_m"] / net_outflows_m) * 100.0
    lcr_afs_pct = ((hqla_afs["total_hqla_m"] + facility_m) / net_outflows_m) * 100.0

    # 4. NSFR (1-year Net Stable Funding Ratio)
    asf_m = (
        BOOK_EQUITY_M * 1.00
        + float((dep_use["balance_m"] * dep_use["nsfr_asf_factor"]).sum())
        + float((wf_use["balance_m"] * wf_use["nsfr_asf_factor"]).sum())
    )
    rsf_m = (
        CASH_RESERVES_M * 0.00
        + OTHER_ASSETS_M * 1.00
        + float((sec_shocked["book_value_m"] * sec_shocked["nsfr_rsf_factor"]).sum())
        + float((loans["balance_m"] * loans["nsfr_rsf_factor"]).sum())
    )
    nsfr_pct = (asf_m / rsf_m) * 100.0

    # 5. Liquidation waterfall & GAAP tainting
    wf_res = run_liquidation_waterfall(
        cash_need_m=net_outflows_m,
        sec_df=sec_shocked,
        extra_facility_m=facility_m,
        fire_sale_haircut_l2b=cfg["fire_sale_disc"],
    )

    # 6. NII & Capital / Equity impact
    nii_res = compute_nii(
        dep_use, sec_use, loans, wf_use,
        rate_shock_bps=cfg["rate_shock_bps"],
        extra_dep_rate_bps=cfg["extra_dep_rate_bps"],
        beta_uplift=cfg["beta_uplift"],
    )
    total_mtm_loss_m = float(sec_shocked["total_unrealized_pnl_m"].sum())  # negative when underwater
    afs_mtm_loss_m = float(sec_shocked.loc[sec_shocked["accounting_bucket"] == "AFS", "total_unrealized_pnl_m"].sum())
    htm_mtm_loss_m = float(sec_shocked.loc[sec_shocked["accounting_bucket"] == "HTM", "total_unrealized_pnl_m"].sum())

    # Economic Equity = Book Equity + ALL unrealized MTM losses (AFS + HTM)
    # Tainted CET1 = Book Equity + AFS loss (+ HTM loss only if tainted!)
    econ_equity_m = BOOK_EQUITY_M + total_mtm_loss_m
    pro_forma_equity_m = BOOK_EQUITY_M + (total_mtm_loss_m if wf_res["htm_tainted"] else afs_mtm_loss_m)
    econ_cet1_ratio_pct = (econ_equity_m / TOTAL_ASSETS_M) * 100.0
    pro_forma_cet1_pct = (pro_forma_equity_m / TOTAL_ASSETS_M) * 100.0

    return {
        "scenario": name,
        "rate_shock_bps": cfg["rate_shock_bps"],
        "hqla_total_m": hqla_full["total_hqla_m"],
        "hqla_cap_binding": hqla_full["cap_binding"],
        "hqla_afs_plus_fac_m": round(hqla_afs["total_hqla_m"] + facility_m, 1),
        "dep_outflows_m": round(dep_outflows_m, 1),
        "wf_outflows_m": round(wf_outflows_m, 1),
        "net_outflows_m": round(net_outflows_m, 1),
        "lcr_pct": round(lcr_pct, 1),
        "lcr_afs_only_pct": round(lcr_afs_pct, 1),
        "nsfr_pct": round(nsfr_pct, 1),
        "nii_m": nii_res["nii_m"],
        "nim_pct": nii_res["nim_pct"],
        "avg_deposit_cost_pct": nii_res["avg_deposit_cost_pct"],
        "afs_mtm_loss_m": round(afs_mtm_loss_m, 1),
        "htm_mtm_loss_m": round(htm_mtm_loss_m, 1),
        "total_mtm_loss_m": round(total_mtm_loss_m, 1),
        "htm_tainted": wf_res["htm_tainted"],
        "survival_runway_days": wf_res["survival_runway_days"],
        "pro_forma_equity_m": round(pro_forma_equity_m, 1),
        "pro_forma_cet1_pct": round(pro_forma_cet1_pct, 2),
        "econ_equity_m": round(econ_equity_m, 1),
        "econ_cet1_ratio_pct": round(econ_cet1_ratio_pct, 2),
        "waterfall_m": wf_res["waterfall_m"],
    }


def make_charts(macro: pd.DataFrame, beta_df: pd.DataFrame, results: list):
    plt.rcParams.update({
        "figure.facecolor": "#FFFFFF",
        "axes.facecolor": "#F8FAFC",
        "axes.edgecolor": "#CBD5E1",
        "grid.color": "#E2E8F0",
        "grid.linewidth": 0.8,
        "font.family": "DejaVu Sans",
        "axes.titlesize": 12,
        "axes.titleweight": "bold",
    })
    palette = {
        "navy": "#0F172A",
        "blue": "#2563EB",
        "teal": "#0D9488",
        "amber": "#D97706",
        "red": "#DC2626",
        "slate": "#64748B",
    }

    # Chart 1: Empirical Deposit Beta OLS
    fig, ax = plt.subplots(figsize=(9.5, 5.2))
    seg_meta = [
        ("retail_stable", "avg_retail_stable_rate_pct", "Retail Stable", palette["teal"]),
        ("corp_operational", "avg_corp_op_rate_pct", "Corp Operational", palette["blue"]),
        ("retail_less_stable", "avg_retail_less_stable_rate_pct", "Retail High-Yield", palette["amber"]),
        ("corp_non_operational", "avg_corp_nonop_rate_pct", "Corp Non-Op (Flighty)", palette["red"]),
    ]
    x_grid = np.linspace(macro["fed_funds_pct"].min(), macro["fed_funds_pct"].max(), 50)
    for seg, col, label, color in seg_meta:
        row = beta_df[beta_df["segment"] == seg].iloc[0]
        ax.scatter(macro["fed_funds_pct"], macro[col], alpha=0.55, s=28, color=color)
        y_line = row["alpha_intercept"] + row["beta_ols"] * x_grid
        ax.plot(x_grid, y_line, color=color, linewidth=2.3,
                label=f"{label}  (β = {row['beta_ols']:.2f}, R² = {row['r_squared']:.2f})")
    ax.set_title("Empirical Deposit Beta: Pass-Through of Fed Funds Rate (2024–2026)", pad=12)
    ax.set_xlabel("Federal Funds Rate (%)")
    ax.set_ylabel("Segment Avg Deposit Rate Paid (%)")
    ax.grid(True, linestyle="--", alpha=0.6)
    ax.legend(frameon=True, facecolor="white", edgecolor="#CBD5E1", fontsize=9.5)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "01_deposit_beta_ols.png", dpi=150)
    plt.close(fig)

    # Chart 2: LCR (Regulatory vs AFS-only) & NSFR across scenarios
    labels = [r["scenario"].replace(" ", "\n", 1) for r in results]
    x = np.arange(len(results))
    w = 0.26
    fig, ax = plt.subplots(figsize=(10, 5.2))
    b1 = ax.bar(x - w, [r["lcr_pct"] for r in results], width=w, color=palette["blue"], label="Regulatory LCR (incl. HTM)")
    b2 = ax.bar(x, [r["lcr_afs_only_pct"] for r in results], width=w, color=palette["red"], label="AFS-Only LCR (No HTM Taint)")
    b3 = ax.bar(x + w, [r["nsfr_pct"] for r in results], width=w, color=palette["teal"], label="NSFR (1-Yr Stable Funding)")
    ax.axhline(100, color=palette["red"], linestyle="--", linewidth=1.6, label="100% Basel III Minimum")
    for bars in (b1, b2, b3):
        for bar in bars:
            h = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2, h + 3, f"{h:.0f}%",
                    ha="center", va="bottom", fontsize=8.2, fontweight="bold", color=palette["navy"])
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=9.5)
    ax.set_ylabel("Ratio (%)")
    ax.set_ylim(0, max(r["lcr_pct"] for r in results) * 1.2)
    ax.set_title("Basel III Liquidity Ratios Across Stress Scenarios", pad=12)
    ax.grid(axis="y", linestyle="--", alpha=0.6)
    ax.legend(frameon=True, facecolor="white", ncol=2, fontsize=9)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "02_lcr_and_nsfr_scenarios.png", dpi=150)
    plt.close(fig)

    # Chart 3: Liquidation Waterfall (Severe Deposit Run)
    severe = [r for r in results if "Severe Deposit Run" == r["scenario"]][0]
    wf = severe["waterfall_m"]
    wf_items = [
        ("Net 30d\nOutflow", severe["net_outflows_m"], palette["navy"]),
        ("Cash\nReserves", -wf["Cash_Reserves"], palette["teal"]),
        ("AFS\nTreasuries", -wf["AFS_Treasuries_L1"], palette["blue"]),
        ("AFS\nMBS", -wf["AFS_MBS_L2A"], "#3B82F6"),
        ("AFS Corp\n(L2B)", -wf["AFS_Corp_L2B"], palette["amber"]),
        ("HTM Forced\n(Tainted!)", -wf["HTM_Forced_Sale"], palette["red"]),
    ]
    running = 0.0
    bottoms, heights, colors, names = [], [], [], []
    for label, val, color in wf_items:
        names.append(label)
        colors.append(color)
        if val > 0:
            bottoms.append(0)
            heights.append(val)
            running = val
        else:
            bottoms.append(running + val)
            heights.append(-val)
            running += val

    fig, ax = plt.subplots(figsize=(9.8, 5.2))
    bars = ax.bar(names, heights, bottom=bottoms, color=colors, width=0.58, edgecolor="white", linewidth=1)
    for bar, (_, val, _), bot in zip(bars, wf_items, bottoms):
        txt = f"${abs(val):,.0f}M"
        y_pos = bot + bar.get_height() + 180
        ax.text(bar.get_x() + bar.get_width() / 2, y_pos, txt, ha="center", fontsize=8.8, fontweight="bold")
    ax.axhline(0, color=palette["navy"], linewidth=1.2)
    ax.yaxis.set_major_formatter(mtick.StrMethodFormatter("${x:,.0f}M"))
    ax.set_title("Severe Run (+300 bps): 30-Day Cash Liquidation Waterfall", pad=12)
    ax.set_ylabel("USD ($ Millions)")
    ax.grid(axis="y", linestyle="--", alpha=0.6)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "03_liquidation_waterfall_severe.png", dpi=150)
    plt.close(fig)

    # Chart 4: Two-panel NII & Equity Impact
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.8))
    short_lbl = ["Baseline", "+200 bps\nHike", "Severe\nRun", "Action\nPlan"]
    bar_colors = [palette["teal"], palette["amber"], palette["red"], palette["blue"]]

    b_nii = ax1.bar(short_lbl, [r["nii_m"] for r in results], color=bar_colors, width=0.56)
    for bar in b_nii:
        h = bar.get_height()
        ax1.text(bar.get_x() + bar.get_width() / 2, h + 25, f"${h:,.0f}M", ha="center", fontsize=9, fontweight="bold")
    ax1.set_title("12-Month Net Interest Income ($M)")
    ax1.set_ylabel("Annual NII ($ Millions)")
    ax1.set_ylim(0, max(r["nii_m"] for r in results) * 1.2)
    ax1.grid(axis="y", linestyle="--", alpha=0.6)

    b_eq = ax2.bar(short_lbl, [r["pro_forma_equity_m"] for r in results], color=bar_colors, width=0.56)
    ax2.axhline(BOOK_EQUITY_M, color=palette["slate"], linestyle="--", linewidth=1.2, label="Book Equity ($4,500M)")
    ax2.axhline(TOTAL_ASSETS_M * 0.04, color=palette["red"], linestyle=":", linewidth=1.4, label="4% Leverage Floor ($2,000M)")
    for bar in b_eq:
        h = bar.get_height()
        ax2.text(bar.get_x() + bar.get_width() / 2, h + 70, f"${h:,.0f}M", ha="center", fontsize=9, fontweight="bold")
    ax2.set_title("Pro-Forma Equity After Bond Losses ($M)")
    ax2.set_ylabel("Equity ($ Millions)")
    ax2.set_ylim(0, 5200)
    ax2.grid(axis="y", linestyle="--", alpha=0.6)
    ax2.legend(fontsize=8.5, loc="lower left")

    fig.suptitle("Profitability vs. Solvency Impact Across Scenarios", fontweight="bold", fontsize=13)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "04_equity_and_nii_impact.png", dpi=150)
    plt.close(fig)


def main():
    deposits, securities, loans, wholesale, macro = load_data()

    # 1. Empirical Deposit Beta OLS
    beta_df = estimate_deposit_betas(macro)
    print("\n=== 1. EMPIRICAL DEPOSIT BETA (OLS: Deposit Rate ~ Fed Funds) ===")
    print(beta_df.to_string(index=False))

    # 2. Define 4 stress scenarios
    scenarios = [
        ("Baseline", {
            "rate_shock_bps": 0,
            "runoff_override": None,
            "wf_runoff_mult": 1.00,
            "inflow_mult": 1.00,
            "fire_sale_disc": 0.00,
            "extra_dep_rate_bps": 0,
            "beta_uplift": 0.00,
            "apply_mitigation": False,
        }),
        ("Adverse (+200 bps)", {
            "rate_shock_bps": 200,
            "runoff_override": {
                "retail_stable": 0.04,
                "retail_less_stable": 0.14,
                "retail_term_cd": 0.07,
                "corp_operational": 0.30,
                "corp_non_operational": 0.50,
            },
            "wf_runoff_mult": 1.25,
            "inflow_mult": 0.90,
            "fire_sale_disc": 0.02,
            "extra_dep_rate_bps": 10,
            "beta_uplift": 0.05,
            "apply_mitigation": False,
        }),
        ("Severe Deposit Run", {
            "rate_shock_bps": 300,
            "runoff_override": {
                "retail_stable": 0.06,
                "retail_less_stable": 0.22,
                "retail_term_cd": 0.10,
                "corp_operational": 0.42,
                "corp_non_operational": 0.72,
            },
            "wf_runoff_mult": 2.40,  # short-term repo rollover freeze!
            "inflow_mult": 0.65,
            "fire_sale_disc": 0.06,
            "extra_dep_rate_bps": 35,
            "beta_uplift": 0.12,
            "apply_mitigation": False,
        }),
        ("Mitigated Action Plan", {
            "rate_shock_bps": 300,
            "runoff_override": {
                "retail_stable": 0.06,
                "retail_less_stable": 0.22,
                "retail_term_cd": 0.10,
                "corp_operational": 0.42,
                "corp_non_operational": 0.72,
            },
            "wf_runoff_mult": 2.40,
            "inflow_mult": 0.65,
            "fire_sale_disc": 0.04,
            "extra_dep_rate_bps": 35,
            "beta_uplift": 0.12,
            "apply_mitigation": True,
        }),
    ]

    results = [evaluate_scenario(name, cfg, deposits, securities, loans, wholesale) for name, cfg in scenarios]
    res_df = pd.DataFrame([{k: v for k, v in r.items() if k != "waterfall_m"} for r in results])
    res_df.to_csv(OUT_DIR / "stress_test_results.csv", index=False)

    print("\n=== 2. ALM & LIQUIDITY STRESS TEST SUMMARY ===")
    cols = [
        "scenario", "rate_shock_bps", "net_outflows_m", "lcr_pct", "lcr_afs_only_pct",
        "nsfr_pct", "nii_m", "total_mtm_loss_m", "htm_tainted", "survival_runway_days",
        "pro_forma_equity_m", "pro_forma_cet1_pct"
    ]
    print(res_df[cols].to_string(index=False))

    print("\n=== 3. SEVERE RUN LIQUIDATION WATERFALL ($M) ===")
    sev = [r for r in results if r["scenario"] == "Severe Deposit Run"][0]
    for k, v in sev["waterfall_m"].items():
        print(f"  {k:<28}: ${v:>8,.1f}M")

    # Export JSON payload for Step 4 Interactive Dashboard
    dep_seg = deposits.groupby("segment", as_index=False).agg(
        balance_m=("balance_m", "sum"),
        uninsured_m=("uninsured_balance_m", "sum"),
        avg_rate=("current_rate_pct", "mean"),
        avg_beta=("deposit_beta", "mean"),
        basel_runoff=("basel_30d_runoff_factor", "mean"),
        nsfr_asf=("nsfr_asf_factor", "mean"),
    ).round(4).to_dict(orient="records")

    sec_agg = securities.groupby(["hqla_level", "accounting_bucket"], as_index=False).agg(
        book_m=("book_value_m", "sum"),
        market_m=("market_value_m", "sum"),
        unrealized_m=("unrealized_pnl_m", "sum"),
        haircut=("hqla_haircut_pct", "mean"),
        duration=("effective_duration_yrs", "mean"),
        rsf=("nsfr_rsf_factor", "mean"),
    ).round(4).to_dict(orient="records")

    sector_agg = deposits[deposits["client_type"] == "Commercial"].groupby("sector", as_index=False).agg(
        balance_m=("balance_m", "sum"),
        uninsured_m=("uninsured_balance_m", "sum"),
        avg_beta=("deposit_beta", "mean"),
    ).sort_values("uninsured_m", ascending=False).round(2).to_dict(orient="records")

    dashboard_payload = {
        "bank_name": "Meridian Commercial Bank",
        "as_of_date": "2026-12-31",
        "totals": {
            "assets_m": TOTAL_ASSETS_M,
            "cash_m": CASH_RESERVES_M,
            "equity_m": BOOK_EQUITY_M,
            "deposits_m": round(float(deposits["balance_m"].sum()), 1),
            "loans_m": round(float(loans["balance_m"].sum()), 1),
            "loans_floating_m": round(float(loans.loc[loans["rate_type"] == "Floating", "balance_m"].sum()), 1),
            "loans_fixed_m": round(float(loans.loc[loans["rate_type"] == "Fixed", "balance_m"].sum()), 1),
            "wholesale_m": round(float(wholesale["balance_m"].sum()), 1),
            "baseline_inflows_m": round(float(loans["lcr_30d_inflow_m"].sum()), 1),
        },
        "deposit_betas_ols": beta_df.to_dict(orient="records"),
        "deposit_segments": dep_seg,
        "securities_summary": sec_agg,
        "sector_concentration": sector_agg,
        "scenarios": results,
    }
    (OUT_DIR / "model_summary.json").write_text(json.dumps(dashboard_payload, indent=2))

    make_charts(macro, beta_df, results)
    print(f"\nSaved CSVs, JSON payload, and 4 PNG charts to {OUT_DIR} ✅")


if __name__ == "__main__":
    main()

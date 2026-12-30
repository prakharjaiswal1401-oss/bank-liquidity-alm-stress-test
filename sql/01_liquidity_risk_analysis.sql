-- ============================================================================
-- Step 2: SQL Liquidity Risk & Concentration Analysis (SQLite / ANSI-style)
-- Bank: Meridian Commercial Bank ($50.0B Total Assets, Synthetic FY2026 Q4)
--
-- Interview Skills Demonstrated:
--   • Common Table Expressions (CTEs)
--   • Window Functions (SUM() OVER, RANK(), cumulative % share)
--   • Risk Segmentation & Maturity Ladder Bucketing (CASE WHEN)
--   • Weighted Averages & Financial Ratio Math in SQL
-- ============================================================================


-- ----------------------------------------------------------------------------
-- QUERY 1: Deposit Mix, Uninsured Exposure & Weighted Avg Rate / Beta
-- Business Question: Where is our flightiest, most rate-sensitive money?
-- ----------------------------------------------------------------------------
WITH total_dep AS (
    SELECT SUM(balance_m) AS bank_total_m FROM deposits
)
SELECT
    d.segment,
    d.client_type,
    COUNT(*)                                                                  AS num_records,
    ROUND(SUM(d.balance_m), 1)                                                AS balance_m,
    ROUND(100.0 * SUM(d.balance_m) / t.bank_total_m, 1)                       AS share_of_deposits_pct,
    ROUND(100.0 * SUM(d.uninsured_balance_m) / SUM(d.balance_m), 1)           AS uninsured_pct,
    ROUND(SUM(d.balance_m * d.current_rate_pct) / SUM(d.balance_m), 2)        AS wavg_rate_pct,
    ROUND(SUM(d.balance_m * d.deposit_beta) / SUM(d.balance_m), 3)            AS wavg_beta,
    ROUND(SUM(d.balance_m * d.basel_30d_runoff_factor), 1)                    AS basel_30d_outflow_m
FROM deposits d
CROSS JOIN total_dep t
GROUP BY d.segment, d.client_type, t.bank_total_m
ORDER BY basel_30d_outflow_m DESC;


-- ----------------------------------------------------------------------------
-- QUERY 2: Top-15 Commercial Depositor Concentration (Window Functions!)
-- Business Question: If our biggest 15 corporate clients panic and leave,
--                    how much cash walks out the door in a single week?
-- ----------------------------------------------------------------------------
WITH all_dep AS (
    SELECT SUM(balance_m) AS total_bank_deposits_m FROM deposits
),
ranked_corp AS (
    SELECT
        d.account_id,
        d.segment,
        d.sector,
        d.balance_m,
        d.uninsured_balance_m,
        d.deposit_beta,
        a.total_bank_deposits_m,
        SUM(d.balance_m) OVER ()                                 AS total_comm_deposits_m,
        SUM(d.balance_m) OVER (ORDER BY d.balance_m DESC)        AS running_balance_m,
        RANK() OVER (ORDER BY d.balance_m DESC)                  AS bal_rank
    FROM deposits d
    CROSS JOIN all_dep a
    WHERE d.client_type = 'Commercial'
)
SELECT
    bal_rank,
    account_id,
    sector,
    segment,
    ROUND(balance_m, 1)                                          AS balance_m,
    ROUND(100.0 * balance_m / total_bank_deposits_m, 2)          AS pct_of_bank_deposits,
    ROUND(100.0 * running_balance_m / total_bank_deposits_m, 2)  AS cum_pct_of_bank_deposits,
    ROUND(100.0 * running_balance_m / total_comm_deposits_m, 2)  AS cum_pct_of_comm_deposits,
    deposit_beta
FROM ranked_corp
WHERE bal_rank <= 15
ORDER BY bal_rank;


-- ----------------------------------------------------------------------------
-- QUERY 3: Sector Concentration Among Uninsured Corporate Deposits
-- Business Question: Are we overly exposed to one correlated sector (e.g. Tech/VC)?
-- ----------------------------------------------------------------------------
WITH corp_tot AS (
    SELECT SUM(uninsured_balance_m) AS tot_uninsured_m
    FROM deposits
    WHERE client_type = 'Commercial'
)
SELECT
    d.sector,
    COUNT(*)                                                                  AS num_clients,
    ROUND(SUM(d.balance_m), 1)                                                AS total_bal_m,
    ROUND(SUM(d.uninsured_balance_m), 1)                                      AS uninsured_bal_m,
    ROUND(100.0 * SUM(d.uninsured_balance_m) / c.tot_uninsured_m, 1)          AS share_of_corp_uninsured_pct,
    ROUND(SUM(d.balance_m * d.deposit_beta) / SUM(d.balance_m), 3)            AS wavg_beta
FROM deposits d
CROSS JOIN corp_tot c
WHERE d.client_type = 'Commercial'
GROUP BY d.sector, c.tot_uninsured_m
ORDER BY uninsured_bal_m DESC;


-- ----------------------------------------------------------------------------
-- QUERY 4: Securities Portfolio — HQLA Tier, Accounting Bucket & Paper Loss
-- Business Question: How much emergency cash is actually liquid (AFS) vs
--                    trapped behind an accounting penalty (HTM)?
-- ----------------------------------------------------------------------------
SELECT
    hqla_level,
    accounting_bucket,
    COUNT(*)                                                                  AS num_positions,
    ROUND(SUM(book_value_m), 1)                                               AS book_value_m,
    ROUND(SUM(market_value_m), 1)                                             AS market_value_m,
    ROUND(SUM(unrealized_pnl_m), 1)                                           AS unrealized_pnl_m,
    ROUND(100.0 * SUM(unrealized_pnl_m) / SUM(book_value_m), 2)               AS mark_to_market_pct,
    ROUND(SUM(hqla_eligible_value_m), 1)                                      AS hqla_after_haircut_m,
    ROUND(SUM(book_value_m * effective_duration_yrs) / SUM(book_value_m), 2)  AS wavg_duration_yrs
FROM securities
GROUP BY hqla_level, accounting_bucket
ORDER BY
    CASE hqla_level
        WHEN 'Level_1' THEN 1
        WHEN 'Level_2A' THEN 2
        WHEN 'Level_2B' THEN 3
        ELSE 4
    END,
    accounting_bucket;


-- ----------------------------------------------------------------------------
-- QUERY 5: Asset-Liability Maturity Ladder (Mismatch / Gap Analysis)
-- Business Question: When do loans & bonds turn back into cash vs. when does
--                    our wholesale funding come due?
-- ----------------------------------------------------------------------------
WITH loan_buckets AS (
    SELECT '1. 0-1 Month' AS bucket, 3500.0 AS asset_m  -- Cash & Central Bank Reserves
    UNION ALL
    SELECT
        CASE
            WHEN remaining_maturity_months <= 1  THEN '1. 0-1 Month'
            WHEN remaining_maturity_months <= 3  THEN '2. 1-3 Months'
            WHEN remaining_maturity_months <= 12 THEN '3. 3-12 Months'
            WHEN remaining_maturity_months <= 36 THEN '4. 1-3 Years'
            ELSE '5. >3 Years'
        END AS bucket,
        balance_m AS asset_m
    FROM loans
    UNION ALL
    SELECT
        CASE
            WHEN remaining_maturity_yrs * 12 <= 1  THEN '1. 0-1 Month'
            WHEN remaining_maturity_yrs * 12 <= 3  THEN '2. 1-3 Months'
            WHEN remaining_maturity_yrs * 12 <= 12 THEN '3. 3-12 Months'
            WHEN remaining_maturity_yrs * 12 <= 36 THEN '4. 1-3 Years'
            ELSE '5. >3 Years'
        END AS bucket,
        book_value_m AS asset_m
    FROM securities
),
funding_buckets AS (
    SELECT
        CASE
            WHEN remaining_maturity_days <= 30  THEN '1. 0-1 Month'
            WHEN remaining_maturity_days <= 90  THEN '2. 1-3 Months'
            WHEN remaining_maturity_days <= 365 THEN '3. 3-12 Months'
            WHEN remaining_maturity_days <= 1095 THEN '4. 1-3 Years'
            ELSE '5. >3 Years'
        END AS bucket,
        balance_m AS liability_m
    FROM wholesale_funding
    UNION ALL
    SELECT
        CASE
            WHEN maturity_days <= 30  THEN '1. 0-1 Month'
            WHEN maturity_days <= 90  THEN '2. 1-3 Months'
            WHEN maturity_days <= 365 THEN '3. 3-12 Months'
            WHEN maturity_days <= 1095 THEN '4. 1-3 Years'
            ELSE '5. >3 Years'
        END AS bucket,
        balance_m AS liability_m
    FROM deposits
),
agg_a AS (SELECT bucket, SUM(asset_m) AS assets_m FROM loan_buckets GROUP BY bucket),
agg_l AS (SELECT bucket, SUM(liability_m) AS liabilities_m FROM funding_buckets GROUP BY bucket)
SELECT
    COALESCE(a.bucket, l.bucket)                                              AS maturity_bucket,
    ROUND(COALESCE(a.assets_m, 0), 1)                                         AS assets_maturing_m,
    ROUND(COALESCE(l.liabilities_m, 0), 1)                                    AS liabilities_maturing_m,
    ROUND(COALESCE(a.assets_m, 0) - COALESCE(l.liabilities_m, 0), 1)          AS net_gap_m
FROM agg_a a
LEFT JOIN agg_l l ON a.bucket = l.bucket
UNION
SELECT
    l.bucket,
    ROUND(COALESCE(a.assets_m, 0), 1),
    ROUND(l.liabilities_m, 1),
    ROUND(COALESCE(a.assets_m, 0) - l.liabilities_m, 1)
FROM agg_l l
LEFT JOIN agg_a a ON l.bucket = a.bucket
ORDER BY maturity_bucket;


-- ----------------------------------------------------------------------------
-- QUERY 6: Baseline Regulatory LCR Calculation Directly in SQL!
-- Business Question: On a normal day, does Meridian pass the 100% LCR test?
-- Note: Simplified Basel III 30-day LCR (inflows capped at 75% of outflows).
-- ----------------------------------------------------------------------------
WITH hqla AS (
    SELECT
        3500.0 + SUM(hqla_eligible_value_m) AS total_hqla_m
    FROM securities
),
outflows AS (
    SELECT
        (SELECT SUM(balance_m * basel_30d_runoff_factor) FROM deposits)
        + (SELECT SUM(balance_m * basel_30d_runoff_factor) FROM wholesale_funding)
        AS gross_30d_outflows_m
),
inflows AS (
    SELECT
        SUM(lcr_30d_inflow_m) AS raw_30d_inflows_m
    FROM loans
)
SELECT
    ROUND(h.total_hqla_m, 1)                                                  AS hqla_m,
    ROUND(o.gross_30d_outflows_m, 1)                                          AS gross_30d_outflows_m,
    ROUND(MIN(i.raw_30d_inflows_m, 0.75 * o.gross_30d_outflows_m), 1)         AS capped_30d_inflows_m,
    ROUND(o.gross_30d_outflows_m - MIN(i.raw_30d_inflows_m, 0.75 * o.gross_30d_outflows_m), 1) AS net_30d_outflows_m,
    ROUND(100.0 * h.total_hqla_m / (o.gross_30d_outflows_m - MIN(i.raw_30d_inflows_m, 0.75 * o.gross_30d_outflows_m)), 1) AS baseline_lcr_pct
FROM hqla h
CROSS JOIN outflows o
CROSS JOIN inflows i;

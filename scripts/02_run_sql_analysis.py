"""
Execute all queries in sql/01_liquidity_risk_analysis.sql against
data/meridian_bank.db and print clean formatted tables.
"""

from pathlib import Path
import sqlite3
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "meridian_bank.db"
SQL_PATH = ROOT / "sql" / "01_liquidity_risk_analysis.sql"

pd.set_option("display.max_columns", 20)
pd.set_option("display.width", 160)


def main() -> None:
    sql_text = SQL_PATH.read_text()
    # Split on semicolons while keeping only executable statements
    raw_stmts = [s.strip() for s in sql_text.split(";") if s.strip()]
    titles = [
        "QUERY 1: Deposit Mix, Uninsured Share, Beta & Basel 30-Day Outflow",
        "QUERY 2: Top-15 Commercial Depositor Concentration",
        "QUERY 3: Sector Concentration in Uninsured Corporate Deposits",
        "QUERY 4: Securities by HQLA Tier & Accounting Bucket (AFS vs HTM)",
        "QUERY 5: Asset-Liability Maturity Gap Ladder",
        "QUERY 6: Baseline 30-Day Regulatory LCR Check",
    ]

    with sqlite3.connect(DB_PATH) as conn:
        for i, stmt in enumerate(raw_stmts):
            # Skip pure comment blocks
            lines = [ln for ln in stmt.splitlines() if ln.strip() and not ln.strip().startswith("--")]
            if not lines:
                continue
            print("\n" + "=" * 95)
            print(titles[i] if i < len(titles) else f"QUERY {i+1}")
            print("=" * 95)
            df = pd.read_sql_query(stmt, conn)
            print(df.to_string(index=False))


if __name__ == "__main__":
    main()

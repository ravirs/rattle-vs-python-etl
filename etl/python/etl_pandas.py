"""The ETL job in Python with pandas (the way most data teams write it).

Usage: python etl_pandas.py <transactions.csv> <countries.csv> <output.csv>
"""
import sys

import pandas as pd


def main(tx_path: str, countries_path: str, out_path: str) -> None:
    # 1. Extract: read both files into DataFrames (tables in memory).
    tx = pd.read_csv(tx_path, dtype={"Invoice": str, "CustomerID": "Int64"})
    countries = pd.read_csv(countries_path)

    # 2. Clean: keep real sales only.
    #    No customer id, cancelled invoices ("C..."), returns and free items go.
    tx = tx[
        tx["CustomerID"].notna()
        & ~tx["Invoice"].str.startswith("C")
        & (tx["Quantity"] > 0)
        & (tx["Price"] > 0)
    ]

    # 3. Transform: add the columns we report on.
    tx = tx.assign(
        Revenue=tx["Quantity"] * tx["Price"],
        Month=tx["InvoiceDate"].str[:7],
    )

    # 4. Join: look up each country's region. A left join keeps rows whose
    #    country is missing from the lookup, and we label them "Unknown".
    tx = tx.merge(countries, on="Country", how="left")
    tx["Region"] = tx["Region"].fillna("Unknown")

    # 5. Aggregate: one row per (month, region).
    out = (
        tx.groupby(["Month", "Region"])
        .agg(
            Lines=("Revenue", "size"),
            Customers=("CustomerID", "nunique"),
            Revenue=("Revenue", "sum"),
        )
        .reset_index()
        .sort_values(["Month", "Region"])
    )

    # 6. Load: write the result.
    out.to_csv(out_path, index=False, float_format="%.2f")


if __name__ == "__main__":
    main(*sys.argv[1:4])

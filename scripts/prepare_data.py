"""Download UCI Online Retail II and turn it into one plain CSV.

The source is an Excel file with two sheets (2009-2010 and 2010-2011).
Both ETL jobs read CSV, so we convert once here and never time this step.

Usage:  python scripts/prepare_data.py [--scale N]
  --scale N  also write transactions_xN.csv, the data repeated N times,
             so we can see how each language scales with input size.
"""
import argparse
import io
import pathlib
import urllib.request
import zipfile

import pandas as pd

URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
DATA = pathlib.Path(__file__).resolve().parent.parent / "data"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scale", type=int, nargs="*", default=[5, 10])
    args = parser.parse_args()

    DATA.mkdir(exist_ok=True)
    base = DATA / "transactions.csv"
    if not base.exists():
        print("Downloading", URL)
        raw = urllib.request.urlopen(URL).read()
        xlsx = zipfile.ZipFile(io.BytesIO(raw)).read("online_retail_II.xlsx")
        print("Reading both Excel sheets (takes a few minutes)...")
        sheets = pd.read_excel(io.BytesIO(xlsx), sheet_name=None, dtype={"Invoice": str, "StockCode": str})
        df = pd.concat(sheets.values(), ignore_index=True)
        df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"]).dt.strftime("%Y-%m-%d %H:%M:%S")
        df["Customer ID"] = df["Customer ID"].astype("Int64")
        df = df.rename(columns={"Customer ID": "CustomerID"})
        df.to_csv(base, index=False)
        print(f"Wrote {base} ({len(df):,} rows)")

    header, *rows = base.read_text().splitlines(keepends=True)
    for n in args.scale:
        out = DATA / f"transactions_x{n}.csv"
        if out.exists():
            continue
        with out.open("w") as f:
            f.write(header)
            for _ in range(n):
                f.writelines(rows)
        print(f"Wrote {out} ({len(rows) * n:,} rows)")


if __name__ == "__main__":
    main()

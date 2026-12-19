"""The same ETL job in plain Python: only the standard library, one row at a time.

This version reads like the Rattle one, so you can compare them line by line.
Usage: python etl_plain.py <transactions.csv> <countries.csv> <output.csv>
"""
import csv
import sys


def main(tx_path: str, countries_path: str, out_path: str) -> None:
    # Extract the small lookup table into a dict: country -> region.
    with open(countries_path, newline="") as f:
        region_of = {row["Country"]: row["Region"] for row in csv.DictReader(f)}

    # (month, region) -> [line count, set of customers, revenue]
    groups: dict[tuple[str, str], list] = {}

    with open(tx_path, newline="") as f:
        reader = csv.reader(f)
        next(reader)  # skip the header
        for invoice, _code, _desc, qty, date, price, customer, country in reader:
            # Clean
            if not customer or invoice.startswith("C"):
                continue
            quantity, unit_price = int(qty), float(price)
            if quantity <= 0 or unit_price <= 0:
                continue
            # Transform + join
            key = (date[:7], region_of.get(country, "Unknown"))
            # Aggregate
            group = groups.get(key)
            if group is None:
                group = groups[key] = [0, set(), 0.0]
            group[0] += 1
            group[1].add(customer)
            group[2] += quantity * unit_price

    # Load
    with open(out_path, "w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["Month", "Region", "Lines", "Customers", "Revenue"])
        for (month, region), (lines, customers, revenue) in sorted(groups.items()):
            writer.writerow([month, region, lines, len(customers), f"{revenue:.2f}"])


if __name__ == "__main__":
    main(*sys.argv[1:4])

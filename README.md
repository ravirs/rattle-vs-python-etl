# Rattle vs Python for ETL

One everyday data job, written in Python and in [Rattle](https://github.com/anthropics/rattle), Anthropic's
Rust-like language that can prove code correct. We time both on a million real sales and tell the story
on a [GitHub Pages site](docs/index.html).

> **Status: stand-in numbers.** Rattle has no ready-made compiler yet (it must be built from source: 4 to 6
> hours on 12 cores and 32 GB RAM, x86-64 Linux only). Until it ships one, every compiled-code number in this
> repo comes from compiling the same Rattle source (`etl/rattle/src/main.rs`) with Rust's compiler, and is
> labelled **Rust stand-in**. The contracts in `etl/rattle-verified` have not been proof-checked yet.

This README is written for learners: it explains what ETL is, then walks through the job step by step
in both languages.

## What is ETL?

**E**xtract, **T**ransform, **L**oad: read raw data, reshape it into something useful, and write the result
somewhere. Almost every data team runs jobs like this every day.

## The data

[UCI Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii) (CC BY 4.0): 1,067,371 sales
lines from a UK online gift shop, Dec 2009 to Dec 2011. Each line has an invoice number, product, quantity,
date, unit price, customer id and country. `data/countries.csv` (in this repo) maps each country to a region.

## Repository layout

```
scripts/prepare_data.py     downloads the data and writes data/transactions*.csv
etl/python/etl_pandas.py    the job in Python with pandas (column at a time)
etl/python/etl_plain.py     the job in plain Python (row at a time)
etl/rattle/src/main.rs      the job in Rattle's Rust dialect (row at a time)
etl/rattle-verified/        two cleaning functions in plain Rattle, with proved contracts
bench/run.py                runs every version, checks outputs match, saves docs/results/<machine>.json
scripts/build_rattle_vm.sh  builds the Rattle compiler on an x86-64 Linux VM and runs the benchmark
docs/                       the GitHub Pages story (index.html reads docs/results/)
```

## Run it

```sh
pip install pandas openpyxl
python scripts/prepare_data.py                # ~1 min; also writes 5x and 10x copies
python etl/python/etl_pandas.py data/transactions.csv data/countries.csv out.csv
python bench/run.py --label my-laptop         # times every version that is available
```

The Rattle version needs the Rattle compiler, which has no download: it must be built from source on
x86-64 Linux (4 to 6 hours on 12 cores, 32 GB RAM). `scripts/build_rattle_vm.sh` does that on a cloud VM.
Until then you can compile the same file with Rust's compiler as a stand-in:
`rustc -C opt-level=3 -o build/etl_rust_standin etl/rattle/src/main.rs`.

## The job, step by step in both languages

The plain Python and Rattle versions are deliberately written the same way, one row at a time, so you can
read them side by side. The pandas version shows how most teams write it today.

### 1. Extract

Read the files. pandas loads the whole table into memory as columns; the row-by-row versions read lines.

```python
# pandas
tx = pd.read_csv(tx_path, dtype={"Invoice": str, "CustomerID": "Int64"})
```

```rust
// Rattle: no CSV library exists yet, so split_csv() handles commas and "quoted, text" by hand
let text = fs::read_to_string(tx_path).expect("read transactions");
for line in text.lines().skip(1) {
    let f = split_csv(line);
```

### 2. Clean

Keep only real sales: a known customer, not a cancelled invoice (those start with "C"), and a positive
quantity and price.

```python
# plain Python
if not customer or invoice.startswith("C"):
    continue
```

```rust
// Rattle
fn is_sale(invoice: &str, customer: &str, quantity: i64, price: f64) -> bool {
    !customer.is_empty() && !invoice.starts_with('C') && quantity > 0 && price > 0.0
}
```

Notice the types in the Rattle signature: `i64` is a whole number, `f64` a decimal, `&str` borrowed text.
Python works these out at run time; Rattle checks them before the program ever runs.

### 3. Transform

Add revenue (quantity × price) and the month (`"2010-03"`, the first 7 characters of the date).

```python
# pandas works on whole columns at once
tx = tx.assign(Revenue=tx["Quantity"] * tx["Price"], Month=tx["InvoiceDate"].str[:7])
```

```rust
let month = f[4][..7].to_string();
```

### 4. Join

Look up each row's region. pandas does a left join; the row-by-row versions use a dictionary
(`HashMap` in Rattle). Countries not in the table become "Unknown".

```python
region_of.get(country, "Unknown")
```

```rust
let region = match region_of.get(&f[7]) {
    Some(r) => r.clone(),
    None => "Unknown".to_string(),
};
```

`match` makes you handle both cases, found and not found. Rattle will not compile code that forgets one.

### 5. Aggregate

Per (month, region): count lines, count distinct customers (a set), and add up revenue.

```python
tx.groupby(["Month", "Region"]).agg(Lines=("Revenue", "size"),
    Customers=("CustomerID", "nunique"), Revenue=("Revenue", "sum"))
```

```rust
let group = groups.entry((month, region)).or_insert_with(|| Group { lines: 0, customers: HashSet::new(), revenue: 0.0 });
group.lines += 1;
group.customers.insert(f[6].parse().expect("customer id"));
group.revenue += quantity as f64 * price;
```

### 6. Load

Sort by month and region and write a CSV. Every version must produce the same 117 rows; `bench/run.py`
checks this and fails the run otherwise.

## The verified part

The Rust-dialect file is already proved **memory-safe** by Rattle when it compiles. `etl/rattle-verified`
shows what plain Rattle adds: **contracts**, checked by proof at build time for every possible input.

```rust
pub fn line_revenue_pence(quantity: u32, price_pence: u32) -> u64
    ensures { result ≡ quantity * price_pence }
{
    quantity as u64 * price_pence as u64
}
```

`ensures { ... }` is the promise: the result is exactly quantity × price. Because `*` in plain Rattle must
be proved not to overflow, the build also proves that a `u32` times a `u32` always fits in a `u64`.
`proofs/Lib.antt` asks Rattle's automatic tactic to find these proofs; if it can't, the build prints the
open goals. **Not yet checked:** without a Rattle compiler, these contracts haven't been run, so they may
need small fixes once one is available. Proofs are written in AnTT, Rattle's proof language (see its
[guide](https://github.com/anthropics/rattle/blob/main/rattle/docs/GUIDE.md)).

## Metrics

| Metric | How |
| --- | --- |
| Run time | Wall clock, median of 5 runs after 1 warm-up |
| Peak memory | The process's maximum resident memory |
| Scaling | Run time at 1×, 5× and 10× the data |
| Lines of code | Non-blank, non-comment lines |
| Build time | Compile time (Rattle proved build, Rattle unproved build, rustc) |

## Caveats

- Rattle is an unmaintained research preview with known holes; see its threat model.
- Results labelled "Rust stand-in" come from compiling the Rattle source with `rustc`, not from Rattle.
- Numbers depend on the machine; each results file records the CPU, cores and RAM.

## License

Code: Apache-2.0. Data: UCI Online Retail II, CC BY 4.0 (Chen, D. 2012), downloaded at run time, not stored here.

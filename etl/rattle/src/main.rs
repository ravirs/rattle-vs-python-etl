// The ETL job in Rattle, using its Rust dialect.
//
// A `.rs` file puts Rattle in its Rust dialect: overflows and bad indexes
// panic at run time instead of needing proofs, so the code reads like Rust.
// Rattle still proves this program memory-safe when it compiles it.
// Rattle has no package manager, so there is no CSV library: we parse by hand.
//
// Usage: etl <transactions.csv> <countries.csv> <output.csv>

use std::collections::{HashMap, HashSet};
use std::env;
use std::fs;

/// Totals for one (month, region) group.
struct Group {
    lines: u64,
    customers: HashSet<u64>,
    revenue: f64,
}

/// Splits one CSV line into fields. Handles "quoted, fields" and "" escapes.
fn split_csv(line: &str) -> Vec<String> {
    let mut fields = Vec::new();
    let mut field = String::new();
    let mut in_quotes = false;
    let mut chars = line.chars().peekable();
    while let Some(c) = chars.next() {
        if in_quotes {
            if c == '"' {
                if chars.peek() == Some(&'"') {
                    field.push('"');
                    chars.next();
                } else {
                    in_quotes = false;
                }
            } else {
                field.push(c);
            }
        } else if c == '"' {
            in_quotes = true;
        } else if c == ',' {
            fields.push(field);
            field = String::new();
        } else {
            field.push(c);
        }
    }
    fields.push(field);
    fields
}

/// The cleaning rule: keep a row only if it is a real sale.
/// (The verified version in ../rattle-verified proves a contract for this rule.)
fn is_sale(invoice: &str, customer: &str, quantity: i64, price: f64) -> bool {
    !customer.is_empty() && !invoice.starts_with('C') && quantity > 0 && price > 0.0
}

fn main() {
    let args: Vec<String> = env::args().collect();
    let (tx_path, countries_path, out_path) = (&args[1], &args[2], &args[3]);

    // 1. Extract the lookup table: country -> region.
    let countries = fs::read_to_string(countries_path).expect("read countries");
    let mut region_of: HashMap<String, String> = HashMap::new();
    for line in countries.lines().skip(1) {
        let f = split_csv(line);
        region_of.insert(f[0].clone(), f[1].clone());
    }

    // 1. Extract the transactions, one line at a time.
    let text = fs::read_to_string(tx_path).expect("read transactions");
    let mut groups: HashMap<(String, String), Group> = HashMap::new();
    for line in text.lines().skip(1) {
        // Columns: Invoice,StockCode,Description,Quantity,InvoiceDate,Price,CustomerID,Country
        let f = split_csv(line);
        let quantity: i64 = f[3].parse().expect("quantity");
        let price: f64 = f[5].parse().expect("price");

        // 2. Clean
        if !is_sale(&f[0], &f[6], quantity, price) {
            continue;
        }

        // 3. Transform + 4. Join
        let month = f[4][..7].to_string();
        let region = match region_of.get(&f[7]) {
            Some(r) => r.clone(),
            None => "Unknown".to_string(),
        };

        // 5. Aggregate
        let group = groups.entry((month, region)).or_insert_with(|| Group {
            lines: 0,
            customers: HashSet::new(),
            revenue: 0.0,
        });
        group.lines += 1;
        group.customers.insert(f[6].parse().expect("customer id"));
        group.revenue += quantity as f64 * price;
    }

    // 6. Load: sort by (month, region) and write the CSV.
    let mut keys: Vec<&(String, String)> = groups.keys().collect();
    keys.sort();
    let mut out = String::from("Month,Region,Lines,Customers,Revenue\n");
    for key in keys {
        let g = &groups[key];
        out.push_str(&format!(
            "{},{},{},{},{:.2}\n",
            key.0,
            key.1,
            g.lines,
            g.customers.len(),
            g.revenue
        ));
    }
    fs::write(out_path, out).expect("write output");
}

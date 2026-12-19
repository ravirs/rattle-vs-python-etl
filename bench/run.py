"""Run every ETL version on every data size, check outputs, and save results.

Usage:
  python bench/run.py --label my-laptop [--runs 5] [--sizes 1 5 10]

For each version and size it does 1 warm-up run, then --runs timed runs,
and records the median wall time and the peak memory of the process.
Every output must match the pandas output, or the version is marked wrong.
Results go to docs/results/<label>.json, which the web page reads.
"""
import argparse
import csv
import json
import os
import pathlib
import platform
import statistics
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA, OUT, BUILD = ROOT / "data", ROOT / "out", ROOT / "build"
PY = sys.executable

# name -> (label, command prefix, source files for line counts)
VERSIONS = {
    "pandas": ("Python + pandas", [PY, ROOT / "etl/python/etl_pandas.py"], ["etl/python/etl_pandas.py"]),
    "plain": ("Plain Python", [PY, ROOT / "etl/python/etl_plain.py"], ["etl/python/etl_plain.py"]),
    "rust_standin": ("Rust stand-in (same code, rustc)", [BUILD / "etl_rust_standin"], ["etl/rattle/src/main.rs"]),
    "rattle": ("Rattle (Rust dialect, O3)", [BUILD / "etl_rattle"], ["etl/rattle/src/main.rs"]),
}


def data_file(size: int) -> pathlib.Path:
    return DATA / ("transactions.csv" if size == 1 else f"transactions_x{size}.csv")


def run_once(cmd: list) -> tuple[float, float]:
    """Runs a command; returns (seconds, peak memory in MB)."""
    start = time.perf_counter()
    proc = subprocess.Popen([str(c) for c in cmd])
    _, status, usage = os.wait4(proc.pid, 0)
    seconds = time.perf_counter() - start
    if status != 0:
        raise RuntimeError(f"{cmd} failed with status {status}")
    return seconds, usage.ru_maxrss / 1024  # Linux reports KB


def read_rows(path: pathlib.Path) -> list[list[str]]:
    with open(path, newline="") as f:
        return list(csv.reader(f))


def same_output(a: pathlib.Path, b: pathlib.Path) -> bool:
    """Equal, allowing revenue to differ by under 1p from summing order."""
    ra, rb = read_rows(a), read_rows(b)
    if len(ra) != len(rb) or ra[0] != rb[0]:
        return False
    for x, y in zip(ra[1:], rb[1:]):
        if x[:4] != y[:4] or abs(float(x[4]) - float(y[4])) > 0.011:
            return False
    return True


def lines_of_code(paths: list[str]) -> int:
    """Counts lines that are not blank, comments or docstrings."""
    count = 0
    for p in paths:
        in_doc = False
        for line in (ROOT / p).read_text().splitlines():
            s = line.strip()
            if s.startswith(('"""', "'''")):
                if not (len(s) > 3 and s.endswith(s[:3])):
                    in_doc = not in_doc
                continue
            if in_doc or not s or s.startswith(("#", "//")):
                continue
            count += 1
    return count


def machine() -> dict:
    cpu = platform.processor()
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
        mem_gb = round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30)
    except (OSError, ValueError):
        mem_gb = None
    return {"cpu": cpu, "cores": os.cpu_count(), "memory_gb": mem_gb,
            "os": platform.platform(), "python": platform.python_version()}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True, help="name for this machine, e.g. gcp-n2-highmem-8")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--sizes", type=int, nargs="*", default=[1, 5, 10])
    parser.add_argument("--only", nargs="*", help="run just these versions")
    parser.add_argument("--build-times", type=json.loads, default={},
                        help='JSON of build seconds, e.g. {"rattle": 12.3}')
    args = parser.parse_args()

    OUT.mkdir(exist_ok=True)
    countries = DATA / "countries.csv"
    results = []
    for size in args.sizes:
        tx = data_file(size)
        if not tx.exists():
            print(f"skip size x{size}: {tx} missing (run scripts/prepare_data.py)")
            continue
        reference = OUT / f"pandas_x{size}.csv"
        for name, (label, prefix, _) in VERSIONS.items():
            if args.only and name not in args.only:
                continue
            if not pathlib.Path(prefix[-1]).exists():
                print(f"skip {name}: {prefix[-1]} not built")
                continue
            out = OUT / f"{name}_x{size}.csv"
            cmd = prefix + [tx, countries, out]
            run_once(cmd)  # warm-up: fills the file cache, loads libraries
            times, mems = zip(*(run_once(cmd) for _ in range(args.runs)))
            ok = same_output(out, reference) if reference.exists() else None
            row = {"version": name, "label": label, "size": size,
                   "seconds": round(statistics.median(times), 3),
                   "seconds_all": [round(t, 3) for t in times],
                   "peak_mb": round(max(mems)), "output_matches": ok}
            results.append(row)
            print(f"x{size:<3} {label:36} {row['seconds']:8.3f} s {row['peak_mb']:7d} MB  match={ok}")

    report = {
        "label": args.label,
        "date": time.strftime("%Y-%m-%d"),
        "machine": machine(),
        "runs": args.runs,
        "lines_of_code": {n: lines_of_code(v[2]) for n, v in VERSIONS.items()},
        "build_seconds": args.build_times,
        "results": results,
    }
    dest = ROOT / "docs/results" / f"{args.label}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(report, indent=2) + "\n")
    index = sorted(p.stem for p in dest.parent.glob("*.json") if p.stem != "index")
    (dest.parent / "index.json").write_text(json.dumps(index) + "\n")
    print("Wrote", dest)


if __name__ == "__main__":
    main()

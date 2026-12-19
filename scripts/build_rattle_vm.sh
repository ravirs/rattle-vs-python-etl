#!/usr/bin/env bash
# Builds the Rattle compiler on a fresh x86-64 Ubuntu VM and runs the benchmark.
#
# Rattle has no prebuilt compiler. Its bootstrap takes 4-6 hours on 12 cores
# with 32 GB of RAM, longer on 8 cores. Run the steps in order:
#
#   ./scripts/build_rattle_vm.sh setup      # ~10 min: tools, Rust, Rattle source
#   ./scripts/build_rattle_vm.sh bootstrap  # starts the long build in the background
#   ./scripts/build_rattle_vm.sh status     # is it done yet?
#   ./scripts/build_rattle_vm.sh bench      # builds our ETL in Rattle, runs everything
#
# Then copy docs/results/<label>.json back, and DELETE THE VM so it stops costing money.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
RATTLE_HOME=${RATTLE_HOME:-$HOME/rattle}      # the anthropics/rattle checkout
RATTLE=$RATTLE_HOME/rattle                    # its language folder
LABEL=${LABEL:-gcp-$(nproc)cpu}
LOG=$HOME/bootstrap.log

setup() {
  sudo apt-get update
  sudo apt-get install -y build-essential git curl bc python3-pip python3-venv
  # Bazelisk, installed as `bazel`, fetches the Bazel version Rattle pins.
  sudo curl -fsSL -o /usr/local/bin/bazel \
    https://github.com/bazelbuild/bazelisk/releases/latest/download/bazelisk-linux-amd64
  sudo chmod +x /usr/local/bin/bazel
  command -v rustup || curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y
  source "$HOME/.cargo/env"
  [ -d "$RATTLE_HOME" ] || git clone --depth 1 https://github.com/anthropics/rattle.git "$RATTLE_HOME"
  (cd "$RATTLE_HOME/antt" && rustup target add x86_64-unknown-linux-musl)
  python3 -m venv "$HOME/venv" && "$HOME/venv/bin/pip" install -q pandas openpyxl
  grep -q avx2 /proc/cpuinfo || echo "WARNING: this CPU has no AVX2, which Rattle needs"
  echo "Setup done. Next: $0 bootstrap"
}

bootstrap() {
  source "$HOME/.cargo/env"
  cd "$RATTLE"
  # nohup keeps it running if the SSH window closes.
  nohup bash -c "time ./bootstrap.sh" > "$LOG" 2>&1 &
  echo "Bootstrap started (pid $!). It can be silent for an hour. Check with: $0 status"
}

status() {
  if [ -x "$RATTLE/build/rattle" ]; then echo "DONE: $RATTLE/build/rattle exists"; fi
  pgrep -f bootstrap.sh > /dev/null && echo "Still running." || echo "Not running."
  tail -n 5 "$LOG" 2>/dev/null || true
}

bench() {
  source "$HOME/.cargo/env"
  [ -x "$RATTLE/build/rattle" ] || { echo "No compiler yet: run bootstrap first"; exit 1; }
  mkdir -p "$REPO/build" "$REPO/logs"
  declare -A secs

  # Point our Bazel modules at the Rattle checkout.
  for crate in rattle rattle-verified; do
    sed "s|RATTLE_DIR|$RATTLE|" "$REPO/etl/$crate/MODULE.bazel" > "$REPO/etl/$crate/MODULE.bazel.local"
    cp "$REPO/etl/$crate/MODULE.bazel.local" "$REPO/etl/$crate/MODULE.bazel"
  done

  # 1. Rust stand-in, for comparison.
  t=$(date +%s.%N)
  rustc -C opt-level=3 -o "$REPO/build/etl_rust_standin" "$REPO/etl/rattle/src/main.rs"
  secs[rust_standin]=$(echo "$(date +%s.%N) - $t" | bc | sed "s/^\./0./")

  # 2. Rattle, proved build at O3 (Rattle proves the program memory-safe).
  t=$(date +%s.%N)
  (cd "$REPO/etl/rattle" && bazel build //:etl 2>&1 | tee "$REPO/logs/rattle_build.log")
  secs[rattle]=$(echo "$(date +%s.%N) - $t" | bc | sed "s/^\./0./")
  cp -L "$REPO/etl/rattle/bazel-bin/etl" "$REPO/build/etl_rattle"

  # 3. Rattle, unproved build (no Bazel), to show how fast the compiler is.
  (cd "$RATTLE" && bazel build --output_groups=code //library/{core,os,access,heap,global,alloc,std})
  t=$(date +%s.%N)
  (cd "$RATTLE" && build/rattle build --unproved --crate-name etl --output "$REPO/build/etl_rattle_unproved" \
    --library-crates core,os,access,heap,global,alloc,std \
    $(for c in core os access heap global alloc std; do echo $c=bazel-bin/library/$c/$c.rti; done) \
    etl="$REPO/etl/rattle/src/main.rs",core,std 2>&1 | tee "$REPO/logs/rattle_unproved.log")
  secs[rattle_unproved]=$(echo "$(date +%s.%N) - $t" | bc | sed "s/^\./0./")

  # 4. The verified functions: this build passes only if every proof checks.
  t=$(date +%s.%N)
  (cd "$REPO/etl/rattle-verified" && bazel build //:clean 2>&1 | tee "$REPO/logs/verified_build.log") \
    && verified=passed || verified=failed
  secs[verified]=$(echo "$(date +%s.%N) - $t" | bc | sed "s/^\./0./")
  echo "Verified build: $verified (log in logs/verified_build.log)"

  # 5. Data and benchmark.
  cd "$REPO"
  "$HOME/venv/bin/python" scripts/prepare_data.py
  times=$(printf '{"rust_standin": %s, "rattle": %s, "rattle_unproved": %s, "verified": %s, "verified_result": "%s"}' \
    "${secs[rust_standin]}" "${secs[rattle]}" "${secs[rattle_unproved]}" "${secs[verified]}" "$verified")
  "$HOME/venv/bin/python" bench/run.py --label "$LABEL" --build-times "$times"
  echo
  echo "Done. Copy docs/results/$LABEL.json and logs/ back, then DELETE THIS VM."
}

case "${1:-}" in
  setup|bootstrap|status|bench) "$1" ;;
  *) sed -n '2,13p' "$0" ;;
esac

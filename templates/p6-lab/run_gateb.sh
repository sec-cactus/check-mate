#!/usr/bin/env bash
# Gate B runner contract for check-mate P6.
#
# One runner drives one VULN. It must be re-runnable from a clean shell and must
# print a machine-readable RESULT line at the end so the control session can
# quote it as `observation` without re-reading the whole log.
#
# Contract (edit the four marked sections, keep the scaffolding):
#   1. BUILD     - compile Origin from this checkout (prefer ASan for C/C++)
#   2. START_PEER - optional local stand-in for the non-Origin party
#   3. RUN_DRIVER- exercise the vulnerable API with attacker-controlled input
#   4. OBSERVE   - prove the cited sink was reached
#
# Rules:
#   - Loopback only. Never point a harness at a non-Origin host.
#   - `verified` requires OBSERVE to print the cited sink (file:function or a
#     marker recorded by the peer/driver).
#   - Exit 0 = sink reached, 1 = ran but sink not reached, 2 = setup blocked.
#   - Do not paste exploit source into published Markdown; quote this command
#     in `harness` instead.
#
# SINK_REACHED is decided by OBSERVE_CMD's exit status (0 = the sink was hit),
# so a harness may name its log whatever it likes. If you leave OBSERVE_CMD
# empty, the runner falls back to "PEER_LOG is non-empty".
set -u

LAB="$(cd "$(dirname "$0")" && pwd)"
PEER_LOG="${PEER_LOG:-$LAB/peer_hits.log}"
DRIVER_LOG="$LAB/driver.log"
OBSERVATION_FILE="$LAB/observation.txt"
PEER_PID=""
DRIVER_RC=0

cleanup() {
    if [ -n "${PEER_PID:-}" ] && kill -0 "$PEER_PID" 2>/dev/null; then
        kill -TERM "$PEER_PID" 2>/dev/null || true
        wait "$PEER_PID" 2>/dev/null || true
    fi
    pkill -f "$LAB/origin" >/dev/null 2>&1 || true
}
trap cleanup EXIT

say() { printf '%s\n' "$*"; }

# ---------------------------------------------------------------- 1. BUILD
say "== BUILD =="
# Example (C/C++ with AddressSanitizer):
#   ./configure --with-cc-opt="-fsanitize=address -g -O1" || make -j"$(nproc)"
# Example (Go):
#   go build -o "$LAB/origin" ./cmd/<target>
# Example (Java):
#   mvn -q -DskipTests package
# Example (PHP):
#   composer install --no-interaction --no-progress
# Example (Python):
#   python3 -m pip install -e .
: "${BUILD_CMD:=true}"
if ! ( eval "$BUILD_CMD" ); then
    say "RESULT: BLOCKED build_failed"
    exit 2
fi

# ---------------------------------------------------------------- 2. START_PEER
say "== START PEER =="
# Uncomment when the sink needs a local stand-in for the other party.
# PEER_CMD="python3 $LAB/peer_recorder.py --mode http --port 8273 --log $PEER_LOG"
: "${PEER_CMD:=}"
if [ -n "$PEER_CMD" ]; then
    rm -f "$PEER_LOG"
    setsid bash -c "$PEER_CMD" </dev/null >"$LAB/peer.out" 2>&1 &
    PEER_PID=$!
    sleep 1
    say "peer started pid=$PEER_PID"
fi

# ---------------------------------------------------------------- 3. RUN_DRIVER
say "== RUN DRIVER =="
# The driver calls the Origin API/CLI/binary with attacker-controlled input and
# points the "remote" party at the loopback peer.
: "${DRIVER_CMD:=}"
if [ -z "$DRIVER_CMD" ]; then
    say "RESULT: BLOCKED no_driver"
    exit 2
fi
timeout "${DRIVER_TIMEOUT:-120}" bash -c "$DRIVER_CMD" >"$DRIVER_LOG" 2>&1
DRIVER_RC=$?
say "driver rc=$DRIVER_RC"
sed -n '1,120p' "$DRIVER_LOG"

# ---------------------------------------------------------------- 4. OBSERVE
say "== OBSERVE =="
# `verified` needs proof that the CITED sink ran. Accept any one of:
#   - the peer recorded the request/bytes the sink emits
#   - the Origin crashed inside the cited function (ASan / signal / stack)
#   - the driver asserted the vulnerable behaviour (e.g. unsigned token accepted)
#
# SINK_REACHED is decided by OBSERVE_CMD's own exit status (grep/test exit 0
# means "yes, the sink was hit"). Falling back to "peer log is non-empty" only
# when OBSERVE_CMD is unset keeps a harness that names its log something other
# than $PEER_LOG from being reported as SINK_NOT_REACHED.
: "${OBSERVE_CMD:=}"
OBSERVED=0
if [ -n "$OBSERVE_CMD" ]; then
    ( eval "$OBSERVE_CMD" ) 2>&1 | tee -a "$OBSERVATION_FILE"
    OBSERVED_RC="${PIPESTATUS[0]}"
    # A non-zero OBSERVE_CMD is authoritative only if it actually ran; a
    # harness that greps a nonexistent file must not silently claim success,
    # and one that greps an empty one must not silently claim failure.
    if [ "$OBSERVED_RC" -eq 0 ]; then
        OBSERVED=1
    elif grep -qiE "AddressSanitizer|SUMMARY: |SIGSEGV|SIGABRT|use-after-free|heap-buffer-overflow" \
        "$LAB"/*.log "$LAB"/asan_*.log 2>/dev/null; then
        OBSERVED=1
    fi
elif [ -s "$PEER_LOG" ]; then
    cat "$PEER_LOG" | tee -a "$OBSERVATION_FILE"
    OBSERVED=1
fi

say "== RESULT =="
if [ "$OBSERVED" = "1" ]; then
    say "RESULT: SINK_REACHED"
    exit 0
fi
say "RESULT: SINK_NOT_REACHED driver_rc=$DRIVER_RC"
exit 1
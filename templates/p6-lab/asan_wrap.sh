#!/usr/bin/env bash
# AddressSanitizer / Valgrind wrapper for memory-safety Gate B runs.
#
# Keeps the crash report in ONE known place so the control session can quote the
# first frame as `observation` instead of hunting through a build log.
#
# Usage:
#   ./asan_wrap.sh ./configure --with-cc-opt="-fsanitize=address -g -O1"
#   ./asan_wrap.sh --run  ./objs/nginx -p "$PWD" -c conf/nginx.conf
#   ./asan_wrap.sh --valgrind ./target input.bin
#
# Exit codes pass through from the wrapped command. Reports land in
# ./asan_logs/asan_<pid>.log (ASan) or ./valgrind_logs/vg_<pid>.log.
set -u

ASAN_DIR="${ASAN_DIR:-$(pwd)/asan_logs}"
VG_DIR="${VG_DIR:-$(pwd)/valgrind_logs}"
ASAN_OPTIONS="${ASAN_OPTIONS:-abort_on_error=0:detect_leaks=0:log_path=$ASAN_DIR/asan}"

usage() {
    cat <<'EOF'
usage: asan_wrap.sh [--run|--valgrind] <command> [args...]
  (default)   run <command> with ASan logging enabled
  --valgrind  run <command> under valgrind (for toolchains without ASan)
EOF
}

MODE=asan
if [ "${1:-}" = "--valgrind" ]; then
    MODE=valgrind
    shift
elif [ "${1:-}" = "--run" ]; then
    shift
elif [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
    usage
    exit 0
fi

if [ "$#" -eq 0 ]; then
    usage
    exit 2
fi

mkdir -p "$ASAN_DIR" "$VG_DIR"

# Make crash output land in a predictable file rather than the caller's stderr.
export ASAN_OPTIONS
export UBSAN_OPTIONS="${UBSAN_OPTIONS:-print_stacktrace=1:log_path=$ASAN_DIR/ubsan}"
export LSAN_OPTIONS="${LSAN_OPTIONS:-report_objects=0}"

if [ "$MODE" = "valgrind" ]; then
    LOG="$VG_DIR/vg_$$.log"
    echo "[asan_wrap] valgrind -> $LOG" >&2
    valgrind \
        --tool=memcheck \
        --error-exitcode=86 \
        --track-origins=yes \
        --num-callers=25 \
        --log-file="$LOG" \
        "$@"
    rc=$?
    if grep -qE "ERROR SUMMARY: [1-9]" "$LOG" 2>/dev/null; then
        echo "[asan_wrap] VALGRIND_REPORT: $(grep -m1 -E 'ERROR SUMMARY' "$LOG")" >&2
    fi
    exit "$rc"
fi

echo "[asan_wrap] ASAN_OPTIONS=$ASAN_OPTIONS" >&2
"$@"
rc=$?

shopt -s nullglob
reports=("$ASAN_DIR"/asan.* "$ASAN_DIR"/ubsan.*)
shopt -u nullglob
if [ "${#reports[@]}" -gt 0 ]; then
    first="${reports[0]}"
    echo "[asan_wrap] SANITIZER_REPORT: $first" >&2
    sed -n '1,40p' "$first" >&2
    exit "${ASAN_EXIT_CODE:-86}"
fi

echo "[asan_wrap] no sanitizer report (command rc=$rc)" >&2
exit "$rc"
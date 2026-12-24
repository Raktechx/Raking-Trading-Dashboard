#!/usr/bin/env bash
# Validate the manual selector without executing scripts or exposing its text.
set -euo pipefail
study=${1:-}
case "$study" in
    1|2|2024|research|stocks|swing) exit 0 ;;
esac
# Existing named research files use simple ASCII identifiers only. Reject
# traversal, whitespace, shell syntax, flags, and names without matching files.
if [[ "$study" =~ ^[a-zA-Z0-9_]{1,64}$ ]] &&
   [[ -f "run_${study}_research.py" && ! -L "run_${study}_research.py" ]]; then
    exit 0
fi
echo "::error::Invalid backtest selector. Choose 1, 2, 2024, research, stocks, swing, or an existing named research script." >&2
exit 2

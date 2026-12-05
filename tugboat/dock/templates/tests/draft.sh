#!/usr/bin/env bash
# Draft check for the Builder: the agent's diff must apply and keep every old test passing.
set -uo pipefail
LOG=/logs/verifier; mkdir -p "$LOG"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PATCH=/tmp/tugboat/agent.patch
cd @@workdir@@
if [ -s "$PATCH" ] && ! git apply --binary "$PATCH" > "$LOG/apply.log" 2>&1; then
  echo 0 > "$LOG/reward.txt"; exit 0
fi
rm -rf tests && cp -r "$HERE/regression" tests
find . -name conftest.py -not -path "./tests/*" -delete
unset NO_COLOR FORCE_COLOR
export COLUMNS=80 TERM=dumb LANG=C.UTF-8 PYTHONHASHSEED=0
export PYTHONPATH="$HERE/harness" TUGBOAT_RESULTS="$LOG/results.json"
python -m pytest tests -c "$HERE/harness/pytest.ini" --rootdir=@@workdir@@ \
  -p tugboat_plugin -p no:cacheprovider -q > "$LOG/pytest.log" 2>&1
python - "$LOG/results.json" > "$LOG/reward.txt" <<'EOF' || echo 0 > "$LOG/reward.txt"
import json, sys
r = json.load(open(sys.argv[1]))
print("1.0" if r and all(v != "failed" for v in r.values()) else "0.0")
EOF

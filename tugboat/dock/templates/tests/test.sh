#!/usr/bin/env bash
# Reward: any pass_to_pass failure -> 0.0, else the share of fail_to_pass tests passing
set -uo pipefail
shopt -s nullglob
LOG=/logs/verifier; mkdir -p "$LOG"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PATCH=/tmp/tugboat/agent.patch                           # the agent's changes
cd @@workdir@@
if [ -s "$PATCH" ] && ! git apply --binary "$PATCH" > "$LOG/apply.log" 2>&1; then
  echo 0 > "$LOG/reward.txt"; exit 0                     # a diff that fails earns 0
fi
rm -rf tests && cp -r "$HERE/regression" tests          # the repository's own tests, untouched
cp "$HERE"/feature/*.py "$HERE"/guard/*.py tests/
find . -name conftest.py -not -path "./tests/*" -delete
unset NO_COLOR FORCE_COLOR                               # the run decides colour, not the shell
export COLUMNS=80 TERM=dumb LANG=C.UTF-8 PYTHONHASHSEED=0
export PYTHONPATH="$HERE/harness" TUGBOAT_RESULTS="$LOG/results.json"
python -m pytest tests -c "$HERE/harness/pytest.ini" --rootdir=@@workdir@@ \
  -p tugboat_plugin -p no:cacheprovider -q > "$LOG/pytest.log" 2>&1
python "$HERE/harness/score.py" "$LOG/results.json" \
  "$HERE/fail_to_pass.json" "$HERE/pass_to_pass.json" > "$LOG/reward.txt" \
  || echo 0 > "$LOG/reward.txt"

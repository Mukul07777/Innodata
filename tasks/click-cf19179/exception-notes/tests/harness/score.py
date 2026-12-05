"""The participant guide's reward rule.

Any pass_to_pass test that does not pass gives 0.0. Otherwise the reward is the share of
fail_to_pass tests that pass.
"""

import json
import sys

results = json.load(open(sys.argv[1]))
f2p = json.load(open(sys.argv[2]))
p2p = json.load(open(sys.argv[3]))

if any(results.get(t) != "passed" for t in p2p):
    reward = 0.0  # a regression broke: nothing counts
else:
    reward = sum(results.get(t) == "passed" for t in f2p) / len(f2p)
print(f"{reward:.4f}")

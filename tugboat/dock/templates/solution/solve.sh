#!/usr/bin/env bash
# Oracle: apply the reference patch to @@repo_name@@ at the base commit.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
echo "solution folder: $here, working folder: $(pwd)"
cd @@workdir@@
git apply --verbose "$here/solution.patch"

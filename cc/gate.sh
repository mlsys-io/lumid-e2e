#!/usr/bin/env bash
# cc/gate.sh <n|all|onb-N|onb> (--fakes | --live) [--keep] [--out DIR]
#   --fakes  stub MCP + the Stage 0 fakes (set CC_FAKES_ROOT to a LumidOS checkout with tests/fakes). Runs anywhere.
#   --live   lum.id + xp.io as the e2e account. Needs ~/.lumid/e2e-cc.pat (0600), CC_E2E_OWNER, CC_E2E_APP
#            (and CC_E2E_RUN_REF / E2E_CC_EMAIL / E2E_CC_PASSWORD for the UI steps). Secrets only via env/stdin.
#   onb-1..onb-5 (or onb): the onboarding tutorial from Claude Code (cc/lib/onb.py). --fakes needs nothing but the
#            claude CLI (stub MCP + a local git remote seeded from fixtures/onboarding-app). --live also needs
#            CC_ONB_OWNER (the owner of an onboarding repo the e2e account can push to) and starts real runs.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 -I "$here/lib/gate.py" "$@"

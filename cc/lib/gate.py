"""CLI: gate.py <n|all> (--fakes|--live) [--keep] [--out DIR]"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cc.lib import claude_driver  # noqa: E402
from cc.lib.ctx import Ctx  # noqa: E402
from cc.lib.gates import GATES, TITLES  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="gate.sh")
    ap.add_argument("gate", help="1..7 or all")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--fakes", action="store_true")
    g.add_argument("--live", action="store_true")
    ap.add_argument("--keep", action="store_true", help="keep the temp dir")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "reports"))
    a = ap.parse_args(argv)
    mode = "live" if a.live else "fakes"
    nums = list(GATES) if a.gate == "all" else [int(a.gate)]
    if any(n not in GATES for n in nums):
        ap.error("gate must be 1..7 or all")
    print(f"claude: {claude_driver.claude_version()}   mode: {mode}")
    rc = 0
    for n in nums:
        print(f"== gate {n}: {TITLES[n]} ({mode})")
        c = Ctx(str(n), mode, Path(a.out))
        c.report.title = f"{TITLES[n]}; claude {claude_driver.claude_version()}"
        try:
            c.setup()
            GATES[n](c)
        except SystemExit:
            raise
        except Exception as e:  # setup failure is a failed gate, not a crash
            c.report.add("setup/driver", False, 0, f"{type(e).__name__}: {e}"[:300])
        finally:
            c.teardown(a.keep)
        p = c.report.write(Path(a.out))
        print(f"== gate {n}: {'PASS' if c.report.passed else 'FAIL'}  report: {p}")
        rc |= 0 if c.report.passed else 1
    return rc


if __name__ == "__main__":
    sys.exit(main())

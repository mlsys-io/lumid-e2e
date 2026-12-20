"""CLI: gate.py <n|all|onb-N|onb> (--fakes|--live) [--keep] [--out DIR]"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cc.lib import claude_driver  # noqa: E402
from cc.lib.ctx import Ctx  # noqa: E402
from cc.lib.gates import GATES, TITLES  # noqa: E402
from cc.lib.onb import ONB_GATES, ONB_TITLES, OnbCtx  # noqa: E402


def _pick(gate: str) -> list:
    """(key, gate fn, title, ctx class) for each gate the argument names; [] when it names none."""
    if gate == "all":
        return [(n, GATES[n], TITLES[n], Ctx) for n in GATES]
    if gate == "onb":
        return [(n, ONB_GATES[n], ONB_TITLES[n], OnbCtx) for n in ONB_GATES if not n.endswith("-tick")]
    if gate in ONB_GATES:
        return [(gate, ONB_GATES[gate], ONB_TITLES[gate], OnbCtx)]
    if gate.isdigit() and int(gate) in GATES:
        return [(int(gate), GATES[int(gate)], TITLES[int(gate)], Ctx)]
    return []


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="gate.sh")
    ap.add_argument("gate", help="1..7, all, onb-1..onb-5, or onb (the five onboarding gates)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--fakes", action="store_true")
    g.add_argument("--live", action="store_true")
    ap.add_argument("--keep", action="store_true", help="keep the temp dir")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "reports"))
    a = ap.parse_args(argv)
    mode = "live" if a.live else "fakes"
    picked = _pick(a.gate)
    if not picked:
        ap.error("gate must be 1..7, all, onb-1..onb-5 or onb")
    print(f"claude: {claude_driver.claude_version()}   mode: {mode}")
    rc = 0
    for n, fn, title, ctx_cls in picked:
        print(f"== gate {n}: {title} ({mode})")
        c = ctx_cls(str(n), mode, Path(a.out))
        c.report.title = f"{title}; claude {claude_driver.claude_version()}"
        try:
            c.setup()
            fn(c)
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

"""The harness itself, end to end, for the gates that need no model (3,4,7 against the Stage 0 fakes)."""
import os

import pytest

from cc.lib import gate as G

pytestmark = pytest.mark.skipif(not os.path.isdir(os.environ.get("CC_FAKES_ROOT", "/proj/LumidOS-wt-cc-contracts") + "/tests/fakes"),
                                reason="Stage 0 fakes not available (set CC_FAKES_ROOT)")


@pytest.mark.parametrize("n", ["3", "4"])
def test_modelless_gates_pass(n, tmp_path):
    assert G.main([n, "--fakes", "--out", str(tmp_path)]) == 0
    assert len(list(tmp_path.glob(f"gate{n}-*.md"))) == 1


def test_gate7_passes(tmp_path):
    assert G.main(["7", "--fakes", "--out", str(tmp_path)]) == 0

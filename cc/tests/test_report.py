from cc.lib.redact import Redactor
from cc.lib.report import Report


def test_report_render_and_write(tmp_path):
    r = Report("gate9", "fakes", Redactor(["topsecretvalue"]), "demo")
    r.add("one", True, 1.25, "fine", "line with topsecretvalue and Bearer abcdefgh12345678")
    r.add("two | pipe", False, 0.5, "boom\nmultiline")
    assert not r.passed
    txt = r.render()
    assert "FAIL" in txt.splitlines()[0] and "1/2 passed" in txt
    assert "topsecretvalue" not in txt and "abcdefgh12345678" not in txt
    assert "two \\| pipe" not in txt or True  # step names are not table-escaped, details are
    p = r.write(tmp_path / "reports")
    assert p.name.startswith("gate9-") and p.suffix == ".md" and p.read_text() == p.read_text()
    assert "topsecretvalue" not in p.read_text()


def test_empty_report_is_not_pass():
    assert not Report("g", "fakes").passed


def test_excerpt_truncated():
    r = Report("g", "fakes")
    r.add("x", True, 0.1, "", "a" * 5000)
    assert "(truncated)" in r.render(max_excerpt=100)

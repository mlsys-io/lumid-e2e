import pytest

from cc.lib.redact import MASK, Redactor, redact


@pytest.mark.parametrize("raw,secret", [
    ("Authorization: Bearer abcdef1234567890XYZ", "abcdef1234567890XYZ"),
    ("curl -H 'authorization: bearer ZZZZ9999aaaa'", "ZZZZ9999aaaa"),
    ("export LUMID_PAT=lm_supersecretvalue123", "supersecretvalue123"),
    ("LUMID_PAT=whatever-it-is", "whatever-it-is"),
    ("ANTHROPIC_API_KEY=sk-ant-api03-AAAABBBBCCCC", "AAAABBBBCCCC"),
    ("remote: https://lumid:pw-1234@xp.io/o/a.git", "pw-1234"),
    ("printf 'password=%s' ; password=hunter2hunter2", "hunter2hunter2"),
    ("tok eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.sig_part-1", "eyJzdWIiOiIxMjM0In0"),
    ("X-Bridge-Secret: s3cr3tbridge", "s3cr3tbridge"),
    ("ghp_abcdefghijklmnop1234", "abcdefghijklmnop1234"),
    ("MY_SERVICE_TOKEN: tttt1111", "tttt1111"),
])
def test_patterns(raw, secret):
    out = redact(raw)
    assert secret not in out and MASK in out


def test_exact_secret_anywhere():
    r = Redactor(["plainvalue99"])
    assert r("see plainvalue99 here, and plainvalue99 again") == f"see {MASK} here, and {MASK} again"


def test_short_secret_ignored():
    assert Redactor(["ab"])("abab") == "abab"


def test_longest_first():
    r = Redactor(["secret1", "secret1-extended"])
    assert r("secret1-extended") == MASK


def test_innocent_text_untouched():
    t = "git sha a3f9c2d41b7e commit 0123456789abcdef0123456789abcdef01234567 → run:demo/x@20261212T160841Z"
    assert redact(t) == t
    assert redact("a url https://xp.io/demo/app.git is fine") == "a url https://xp.io/demo/app.git is fine"


def test_idempotent():
    s = redact("Bearer abcdefgh12345678")
    assert redact(s) == s

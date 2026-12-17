#!/home/luyao/lumid/.venv/bin/python3
"""Real-process integration harness for the Claude Code git chain.

  git push -> xpcloud post-receive -> POST identity /api/v1/internal/xpio/events
           -> identity head row + Redis xpio:events:<owner_sub> + SSE app_git
  plus GET /me/refs/resolve, GET /me/apps/:app/git, run records with git fields.

Everything is a throwaway: MySQL (cc-int-a-mysql :33412) and Redis
(cc-int-a-redis :36380; :36379 is taken by lqt-dev-redis-1), identity (go
build) :19901, xpcloud (uvicorn) :18992 with events on, and a second xpcloud
:18994 on the SAME storage with events off (to exercise the head-poll fallback).
Secrets (bridge secret, DB password, user password, PATs) are generated here,
live only in env/process memory and are never printed.

Usage:  xpio_chain_int.py [--keep]      (--keep leaves containers/processes up)
Env:    CCI_IDENTITY_DIR, CCI_XPCLOUD_DIR, CCI_PY, CCI_WORK (default /tmp/cc-int-a)
Exit:   0 when every assertion passed.
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

IDENT_DIR = os.getenv("CCI_IDENTITY_DIR", "/proj/lumid_identity-wt-cc-s5")
XPC_DIR = os.getenv("CCI_XPCLOUD_DIR", "/proj/xpcloud-wt-cc-s4")
PY = os.getenv("CCI_PY", "/home/luyao/lumid/.venv/bin/python3")
DEPS = os.getenv("CCI_DEPS", "/tmp/s4deps")
WORK = Path(os.getenv("CCI_WORK", "/tmp/cc-int-a"))

MYSQL_NAME, MYSQL_PORT = "cc-int-a-mysql", 33412
REDIS_NAME, REDIS_PORT = "cc-int-a-redis", 36380
ID_PORT, XPC_PORT, XPC_B_PORT = 19901, 18992, 18994
ID = f"http://127.0.0.1:{ID_PORT}"
XPC = f"http://127.0.0.1:{XPC_PORT}"
XPC_B = f"http://127.0.0.1:{XPC_B_PORT}"
POLL_SEC = 4

SECRETS = {
    "bridge": secrets.token_hex(24),
    "mysql": secrets.token_hex(12),
    "user_pw": "Aa1-" + secrets.token_hex(10),
}
RESULTS: list[tuple[str, bool, float, str]] = []
PROCS: list[subprocess.Popen] = []


# ── tiny helpers ─────────────────────────────────────────────────────────────

def sh(*a, env=None, cwd=None, check=True, inp=None, timeout=120):
    r = subprocess.run(a, env=env, cwd=cwd, capture_output=True, text=True, input=inp, timeout=timeout)
    if check and r.returncode != 0:
        raise RuntimeError(f"{a[0]} {a[1] if len(a) > 1 else ''} failed rc={r.returncode}: {r.stderr[-400:]}")
    return r


def http(method, url, *, token=None, body=None, headers=None, timeout=15):
    h = dict(headers or {})
    if token:
        h["Authorization"] = "Bearer " + token
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            code = r.status
    except urllib.error.HTTPError as e:
        raw, code = e.read(), e.code
    try:
        return code, json.loads(raw or b"null")
    except ValueError:
        return code, raw.decode("utf-8", "replace")


def data_of(js):
    return js.get("data", js) if isinstance(js, dict) else js


def mysql(sql: str) -> str:
    env = {**os.environ, "MYSQL_PWD": SECRETS["mysql"]}
    r = sh("docker", "exec", "-e", "MYSQL_PWD", MYSQL_NAME, "mysql", "-uroot", "-N", "-B",
           "lumid_identity", "-e", sql, env=env)
    return r.stdout.strip()


def port_free(p: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", p)) != 0


def wait_for(fn, timeout, every=0.2):
    end = time.time() + timeout
    while time.time() < end:
        try:
            v = fn()
            if v:
                return v
        except Exception:
            pass
        time.sleep(every)
    return None


def check(name, cond, t0, detail=""):
    dt = time.time() - t0
    RESULTS.append((name, bool(cond), dt, detail if not cond else detail))
    print(f"[{'PASS' if cond else 'FAIL'}] {dt:6.2f}s  {name}" + (f"   ({detail})" if detail else ""), flush=True)
    return bool(cond)


# ── SSE client ───────────────────────────────────────────────────────────────

class Sse:
    """curl -N on /me/runs/stream, parsed in a thread."""

    def __init__(self, token):
        self.events: list[tuple[float, dict]] = []
        self.p = subprocess.Popen(
            ["curl", "-sN", "-H", "Authorization: Bearer " + token, f"{ID}/api/v1/me/runs/stream"],
            stdout=subprocess.PIPE, text=True, bufsize=1)
        self.connected = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        for line in self.p.stdout:
            if line.startswith(": connected"):
                self.connected.set()
            if line.startswith("data: "):
                try:
                    self.events.append((time.time(), json.loads(line[6:])))
                except ValueError:
                    pass

    def wait_app_git(self, pred, timeout):
        end = time.time() + timeout
        seen = 0
        while time.time() < end:
            for ts, ev in self.events[seen:]:
                if ev.get("type") == "app_git" and pred(ev["app_git"]):
                    return ts, ev["app_git"]
            seen = len(self.events)
            time.sleep(0.05)
        return None

    def close(self):
        self.p.terminate()


class RedisSub:
    def __init__(self, channel):
        self.lines: list[str] = []
        self.p = subprocess.Popen(["docker", "exec", REDIS_NAME, "redis-cli", "-n", "3", "subscribe", channel],
                                  stdout=subprocess.PIPE, text=True, bufsize=1)
        threading.Thread(target=lambda: [self.lines.append(x.strip()) for x in self.p.stdout], daemon=True).start()

    def messages(self):
        return [json.loads(l) for l in self.lines if l.startswith("{")]

    def close(self):
        self.p.terminate()


# ── git ──────────────────────────────────────────────────────────────────────

class Git:
    def __init__(self, url, tmp):
        self.url, self.dir = url, Path(tmp) / "clone"
        self.env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x.invalid",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x.invalid", "HOME": str(tmp)}

    def run(self, *a, check_rc=True):
        return sh("git", *a, cwd=self.dir if self.dir.exists() else None, env=self.env, check=check_rc)

    def clone(self, url=None):
        return sh("git", "clone", "-q", url or self.url, str(self.dir), env=self.env, check=False)

    def write(self, rel, text):
        p = self.dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def commit(self, msg):
        self.run("add", "-A")
        self.run("commit", "-q", "-m", msg)
        return self.run("rev-parse", "HEAD").stdout.strip()


def spec(version):
    return (f"name: ccapp\ntitle: CC app\nsummary: integration\nversion: {version}\nkind: agent\n")


WF = "id: screen\ntitle: Screen\nsteps: []\n"


# ── service lifecycle ────────────────────────────────────────────────────────

def start_proc(name, argv, env, cwd):
    log = open(WORK / f"{name}.log", "w")
    p = subprocess.Popen(argv, env=env, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    PROCS.append(p)
    return p


IDENTITY_ENV: dict = {}
IDENTITY_PROC: list = []


def start_identity(name="identity"):
    p = start_proc(name, [str(WORK / "identity-bin"), "-c", str(WORK / "identity.yaml")], IDENTITY_ENV, IDENT_DIR)
    IDENTITY_PROC[:] = [p]
    if not wait_for(lambda: http("GET", f"{ID}/.well-known/jwks.json")[0] == 200, 90, 1):
        raise SystemExit("identity did not come up; see " + str(WORK / f"{name}.log"))


def bring_up():
    WORK.mkdir(parents=True, exist_ok=True)
    for port in (MYSQL_PORT, REDIS_PORT, ID_PORT, XPC_PORT, XPC_B_PORT):
        if not port_free(port):
            raise SystemExit(f"port {port} busy; refusing to touch whatever owns it")
    sh("docker", "run", "-d", "--name", MYSQL_NAME, "-p", f"127.0.0.1:{MYSQL_PORT}:3306",
       "-e", "MYSQL_ROOT_PASSWORD", "-e", "MYSQL_DATABASE=lumid_identity", "mysql:8.0",
       env={**os.environ, "MYSQL_ROOT_PASSWORD": SECRETS["mysql"]})
    sh("docker", "run", "-d", "--name", REDIS_NAME, "-p", f"127.0.0.1:{REDIS_PORT}:6379", "redis:7-alpine")
    env = {**os.environ, "MYSQL_PWD": SECRETS["mysql"]}
    if not wait_for(lambda: sh("docker", "exec", "-e", "MYSQL_PWD", MYSQL_NAME, "mysql", "-uroot", "-h127.0.0.1",
                               "-e", "select 1", env=env, check=False).returncode == 0, 120, 2):
        raise SystemExit("mysql did not come up")
    time.sleep(3)  # the entrypoint restarts mysqld once after init
    wait_for(lambda: sh("docker", "exec", "-e", "MYSQL_PWD", MYSQL_NAME, "mysql", "-uroot", "-h127.0.0.1",
                        "-e", "select 1", env=env, check=False).returncode == 0, 60, 1)

    sh("go", "build", "-o", str(WORK / "identity-bin"), "./cmd/identity", cwd=IDENT_DIR)
    (WORK / "identity.yaml").write_text(f"""app: {{port: {ID_PORT}, mode: debug, issuer: "{ID}"}}
mysql: {{host: 127.0.0.1, port: {MYSQL_PORT}, user: root, password: "${{CCI_MYSQL_PW}}", database: lumid_identity}}
redis: {{addr: "127.0.0.1:{REDIS_PORT}", password: "", db: 3}}
signing: {{key_dir: "{WORK}/keys"}}
jwt: {{access_ttl_sec: 86400, session_ttl_sec: 86400, refresh_ttl_sec: 86400}}
legacy: {{enabled: false}}
email: {{smtp_host: "", smtp_port: 465, from_address: "x@example.invalid", from_name: "t"}}
""")
    shutil.rmtree(WORK / "keys", ignore_errors=True)
    shutil.rmtree(WORK / "storage", ignore_errors=True)
    shutil.rmtree(WORK / "ophome", ignore_errors=True)
    (WORK / "storage").mkdir()
    ienv = {**os.environ, "CCI_MYSQL_PW": SECRETS["mysql"], "LUMID_IDENTITY_BRIDGE_SECRET": SECRETS["bridge"],
            "XPCLOUD_URL": XPC, "LUMID_OPERATOR_HOME": str(WORK / "ophome"), "XPIO_HEAD_POLL_SEC": str(POLL_SEC), "GIN_MODE": "release"}
    IDENTITY_ENV.update(ienv)
    start_identity()

    base = {**os.environ, "LUMID_HOST": ID, "XPCLOUD_STORAGE": str(WORK / "storage"),
            "XPCLOUD_ALLOWED_AUDIENCES": "lumid-ecosystem,xpcloud",
            "LUMID_IDENTITY_BRIDGE_SECRET": SECRETS["bridge"],
            "PYTHONPATH": f"{DEPS}:{XPC_DIR}"}
    a = {**base, "LUMID_IDENTITY_EVENTS_URL": f"{ID}/api/v1/internal/xpio/events"}
    b = {k: v for k, v in base.items()}  # events OFF: pushes through B emit nothing
    for name, port, e in (("xpcloud-a", XPC_PORT, a), ("xpcloud-b", XPC_B_PORT, b)):
        start_proc(name, [PY, "-m", "uvicorn", "xpcloud.api:app", "--host", "127.0.0.1", "--port", str(port)], e, XPC_DIR)
    for port in (XPC_PORT, XPC_B_PORT):
        if not wait_for(lambda p=port: http("GET", f"http://127.0.0.1:{p}/api/v1/repos")[0] == 200, 30, 0.5):
            raise SystemExit(f"xpcloud :{port} did not come up")


def tear_down():
    for p in PROCS:
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except Exception:
            pass
    sh("docker", "rm", "-f", MYSQL_NAME, REDIS_NAME, check=False)


# ── the assertions ───────────────────────────────────────────────────────────

def register(email, name):
    sh("docker", "exec", REDIS_NAME, "redis-cli", "-n", "3", "set", f"identity:otp:{email}", "424242", "EX", "600")
    c, js = http("POST", f"{ID}/api/v1/register", body={"email": email, "password": SECRETS["user_pw"], "name": name,
                                                         "verification_code": "424242"})
    assert c == 200, (c, js)
    c, js = http("POST", f"{ID}/api/v1/login", body={"email": email, "password": SECRETS["user_pw"]})
    d = data_of(js)
    return d["user_info"]["id"], d["token"]


def mint(session, **body):
    c, js = http("POST", f"{ID}/api/v1/identity/personal-access-tokens", token=session, body=body)
    assert c == 200, (c, js)
    return data_of(js)


def main():
    keep = "--keep" in sys.argv
    tmp = tempfile.mkdtemp(prefix="cci-git-")
    try:
        t0 = time.time()
        bring_up()
        check("stack up (mysql, redis, identity, xpcloud A events-on, xpcloud B events-off)", True, t0)

        # ---- user + tokens through identity's real mint path ----
        t0 = time.time()
        sub, session = register("cc-owner@example.invalid", "ccowner")
        cc = mint(session, name="cc preset", preset="claude_code")
        legacy = mint(session, name="legacy", scopes=["lumid:read"], ttl_days=1)
        mcp_only = mint(session, name="mcp only", scopes=["mcp"], ttl_days=1)
        restricted = mint(session, name="no xp:git", scopes=["lumid:read"], ttl_days=1)
        # No mintable scope is an xp:* other than xp:git, so make the "xp:* present but not xp:git" case by
        # editing the stored row (test setup only).
        mysql(f"update tokens set scopes='mcp xp:read' where id='{restricted['id']}'")
        ok = (cc["scopes"] == ["mcp", "xp:git"] and cc["source"] == "claude_code" and cc.get("expires_at"))
        check("mint: claude_code preset -> scopes [mcp xp:git], source=claude_code, expiry set", ok, t0, str(cc["scopes"]))
        PAT = cc["token"]
        _ = (legacy, mcp_only)

        # ---- repo on xpcloud, owned by the user (REST create, authed by the PAT) ----
        t0 = time.time()
        c, js = http("POST", f"{XPC}/api/v1/repos", token=PAT,
                     body={"kind": "agent", "name": "ccapp", "visibility": "private",
                           "initial_files": {".xpcloud.yaml": spec("0.0.1"), "workflows/screen.yaml": WF}})
        if c not in (200, 201):  # tolerate other initial_files shapes
            c, js = http("POST", f"{XPC}/api/v1/repos", token=PAT,
                         body={"kind": "agent", "name": "ccapp", "visibility": "private"})
        check("xpcloud: create private repo ccapp with the PAT", c in (200, 201), t0, f"{c} {str(js)[:160]}")

        gurl = lambda tok, host=XPC: f"http://lumid:{tok}@{host[7:]}/git/{sub}/ccapp"
        g = Git(gurl(PAT), tmp)
        t0 = time.time()
        r = g.clone()
        check("git clone (private) with Basic password = claude_code PAT", r.returncode == 0, t0, r.stderr[-200:])
        if r.returncode != 0:
            return finish()
        g.run("config", "user.name", "t")
        g.run("config", "user.email", "t@x.invalid")
        g.run("checkout", "-q", "-B", "main")
        g.write(".xpcloud.yaml", spec("0.0.1"))
        g.write("workflows/screen.yaml", WF)
        g.write("experiments/ex1.yaml", "id: ex1\nversions: []\n")

        # baseline listeners before the first push
        sse = Sse(session)  # a browser-style session token
        sse_pat = Sse(PAT)  # and the Claude Code PAT itself
        rsub = RedisSub(f"xpio:events:{sub}")
        wait_for(lambda: sse.connected.is_set() and sse_pat.connected.is_set(), 10)
        time.sleep(1.0)

        # ---- push to main ----
        sha1 = g.commit("v1")
        t0 = time.time()
        r = g.run("push", "-q", "origin", "main", check_rc=False)
        push_s = time.time() - t0
        check("git push main over http accepted", r.returncode == 0, t0, r.stderr[-300:])
        hit = sse.wait_app_git(lambda a: a["sha"] == sha1 and a["ref"] == "refs/heads/main", 3.0)
        check("SSE app_git (session token) for main push within 3 s of push start",
              hit, t0, f"latency {hit[0] - t0:.2f}s" if hit else "no event")
        hit2 = sse_pat.wait_app_git(lambda a: a["sha"] == sha1, 3.0)
        check("SSE app_git also reaches a stream opened with the PAT", hit2, t0)
        if hit:
            a = hit[1]
            check("app_git payload shape (app, ref, sha, tag=null, published=false, pushed_at, client=git, sync)",
                  a["app"] == "ccapp" and a["tag"] is None and a["published"] is False and a["client"] == "git"
                  and a["sync"] in ("pending", "synced", "conflict") and a["pushed_at"], t0, json.dumps(a))
        t1 = time.time()
        row = wait_for(lambda: mysql(f"select head_sha,client from xpio_app_heads where repo='{sub}/ccapp' "
                                     f"and ref='refs/heads/main'"), 3)
        check("identity head row (xpio_app_heads main) == pushed sha", row and row.split()[0] == sha1, t1, row or "none")
        t1 = time.time()
        msgs = rsub.messages()
        check("Redis xpio:events:<owner_sub> carried the push", any(m.get("sha") == sha1 for m in msgs), t1,
              f"{len(msgs)} msgs")
        ev_rows = mysql("select count(*) from xpio_events")
        check("event deduped store has the event", int(ev_rows or 0) >= 1, t1, ev_rows)

        # ---- /me/apps/:app/git ----
        t1 = time.time()
        c, js = http("GET", f"{ID}/api/v1/me/apps/ccapp/git", token=PAT)
        d = data_of(js)
        check("GET /me/apps/ccapp/git returns head sha + app_git shape", c == 200 and d.get("sha") == sha1
              and d.get("ref") == "refs/heads/main", t1, f"{c} {str(js)[:200]}")

        # ---- refs/resolve ----
        mysql(f"update users set username='ccowner' where id='{sub}'")
        t1 = time.time()
        resolve = lambda ref, tok=PAT: http("GET", f"{ID}/api/v1/me/refs/resolve?ref={urllib.request.quote(ref)}", token=tok)
        c, js = resolve("workflow:ccapp/screen")
        d = js if isinstance(js, dict) else {}
        d = d.get("data", d)
        want = {"ref", "app", "owner", "is_owner", "clone_url", "checkout", "path", "studio_url", "session_id"}
        check("resolve workflow: contract keys, owner main branch, workflows/screen.yaml",
              c == 200 and want <= set(d) and d["checkout"] == {"kind": "branch", "value": "main"}
              and d["path"] == "workflows/screen.yaml" and d["is_owner"] is True
              and d["clone_url"] == "https://xp.io/ccowner/ccapp.git" and d["owner"] == "ccowner",
              t1, f"{c} {json.dumps(d)[:300]}")
        c, js = resolve("experiment:ccapp/ex1")
        d = js.get("data", js) if isinstance(js, dict) else {}
        check("resolve experiment: branch main, experiments/ex1.yaml",
              c == 200 and d.get("checkout") == {"kind": "branch", "value": "main"} and d.get("path") == "experiments/ex1.yaml",
              t1, f"{c} {json.dumps(d)[:200]}")

        # run record with git fields, through the real run-reporting store
        runts = int(time.time()) - 120
        iso = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(runts))
        h = {"X-Bridge-Secret": SECRETS["bridge"]}
        # the scheduler volume, as identity's direct-disk path reads it (the scheduler's own writer is another stream)
        cyc = WORK / "ophome" / ".tenants" / sub / ".xp" / "apps" / "ccapp" / "data" / "cycles" / "screen" / iso
        cyc.mkdir(parents=True, exist_ok=True)
        (cyc / "summary.json").write_text(json.dumps({"git": {"sha": sha1, "ref": "main", "dirty": False},
                                                       "version": "v-a", "inputs": {"q": 1}, "client": "claude-code-mcp"}))
        (cyc / "step_log.json").write_text("[]")
        c, js = http("POST", f"{ID}/api/v1/internal/app-runs", headers=h, body={
            "user_sub": sub, "app": "ccapp", "loop": "screen", "run_ts": runts, "ok": True, "duration_s": 3.5,
            "source": "self_report",
            "metrics": {"git": {"sha": sha1, "ref": "main", "dirty": False}, "arm": "v-a", "inputs": {"q": 1},
                        "client": "claude-code-mcp"}})
        check("internal/app-runs accepts a run record carrying git/inputs/client", c == 200, t1, f"{c} {str(js)[:120]}")
        since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(runts - 600))
        c, js = http("GET", f"{ID}/api/v1/me/runs?since={since}&limit=50", token=PAT)
        d = data_of(js)
        rows = d.get("runs") or d.get("items") or (d if isinstance(d, list) else [])
        mine = [r for r in rows if r.get("app") == "ccapp"]
        r0 = mine[0] if mine else {}
        check("GET /me/runs row carries git{sha,ref,dirty}, version, inputs, client",
              r0.get("git", {}).get("sha") == sha1 and r0.get("client") == "claude-code-mcp"
              and r0.get("inputs") == {"q": 1} and r0.get("version") == "v-a", t1, json.dumps(r0)[:300] or str(js)[:300])
        run_id = r0.get("run_id")
        c, js = http("GET", f"{ID}/api/v1/me/runs/{run_id}", token=PAT)
        d = data_of(js)
        check("GET /me/runs/:id carries git + client + version + inputs (summary.json on the tenant volume)",
              c == 200 and (d.get("git") or {}).get("sha") == sha1 and d.get("client") == "claude-code-mcp"
              and d.get("version") == "v-a" and d.get("inputs") == {"q": 1}, t1, f"{c} {str(js)[:300]}")
        c, js = http("GET", f"{ID}/api/v1/me/runs?since={since}&git_ref=main", token=PAT)
        d = data_of(js)
        rows = d.get("runs") or d.get("items") or []
        c2, js2 = http("GET", f"{ID}/api/v1/me/runs?since={since}&git_ref=cc/none", token=PAT)
        d2 = data_of(js2)
        rows2 = d2.get("runs") or d2.get("items") or []
        check("GET /me/runs?git_ref= filters (main matches, cc/none empty)",
              any(r.get("app") == "ccapp" for r in rows) and not any(r.get("app") == "ccapp" for r in rows2), t1)
        c, js = resolve(f"run:ccapp/screen@{iso}")
        d = js.get("data", js) if isinstance(js, dict) else {}
        check("resolve run@ts: checkout sha == run's git.sha", c == 200 and d.get("checkout") == {"kind": "sha", "value": sha1},
              t1, f"{c} {json.dumps(d)[:240]}")
        c, js = resolve("run:ccapp/screen@latest")
        d = js.get("data", js) if isinstance(js, dict) else {}
        check("resolve run@latest -> same sha", c == 200 and d.get("checkout", {}).get("value") == sha1, t1, f"{c} {str(js)[:160]}")
        # chat
        mysql("insert into me_chats (id,user_sub,title,app,claude_session_id,msg_count,messages,created_at,updated_at) "
              f"values ('thr1','{sub}','t','ccapp','sess-123',0,'[]',now(),now())")
        c, js = resolve("chat:thr1")
        d = js.get("data", js) if isinstance(js, dict) else {}
        check("resolve chat: branch cc/<thread>, session_id", c == 200 and d.get("checkout") == {"kind": "branch", "value": "cc/thr1"}
              and d.get("session_id") == "sess-123", t1, f"{c} {json.dumps(d)[:240]}")
        c, js = resolve("workflow:ccapp/nope")
        c3, _ = resolve("bogus ref!!")
        check("resolve: unknown app 404 / malformed ref 400",
              resolve("workflow:ghost/screen")[0] == 404 and c3 == 400, t1)

        # ---- tag push ----
        g.write(".xpcloud.yaml", spec("0.1.0"))
        sha2 = g.commit("release 0.1.0")
        g.run("tag", "v0.1.0")
        t0 = time.time()
        r = g.run("push", "-q", "origin", "main", "v0.1.0", check_rc=False)
        check("git push main + tag v0.1.0 accepted", r.returncode == 0, t0, r.stderr[-300:])
        hit = sse.wait_app_git(lambda a: a["tag"] == "v0.1.0", 3.0)
        check("SSE app_git for tag push: tag=v0.1.0, published=true, within 3 s",
              hit and hit[1]["published"] is True and hit[1]["sha"] == sha2, t0,
              f"{time.time() - t0:.2f}s " + (json.dumps(hit[1]) if hit else "none"))
        row = mysql(f"select head_sha,tag from xpio_app_heads where repo='{sub}/ccapp' and ref='refs/tags/v0.1.0'")
        check("identity head row for refs/tags/v0.1.0", row.split() == [sha2, "v0.1.0"], t0, row)
        check("Redis published the tag event", any(m.get("tag") == "v0.1.0" for m in rsub.messages()), t0)
        c, js = http("GET", f"{ID}/api/v1/me/apps/ccapp/git", token=PAT)
        check("GET /me/apps/ccapp/git (owner) still shows main head", data_of(js).get("sha") == sha2, t0, str(js)[:160])
        c, js = resolve("workflow:ccapp/screen")
        d = js.get("data", js) if isinstance(js, dict) else {}
        check("resolve (owner) reports published tag v0.1.0 / head_sha",
              d.get("published_tag") == "v0.1.0" and d.get("head_sha") == sha2, t0, json.dumps(d)[:300])

        # ---- refused pushes ----
        n_heads = mysql(f"select count(*) from xpio_app_heads where repo='{sub}/ccapp'")
        n_ev = mysql("select count(*) from xpio_events")
        # bad tag: not greater than last, and mismatching spec version
        g.write("a.txt", "x")
        sha3 = g.commit("more")
        g.run("tag", "v0.0.9")
        t0 = time.time()
        r = g.run("push", "-q", "origin", "v0.0.9", check_rc=False)
        check("bad tag (v0.0.9 <= v0.1.0 / spec mismatch) refused with readable remote: error",
              r.returncode != 0 and "remote:" in r.stderr and "v0.0.9" in r.stderr, t0, r.stderr.strip()[-300:])
        g.run("tag", "-f", "v0.1.0", sha3, check_rc=False)
        r = g.run("push", "-q", "origin", "+refs/tags/v0.1.0", check_rc=False)
        check("moving an existing v* tag refused", r.returncode != 0 and "remote:" in r.stderr, t0, r.stderr.strip()[-240:])
        g.run("reset", "-q", "--hard", "HEAD~0")
        # symlink
        g.run("branch", "-q", "-f", "cc/sym")
        g.run("checkout", "-q", "cc/sym")
        os.symlink("/etc/passwd", g.dir / "evil")
        g.commit("symlink")
        r = g.run("push", "-q", "origin", "cc/sym", check_rc=False)
        check("symlink push refused with readable remote: error",
              r.returncode != 0 and "remote:" in r.stderr and "symlink" in r.stderr.lower(), t0, r.stderr.strip()[-300:])
        g.run("checkout", "-q", "main")
        time.sleep(1.5)
        check("refused pushes emitted no events and changed no heads",
              mysql(f"select count(*) from xpio_app_heads where repo='{sub}/ccapp'") == n_heads
              and mysql("select count(*) from xpio_events") == n_ev, t0)

        # ---- scopes ----
        t0 = time.time()
        gr = Git(gurl(restricted["token"]), tmp + "-r")
        Path(tmp + "-r").mkdir(exist_ok=True)
        r = gr.clone()
        check("token with xp:* but without xp:git is refused on the private repo", r.returncode != 0
              and ("xp:git" in r.stderr or "403" in r.stderr), t0, r.stderr.strip()[-200:])
        for label, tok in (("legacy unscoped-xp PAT (lumid:read)", legacy["token"]), ("mcp-only PAT", mcp_only["token"])):
            Path(tmp + "-l").mkdir(exist_ok=True)
            gl = Git(gurl(tok), tmp + "-l")
            shutil.rmtree(gl.dir, ignore_errors=True)
            r = gl.clone()
            ok_clone = r.returncode == 0
            ok_push = False
            if ok_clone:
                gl.run("config", "user.name", "t")
                gl.run("config", "user.email", "t@x.invalid")
                gl.run("checkout", "-q", "-B", "cc/legacy-" + label[:3].strip())
                gl.write("l.txt", "l")
                gl.commit("legacy")
                r2 = gl.run("push", "-q", "origin", "HEAD", check_rc=False)
                ok_push = r2.returncode == 0
            check(f"{label}: clone private + push still work (legacy rule)", ok_clone and ok_push, t0, r.stderr.strip()[-160:])
        r = sh("git", "ls-remote", f"http://127.0.0.1:{XPC_PORT}/git/{sub}/ccapp", env=g.env, check=False)
        check("anonymous read of a private repo refused", r.returncode != 0, t0, r.stderr.strip()[-120:])

        # ---- head-poll fallback: events blocked (xpcloud B has no events URL) ----
        t0 = time.time()
        mysql(f"insert into me_app_intents (id,action,user_sub,payload,status,created_at) values "
              f"(uuid(),'new_app','{sub}','{{\"app\":\"ccapp\",\"as\":\"ccapp\"}}','done',now())")
        sse2 = Sse(session)
        wait_for(sse2.connected.is_set, 5)
        time.sleep(POLL_SEC + 3)  # let one poll baseline pass
        gb = Git(f"http://lumid:{PAT}@127.0.0.1:{XPC_B_PORT}/git/{sub}/ccapp", tmp + "-b")
        Path(tmp + "-b").mkdir(exist_ok=True)
        gb.clone()
        gb.run("config", "user.name", "t")
        gb.run("config", "user.email", "t@x.invalid")
        gb.run("checkout", "-q", "main")
        gb.write("poll.txt", "p")
        sha4 = gb.commit("pushed with events off")
        tp = time.time()
        r = gb.run("push", "-q", "origin", "main", check_rc=False)
        check("push via events-off xpcloud accepted", r.returncode == 0, tp, r.stderr[-200:])
        hit = sse2.wait_app_git(lambda a: a["sha"] == sha4, POLL_SEC * 2 + 5)
        ids = mysql(f"select event_id from xpio_events where new_sha='{sha4}'").split()
        check("no xpcloud event reached identity for that push (only the poll-synthesized one is recorded)",
              ids and all(i.startswith("poll-") for i in ids), tp, str(ids))
        check(f"head-poll fallback (XPIO_HEAD_POLL_SEC={POLL_SEC}) synthesizes app_git after the missed event",
              hit, tp, f"after {hit[0] - tp:.1f}s" if hit else "never")
        stored = mysql(f"select head_sha from xpio_app_heads where repo='{sub}/ccapp' and ref='refs/heads/main'")
        check("fallback stored the new head", stored == sha4, tp, stored)
        for s in (sse, sse_pat, sse2, rsub):
            s.close()

        # ---- delivery is queued on disk and retried while identity is down ----
        t0 = time.time()
        os.killpg(IDENTITY_PROC[0].pid, signal.SIGTERM)
        IDENTITY_PROC[0].wait(10)
        g.run("checkout", "-q", "main")
        g.run("fetch", "-q", "origin")
        g.run("reset", "-q", "--hard", "origin/main")
        g.write("q.txt", "q")
        sha5 = g.commit("pushed while identity is down")
        r = g.run("push", "-q", "origin", "main", check_rc=False)
        check("push accepted while identity is down (events never block a push)", r.returncode == 0, t0, r.stderr[-200:])
        qdir = WORK / "storage" / "events-queue"
        time.sleep(1.5)
        check("event waits in the on-disk queue", any(qdir.glob("*.json")), t0, str(list(qdir.glob("*"))[:2]))
        start_identity("identity2")
        row = wait_for(lambda: mysql(f"select head_sha from xpio_app_heads where repo='{sub}/ccapp' "
                                     f"and ref='refs/heads/main'") == sha5, 60, 1)
        check("queued event delivered after identity returns (head row == pushed sha)", row, t0,
              f"{time.time() - t0:.0f}s total incl. identity restart")
        check("queue drained", wait_for(lambda: not list(qdir.glob("*.json")), 20, 1), t0)
    except (Exception, SystemExit) as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        RESULTS.append(("harness error: " + repr(e)[:200], False, 0.0, ""))
    finally:
        finish(keep)


def finish(keep=False):
    npass = sum(1 for r in RESULTS if r[1])
    print(f"\n{npass}/{len(RESULTS)} passed")
    for n, ok, dt, d in RESULTS:
        if not ok:
            print("FAILED:", n, d)
    if not keep:
        tear_down()
    sys.exit(0 if npass == len(RESULTS) else 1)


if __name__ == "__main__":
    main()

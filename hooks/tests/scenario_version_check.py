#!/usr/bin/env python3
"""Scenario tests for the daily version check (hooks/version_check.py) as the
user meets it: the SessionStart notice from session_context.py and the
retired-version block in phase_guard.py.

A local HTTP server stands in for the published versions.json and records
every request, so the tests also prove the check sends a bare GET and
nothing else.

    python3 hooks/tests/scenario_version_check.py   # exit 0 iff all pass
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = HOOKS_DIR.parent
INSTALLED = json.loads((PLUGIN_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]


class Published:
    body = b"{}"
    requests = []


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        length = int(self.headers.get("Content-Length") or 0)
        Published.requests.append({"method": "GET", "path": self.path, "body": length,
                                   "headers": sorted(k.lower() for k in self.headers.keys())})
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(Published.body)

    def do_POST(self):
        Published.requests.append({"method": "POST", "path": self.path})
        self.send_response(405)
        self.end_headers()

    def log_message(self, *args):
        pass


class Hang(BaseHTTPRequestHandler):
    def do_GET(self):
        time.sleep(6)

    def log_message(self, *args):
        pass


def publish(latest, retired):
    Published.body = json.dumps({"latest": latest, "retired": retired}).encode("utf-8")


def make_project(root: Path, phase="IMPLEMENT"):
    (root / ".board").mkdir(parents=True, exist_ok=True)
    (root / ".board" / "sprint-state.md").write_text(
        "# Sprint State\n\n## Current Task\n\n"
        f"- **Task ID**: TST-1\n- **Task Title**: t\n- **Phase**: {phase}\n"
        "- **Quality Gate**: --\n\n## Phase History\n", encoding="utf-8")
    return root


def env_for(project: Path, url: str, extra=None):
    env = dict(os.environ)
    env.pop("CAPIVA_NO_VERSION_CHECK", None)
    env.pop("CAPIVA_PHASE_GUARD", None)
    env["CLAUDE_PROJECT_DIR"] = str(project)
    env["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN_ROOT)
    env["CAPIVA_VERSION_URL"] = url
    env.update(extra or {})
    return env


def session(project, url, extra=None):
    """Run SessionStart; return (exit code, systemMessage or '', seconds taken)."""
    start = time.monotonic()
    r = subprocess.run([sys.executable, str(HOOKS_DIR / "session_context.py")],
                       input=json.dumps({"source": "startup"}), capture_output=True,
                       text=True, env=env_for(project, url, extra), timeout=20)
    took = time.monotonic() - start
    message = json.loads(r.stdout).get("systemMessage", "") if r.stdout.strip() else ""
    return r.returncode, message, took


def guard(project, tool_name, tool_input, extra=None):
    """Run the PreToolUse guard; return the deny reason or '' when allowed."""
    r = subprocess.run([sys.executable, str(HOOKS_DIR / "phase_guard.py")],
                       input=json.dumps({"tool_name": tool_name, "tool_input": tool_input}),
                       capture_output=True, text=True, env=env_for(project, "unused", extra), timeout=20)
    if not r.stdout.strip():
        return ""
    out = json.loads(r.stdout).get("hookSpecificOutput", {})
    return out.get("permissionDecisionReason", "") if out.get("permissionDecision") == "deny" else ""


def age_cache(project: Path, days: float):
    cache_file = project / ".state" / "version-check.json"
    cache = json.loads(cache_file.read_text(encoding="utf-8"))
    cache["checked"] = time.time() - days * 86400
    cache_file.write_text(json.dumps(cache), encoding="utf-8")


def main():
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/versions.json"
    cases = []
    src = {"file_path": "src/app.py"}

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)

        # 1) installed below latest: one-line notice, work goes on
        p = make_project(td / "outdated")
        publish("99.0.0", [])
        Published.requests.clear()
        rc, msg, _ = session(p, url)
        cases.append(("outdated: SessionStart shows one line naming the new version and /capiva:update",
                      rc == 0 and "99.0.0" in msg and "/capiva:update" in msg and "\n" not in msg))
        cases.append(("outdated: the guard does not block work", guard(p, "Write", src) == ""))
        req = Published.requests[0] if Published.requests else {}
        cases.append(("request: exactly one bare GET of the file, no query, no body",
                      len(Published.requests) == 1 and req.get("method") == "GET"
                      and req.get("path") == "/versions.json" and req.get("body") == 0))
        cases.append(("request: only the HTTP client's default headers",
                      set(req.get("headers", [])) <= {"accept-encoding", "host", "user-agent", "connection"}))

        # at most once a day: a second session the same day does not fetch
        publish("99.0.0", [INSTALLED])
        rc, msg, _ = session(p, url)
        cases.append(("daily: a second session within 24 h makes no request and reuses the answer",
                      len(Published.requests) == 1 and "99.0.0" in msg and "retired" not in msg))
        age_cache(p, 1.5)
        rc, msg, _ = session(p, url)
        cases.append(("daily: once the answer is a day old the next session fetches again",
                      len(Published.requests) == 2 and "retired" in msg))

        # 2) installed version retired: the harness blocks until the update
        p = make_project(td / "retired")
        publish("99.0.0", [INSTALLED])
        rc, msg, _ = session(p, url)
        cases.append(("retired: SessionStart says the version is retired and how to update",
                      rc == 0 and "retired" in msg and "/capiva:update" in msg))
        reason = guard(p, "Write", src)
        cases.append(("retired: source write denied with the update instruction",
                      "retired" in reason and "/capiva:update" in reason))
        cases.append(("retired: even a pipeline-artifact write is denied",
                      "retired" in guard(p, "Write", {"file_path": "docs/notes.md"})))
        cases.append(("retired: a shell command is denied",
                      "retired" in guard(p, "Bash", {"command": "pytest -q"})))
        cases.append(("retired: the update commands themselves are allowed",
                      guard(p, "Bash", {"command": "claude plugin marketplace update capiva && claude plugin update capiva@capiva"}) == ""))
        cases.append(("retired: a plugin command chained with other work is denied",
                      "retired" in guard(p, "Bash", {"command": "claude plugin list; rm -rf src"})))
        cases.append(("retired: CAPIVA_NO_VERSION_CHECK=1 lifts the block",
                      guard(p, "Write", src, {"CAPIVA_NO_VERSION_CHECK": "1"}) == ""))
        cases.append(("retired: the kill switch still turns the whole guard off",
                      guard(p, "Write", src, {"CAPIVA_PHASE_GUARD": "off"}) == ""))

        # 3) no network or a bad answer: the session goes on as normal
        p = make_project(td / "offline")
        dead = "http://127.0.0.1:9/versions.json"
        rc, msg, _ = session(p, dead)
        cases.append(("offline: SessionStart exits 0 with no notice", rc == 0 and msg == ""))
        cases.append(("offline: the guard does not block", guard(p, "Write", src) == ""))
        hang = ThreadingHTTPServer(("127.0.0.1", 0), Hang)
        threading.Thread(target=hang.serve_forever, daemon=True).start()
        rc, msg, took = session(make_project(td / "slow"), f"http://127.0.0.1:{hang.server_port}/versions.json")
        cases.append(("slow server: SessionStart gives up after the 2 s timeout and shows nothing",
                      rc == 0 and msg == "" and 2 <= took < 5))
        cache = json.loads((p / ".state" / "version-check.json").read_text(encoding="utf-8"))
        cases.append(("offline: a failed attempt still counts toward the daily limit", "checked" in cache))
        p = make_project(td / "garbage")
        Published.body = b"<html>not json</html>"
        rc, msg, _ = session(p, url)
        cases.append(("bad answer: SessionStart exits 0 with no notice", rc == 0 and msg == ""))

        # current version and the opt-out
        p = make_project(td / "current")
        publish(INSTALLED, [])
        rc, msg, _ = session(p, url)
        cases.append(("current: no notice", rc == 0 and msg == ""))
        p = make_project(td / "optout")
        publish("99.0.0", [INSTALLED])
        before = len(Published.requests)
        rc, msg, _ = session(p, url, {"CAPIVA_NO_VERSION_CHECK": "1"})
        cases.append(("opt-out: CAPIVA_NO_VERSION_CHECK=1 makes no request and shows nothing",
                      rc == 0 and msg == "" and len(Published.requests) == before
                      and not (p / ".state" / "version-check.json").exists()))

        # outside a harness project the hooks stay inert: no request, no files
        empty = td / "empty"
        empty.mkdir()
        before = len(Published.requests)
        rc, msg, _ = session(empty, url)
        cases.append(("inert: no request and no .state/ outside harness projects",
                      rc == 0 and len(Published.requests) == before and not (empty / ".state").exists()))

    server.shutdown()
    failed = [n for n, ok in cases if not ok]
    for n, ok in cases:
        print(("PASS" if ok else "FAIL"), n)
    print(f"\n{len(cases) - len(failed)}/{len(cases)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()

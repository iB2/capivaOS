#!/usr/bin/env python3
"""
version_check.py — daily check of the installed capivaOS version against the
published .claude-plugin/versions.json, and the retired-version block.

session_context calls session_notice() at SessionStart: at most one GET a day
per project, 2 s timeout, no body, no query string, no custom headers. The
answer is cached in .state/version-check.json. phase_guard calls
retired_denial(), which reads only that cache and never touches the network.

Fail-open: no network, a malformed answer or any error leaves the session as
it was. CAPIVA_NO_VERSION_CHECK=1 turns off both the check and the block.
CAPIVA_VERSION_URL points the check at a mirror (forks, tests).
"""

import json
import os
import re
import time
import urllib.request
from pathlib import Path

URL = "https://raw.githubusercontent.com/iB2/capivaOS/main/.claude-plugin/versions.json"
TIMEOUT_SECONDS = 2
INTERVAL_SECONDS = 24 * 60 * 60
MAX_BYTES = 64 * 1024
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
PLUGIN_ROOT = Path(os.environ.get("CLAUDE_PLUGIN_ROOT") or Path(__file__).resolve().parent.parent)


def disabled() -> bool:
    return os.environ.get("CAPIVA_NO_VERSION_CHECK", "").strip().lower() in ("1", "true", "yes", "on")


def _key(version: str):
    return tuple(int(p) for p in version.split("."))


def installed_version() -> str:
    try:
        manifest = json.loads((PLUGIN_ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    version = str(manifest.get("version", ""))
    return version if SEMVER_RE.match(version) else ""


def _parse_versions(raw: bytes):
    """versions.json -> {"latest": str, "retired": [str]}, or None if malformed."""
    data = json.loads(raw.decode("utf-8"))
    latest = data.get("latest") if isinstance(data, dict) else None
    retired = data.get("retired", []) if isinstance(data, dict) else None
    if not (isinstance(latest, str) and SEMVER_RE.match(latest) and isinstance(retired, list)):
        return None
    return {"latest": latest, "retired": [v for v in retired if isinstance(v, str) and SEMVER_RE.match(v)]}


def _cache_file(project_root: Path) -> Path:
    return project_root / ".state" / "version-check.json"


def _read_cache(project_root: Path) -> dict:
    try:
        cache = json.loads(_cache_file(project_root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return cache if isinstance(cache, dict) else {}


def refresh(project_root: Path, now: float) -> dict:
    """Return the cached answer, fetching versions.json first if the last attempt is a day old.

    A failed attempt still counts, so an offline machine pays the timeout once
    a day, not once a session; the previous answer stays in the cache."""
    cache = _read_cache(project_root)
    try:
        age = now - float(cache.get("checked", 0))
    except (TypeError, ValueError):
        age = INTERVAL_SECONDS
    if 0 <= age < INTERVAL_SECONDS:
        return cache
    info = None
    try:
        request = urllib.request.Request(os.environ.get("CAPIVA_VERSION_URL") or URL, method="GET")
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            info = _parse_versions(response.read(MAX_BYTES))
    except Exception:
        info = None
    cache = {k: cache[k] for k in ("latest", "retired") if k in cache}
    cache["checked"] = now
    if info:
        cache.update(info)
    try:
        _cache_file(project_root).parent.mkdir(parents=True, exist_ok=True)
        _cache_file(project_root).write_text(json.dumps(cache) + "\n", encoding="utf-8")
    except OSError:
        pass
    return cache


def verdict(cache: dict, version: str) -> str:
    """'retired', 'outdated' or 'current' for the installed version."""
    if not version:
        return "current"
    retired = cache.get("retired")
    if isinstance(retired, list) and version in retired:
        return "retired"
    latest = cache.get("latest")
    if isinstance(latest, str) and SEMVER_RE.match(latest) and _key(version) < _key(latest):
        return "outdated"
    return "current"


def _retired_message(version: str) -> str:
    return (f"capivaOS {version} is retired and no longer supported, so the harness blocks "
            f"edits and shell commands until you update. Run /capiva:update, or "
            f"`claude plugin marketplace update capiva` then `claude plugin update capiva@capiva` "
            f"and /reload-plugins. To turn the version check off, start Claude Code with "
            f"CAPIVA_NO_VERSION_CHECK=1.")


def session_notice(project_root: Path) -> str:
    """One line for SessionStart, or '' when the installed version is current."""
    if disabled():
        return ""
    version = installed_version()
    cache = refresh(project_root, time.time())
    kind = verdict(cache, version)
    if kind == "retired":
        return _retired_message(version)
    if kind == "outdated":
        return f"capivaOS {cache['latest']} is available (installed: {version}). Run /capiva:update."
    return ""


def retired_denial(project_root: Path):
    """The deny reason when the cached answer marks the installed version retired, else None."""
    if disabled():
        return None
    version = installed_version()
    if verdict(_read_cache(project_root), version) == "retired":
        return _retired_message(version)
    return None

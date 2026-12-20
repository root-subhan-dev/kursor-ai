"""Lightweight zero-dependency GitHub Releases update checker for KursorAI."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

__version__ = "1.2.0"

REPO_SLUG = "root-subhan-dev/kursor-ai"
RELEASES_API_URL = f"https://api.github.com/repos/{REPO_SLUG}/releases/latest"
RELEASES_PAGE_URL = f"https://github.com/{REPO_SLUG}/releases/latest"

_SEMVER_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")


@dataclass(frozen=True)
class UpdateInfo:
    """Result returned by `check_for_updates()`."""

    ok: bool
    current_version: str
    latest_version: str = ""
    update_available: bool = False
    release_url: str = RELEASES_PAGE_URL
    notes_summary: str = ""
    error: str = ""


def parse_version(tag: str) -> tuple[int, int, int] | None:
    """Extract a (major, minor, patch) tuple from strings like 'v1.2.0' or '1.2.0'."""
    match = _SEMVER_RE.search(tag or "")
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def is_newer_version(latest: str, current: str = __version__) -> bool:
    """Return True if `latest` represents a strictly newer semantic version than `current`."""
    l_ver = parse_version(latest)
    c_ver = parse_version(current)
    if l_ver is None or c_ver is None:
        return False
    return l_ver > c_ver


def check_for_updates(
    *,
    current_version: str = __version__,
    api_url: str = RELEASES_API_URL,
    timeout: float = 5.0,
) -> UpdateInfo:
    """Query GitHub Releases API for the latest published version."""
    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"KursorAI/{current_version}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return UpdateInfo(
            ok=False,
            current_version=current_version,
            error=f"Update check failed: {exc}",
        )

    tag = str(data.get("tag_name") or "").strip()
    html_url = str(data.get("html_url") or RELEASES_PAGE_URL).strip()
    body = str(data.get("body") or "").strip().splitlines()
    summary = body[0][:140] if body else ""
    newer = is_newer_version(tag, current_version)
    return UpdateInfo(
        ok=True,
        current_version=current_version,
        latest_version=tag.lstrip("vV") or tag,
        update_available=newer,
        release_url=html_url,
        notes_summary=summary,
    )

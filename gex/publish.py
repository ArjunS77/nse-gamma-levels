"""Commits the website's data and pushes it to GitHub."""

from __future__ import annotations

import subprocess
from pathlib import Path

from .config import ROOT

DATA = "site/data"
# Used only if this copy of the repository has no git identity of its own.
IDENTITY = {"user.name": "GEX updater", "user.email": "gex-updater@laptop.invalid"}


class PublishError(RuntimeError):
    """Git could not sync or push."""


def _git(*args: str, root: Path, check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),  # no flashing window on Windows
    )  # fmt: skip
    if check and result.returncode:
        raise PublishError(f"git {args[0]} failed: {(result.stderr or result.stdout).strip()}")
    return result


def sync(root: Path = ROOT) -> None:
    """Get the newest data first, so the day's history file is complete."""
    _git("pull", "--rebase", "--autostash", "--quiet", root=root)


def publish(message: str, root: Path = ROOT) -> str:
    _git("add", "--", DATA, root=root)
    if _git("diff", "--cached", "--quiet", "--", DATA, root=root, check=False).returncode == 0:
        return "No new data to publish."
    identity = []
    for key, value in IDENTITY.items():
        if not _git("config", key, root=root, check=False).stdout.strip():
            identity += ["-c", f"{key}={value}"]
    _git(*identity, "commit", "--quiet", "-m", message, "--", DATA, root=root)
    for _ in range(3):
        push = _git("push", "--quiet", root=root, check=False)
        if push.returncode == 0:
            return "Published."
        # Someone else pushed in between. Put this commit on top, keeping its data.
        _git(*identity, "pull", "--rebase", "--autostash", "--quiet", "-X", "theirs", root=root)
    raise PublishError(f"git push failed: {push.stderr.strip()}")

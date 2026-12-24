"""Commits the website's data and pushes it to GitHub."""

from __future__ import annotations

import subprocess
from pathlib import Path

from .config import ROOT

DATA = "site/data"
BRANCH = "main"
# Used only if this copy of the repository has no git identity of its own.
IDENTITY = {"user.name": "GEX updater", "user.email": "gex-updater@laptop.invalid"}


class PublishError(RuntimeError):
    """Git could not sync or push."""


def git(*args: str, root: Path, check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),  # no flashing window on Windows
    )  # fmt: skip
    if check and result.returncode:
        raise PublishError(f"git {args[0]} failed: {(result.stderr or result.stdout).strip()}")
    return result


def identity(root: Path) -> list[str]:
    """Options that name the author, if git has no name of its own here."""
    options = []
    for key, value in IDENTITY.items():
        if not git("config", key, root=root, check=False).stdout.strip():
            options += ["-c", f"{key}={value}"]
    return options


def sync(root: Path = ROOT) -> None:
    """Get the newest data first, so the day's history file is complete. Leaves the chains branch alone."""
    git("pull", "--rebase", "--autostash", "--quiet", "origin", BRANCH, root=root)


def discard(root: Path = ROOT) -> None:
    """Undo changes to the data that cannot be published, so the next run starts clean."""
    git("checkout", "--", DATA, root=root)
    git("clean", "--quiet", "--force", "--", DATA, root=root)


def publish(message: str, root: Path = ROOT) -> str:
    git("add", "--", DATA, root=root)
    if git("diff", "--cached", "--quiet", "--", DATA, root=root, check=False).returncode == 0:
        return "No new data to publish."
    author = identity(root)
    git(*author, "commit", "--quiet", "-m", message, "--", DATA, root=root)
    for _ in range(3):
        push = git("push", "--quiet", root=root, check=False)
        if push.returncode == 0:
            return "Published."
        # Someone else pushed in between. Put this commit on top, keeping its data.
        git(*author, "pull", "--rebase", "--autostash", "--quiet", "-X", "theirs", "origin", BRANCH, root=root)
    raise PublishError(f"git push failed: {push.stderr.strip()}")

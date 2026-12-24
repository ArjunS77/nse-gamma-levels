"""Keeps the saved chains and the run log on a branch of their own, so the website never loads them.

The chains folder is a checkout of that branch. The laptop and GitHub both add to it. Every file on it is
written once, by one run, so two computers never edit the same one. The log is worked out again each time.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Callable

from .chain_store import expiries_saved
from .publish import PublishError, git, identity

BRANCH = "chains"


def attach(folder: Path, root: Path) -> None:
    """Make the folder a checkout of the branch, keeping chains already saved in it."""
    if not (folder / ".git").exists():
        url = git("remote", "get-url", "origin", root=root).stdout.strip()
        folder.mkdir(parents=True, exist_ok=True)
        git("init", "--quiet", "-b", BRANCH, root=folder)
        git("remote", "add", "origin", url, root=folder)
    refresh(folder)


def refresh(folder: Path) -> None:
    """Bring in what the branch has. Files that only this computer has stay, ready to be added.

    Where both have a chain, the branch's copy is kept, unless this one has more expiries.
    """
    if not (folder / ".git").exists():  # without this, git would act on the repository around the folder
        raise PublishError(f"{folder} is not a checkout of the {BRANCH} branch")
    changed = git("diff", "--name-only", "--diff-filter=M", root=folder).stdout.split()
    fuller = {name: (folder / name).read_bytes() for name in changed if name.endswith(".json.gz")}
    git("fetch", "--quiet", "origin", BRANCH, root=folder)
    git("reset", "--quiet", "--mixed", "FETCH_HEAD", root=folder)
    git("checkout", "--quiet", "--", ".", root=folder)
    for name, data in fuller.items():
        path = folder / name
        before = path.read_bytes()
        have = expiries_saved(path)
        path.write_bytes(data)
        if expiries_saved(path) <= have:
            path.write_bytes(before)


def publish(folder: Path, message: str, prepare: Callable[[], None], sleep=time.sleep) -> str:
    """Add everything new to the branch. `prepare` rewrites the log, after the other computer's files arrive."""
    problem = ""
    for attempt in range(5):
        if attempt:
            sleep(attempt)  # the other computer pushed in between
        refresh(folder)
        prepare()
        git("add", "--all", root=folder)
        if git("diff", "--cached", "--quiet", root=folder, check=False).returncode == 0:
            return "Nothing new to save."
        git(*identity(folder), "commit", "--quiet", "-m", message, root=folder)
        push = git("push", "--quiet", "origin", f"HEAD:refs/heads/{BRANCH}", root=folder, check=False)
        if push.returncode == 0:
            return "Chains and run log saved."
        problem = push.stderr.strip()
    raise PublishError(f"The chains could not be pushed: {problem}")

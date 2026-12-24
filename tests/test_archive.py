"""Sharing the chains between computers, with real git and a throwaway repository on disk."""

import shutil
from datetime import timedelta

import pytest
from test_chain_store import LOTS, a_chain
from test_publish import git
from test_site import MONTHLY, NOW, WEEKLY

from gex import archive
from gex.chain_store import read_chain, save_chain
from gex.publish import PublishError

FIRST = "2026-12-23/NIFTY_094500.json.gz"


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    folder = tmp_path_factory.mktemp("template")
    git(folder, "init", "--quiet", "--bare", "-b", "main", "remote.git")
    git(folder, "clone", "--quiet", "remote.git", "seed")
    git(folder / "seed", "checkout", "--quiet", "-B", "chains")
    (folder / "seed" / ".gitattributes").write_text("* -text\n")
    git(folder / "seed", "add", ".")
    git(folder / "seed", "-c", "user.name=t", "-c", "user.email=t@t.invalid", "commit", "--quiet", "-m", "start")
    git(folder / "seed", "push", "--quiet", "origin", "chains")
    return folder / "remote.git"


@pytest.fixture
def remote(template, tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "none"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    shutil.copytree(template, tmp_path / "remote.git")
    git(tmp_path, "init", "--quiet", "project")  # the repository around the chains folder
    git(tmp_path / "project", "remote", "add", "origin", str(tmp_path / "remote.git"))
    return tmp_path / "remote.git"


def attached(remote, name):
    folder = remote.parent / name / "chains"
    archive.attach(folder, remote.parent / "project")
    return folder


def publish(folder, prepare=lambda: None):
    return archive.publish(folder, "Chains", prepare, sleep=lambda seconds: None)


def on_branch(remote):
    return git(remote, "ls-tree", "-r", "--name-only", "chains").split()[1:]


def test_two_computers_share_the_branch_even_when_they_push_together(remote):
    laptop, github = attached(remote, "laptop"), attached(remote, "github")
    save_chain(laptop, a_chain(WEEKLY), LOTS)
    same_time = a_chain(WEEKLY)
    same_time.spot = 1.0  # so the two copies can be told apart
    save_chain(github, same_time, LOTS)
    later = a_chain(WEEKLY)
    later.asof = NOW + timedelta(seconds=30)
    save_chain(github, later, LOTS)
    raced = []

    def prepare():
        (github / "log.csv").write_text(f"{len(list(github.glob('*/*.gz')))} chains\n", newline="\n")
        if not raced:
            raced.append(publish(laptop))

    assert publish(github, prepare) == "Chains and run log saved." == raced[0]
    assert on_branch(remote) == [FIRST, "2026-12-23/NIFTY_094530.json.gz", "log.csv"]
    assert read_chain(github / FIRST)[0].spot == 25012.35  # the copy that arrived first
    assert (github / "log.csv").read_text() == "2 chains\n"
    archive.refresh(laptop)
    assert (laptop / "2026-12-23" / "NIFTY_094530.json.gz").exists()
    assert publish(laptop) == "Nothing new to save."


def test_a_fuller_chain_replaces_one_with_missing_expiries(remote):
    laptop, github = attached(remote, "laptop"), attached(remote, "github")
    save_chain(github, a_chain(WEEKLY), LOTS)
    publish(github)
    save_chain(laptop, a_chain(WEEKLY, MONTHLY), LOTS)
    publish(laptop)
    archive.refresh(laptop)
    save_chain(laptop, a_chain(WEEKLY, MONTHLY), LOTS)
    publish(laptop)
    archive.refresh(github)
    assert read_chain(github / FIRST)[0].expiries == [WEEKLY, MONTHLY]


def test_chains_wait_on_this_computer_while_github_cannot_be_reached(remote):
    laptop, away = attached(remote, "laptop"), remote.with_name("away.git")
    save_chain(laptop, a_chain(WEEKLY), LOTS)
    remote.rename(away)
    with pytest.raises(PublishError):
        publish(laptop)
    away.rename(remote)
    assert publish(laptop) == "Chains and run log saved." and on_branch(remote) == [FIRST]


def test_chains_saved_before_the_folder_was_attached_are_added(remote):
    save_chain(remote.parent / "laptop" / "chains", a_chain(WEEKLY), LOTS)
    publish(attached(remote, "laptop"))
    assert on_branch(remote) == [FIRST]


def test_git_never_acts_on_the_repository_around_the_folder(remote):
    inside = remote.parent / "project" / "chains"
    inside.mkdir()
    with pytest.raises(PublishError, match="not a checkout"):
        archive.refresh(inside)

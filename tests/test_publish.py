"""Publishing, against a throwaway repository on disk."""

import subprocess

import pytest

from gex.publish import PublishError, publish, sync


def git(folder, *args):
    done = subprocess.run(["git", *args], cwd=folder, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def save(folder, name, text):
    path = folder / "site" / "data" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def clones(tmp_path, monkeypatch):
    """Two copies of one repository, on a machine with no git identity set."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "none"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    remote, first, second = tmp_path / "remote.git", tmp_path / "first", tmp_path / "second"
    git(tmp_path, "init", "--quiet", "--bare", "-b", "main", str(remote))
    git(tmp_path, "clone", "--quiet", str(remote), str(first))
    git(first, "checkout", "--quiet", "-B", "main")
    save(first, "latest.json", "0")
    git(first, "add", ".")
    git(first, "-c", "user.name=t", "-c", "user.email=t@t.invalid", "commit", "--quiet", "-m", "start")
    git(first, "push", "--quiet", "-u", "origin", "main")
    git(tmp_path, "clone", "--quiet", str(remote), str(second))
    return remote, first, second


def test_publishes_only_the_data(clones):
    remote, first, _ = clones
    save(first, "latest.json", "1")
    (first / "notes.txt").write_text("private")
    assert publish("Levels", root=first) == "Published."
    assert git(remote, "show", "main:site/data/latest.json") == "1"
    assert "notes.txt" not in git(remote, "ls-tree", "-r", "--name-only", "main")
    assert publish("Levels", root=first) == "No new data to publish."


def test_two_machines_pushing_at_once(clones):
    remote, first, second = clones
    save(first, "latest.json", "from first")
    publish("one", root=first)
    save(second, "latest.json", "from second")
    save(second, "extra.json", "kept")
    assert publish("two", root=second) == "Published."
    assert git(remote, "show", "main:site/data/latest.json") == "from second"
    sync(root=first)
    assert (first / "site" / "data" / "extra.json").read_text() == "kept"


def test_unreachable_remote_is_reported(clones, tmp_path):
    _, first, _ = clones
    git(first, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    save(first, "latest.json", "2")
    with pytest.raises(PublishError):
        publish("Levels", root=first)

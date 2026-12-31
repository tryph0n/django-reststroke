import os
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


@pytest.fixture
def git(tmp_path, monkeypatch):
    """Run git in a new repository: one commit on main, then the branch "work"."""
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Ana")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "ana@acme.example")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.chdir(tmp_path)

    def run(*args):
        done = subprocess.run(
            ["git", *args], capture_output=True, text=True, check=True
        )
        return done.stdout.strip()

    run("init", "--initial-branch=main")
    run("commit", "--allow-empty", "-m", "chore: start")
    run("switch", "--create", "work")
    return run


def commit(git, subject):
    git("commit", "--allow-empty", "-m", subject)
    return git("rev-parse", "--short", "HEAD")


def check_commits(base="main", **options):
    return subprocess.run(
        [SCRIPTS / "check-commits.sh", base],
        capture_output=True,
        text=True,
        check=False,
        **options,
    )


def test_a_branch_of_clean_commits_passes(git):
    commit(git, "feat(admin)!: add the approve button")
    commit(git, "docs: name the button")

    done = check_commits()

    assert (done.returncode, done.stderr) == (0, "")


@pytest.mark.parametrize(
    "subject",
    [
        pytest.param("Add the approve button", id="no-conventional-commit"),
        pytest.param("fixup! feat: add the approve button", id="fixup"),
    ],
)
def test_a_subject_that_must_not_reach_main_is_named(git, subject):
    clean = commit(git, "feat: add the approve button")
    bad = commit(git, subject)
    commit(git, "docs: name the button")

    done = check_commits()

    assert done.returncode == 1
    assert f"Commit {bad}" in done.stderr
    assert f"Commit {clean}" not in done.stderr


def test_a_merge_commit_with_a_clean_subject_is_named(git):
    commit(git, "feat: add the approve button")
    git("switch", "main")
    commit(git, "fix: keep the page")
    git("switch", "work")
    git("merge", "--no-ff", "-m", "chore: take main", "main")
    merge = git("rev-parse", "--short", "HEAD")

    done = check_commits()

    assert done.returncode == 1
    assert f"Commit {merge}" in done.stderr


@pytest.mark.parametrize(
    "base",
    [
        pytest.param("origin/main", id="base-not-fetched"),
        pytest.param("HEAD", id="no-commit-in-the-range"),
    ],
)
def test_the_check_fails_when_it_finds_no_commit_to_read(git, base):
    commit(git, "feat: add the approve button")

    assert check_commits(base).returncode == 1


def test_the_check_fails_on_a_shallow_clone(git, tmp_path):
    commit(git, "Add the approve button")
    commit(git, "docs: name the button")
    git("clone", "--depth=1", "--no-single-branch", f"file://{tmp_path}", "shallow")

    done = check_commits("origin/main", cwd=tmp_path / "shallow")

    assert done.returncode == 1
    assert "shallow" in done.stderr


def test_the_local_hook_accepts_a_fixup_commit(tmp_path):
    message = tmp_path / "message"
    message.write_text("fixup! feat: add the approve button\n")

    done = subprocess.run(
        ["bash", SCRIPTS / "check-commit-message.sh", message], check=False
    )

    assert done.returncode == 0

"""Build small throwaway git repos for the living_docs tests."""
from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

RECORD = """# {title}

- **Decision:** what was decided.
- **Who and when:** the team, 2026-01-12.
- **Why:** the reason.
- **Paths:** {paths}
"""


def git(root: Path, *arguments: str) -> None:
    """Run git in a test repo under a made-up name, and fail the test when git fails."""
    git_options = ("-c", "user.name=Test", "-c", "user.email=test@example.com",
                   "-c", "commit.gpgsign=false")
    subprocess.run(["git", *git_options, *arguments], cwd=root, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Return a git repo with one code file and an empty decisions folder, on a branch off main."""
    (tmp_path / "orders").mkdir()
    (tmp_path / "decisions").mkdir()
    (tmp_path / "orders" / "store.py").write_text('"""Save orders."""\n', encoding="utf-8")
    git(tmp_path, "init", "-b", "main")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "start")
    git(tmp_path, "checkout", "-b", "feat/change")
    return tmp_path


@pytest.fixture
def write_record(repo: Path) -> Callable[..., Path]:
    """Return a function that writes a decision record into the repo."""
    def write(name: str, paths: str, extra: str = "") -> Path:
        """Write one record that covers these paths, with any extra lines at the end."""
        record_path = repo / "decisions" / name
        text = RECORD.format(title=name.removesuffix(".md"), paths=paths) + extra
        record_path.write_text(text, encoding="utf-8")
        return record_path

    return write


@pytest.fixture
def commit_change(repo: Path) -> Callable[[], None]:
    """Return a function that changes the code file and commits it on the branch."""
    def commit() -> None:
        """Change orders/store.py and commit everything."""
        (repo / "orders" / "store.py").write_text('"""Save all orders."""\n', encoding="utf-8")
        git(repo, "add", ".")
        git(repo, "commit", "-m", "change")

    return commit

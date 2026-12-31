"""List a repo's files through git, so ignored files stay out of every tool here."""
from __future__ import annotations

import subprocess
from pathlib import Path


def list_git_paths(root: Path, *arguments: str) -> list[str]:
    """Run a git command that prints paths separated by NUL, and return the paths.

    It raises RuntimeError when git fails, so a check fails instead of passing on an empty list.
    """
    command = ["git", *arguments]
    result = subprocess.run(command, cwd=root, capture_output=True, text=True, encoding="utf-8")
    if result.returncode != 0:
        raise RuntimeError(f"git {arguments[0]} failed in {root}: {result.stderr.strip()}")
    return [path for path in result.stdout.split("\0") if path]


def list_repo_files(root: Path) -> list[str]:
    """Return every file under the root that git tracks or would track, in order."""
    paths = list_git_paths(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    # Git still lists a deleted file until the deletion is staged, and lists a conflict three times.
    return sorted({path for path in paths if (root / path).is_file()})

"""Check the lines a pull request body needs, and when the decisions line is needed."""
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from living_docs import pr_check


@pytest.mark.parametrize("line", [
    "map: no change", "- **map:** adds refunds", "`map: no change`", "> 1. Map: no change",
])
def test_the_usual_ways_of_writing_a_line_count(line: str) -> None:
    """Accept lists, bold, code, quotes and capitals."""
    assert pr_check.has_line("map", f"Words.\n\n{line}\n")


@pytest.mark.parametrize("line", [
    "map:", "**map:**", "The map: no change", "roadmap: no change",
    "<!--\nmap: say what moved\n-->",
])
def test_an_empty_line_or_a_template_comment_does_not_count(line: str) -> None:
    """Refuse a line that says nothing, a word in a sentence and a hidden comment."""
    assert not pr_check.has_line("map", f"Words.\n{line}\nWords.")


def run(repo: Path, body: str | None) -> int:
    """Run the check on a GitHub event that holds this body, and return its exit code."""
    event_path = repo.parent / f"{repo.name}-event.json"
    event_path.write_text(json.dumps({"pull_request": {"body": body}}), encoding="utf-8")
    return pr_check.main(["--event", str(event_path), "--root", str(repo), "--base", "main"])


def test_a_covered_file_needs_a_decisions_line(
    repo: Path,
    write_record: Callable[..., Path],
    commit_change: Callable[[], None],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Fail with the record's name, and pass once the body answers for it."""
    write_record("one.md", "`orders/`")
    commit_change()
    assert run(repo, "map: no change") == 1
    assert "decisions/one.md" in capsys.readouterr().err
    assert run(repo, "map: no change\r\ndecisions: no change\r\n") == 0


def test_an_uncovered_change_needs_only_the_map_line(
    repo: Path, commit_change: Callable[[], None]
) -> None:
    """Pass with no decisions line when no record covers the change, and fail an empty body."""
    commit_change()
    assert run(repo, "map: no change") == 0
    assert run(repo, None) == 1


def test_a_plain_text_body_works_without_github(
    repo: Path, commit_change: Callable[[], None]
) -> None:
    """Read the body from a text file, and fail on a wrong folder name instead of asking for less.

    The byte order mark is what a Windows editor puts in front of the first line.
    """
    commit_change()
    body_path = repo.parent / f"{repo.name}-body.txt"
    body_path.write_text("map: no change", encoding="utf-8-sig")
    arguments = ["--body-file", str(body_path), "--root", str(repo), "--base", "main"]
    assert pr_check.main(arguments) == 0
    assert pr_check.main([*arguments, "--folder", "adr"]) == 1

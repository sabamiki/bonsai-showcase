"""Check that the right decision records come up for a file, and that broken records are named."""
from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest

from living_docs import decisions

EXAMPLE = Path(decisions.__file__).parent / "example"


@pytest.mark.parametrize(("pattern", "path", "expected"), [
    ("orders/store.py", "orders/store.py", True),
    ("orders/", "orders/reports/daily.py", True),
    ("orders/", "orders_old/store.py", False),
    ("orders/*.py", "orders/reports/daily.py", True),
    ("orders/*.py", "orders/readme.md", False),
    ("pages/[id]/*.py", "pages/[id]/show.py", True),
    ("services/*/migrations/", "services/orders/migrations/one.sql", True),
    ("services/*/migrations/", "services/orders/store.py", False),
])
def test_patterns(pattern: str, path: str, expected: bool) -> None:
    """Match an exact path, a folder and a star, and take brackets in an exact path literally."""
    assert decisions.matches(pattern, path) is expected


def test_a_wrapped_line_is_read_whole() -> None:
    """Join a line that wraps, indented or not, and stop at the end of the list."""
    text = "# Title\n\n- **Why:** one\n  two\n- **Paths:** `a.py`,\n`b.py`\n\nOther words.\n"
    record = decisions.parse_record("decisions/one.md", text)
    assert record.title == "Title"
    assert record.fields["why"] == "one two"
    assert record.patterns == ["a.py", "b.py"]


def test_a_replaced_record_is_not_shown(capsys: pytest.CaptureFixture[str]) -> None:
    """Show the record in force for the example's store, and leave the one it replaced out."""
    assert decisions.main(["--root", str(EXAMPLE), "for", "orders/store.py"]) == 0
    printed = capsys.readouterr().out
    assert "Order ids are random" in printed
    assert "Order ids count up" not in printed


def test_the_example_records_pass_the_check() -> None:
    """Keep the example complete and its paths real."""
    assert decisions.find_record_problems(EXAMPLE, "decisions") == []


@pytest.mark.parametrize(("paths", "extra", "expected"), [
    ("`orders/store.py`", "", ""),
    ("none", "", ""),
    ("`orders/gone.py`", "", "`orders/gone.py` matches no file"),
    ("orders/store.py", "", "put each path in backticks"),
    ("", "", "the Paths line is missing or empty"),
    ("none", "- **Replaced by:** `gone.md`\n", "Replaced by has to name another record"),
])
def test_the_check_names_a_broken_record(
    repo: Path, write_record: Callable[..., Path], paths: str, extra: str, expected: str
) -> None:
    """Pass a good record and name what's wrong with each broken one."""
    write_record("one.md", paths, extra)
    problems = decisions.find_record_problems(repo, "decisions")
    assert len(problems) == (1 if expected else 0)
    assert expected in "".join(problems)


@pytest.mark.parametrize("command", [["check"], ["for", "orders/store.py"],
                                     ["changed", "--base", "main"]])
def test_a_missing_decisions_folder_fails(repo: Path, command: list[str]) -> None:
    """Fail on a wrong folder name, which would otherwise look like a repo with no decisions."""
    assert decisions.main(["--root", str(repo), "--folder", "adr", *command]) == 1


@pytest.mark.parametrize("written", ["orders/store.py", "./orders/store.py", "orders", "orders/",
                                     "{root}/orders/store.py"])
def test_for_finds_the_record_however_the_path_is_written(
    repo: Path,
    write_record: Callable[..., Path],
    capsys: pytest.CaptureFixture[str],
    written: str,
) -> None:
    """Accept a file, a folder and an absolute path."""
    write_record("one.md", "`orders/store.py`")
    path = written.format(root=repo)
    assert decisions.main(["--root", str(repo), "for", path]) == 0
    assert "decisions/one.md" in capsys.readouterr().out


def test_for_refuses_a_path_outside_the_repo(repo: Path) -> None:
    """Fail on a path from somewhere else, because no record here can answer for it."""
    assert decisions.main(["--root", str(repo), "for", str(repo.parent / "other.py")]) == 1


def test_labels_match_in_any_capitals(repo: Path, write_record: Callable[..., Path]) -> None:
    """Count "Replaced By" as "Replaced by", so the old record stops being shown."""
    write_record("two.md", "none")
    write_record("one.md", "`orders/`", "- **Replaced By:** `two.md`\n")
    records = decisions.read_decisions(repo, "decisions")
    assert decisions.find_covering(records, ["orders/store.py"]) == []


def test_a_record_that_is_not_utf8_is_still_read(repo: Path) -> None:
    """Read a record saved in an old Windows encoding, and keep its paths."""
    (repo / "decisions" / "one.md").write_bytes(b"# Caf\xe9\n\n- **Paths:** `orders/`\n")
    assert decisions.read_decisions(repo, "decisions")[0].patterns == ["orders/"]


def test_changed_covers_committed_files(
    repo: Path,
    write_record: Callable[..., Path],
    commit_change: Callable[[], None],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Print the records for the files a branch changed since main."""
    write_record("one.md", "`orders/`")
    commit_change()
    assert decisions.main(["--root", str(repo), "changed", "--base", "main"]) == 0
    assert "decisions/one.md" in capsys.readouterr().out


def test_changed_fails_when_git_does_not_know_the_base(repo: Path) -> None:
    """Return 1 on a base that isn't there, so CI can't pass on an empty list."""
    assert decisions.main(["--root", str(repo), "changed", "--base", "nowhere"]) == 1


def run_hook(monkeypatch: pytest.MonkeyPatch, sent: str) -> int:
    """Send text to the hook on stdin and return its exit code."""
    stdin = SimpleNamespace(buffer=io.BytesIO(sent.encode("utf-8")))
    monkeypatch.setattr(decisions.sys, "stdin", stdin)
    return decisions.main(["hook"])


def test_the_hook_finds_the_repo_from_the_file(
    repo: Path,
    write_record: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Add the record as context wherever the hook was started, and never allow or block."""
    write_record("one.md", "`orders/`")
    event = {"hook_event_name": "PreToolUse",
             "tool_input": {"file_path": str(repo / "orders" / "store.py")}}
    assert run_hook(monkeypatch, json.dumps(event)) == 0
    reply = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
    assert reply["hookEventName"] == "PreToolUse"
    assert "decisions/one.md" in reply["additionalContext"]
    assert "permissionDecision" not in reply


def test_the_hook_reads_past_a_code_folder_called_decisions(
    repo: Path, write_record: Callable[..., Path]
) -> None:
    """Show the repo's records for a file whose own package has a decisions folder."""
    write_record("one.md", "`orders/`")
    (repo / "orders" / "decisions").mkdir()
    event = {"tool_input": {"file_path": str(repo / "orders" / "store.py")}}
    assert "decisions/one.md" in json.dumps(decisions.answer_hook(event, "decisions"))


@pytest.mark.parametrize("sent", ["{broken", "[]", "{}", '{"tool_input": {"file_path": 5}}'])
def test_the_hook_lets_the_agent_work_on_an_event_it_cannot_read(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], sent: str
) -> None:
    """Return 0 and print no reply on broken input."""
    assert run_hook(monkeypatch, sent) == 0
    assert capsys.readouterr().out == ""

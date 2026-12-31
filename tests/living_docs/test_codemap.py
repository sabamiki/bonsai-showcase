"""Check that the generated code map reads code correctly and fails when it's out of date."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from living_docs import codemap

EXAMPLE = Path(codemap.__file__).parent / "example"
CONFIG = """[codemap]
skip = ["tests"]

[[codemap.folders]]
path = "orders"
section = "Orders"
"""


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """Return a project whose only module would crash if anything imported it."""
    (tmp_path / "living-docs.toml").write_text(CONFIG, encoding="utf-8")
    (tmp_path / "orders").mkdir()
    (tmp_path / "orders" / "store.py").write_text(
        '"""Save orders."""\nraise RuntimeError("imported")\n\n\n'
        'def save() -> None:\n    """Save one."""\n\n\ndef _hide() -> None:\n    """Hide."""\n',
        encoding="utf-8",
    )
    return tmp_path


def run(project: Path, *arguments: str) -> int:
    """Run the command on a project and return its exit code."""
    return codemap.main(["--root", str(project), *arguments])


def test_the_example_page_is_current() -> None:
    """Fail when the example's code changed and its page didn't."""
    assert run(EXAMPLE, "--check") == 0


def test_the_map_reads_code_without_importing_it(project: Path) -> None:
    """List public functions with their summaries, and leave private ones out."""
    assert run(project) == 0
    page = (project / "docs" / "codemap.md").read_text(encoding="utf-8")
    assert "- `save()`: Save one." in page
    assert "_hide" not in page


def test_check_fails_until_the_page_is_rebuilt(project: Path) -> None:
    """Fail on a missing page and on a changed docstring, and pass after a rebuild."""
    assert run(project, "--check") == 1
    run(project)
    assert run(project, "--check") == 0
    module_path = project / "orders" / "store.py"
    changed = module_path.read_text(encoding="utf-8").replace("Save one.", "Save one order.")
    module_path.write_text(changed, encoding="utf-8")
    assert run(project, "--check") == 1


def test_a_docstring_that_no_longer_matches_its_code_still_passes(project: Path) -> None:
    """Pin the limit the guide warns about: the check never compares a docstring with its code."""
    run(project)
    module_path = project / "orders" / "store.py"
    source = module_path.read_text(encoding="utf-8")
    module_path.write_text(source.replace('"""Save one."""', '"""Save one."""\n    delete_all()'),
                           encoding="utf-8")
    assert run(project, "--check") == 0


def test_a_new_code_folder_has_to_be_listed(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Name a folder nobody listed, and leave skipped and hidden folders alone."""
    for folder in ("billing", "tests", ".venv"):
        (project / folder).mkdir()
        (project / folder / "code.py").write_text("", encoding="utf-8")
    assert run(project) == 1
    message = capsys.readouterr().err
    assert "billing/" in message
    assert "tests/" not in message
    assert ".venv" not in message


def test_a_listed_folder_has_to_exist(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Name a listed folder that was renamed or removed."""
    (project / "orders").rename(project / "sales")
    assert run(project) == 1
    assert "orders/ is listed in the config but doesn't exist" in capsys.readouterr().err


@pytest.mark.parametrize(("path", "source", "expected"), [
    ("orders/__main__.py", "", "python -m orders"),
    ("src/orders/load.py", 'if __name__ == "__main__":\n    main()\n', "python -m orders.load"),
    ("orders/load.py", '"""Runs when __name__ == "__main__" is true."""\n', ""),
])
def test_commands_come_from_the_code(path: str, source: str, expected: str) -> None:
    """Find a command from __main__.py or a real main guard, and never from a docstring."""
    assert codemap.command_for(path, ast.parse(source)) == expected


def test_summary_is_the_first_paragraph() -> None:
    """Join a wrapped first paragraph and drop a lead-in to a list."""
    assert codemap.summary_of("Count the\nnotes.\n\nMore.") == "Count the notes."
    assert codemap.summary_of("Run it. Two ways:\n\n- one") == "Run it."
    assert codemap.summary_of(None) == ""

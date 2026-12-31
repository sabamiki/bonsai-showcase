"""Find the decision records that cover a file, so an agent sees them before it changes the code.

    python -m living_docs.decisions for PATH [PATH ...]
    python -m living_docs.decisions changed --base origin/main
    python -m living_docs.decisions check
    python -m living_docs.decisions hook

A record is a markdown file whose `Paths` line names the files it covers. `for` and `changed` print
the records that cover some files or a branch, `check` exits 1 when a record is incomplete or
points at nothing, and `hook` answers a Claude Code hook. The format is in decision-template.md.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from living_docs.repo_files import list_git_paths, list_repo_files

DEFAULT_FOLDER = "decisions"
NOT_RECORDS = ("readme.md", "template.md")
REQUIRED_LABELS = ("Decision", "Who and when", "Why", "Paths")
NO_PATHS = "none"
LABELED_LINE = re.compile(r"- \*\*(?P<label>[^*:]+):\*\*\s*(?P<text>.*)")
BACKTICKED = re.compile(r"`([^`]+)`")


@dataclass(frozen=True)
class Decision:
    """Hold one record: where it is, its title and the text after each lowercase label."""

    record_path: str
    title: str
    fields: dict[str, str]

    @property
    def patterns(self) -> list[str]:
        """Return the paths and patterns the record covers."""
        return BACKTICKED.findall(self.fields.get("paths", ""))

    @property
    def is_replaced(self) -> bool:
        """Say whether a later record took this one's place."""
        return bool(self.fields.get("replaced by"))

    def covers(self, path: str) -> bool:
        """Say whether any of the record's patterns match the path."""
        return any(matches(pattern, path) for pattern in self.patterns)


def matches(pattern: str, path: str) -> bool:
    """Say whether a path fits a pattern, where a slash at the end covers the whole folder.

    A `*` crosses folders, so `orders/*.py` also covers `orders/reports/daily.py`. Every other
    character means itself, because web frameworks use names like `[id].py`.
    """
    if pattern.endswith("/"):
        pattern += "*"
    regex = ".*".join(re.escape(piece) for piece in pattern.split("*"))
    return re.fullmatch(regex, path, re.DOTALL) is not None


def parse_record(record_path: str, text: str) -> Decision:
    """Read a record's title and labeled lines, joining a line that wraps onto the next ones.

    A wrapped line counts with or without an indent, the way markdown reads it, because a path left
    out here is a decision nobody gets shown.
    """
    title = record_path
    fields: dict[str, str] = {}
    label = ""
    for line in text.splitlines():
        labeled = LABELED_LINE.match(line)
        if labeled:
            label = labeled["label"].strip().lower()
            fields[label] = labeled["text"].strip()
        elif label and line.strip() and not line.startswith(("- ", "#")):
            fields[label] = f"{fields[label]} {line.strip()}".strip()
        else:
            label = ""
            if line.startswith("# ") and title == record_path:
                title = line[2:].strip()
    return Decision(record_path, title, fields)


def read_decisions(root: Path, folder: str) -> list[Decision]:
    """Read every record in the folder, oldest first when the names start with a date.

    It raises RuntimeError when the folder isn't there, because a mistyped name would otherwise
    look like a repo with no decisions. A character that isn't UTF-8 is replaced, so one badly
    saved record can't hide the others.
    """
    if not (root / folder).is_dir():
        raise RuntimeError(f"there is no {folder}/ folder in {root}")
    return [
        parse_record(
            file_path.relative_to(root).as_posix(),
            file_path.read_text(encoding="utf-8-sig", errors="replace"),
        )
        for file_path in sorted((root / folder).glob("*.md"))
        if file_path.name.lower() not in NOT_RECORDS
    ]


def find_covering(decisions: list[Decision], paths: list[str]) -> list[Decision]:
    """Return the records still in force that cover at least one of the paths."""
    return [
        decision for decision in decisions
        if not decision.is_replaced and any(decision.covers(path) for path in paths)
    ]


def describe_decisions(decisions: list[Decision]) -> str:
    """Return each record as its title, its file, what was decided and why."""
    blocks = [
        f"{decision.title} ({decision.record_path})\n"
        f"  Decision: {decision.fields.get('decision', '')}\n"
        f"  Why: {decision.fields.get('why', '')}"
        for decision in decisions
    ]
    return "\n".join(blocks)


def list_changed_paths(root: Path, base: str) -> list[str]:
    """Return the files committed on this branch since it left the base, from the root down."""
    return list_git_paths(root, "diff", "--name-only", "--no-renames", "--relative", "-z",
                          f"{base}...HEAD")


def find_record_problems(root: Path, folder: str) -> list[str]:
    """Return a message for each record that's incomplete, covers no file or names a lost record.

    A rename breaks a record without a word, because its pattern then matches nothing and nobody
    is shown the decision again.
    """
    decisions = read_decisions(root, folder)
    paths = list_repo_files(root)
    problems = []
    for decision in decisions:
        problems += [f"{decision.record_path}: the {label} line is missing or empty"
                     for label in REQUIRED_LABELS if not decision.fields.get(label.lower())]
        problems += find_link_problems(root, folder, decision)
        if not decision.is_replaced:
            problems += find_path_problems(decision, paths)
    return problems


def find_path_problems(decision: Decision, paths: list[str]) -> list[str]:
    """Return a message for each pattern that matches no file, or for a line with no pattern."""
    written = decision.fields.get("paths", "")
    if written and not decision.patterns and written.rstrip(".").lower() != NO_PATHS:
        return [f"{decision.record_path}: put each path in backticks, or write \"{NO_PATHS}\""]
    return [
        f"{decision.record_path}: `{pattern}` matches no file"
        for pattern in decision.patterns
        if not any(matches(pattern, path) for path in paths)
    ]


def find_link_problems(root: Path, folder: str, decision: Decision) -> list[str]:
    """Return a message when the record says it was replaced by one that isn't there."""
    if not decision.is_replaced:
        return []
    names = BACKTICKED.findall(decision.fields["replaced by"])
    if names and all((root / folder / name).is_file() for name in names):
        return []
    return [f"{decision.record_path}: Replaced by has to name another record's file in backticks"]


def find_roots(file_path: Path, folder: str) -> list[Path]:
    """Return each folder above a file that has a decisions folder, up to the top of its repo.

    Walking up from the file finds the right records in a git worktree, when one session works
    across several repos, and when a service in a big repo keeps records of its own.
    """
    roots = []
    for parent in file_path.parents:
        if (parent / folder).is_dir():
            roots.append(parent)
        # A worktree has a .git file where a normal checkout has a folder.
        if (parent / ".git").exists():
            break
    return roots


def answer_hook(event: dict, folder: str) -> dict | None:
    """Return the hook reply that shows the records for the file, or None when there are none.

    The reply only adds context and never allows or blocks the tool call.
    """
    written_path = (event.get("tool_input") or {}).get("file_path")
    if not written_path:
        return None
    file_path = Path(written_path).resolve()
    blocks = []
    for root in find_roots(file_path, folder):
        shown_path = file_path.relative_to(root).as_posix()
        covering = find_covering(read_decisions(root, folder), [shown_path])
        if covering:
            blocks.append(f"In {root}:\n{describe_decisions(covering)}")
    if not blocks:
        return None
    records = "\n".join(blocks)
    context = (
        f"The team has recorded decisions that cover {file_path.name}. A change that goes against "
        f"one needs a person's OK and a new record.\n{records}"
    )
    return {"hookSpecificOutput": {
        "hookEventName": event.get("hook_event_name", "PreToolUse"),
        "additionalContext": context,
    }}


def run_hook(folder: str) -> int:
    """Answer the hook event on stdin, and return 0 even when it can't be read.

    A broken record or an unexpected event has to leave the agent free to work, so the problem goes
    to stderr and the edit goes through.
    """
    try:
        reply = answer_hook(json.loads(sys.stdin.buffer.read()), folder)
    except (OSError, RuntimeError, ValueError, AttributeError, TypeError) as error:
        print(f"decisions hook: {error}", file=sys.stderr)
        return 0
    if reply:
        print(json.dumps(reply))
    return 0


def run_check(root: Path, folder: str) -> int:
    """Print what's wrong with the records, and return 1 when anything is."""
    problems = find_record_problems(root, folder)
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


def expand_paths(root: Path, written_paths: list[str]) -> list[str]:
    """Return paths from the root for what was typed, with a folder standing for its files.

    Agents often pass absolute paths, and one outside the root raises RuntimeError, because
    "nothing covers it" would be a wrong answer.
    """
    expanded = []
    for written_path in written_paths:
        full_path = (root / written_path).resolve()
        if not full_path.is_relative_to(root):
            raise RuntimeError(f"{written_path} is outside {root}")
        shown_path = full_path.relative_to(root).as_posix()
        if full_path.is_dir():
            prefix = "" if shown_path == "." else f"{shown_path}/"
            expanded += [path for path in list_repo_files(root) if path.startswith(prefix)]
        else:
            expanded.append(shown_path)
    return expanded


def build_parser() -> argparse.ArgumentParser:
    """Build the command line, with one subcommand for each way of asking."""
    parser = argparse.ArgumentParser(prog="python -m living_docs.decisions")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="the repo to look in")
    parser.add_argument("--folder", default=DEFAULT_FOLDER, help="the records, from the root")
    commands = parser.add_subparsers(dest="command", required=True)
    for_parser = commands.add_parser("for", help="print the records that cover these files")
    for_parser.add_argument("paths", nargs="+",
                            help="files or folders, absolute or from the root")
    changed_parser = commands.add_parser("changed", help="print the records that cover this branch")
    changed_parser.add_argument("--base", default="origin/main",
                                help="what the branch is compared with")
    commands.add_parser("check", help="exit 1 when a record is incomplete or covers nothing")
    commands.add_parser("hook", help="answer a Claude Code hook event on stdin")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run one subcommand, and return its exit code."""
    options = build_parser().parse_args(argv)
    if options.command == "hook":
        return run_hook(options.folder)
    # A pipe on Windows uses an old code page that can't print every character a record may hold.
    sys.stdout.reconfigure(encoding="utf-8")
    root = options.root.resolve()
    try:
        if options.command == "check":
            return run_check(root, options.folder)
        if options.command == "changed":
            paths = list_changed_paths(root, options.base)
        else:
            paths = expand_paths(root, options.paths)
        covering = find_covering(read_decisions(root, options.folder), paths)
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 1
    print(describe_decisions(covering) or "No recorded decision covers these files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Check that a pull request says what it did to the system map and to the decisions it touches.

    python -m living_docs.pr_check (--event FILE | --body-file FILE) [--base REF]

Every body needs a `map:` line, and a body whose files are covered by a decision record also needs
a `decisions:` line. "no change" is a fine answer to both, because the line is there to make the
author look. The check reads only that a line exists, so a reviewer judges whether it's true.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from living_docs import decisions

HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
# People and agents write the line as a quote, a list item, a checkbox or a heading, so all pass.
LINE_OPENING = (
    r"^[ \t]*(?:>[ \t]*)*(?:(?:[-*+]|\d+[.)])[ \t]+)?(?:\[[ xX]\][ \t]+)?(?:#{1,6}[ \t]+)?"
)
MISSING_MAP = (
    "The PR body has no map: line. Add a line that starts with \"map:\" and says what changed on "
    "the system map, or \"map: no change\"."
)
MISSING_DECISIONS = (
    "This PR changes files that recorded decisions cover, and its body has no decisions: line. Add "
    "\"decisions: no change\" if it keeps to them, or name the record it adds. They are: {records}"
)


def has_line(label: str, body: str) -> bool:
    """Say whether the body has a line with this label and something after the colon.

    HTML comments don't count, because a pull request template often explains the line in one.
    """
    line_pattern = re.compile(
        LINE_OPENING + rf"(?:\*\*|__)?`?{label}`?(?:\*\*|__)?[ \t]*:(?=[^\n]*[^\s*_`])",
        re.IGNORECASE | re.MULTILINE,
    )
    return bool(line_pattern.search(HTML_COMMENT.sub("", body)))


def find_problems(body: str, covering: list[decisions.Decision]) -> list[str]:
    """Return one message for each line the body is missing."""
    problems = []
    if not has_line("map", body):
        problems.append(MISSING_MAP)
    if covering and not has_line("decisions", body):
        records = ", ".join(decision.record_path for decision in covering)
        problems.append(MISSING_DECISIONS.format(records=records))
    return problems


def read_body(options: argparse.Namespace) -> str:
    """Return the body from a GitHub event file, or from a plain text file on any other host."""
    if options.body_file:
        return options.body_file.read_text(encoding="utf-8-sig")
    event = json.loads(options.event.read_text(encoding="utf-8"))
    # GitHub sends an empty body as null and keeps CRLF line endings.
    body = (event.get("pull_request") or {}).get("body") or ""
    return body.replace("\r\n", "\n")


def build_parser() -> argparse.ArgumentParser:
    """Build the command line: where the body is, and what the branch is compared with."""
    parser = argparse.ArgumentParser(prog="python -m living_docs.pr_check")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--event", type=Path, help="GitHub's event file, $GITHUB_EVENT_PATH")
    source.add_argument("--body-file", type=Path, help="a text file that holds the body")
    parser.add_argument("--base", default="origin/main", help="what the branch is compared with")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="the repo to look in")
    parser.add_argument("--folder", default=decisions.DEFAULT_FOLDER,
                        help="the decision records, from the root")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Print what the body is missing, and return 1 when anything is or git can't answer."""
    options = build_parser().parse_args(argv)
    root = options.root.resolve()
    try:
        body = read_body(options)
        changed_paths = decisions.list_changed_paths(root, options.base)
        records = decisions.read_decisions(root, options.folder)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"pr_check: {error}", file=sys.stderr)
        return 1
    problems = find_problems(body, decisions.find_covering(records, changed_paths))
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

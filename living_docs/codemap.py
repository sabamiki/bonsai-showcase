"""Write a code map: the Python modules with their public functions, classes and commands.

    python -m living_docs.codemap [--root FOLDER] [--config living-docs.toml] [--check]

The map is built from docstrings, so an agent can find the right file before it greps, and
`--check` exits 1 when the page is stale. It proves that the page matches the docstrings, and it
can't tell whether a docstring still matches its code. The settings are described in README.md.
"""
from __future__ import annotations

import argparse
import ast
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from living_docs.repo_files import list_repo_files

MAIN_GUARDS = ("__name__ == '__main__'", '__name__ == "__main__"')
DEFAULT_CONFIG = "living-docs.toml"
DEFAULT_OUTPUT = "docs/codemap.md"
SOURCE_FOLDER = "src"


@dataclass(frozen=True)
class MappedFolder:
    """Hold one code folder, or a single file, and the section name it gets on the map."""

    path: str
    section: str


@dataclass(frozen=True)
class MapSettings:
    """Hold what the map covers, where the page goes and which paths are left out on purpose."""

    root: Path
    title: str
    output: str
    folders: tuple[MappedFolder, ...]
    skip: tuple[str, ...]


@dataclass(frozen=True)
class Definition:
    """Hold one public function or class and the summary from its docstring."""

    name: str
    is_class: bool
    summary: str


@dataclass
class Module:
    """Hold one module: its path, its summary, its public definitions and how it runs."""

    path: str
    summary: str
    definitions: list[Definition] = field(default_factory=list)
    command: str = ""


def clean_path(written_path: str) -> str:
    """Return a path from the config the way git writes it, so `./orders/` becomes `orders`."""
    return Path(written_path.replace("\\", "/")).as_posix()


def read_settings(root: Path, config_name: str) -> MapSettings:
    """Read the `[codemap]` table of the config file, and raise ValueError when a key is missing."""
    config = tomllib.loads((root / config_name).read_text(encoding="utf-8-sig"))
    try:
        table = config["codemap"]
        folders = tuple(
            MappedFolder(clean_path(folder["path"]), folder["section"])
            for folder in table["folders"]
        )
    except KeyError as error:
        raise ValueError(f"{config_name} has no {error} key") from error
    except TypeError as error:
        raise ValueError(f"{config_name}: each folder needs its own table, with a path and a "
                         "section") from error
    return MapSettings(
        root=root,
        title=table.get("title", "The code map"),
        output=table.get("output", DEFAULT_OUTPUT),
        folders=folders,
        skip=tuple(clean_path(path) for path in table.get("skip", [])),
    )


def is_under(path: str, folder: str) -> bool:
    """Say whether a path is the folder itself or something inside it, where `.` is the root."""
    return folder in (".", path) or path.startswith(folder + "/")


def list_python_files(settings: MapSettings) -> list[str]:
    """Return the Python files git knows, without skipped ones and ones in a hidden folder.

    A file git ignores would go on one computer's page and make the check fail everywhere else.
    """
    return [
        path for path in list_repo_files(settings.root)
        if path.endswith(".py")
        and not any(part.startswith(".") for part in path.split("/"))
        and not any(is_under(path, skipped) for skipped in settings.skip)
    ]


def find_config_problems(settings: MapSettings) -> list[str]:
    """Return a message for each listed folder with no code and each code folder nobody listed.

    Without this a new package stays off the map, and nothing on the page says so.
    """
    shown_paths = list_python_files(settings)
    problems = [
        f"{folder.path} is listed in the config but has no Python files the map can show"
        for folder in settings.folders
        if not any(is_under(shown_path, folder.path) for shown_path in shown_paths)
    ]
    unlisted = set()
    for shown_path in shown_paths:
        if not any(is_under(shown_path, folder.path) for folder in settings.folders):
            parent = Path(shown_path).parent.as_posix()
            unlisted.add(shown_path if parent == "." else f"{parent}/")
    problems += [f"{path} has Python code but is neither listed nor skipped"
                 for path in sorted(unlisted)]
    return problems


def summarize(docstring: str | None) -> str:
    """Return a docstring's first paragraph on one line, or an empty string when there's none."""
    if not docstring:
        return ""
    summary = " ".join(docstring.strip().split("\n\n")[0].split())
    # A paragraph that ends on a colon introduces a list below it, so keep only its full sentences.
    if summary.endswith(":") and ". " in summary:
        summary = summary[: summary.rindex(". ") + 1]
    return summary


def is_public(node: ast.stmt) -> bool:
    """Say whether a top-level statement is a function or class meant for other modules."""
    kinds = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    return isinstance(node, kinds) and not node.name.startswith("_")


def has_main_guard(tree: ast.Module) -> bool:
    """Say whether a module has a top-level `if __name__ == "__main__":` block."""
    return any(
        isinstance(node, ast.If) and ast.unparse(node.test) in MAIN_GUARDS for node in tree.body
    )


def find_command(shown_path: str, tree: ast.Module) -> str:
    """Return the `python -m` command that runs a module, or an empty string when it doesn't run."""
    parts = Path(shown_path).with_suffix("").parts
    # Code under a src/ folder is imported from there, so the command starts after it.
    if SOURCE_FOLDER in parts[:-1]:
        parts = parts[parts.index(SOURCE_FOLDER) + 1:]
    if parts == ("__main__",):
        return ""
    if parts[-1] == "__main__":
        return "python -m " + ".".join(parts[:-1])
    if has_main_guard(tree):
        return "python -m " + ".".join(parts)
    return ""


def read_module(settings: MapSettings, shown_path: str) -> Module:
    """Read one module's docstrings and public definitions, without importing it."""
    try:
        source = (settings.root / shown_path).read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError(f"{shown_path} isn't saved as UTF-8") from error
    tree = ast.parse(source, filename=shown_path)
    definitions = [
        Definition(node.name, isinstance(node, ast.ClassDef), summarize(ast.get_docstring(node)))
        for node in tree.body
        if is_public(node)
    ]
    summary = summarize(ast.get_docstring(tree))
    return Module(shown_path, summary, definitions, find_command(shown_path, tree))


def make_sort_key(shown_path: str) -> tuple[str, int, str]:
    """Return a key that sorts by folder, with its __init__.py and __main__.py first."""
    leading = ("__init__.py", "__main__.py")
    path = Path(shown_path)
    rank = leading.index(path.name) if path.name in leading else len(leading)
    return path.parent.as_posix(), rank, shown_path


def read_folder(settings: MapSettings, folder: MappedFolder) -> list[Module]:
    """Read every module in a folder, leaving out one with nothing to say about it."""
    paths = [path for path in list_python_files(settings) if is_under(path, folder.path)]
    modules = [read_module(settings, path) for path in sorted(paths, key=make_sort_key)]
    return [module for module in modules if module.summary or module.definitions or module.command]


def render_definition(definition: Definition) -> str:
    """Return one list line for a function or a class."""
    shown_name = f"`{definition.name}`" if definition.is_class else f"`{definition.name}()`"
    if not definition.summary:
        return f"- {shown_name}"
    return f"- {shown_name}: {definition.summary}"


def render_module(module: Module) -> list[str]:
    """Return the lines for one module: a heading, its summary, how it runs and its definitions."""
    lines = [f"### `{module.path}`", ""]
    if module.summary:
        lines += [module.summary, ""]
    if module.command:
        lines += [f"Runs as `{module.command}`.", ""]
    if module.definitions:
        lines += [render_definition(definition) for definition in module.definitions]
        lines.append("")
    return lines


def render_commands(modules: list[Module]) -> list[str]:
    """Return the section that lists every command, or nothing when no module runs."""
    lines = [
        f"- `{module.command}`: {module.summary}".removesuffix(": ")
        for module in modules
        if module.command
    ]
    return ["## Commands", "", *lines, ""] if lines else []


def render_codemap(settings: MapSettings) -> str:
    """Build the whole page as markdown, in the same order every time.

    The page has no totals, because a line that every code change rewrites is one that two open
    pull requests conflict on, or merge into a wrong number.
    """
    folders = {folder: read_folder(settings, folder) for folder in settings.folders}
    lines = [
        f"# {settings.title}",
        "",
        "Generated by `python -m living_docs.codemap` from the docstrings. Don't edit it by hand:",
        "change the docstrings and run the command again.",
        "",
    ]
    lines += render_commands([module for modules in folders.values() for module in modules])
    for folder, modules in folders.items():
        lines += [f"## `{folder.path}` ({folder.section})", ""]
        for module in modules:
            lines += render_module(module)
    return "\n".join(lines).rstrip("\n") + "\n"


def build_parser() -> argparse.ArgumentParser:
    """Build the command line: write the map, or only check that it's current."""
    parser = argparse.ArgumentParser(prog="python -m living_docs.codemap")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="the repo to map")
    parser.add_argument("--config", default=DEFAULT_CONFIG, help="the config file, from the root")
    parser.add_argument("--check", action="store_true", help="exit 1 when the page is stale")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Write or check the map, and return 1 when the config or the page needs a fix."""
    options = build_parser().parse_args(argv)
    try:
        settings = read_settings(options.root.resolve(), options.config)
        problems = find_config_problems(settings)
        codemap = "" if problems else render_codemap(settings)
    except (OSError, RuntimeError, SyntaxError, ValueError) as error:
        problems = [f"codemap: {error}"]
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    output_path = settings.root / settings.output
    if options.check:
        current = output_path.read_text(encoding="utf-8") if output_path.exists() else ""
        if current == codemap:
            return 0
        print(f"{settings.output} is stale. Run `python -m living_docs.codemap`.", file=sys.stderr)
        return 1
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(codemap, encoding="utf-8", newline="\n")
    print(f"Wrote {settings.output}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

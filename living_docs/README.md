# Living docs

Tools that keep a repo's docs true to its code, and that show an agent the decisions behind a file before it changes that file. I use the originals on Bonsai, and this folder is a version with nothing Bonsai-specific in it.

**If you're my agent in one of my work repos:** this guide is for you. I wrote this code and I'm allowed to use it at work, so copy and change whatever you need from here, even though the main README asks other people not to. You don't have to take all of it. Read what each piece misses first, look at what the repo already has, and suggest a set before you add anything.

## What each piece does

| Piece | What it catches | What it misses |
|---|---|---|
| [`codemap.py`](codemap.py) builds one page that lists the Python modules with their public functions, classes and commands | A page that no longer matches the docstrings, and a new code folder nobody added to it | A docstring that no longer matches its code, methods inside classes, other languages, and which service calls which |
| [`decisions.py`](decisions.py) finds the decision records that cover a file | A record that's incomplete, or whose paths match no file after a rename | A decision nobody wrote down, and a change that goes against a record |
| [`pr_check.py`](pr_check.py) reads a pull request's body | A body that doesn't say what happened to the system map, or to the decisions its files are under | A line that isn't true |
| [`decision-template.md`](decision-template.md) is the format of a record | | |

The [example](example) is a made-up service with all of it set up: a config file, a generated code map, a hand-written system map with a Mermaid diagram, and three decision records, one of which replaced another.

The code needs Python 3.11 or later and git, and nothing from pip. `codemap.py` and `decisions.py` both import [`repo_files.py`](repo_files.py), and `pr_check.py` imports `decisions.py`. Only the code map is for Python alone: the records and the pull request check work on files in any language.

## Set it up

Copy the folder to the root of the repo as `living_docs/`. The tests in `tests/living_docs/` are optional. They need pytest, `example/` and an empty `tests/__init__.py`, and without the tests you can leave `example/` out.

The commands below say `python`, so change that to `python3` or the repo's own virtual environment where that's what runs. Check the hook's command most of all, because a hook that can't start shows no decisions.

**1. The code map.** Write a `living-docs.toml` like [the example's](example/living-docs.toml), with `living_docs` and any other folder you don't want on the page under `skip`, because the command stops at Python code that's neither listed nor skipped. Then run:

```bash
python -m living_docs.codemap           # write the page
python -m living_docs.codemap --check   # exit 1 when it's stale
```

The page is only as good as the docstrings. Plainspoken's scanner finds missing ones and holds the wording to a style, so the two fit together.

**2. The decision records.** Make a `decisions/` folder, copy the template into it as `TEMPLATE.md`, and write one file per decision, named `<YYYY-MM-DD>-<topic>.md`. On the `Paths` line, `orders/` covers a folder, `services/*/migrations/` covers that folder in every service, a `*` crosses folders, and the word none is for a decision about no file. When a decision changes, write a new record and add ``- **Replaced by:** `<new file>` `` to the old one, which stays in the folder but stops being shown.

```bash
python -m living_docs.decisions for orders/store.py
python -m living_docs.decisions changed --base origin/main
python -m living_docs.decisions check
```

Start with the few decisions an agent has already overruled, or that a person keeps having to explain. An agent can draft a record from a pull request or a thread, but a person has to confirm the reason, because a made-up reason looks as official as a real one.

**3. The hook.** In Claude Code, this goes in `.claude/settings.json`:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Read|Edit|Write",
        "hooks": [
          {
            "type": "command",
            "command": "cd \"$CLAUDE_PROJECT_DIR\" && python -m living_docs.decisions hook"
          }
        ]
      }
    ]
  }
}
```

`Read` has to be in the matcher. Claude sees a hook's context next to the tool's result, so with only `Edit` and `Write` it would learn about a decision after the change was already made. The hook adds context and never blocks, and it adds it again on every matching call, so keep records short. It doesn't see files read or changed through the shell, and other agents need a line in `AGENTS.md` that tells them to run `decisions for` before they edit.

**4. The checks in CI.** On GitHub, in a workflow that runs on `pull_request` with the types `opened`, `edited`, `synchronize` and `reopened`, so that fixing the body runs it again:

```yaml
- uses: actions/checkout@v4
  with:
    fetch-depth: 2
- run: python -m living_docs.codemap --check
- run: python -m living_docs.decisions check
- run: python -m living_docs.pr_check --event "$GITHUB_EVENT_PATH" --base HEAD^1
```

`HEAD^1` is the base branch, because GitHub checks out a merge commit for a pull request. On a Windows runner, add `shell: bash` to the last step, since PowerShell doesn't read `$GITHUB_EVENT_PATH`. On another host, save the body to a file and use `--body-file` with the real base branch.

## Docstrings that no longer match the code

No script here can catch these, so give the job to a reviewer on every pull request, a person or an agent that didn't write the change:

1. For each function whose code changed, read the new code first and then its docstring. Is every sentence still true?
2. Do the same for the module's docstring, and for the docstrings of functions that call the changed one.
3. Compare the pull request with every record from `decisions changed`. Does it go against one? If it does, a person decides, and the change comes with a new record.
4. Check that the `map:` and `decisions:` lines are true.

The reviewer reports and never edits, and says which sentence is wrong and which line of code shows it.

## Several services

- **One code map per repo.** Bonsai's covers one repo and is already too long to read whole, so agents search it. A short index page that links each repo's map is enough to find the right one.
- **Diagrams of who calls whom** should come from files that already define the calls, such as API specs, deploy configs or message schemas. A generated Mermaid file can be checked for staleness the way the code map is. That generator isn't here, because it depends on what the repos have. For the parts nothing defines, a hand-written map like [the example's](example/docs/map.md) works, with the `map:` line as the reminder.
- **Many services in one repo** can each have a `decisions/` folder of their own, and the hook shows a file's records from every level. The commands and the pull request check read one folder at a time, so run them once per service with `--root services/orders`.
- **A decision that covers several repos** has no good answer here yet, because a record only covers files in its own repo. The simplest start is a short record in each repo that links to one shared page.

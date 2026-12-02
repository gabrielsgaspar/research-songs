---
id: "0014"
title: ty checks types in CI, against a baseline of old errors
status: accepted
date: 2026-12-02
supersedes: null
---

# ty checks types in CI, against a baseline of old errors

## Context

CI ran ruff and pytest only. No tool checked types. Agents write much of the code, and their common mistakes are type mistakes: a value that can be `None`, a wrong argument type, a wrong callback signature. pytest finds these only when a test reaches the line. AGENTS.md says to fix a repeated mistake with a check, not a sentence.

ty 1.0 came out on 2026-12-01. It is a type checker from Astral, who also make uv and ruff. It checks all of `src/` and `tests/` in a few seconds. Its first run on this repository found 480 diagnostics. Two were wrong annotations. They are fixed in the same pull request as this decision. Most of the others are values that can be `None` and gaps in the pandas and duckdb type stubs. They do not cause wrong results.

## Decision

1. `ty` is a dev dependency. `uv run ty check` runs in the `test` job of `.github/workflows/ci.yml`, in the verify step of `agent-build.yml` and in the check step of `weekly-learner.yml`. The builder and the learner may run `uv run ty ...`.
2. ty checks `src/` and `tests/` for Linux, the platform of CI. The configuration is `[tool.ty]` in `pyproject.toml`.
3. `ty-baseline.json` lists the errors that existed on 2026-12-02. `uv run ty check` fails only on errors that are not in it. The baseline matches an error by file, rule and columns, not by line number, so an edit in another part of a file does not break it.
4. A new error is fixed in the code. Nobody adds it to the baseline or hides it with a `# ty: ignore` comment without a reason in the pull request. Only a person updates the baseline (`uv run ty check --update-baseline`), in its own pull request.

## Consequences

- An edit to a line that holds an old error can change its columns. Then ty reports that error as new, and the author fixes it. The baseline gets smaller over time.
- The baseline is a preview feature of ty 1.0. `uv.lock` pins the ty version, so a new ty version arrives only through a pull request that changes the lock file. That pull request may have to update the baseline.
- ty checks for Linux. On Windows, `uv run ty check` gives the same result as CI.
- A branch that started before this decision gets the ty check when it merges `main`. It fails only if it adds new type errors.

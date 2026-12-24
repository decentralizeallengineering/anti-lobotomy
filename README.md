![anti-lobotomy](docs/banner.gif)

# anti-lobotomy

Read-only audit of a Claude Code setup: output limits, early compaction, hooks that change requests, cut files.

The number in the picture: the audit of the made-up setup in `examples/demo`: eight findings, one of them a file read limit of 12,000 tokens where the default is 25,000.

Python 3.9+. Apache-2.0.

## Purpose

A long-running agent can be limited without anyone noticing: output caps lowered, an early compaction trigger, a hook that
rewrites its requests or feeds it a truncated file, subagents forced to a small model, rule files too long to follow.
`anti-lobotomy audit` reads your Claude Code config directory and recent transcripts and prints one ranked markdown
report. It only reads; it changes nothing, makes no network calls and runs no hook. Python 3.9+, standard library only.

## Try it

```console
$ git clone https://github.com/decentralizeallengineering/anti-lobotomy && cd anti-lobotomy
$ python3 -m anti_lobotomy audit --claude-dir examples/demo | grep -F '**'
1. **[HIGH] PreToolUse hook rewrite.py rewrites tool input** (hooks)
2. **[HIGH] Bash output cap (characters) lowered to 12000** (settings)
3. **[HIGH] read cap (tokens) lowered to 12000** (settings)
4. **[HIGH] SessionStart hook inject.py injects truncated text** (hooks)
5. **[HIGH] reply output cap (tokens) lowered to 16000** (settings)
6. **[MEDIUM] autocompact fires at 100,000 of a 200,000-token window (50%)** (settings)
7. **[MEDIUM] every subagent is forced to 'sonnet'** (settings)
8. **[MEDIUM] model 'claude-opus-4-6' runs without the 1M window** (settings)
```

Without `grep` each finding also has its evidence and a fix.

## Quick start

Ubuntu and Debian refuse `pip install` outside a virtual environment. There, first run `sudo apt install git python3-venv && python3 -m venv .venv && . .venv/bin/activate`.

    pip install git+https://github.com/decentralizeallengineering/anti-lobotomy
    anti-lobotomy audit                      # reads ~/.claude, last 7 days
    anti-lobotomy audit --days 30 > audit.md

Without installing: `python3 -m anti_lobotomy audit`. Run the tests with `python3 -m pytest`.

## The audit command

    anti-lobotomy audit [--claude-dir DIR] [--days N]

`--claude-dir` defaults to `$CLAUDE_CONFIG_DIR`, then `~/.claude`. `--days` is the transcript window (default 7).
It exits 2 if the directory does not exist. The report has a ranked findings list (high, medium, low), a table of the
hooks it found, and a per-project table (compactions per day, truncated reads, alarm words per 1,000 assistant words,
rule words, subagent turns by model).

What it checks:

- Settings (`settings.json`, then `settings.local.json`; later keys win, `env` is merged):
  - `CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS`, `BASH_MAX_OUTPUT_LENGTH` or `CLAUDE_CODE_MAX_OUTPUT_TOKENS` set below the
    program defaults (25,000 tokens, 30,000 characters, 32,000 tokens): high.
  - A model that runs with a 200,000-token window although Claude Code offers 1,000,000: medium. A model name the
    documentation does not cover is reported as `unknown`: low.
  - An autocompact trigger (`autoCompactWindow`, `CLAUDE_CODE_AUTO_COMPACT_WINDOW`, or `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE`)
    under 80% of the window: medium. Under 100,000 of 200,000 or 400,000 of 1,000,000: high.
  - `CLAUDE_CODE_SUBAGENT_MODEL` with `CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1`, which puts every subagent on one model: medium.
    Without the second it is only the default: low.
- Hooks (static reading of the script each hook command names; nothing is executed):
  - A `PreToolUse` script containing `updatedInput`, which changes the agent's request without telling it: high.
  - A `SessionStart` script that looks like it slices a file before injecting it (`[-3000:]`, `head -c`, `truncate`,
    `CAP`, `MAX_BYTES` ...): high.
- Transcripts (`projects/*/*.jsonl` and their subagent files in the window):
  - More than 3 compactions per day in a project (medium, high above 8).
  - Five or more truncated or partial file reads (medium, high at 20).
  - Subagent turns mostly on `sonnet` or `haiku`: low, as information.
  - A rate of alarm words (blocked, never, leak, hold, P0, guard, alarm, UNVERIFIED) above 5 per 1,000 assistant words
    (medium, high above 8), counted only when there are at least 500 assistant words.
  - More than 8,000 words of `CLAUDE.md` rules on the path from the user file down to the project folder (medium, high
    above 20,000).

## Also here

| folder | what it does |
|---|---|
| [`autocontext`](autocontext) | Reads the same transcripts and picks the context window and compaction threshold from measured cost, with the evidence. |

## Limits

- Heuristics, not proof. A flagged hook may be fine; a clean report does not show the setup is healthy.
- The hook check is a text pattern over the script file only. A hook that is a shell one-liner or a binary is listed but
  not analysed, and a script
  over 400,000 bytes is listed, and only the first 400,000 bytes are read.
- Truncation and compaction counts rely on markers in transcripts. They are tested on a recording from Claude Code
  2.1.357 (`tests/fixtures`). A release that marks them differently will produce undercounts.
- Model and alarm-word counts are per project folder and per window; a short window gives noisy numbers.
- Window sizes are a fixed table in `anti_lobotomy/windows.py`, taken from the
  [Claude Code documentation](https://code.claude.com/docs/en/model-config) on 2026-12-23. The cap defaults are fixed in
  `settings.py`. Both need an update when Claude Code changes.
- Plugin, managed and project-level settings files other than the two named above are not read.
- It does not look at the content of your rules beyond their length.

## License

Apache-2.0, see `LICENSE` and `NOTICE`.

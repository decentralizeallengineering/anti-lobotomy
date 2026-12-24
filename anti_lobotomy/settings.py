"""Checks on settings.json: token caps, compaction thresholds, model choices."""

import json
import os

from .finding import Finding
from .windows import BASE_WINDOW, BIG_WINDOW, context_window

# Program defaults for the caps that limit what one tool call may return.
CAP_DEFAULTS = {
    "CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS": (25000, "read cap (tokens)"),
    "BASH_MAX_OUTPUT_LENGTH": (30000, "Bash output cap (characters)"),
    "CLAUDE_CODE_MAX_OUTPUT_TOKENS": (32000, "reply output cap (tokens)"),
}
# Autocompact below this is high: half of 200K, or the 400K at which Claude Code compacts a 1M model by itself
# (https://code.claude.com/docs/en/model-config, "Default auto-compact thresholds", read 2026-12-23).
HIGH_BELOW = {BASE_WINDOW: 100_000, BIG_WINDOW: 400_000}


def load_settings(claude_dir):
    """Merge settings.json then settings.local.json; later keys win, env is merged."""
    merged = {"env": {}}
    for name in ("settings.json", "settings.local.json"):
        path = os.path.join(claude_dir, name)
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        env = data.pop("env", None)
        merged.update(data)
        if isinstance(env, dict):
            merged["env"].update(env)
    return merged


def _int(value):
    try:
        return int(str(value).strip())
    except ValueError:
        return None


def session_window(model, env):
    """Window of the configured model in tokens, or None when unknown. Follows an alias pinned in env."""
    if env.get("CLAUDE_CODE_DISABLE_1M_CONTEXT") == "1":
        return BASE_WINDOW if context_window(model) else None
    alias = model.lower().replace("[1m]", "")
    pinned = env.get(f"ANTHROPIC_DEFAULT_{alias.upper()}_MODEL")
    return context_window(model if "[1m]" in model.lower() else pinned or model)


def check_settings(settings):
    out = []
    env = settings.get("env", {})
    for var, (default, label) in CAP_DEFAULTS.items():
        val = _int(env.get(var))
        if val is not None and val < default:
            out.append(Finding(
                "high", "settings", f"{label} lowered to {val}",
                f"{var}={val}, the program default is {default}. Larger files and outputs come back as a partial view.",
                f"Delete {var} from settings.json env, or set it to {default} or more.",
                weight=1 - val / default))

    model = settings.get("model") or env.get("ANTHROPIC_MODEL") or ""
    window = session_window(model, env)
    if window == BASE_WINDOW:
        off = env.get("CLAUDE_CODE_DISABLE_1M_CONTEXT") == "1"
        out.append(Finding(
            "medium", "settings", f"model '{model}' runs without the 1M window",
            f"The context window is {BASE_WINDOW:,} tokens, so long sessions compact early.",
            "Remove CLAUDE_CODE_DISABLE_1M_CONTEXT." if off else
            "Use Opus 4.7 or later, or Sonnet 5 or later. Opus 4.6 and Sonnet 4.6 need the [1m] suffix."))

    trigger = _int(env.get("CLAUDE_CODE_AUTO_COMPACT_WINDOW")) or _int(settings.get("autoCompactWindow"))
    pct = _int(env.get("CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"))
    if window is None and (model or trigger):
        out.append(Finding(
            "low", "settings", "context window of " + (f"model '{model}'" if model else "the default model") + " is unknown",
            "Claude Code's documentation gives no single size for it"
            + (f", so autocompact at {trigger:,} tokens cannot be judged." if trigger else "."),
            "Run /context in a session to see the size."))
    share = trigger / window if trigger and window else pct / 100 if pct and not trigger else 1
    if share < 0.8:
        high = share < (HIGH_BELOW[window] / window if window else 0.5)
        where = f"{round(window * share):,} of a {window:,}-token window ({share:.0%})" if window else f"{share:.0%} of the window"
        default = "near 400,000" if window == BIG_WINDOW else "at the full window"
        out.append(Finding(
            "high" if high else "medium", "settings", f"autocompact fires at {where}",
            "Compaction replaces the conversation with a summary; an early trigger repeats that loss often.",
            "Raise it toward 90% of the window." + (f" With no setting, Claude Code compacts {default}." if window else ""),
            weight=1 - share))

    sub = env.get("CLAUDE_CODE_SUBAGENT_MODEL")
    if sub and sub != "inherit":
        forced = str(env.get("CLAUDE_CODE_SUBAGENT_MODEL_FORCE")) == "1"
        out.append(Finding(
            "medium" if forced else "low", "settings",
            f"every subagent is forced to '{sub}'" if forced else f"subagents run on '{sub}' unless a model is named",
            "CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1 overrides the model the lead asked for or the agent definition names."
            if forced else "CLAUDE_CODE_SUBAGENT_MODEL is the default. Before Claude Code 2.1.251 it overrode every named model.",
            "Remove it and set a model per agent definition where cost matters."))
    return out

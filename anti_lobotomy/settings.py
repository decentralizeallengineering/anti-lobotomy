"""Checks on settings.json: token caps, compaction thresholds, model choices."""

import json
import os

from .finding import Finding

# Program defaults for the caps that limit what one tool call may return.
CAP_DEFAULTS = {
    "CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS": (25000, "read cap (tokens)"),
    "BASH_MAX_OUTPUT_LENGTH": (30000, "Bash output cap (characters)"),
    "CLAUDE_CODE_MAX_OUTPUT_TOKENS": (32000, "reply output cap (tokens)"),
}
BASE_WINDOW = 200_000
BIG_WINDOW = 1_000_000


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


def context_window(model):
    """Context window implied by a model string; the 1M window needs an explicit [1m] suffix."""
    return BIG_WINDOW if model and "1m" in model.lower() else BASE_WINDOW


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
    window = context_window(model)
    if model and window == BASE_WINDOW:
        out.append(Finding(
            "medium", "settings", f"model '{model}' runs without the 1M window",
            f"The context window is {BASE_WINDOW:,} tokens, so long sessions compact early.",
            "Use a model name with the [1m] suffix (for example 'opus[1m]') if your plan allows it."))

    trigger = _int(settings.get("autoCompactWindow")) or _int(env.get("CLAUDE_CODE_AUTO_COMPACT_WINDOW"))
    pct = _int(env.get("CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"))
    if trigger is None and pct is not None:
        trigger = window * pct // 100
    if trigger is not None:
        share = trigger / window
        if share < 0.8:
            sev = "high" if share < 0.5 else "medium"
            out.append(Finding(
                sev, "settings", f"autocompact fires at {trigger:,} of a {window:,}-token window ({share:.0%})",
                "Compaction replaces the conversation with a summary; an early trigger repeats that loss often.",
                f"Raise autoCompactWindow toward {int(window * 0.9):,}, or remove it to use the default.",
                weight=1 - share))

    sub = env.get("CLAUDE_CODE_SUBAGENT_MODEL")
    if sub:
        out.append(Finding(
            "medium", "settings", f"every subagent is forced to '{sub}'",
            "CLAUDE_CODE_SUBAGENT_MODEL overrides the model the lead asked for or the agent definition names.",
            "Remove CLAUDE_CODE_SUBAGENT_MODEL and set a model per agent definition where cost matters."))
    return out

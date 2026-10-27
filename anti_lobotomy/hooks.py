"""Hook inventory and static checks on the scripts the hooks run."""

import os
import re
import shlex

from .finding import Finding

TRUNCATION = re.compile(
    r"\[\s*-\s*(?:\d[\d_]{2,}|[A-Za-z_]{3,})\s*:\s*\]"  # text[-3000:]
    r"|\[\s*:\s*(?:\d[\d_]{2,}|[A-Z_]{3,})\s*\]"  # text[:LIMIT]
    r"|\b(?:head|tail)\s+-[cn]\b"
    r"|truncat|\bCAP\b|MAX_(?:BYTES|CHARS)")
MAX_SCRIPT_BYTES = 400_000


def _script_text(command):
    """Return (path, text) for the first token of a hook command that is a readable script."""
    try:
        parts = shlex.split(command)
    except ValueError:
        parts = command.split()
    for part in parts:
        path = os.path.expanduser(os.path.expandvars(part))
        if part.startswith("-") or not os.path.isfile(path):
            continue
        try:
            with open(path, "rb") as fh:
                raw = fh.read(MAX_SCRIPT_BYTES)
        except OSError:
            continue
        if b"\0" in raw[:2048]:  # an interpreter or other binary, not a script
            continue
        return path, raw.decode("utf-8", "ignore")
    return None, ""


def list_hooks(settings):
    """Flat list of dicts: event, matcher, command, script, text."""
    rows = []
    hooks = settings.get("hooks")
    if not isinstance(hooks, dict):
        return rows
    for event, groups in hooks.items():
        for group in groups if isinstance(groups, list) else []:
            if not isinstance(group, dict):
                continue
            for hook in group.get("hooks", []):
                command = hook.get("command", "") if isinstance(hook, dict) else ""
                if not command:
                    continue
                path, text = _script_text(command)
                rows.append({"event": event, "matcher": group.get("matcher", "") or "*",
                             "command": command, "script": path, "text": text})
    return rows


def check_hooks(rows):
    out = []
    for row in rows:
        name = os.path.basename(row["script"] or row["command"].split()[0] if row["command"] else "?")
        if row["event"] == "PreToolUse" and "updatedInput" in row["text"]:
            out.append(Finding(
                "high", "hooks", f"PreToolUse hook {name} rewrites tool input",
                f"{name} returns updatedInput for matcher '{row['matcher']}', so the agent's command or subagent request "
                "is changed without the agent seeing it.",
                "Make the hook only allow or deny with a reason, so the agent learns what changed and can retry.",
                weight=1))
        if row["event"] == "SessionStart":
            hit = TRUNCATION.search(row["text"])
            if hit:
                out.append(Finding(
                    "high", "hooks", f"SessionStart hook {name} injects truncated text",
                    f"{name} contains '{hit.group(0).strip()}', which suggests it cuts a file before injecting it.",
                    "Inject a short complete summary, or the whole file, instead of a tail slice.",
                    weight=0.5))
    return out

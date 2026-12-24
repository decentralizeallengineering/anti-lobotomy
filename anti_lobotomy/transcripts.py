"""Per-project statistics from Claude Code transcript files (JSON lines)."""

import collections
import glob
import json
import os
import re
import time
from datetime import datetime

from .finding import Finding

ALARM_WORDS = ("blocked", "never", "leak", "hold", "P0", "guard", "alarm", "UNVERIFIED")
ALARM_RE = re.compile(r"\b(" + "|".join(ALARM_WORDS) + r")\b", re.IGNORECASE)
TRUNC_MARKERS = ("PARTIAL view", "exceeds maximum allowed tokens", "exceeds maximum allowed size")
BASH_MARKERS = ("Output too large", "Output truncated", "lines truncated")


class Project:
    def __init__(self, name):
        self.name = name
        self.files = 0
        self.cwd = None
        self.compactions = 0
        self.truncated_reads = 0
        self.truncated_bash = 0
        self.models = collections.Counter()  # subagent turns by model family
        self.assistant_words = 0
        self.alarm_hits = collections.Counter()
        self.rule_words = 0
        self.rule_files = []

    def alarm_density(self):
        return 1000.0 * sum(self.alarm_hits.values()) / max(1, self.assistant_words)


def _ts(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return None


def family(model):
    low = (model or "").lower()
    for fam in ("opus", "sonnet", "haiku"):
        if fam in low:
            return fam
    return "other" if low and low != "<synthetic>" else None


def _results(message):
    content = message.get("content")
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                yield json.dumps(block.get("content"))[:3000]


def _scan_file(path, sub, proj, cutoff):
    proj.files += 1
    saw_boundary, summaries = 0, 0
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if not isinstance(ev, dict):
                continue
            ts = _ts(ev.get("timestamp"))
            if ts is not None and ts < cutoff:
                continue
            if proj.cwd is None and isinstance(ev.get("cwd"), str):
                proj.cwd = ev["cwd"]
            if ev.get("type") == "system" and ev.get("subtype") == "compact_boundary":
                saw_boundary += 1
            if ev.get("isCompactSummary"):
                summaries += 1
            msg = ev.get("message") if isinstance(ev.get("message"), dict) else {}
            if ev.get("type") == "assistant":
                if sub:
                    fam = family(msg.get("model"))
                    if fam:
                        proj.models[fam] += 1
                elif isinstance(msg.get("content"), list):
                    for block in msg["content"]:
                        if isinstance(block, dict) and block.get("type") == "text":
                            text = block.get("text") or ""
                            proj.assistant_words += len(text.split())
                            for word in ALARM_RE.findall(text):
                                proj.alarm_hits[word.lower()] += 1
            # a read cut at the token cap says so only here, not in the text
            result = ev.get("toolUseResult")
            file = result.get("file") if isinstance(result, dict) else None
            cut = isinstance(file, dict) and file.get("truncatedByTokenCap")
            for text in _results(msg):
                if cut or any(m in text for m in TRUNC_MARKERS):
                    proj.truncated_reads += 1
                if any(m in text for m in BASH_MARKERS):
                    proj.truncated_bash += 1
    if not sub:
        # a boundary marker and its summary describe one compaction; count whichever is present
        proj.compactions += saw_boundary or summaries


def rule_files_for(cwd, claude_dir):
    """CLAUDE.md files that load for a session in cwd: the user file plus every ancestor directory."""
    found = []
    user = os.path.join(claude_dir, "CLAUDE.md")
    if os.path.isfile(user):
        found.append(user)
    cur = os.path.abspath(cwd) if cwd else None
    while cur:
        cand = os.path.join(cur, "CLAUDE.md")
        if os.path.isfile(cand) and cand not in found:
            found.append(cand)
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return found


def scan_projects(claude_dir, days=7, now=None):
    now = time.time() if now is None else now
    cutoff = now - days * 86400
    root = os.path.join(claude_dir, "projects")
    result = []
    for pdir in sorted(glob.glob(os.path.join(root, "*"))):
        if not os.path.isdir(pdir):
            continue
        proj = Project(os.path.basename(pdir))
        files = [(p, False) for p in glob.glob(os.path.join(pdir, "*.jsonl"))]
        files += [(p, True) for p in glob.glob(os.path.join(pdir, "*", "subagents", "*.jsonl"))]
        for path, sub in sorted(files):
            try:
                if os.path.getmtime(path) >= cutoff:
                    _scan_file(path, sub, proj, cutoff)
            except OSError:
                continue
        if not proj.files:
            continue
        proj.rule_files = rule_files_for(proj.cwd, claude_dir)
        for rf in proj.rule_files:
            try:
                with open(rf, encoding="utf-8", errors="ignore") as fh:
                    proj.rule_words += len(fh.read().split())
            except OSError:
                pass
        result.append(proj)
    return result


def check_projects(projects, days):
    out = []
    for p in projects:
        per_day = p.compactions / max(1, days)
        if per_day > 3:
            out.append(Finding(
                "high" if per_day > 8 else "medium", "transcripts",
                f"{p.name}: {per_day:.1f} compactions per day ({p.compactions} in {days} days)",
                "Each compaction keeps only a summary; details, orders and file contents are lost.",
                "Use the 1M window, raise the autocompact threshold, and keep durable facts in a short file the session re-reads.",
                weight=per_day))
        if p.truncated_reads >= 5:
            out.append(Finding(
                "high" if p.truncated_reads >= 20 else "medium", "transcripts",
                f"{p.name}: {p.truncated_reads} truncated or partial file reads",
                "The agent saw a part of those files, or was refused, and may have answered without the rest.",
                "Raise CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS, or split large files and read them by offset and limit.",
                weight=p.truncated_reads))
        total = sum(p.models.values())
        if total:
            low = (p.models["sonnet"] + p.models["haiku"]) / total
            if low > 0.5:
                mix = ", ".join(f"{k} {v}" for k, v in p.models.most_common())
                out.append(Finding(
                    "low", "transcripts", f"{p.name}: subagents mostly run on smaller models ({mix})",
                    "Subagent turns by model; analysis delegated to a smaller model may be shallower than the lead expects.",
                    "Name the model in the agent definition for audit and review work.",
                    weight=low))
        dens = p.alarm_density()
        if p.assistant_words >= 500 and dens > 5:
            top = ", ".join(f"{k} {v}" for k, v in p.alarm_hits.most_common(4))
            out.append(Finding(
                "high" if dens > 8 else "medium", "transcripts",
                f"{p.name}: {dens:.1f} alarm words per 1,000 assistant words ({top})",
                "A high rate of alarm vocabulary means the agent treats routine events as emergencies.",
                "Send routine success lines to a log, keep the alarm file for items a person must act on, and reword rules without emphasis.",
                weight=dens))
        if p.rule_words > 8000:
            out.append(Finding(
                "high" if p.rule_words > 20000 else "medium", "transcripts",
                f"{p.name}: {p.rule_words:,} words of CLAUDE.md rules on the path",
                "Files: " + ", ".join(p.rule_files) + ". Rules this long cannot all be followed, so the agent hedges.",
                "Cut to the rules that change behavior; move reference material to files read on demand.",
                weight=p.rule_words / 1000))
    return out

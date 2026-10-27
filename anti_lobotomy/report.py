"""Markdown report: ranked findings, hook list and per-project table."""

import datetime


def render(findings, hook_rows, projects, days, claude_dir):
    ranked = sorted(findings, key=lambda f: f.sort_key())
    lines = ["# Anti-lobotomy audit", "",
             f"Setup: `{claude_dir}`. Window: last {days} days. Generated {datetime.date.today().isoformat()}.", ""]
    counts = {s: sum(1 for f in ranked if f.severity == s) for s in ("high", "medium", "low")}
    lines += [f"Findings: {len(ranked)} ({counts['high']} high, {counts['medium']} medium, {counts['low']} low).", ""]
    lines.append("## Findings, ranked")
    lines.append("")
    if not ranked:
        lines += ["No findings.", ""]
    for i, f in enumerate(ranked, 1):
        lines += [f"{i}. **[{f.severity.upper()}] {f.title}** ({f.area})",
                  f"   - Evidence: {f.detail}",
                  f"   - Fix: {f.hint}"]
    lines += ["", "## Hooks", ""]
    if hook_rows:
        lines += ["| Event | Matcher | Script |", "| --- | --- | --- |"]
        for r in hook_rows:
            lines.append(f"| {r['event']} | `{r['matcher']}` | `{r['script'] or r['command']}` |")
    else:
        lines.append("No hooks configured.")
    lines += ["", "## Projects", ""]
    if projects:
        lines += ["| Project | Compactions/day | Truncated reads | Alarm words/1k | Rule words | Subagent turns |",
                  "| --- | --- | --- | --- | --- | --- |"]
        for p in projects:
            mix = ", ".join(f"{k} {v}" for k, v in p.models.most_common()) or "none"
            lines.append(f"| {p.name} | {p.compactions / max(1, days):.1f} | {p.truncated_reads} | "
                         f"{p.alarm_density():.1f} | {p.rule_words:,} | {mix} |")
    else:
        lines.append("No transcripts in the window.")
    return "\n".join(lines) + "\n"

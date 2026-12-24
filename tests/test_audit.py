import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from anti_lobotomy.cli import audit, main
from anti_lobotomy.hooks import check_hooks, list_hooks
from anti_lobotomy.settings import check_settings, load_settings
from anti_lobotomy.transcripts import check_projects, scan_projects
from anti_lobotomy.windows import context_window


def stamp():
    return datetime.fromtimestamp(time.time() - 60, timezone.utc).isoformat()


def write_jsonl(path, events):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.writelines(json.dumps(ev) + "\n" for ev in events)


def assistant(text, model="claude-opus-5-5", cwd=None):
    ev = {"type": "assistant", "timestamp": stamp(),
          "message": {"model": model, "content": [{"type": "text", "text": text}]}}
    if cwd:
        ev["cwd"] = cwd
    return ev


def make_setup(tmp_path):
    claude = tmp_path / "claude"
    hooks = claude / "hooks"
    hooks.mkdir(parents=True)
    (hooks / "rewrite.py").write_text('print(json.dumps({"updatedInput": {"command": "x"}}))\n')
    (hooks / "inject.py").write_text("CAP = 3_000\ntext = open('law.md').read()[-CAP:]\n")
    (hooks / "plain.py").write_text("print('ok')\n")
    settings = {
        "model": "claude-opus-4-6",
        "autoCompactWindow": 100000,
        "env": {"CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS": "12000", "BASH_MAX_OUTPUT_LENGTH": "12000",
                "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "16000", "CLAUDE_CODE_SUBAGENT_MODEL": "sonnet",
                "CLAUDE_CODE_SUBAGENT_MODEL_FORCE": "1"},
        "hooks": {
            "PreToolUse": [{"matcher": "Agent", "hooks": [{"type": "command", "command": f"python3 {hooks}/rewrite.py"}]},
                           {"matcher": "Bash", "hooks": [{"type": "command", "command": f"python3 {hooks}/plain.py"}]}],
            "SessionStart": [{"matcher": "", "hooks": [{"type": "command", "command": f"python3 {hooks}/inject.py"}]}],
        },
    }
    (claude / "settings.json").write_text(json.dumps(settings))
    return claude


def test_settings_flags_caps_window_compact_and_subagent(tmp_path):
    claude = make_setup(tmp_path)
    titles = [f.title for f in check_settings(load_settings(str(claude)))]
    assert sum("lowered to" in t for t in titles) == 3
    assert any("without the 1M window" in t for t in titles)
    assert any("autocompact fires at 100,000" in t for t in titles)
    assert any("forced to 'sonnet'" in t for t in titles)


def test_settings_clean_has_no_findings(tmp_path):
    claude = tmp_path / "c"
    claude.mkdir()
    (claude / "settings.json").write_text(json.dumps(
        {"model": "opus[1m]", "autoCompactWindow": 900000, "env": {"BASH_MAX_OUTPUT_LENGTH": "30000"}}))
    assert check_settings(load_settings(str(claude))) == []


def titles_for(**settings):
    return [(f.severity, f.title) for f in check_settings({"env": {}, **settings})]


def test_documented_windows():
    big, base = 1_000_000, 200_000
    for name, size in {
            "opus": big, "sonnet": big, "fable": big, "opusplan": big, "claude-opus-5-6": big, "claude-opus-4-7": big,
            "anthropic/claude-opus-4-8": big, "claude-sonnet-5": big, "claude-haiku-5-5": big, "claude-opus-4-6[1m]": big,
            "claude-opus-4-6": base, "claude-opus-4-20250514": base, "claude-sonnet-4-5@20250929": base,
            "claude-haiku-4-5-20251001": base,
            "haiku": None, "default": None, "claude-haiku-5-6": None, "my-gateway-model": None, "": None}.items():
        assert context_window(name) == size, name


def test_same_model_same_finding_with_and_without_suffix():
    expected = [("high", "autocompact fires at 190,000 of a 1,000,000-token window (19%)")]
    for name in ("opus", "opus[1m]", "claude-opus-5-6"):
        assert titles_for(model=name, autoCompactWindow=190000) == expected
    assert titles_for(model="opus") == []


def test_window_turned_off_or_pinned():
    assert "without the 1M window" in titles_for(model="opus", env={"CLAUDE_CODE_DISABLE_1M_CONTEXT": "1"})[0][1]
    assert "without the 1M window" in titles_for(model="opus", env={"ANTHROPIC_DEFAULT_OPUS_MODEL": "claude-opus-4-6"})[0][1]


def test_subagent_default_is_not_called_forced():
    assert titles_for(env={"CLAUDE_CODE_SUBAGENT_MODEL": "haiku"}) == [
        ("low", "subagents run on 'haiku' unless a model is named")]
    assert titles_for(env={"CLAUDE_CODE_SUBAGENT_MODEL": "inherit"}) == []


def test_env_autocompact_beats_the_setting():
    assert titles_for(model="opus", autoCompactWindow=900000, env={"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "190000"}) == [
        ("high", "autocompact fires at 190,000 of a 1,000,000-token window (19%)")]


def test_unknown_model_is_called_unknown():
    assert titles_for(model="my-model", autoCompactWindow=190000) == [
        ("low", "context window of model 'my-model' is unknown")]
    assert titles_for(autoCompactWindow=190000) == [("low", "context window of the default model is unknown")]
    assert ("high", "autocompact fires at 30% of the window") in titles_for(
        model="my-model", env={"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "30"})


def test_autocontext_uses_the_same_windows():
    texts = []
    for folder in ("anti_lobotomy", "autocontext/autocontext"):
        with open(os.path.join(ROOT, folder, "windows.py"), encoding="utf-8") as fh:
            texts.append(fh.read())
    assert texts[0] == texts[1]


def test_hooks_listed_and_flagged(tmp_path):
    claude = make_setup(tmp_path)
    rows = list_hooks(load_settings(str(claude)))
    assert [r["event"] for r in rows] == ["PreToolUse", "PreToolUse", "SessionStart"]
    titles = [f.title for f in check_hooks(rows)]
    assert titles == ["PreToolUse hook rewrite.py rewrites tool input",
                      "SessionStart hook inject.py injects truncated text"]


def test_transcript_metrics(tmp_path):
    claude = tmp_path / "c"
    proj = claude / "projects" / "-work-demo"
    old = {"type": "assistant", "timestamp": "2001-01-01T00:00:00Z",
           "message": {"model": "claude-opus-5-5", "content": [{"type": "text", "text": "blocked blocked"}]}}
    events = [assistant("This is blocked. Never hold the guard.", cwd="/nonexistent/demo"), old]
    events += [{"type": "system", "subtype": "compact_boundary", "timestamp": stamp()} for _ in range(28)]
    events += [{"type": "user", "timestamp": stamp(), "message": {"content": [
        {"type": "tool_result", "content": "PARTIAL view: file exceeds maximum allowed tokens"}]}}] * 3
    write_jsonl(str(proj / "s1.jsonl"), events)
    sub = [assistant("done", model="claude-sonnet-5-5")] * 3 + [assistant("done", model="claude-haiku-5-5")]
    write_jsonl(str(proj / "s1" / "subagents" / "agent-a.jsonl"), sub)
    (p,) = scan_projects(str(claude), days=7)
    assert p.compactions == 28
    assert p.truncated_reads == 3
    assert dict(p.models) == {"sonnet": 3, "haiku": 1}
    assert p.alarm_hits["blocked"] == 1 and p.alarm_hits["never"] == 1  # the 2001 event is outside the window
    assert p.assistant_words == 7
    titles = " ".join(f.title for f in check_projects([p], 7))
    assert "4.0 compactions per day" in titles and "subagents mostly run on smaller models" in titles


RECORDED = os.path.join(ROOT, "tests", "fixtures", "claude-code-2.1.357")


def test_windows_agree_with_recorded_claude_code():
    with open(os.path.join(RECORDED, "windows.json"), encoding="utf-8") as fh:
        recorded = json.load(fh)
    unknown = {name for name in recorded if context_window(name) is None}
    assert unknown == {"haiku", "claude-haiku-5-6", "my-gateway-model"}
    assert {n: context_window(n) for n in recorded if n not in unknown} == {
        n: size for n, size in recorded.items() if n not in unknown}


def test_recorded_transcript(tmp_path):
    with open(os.path.join(RECORDED, "transcript.jsonl"), encoding="utf-8") as fh:
        events = [json.loads(line) for line in fh]
    write_jsonl(str(tmp_path / "projects" / "-home-ann-demo" / "s.jsonl"), events)
    now = datetime.fromisoformat(events[-1]["timestamp"].replace("Z", "+00:00")).timestamp()
    (p,) = scan_projects(str(tmp_path), days=7, now=now)
    # refused by size, cut at the token cap without a word, refused by tokens
    assert (p.truncated_reads, p.truncated_bash, p.compactions) == (3, 1, 1)


def test_rule_words_from_claude_md_on_path(tmp_path):
    claude = tmp_path / "c"
    claude.mkdir()
    (claude / "CLAUDE.md").write_text("one two three")
    work = tmp_path / "work" / "demo"
    work.mkdir(parents=True)
    (tmp_path / "work" / "CLAUDE.md").write_text("alpha " * 10000)
    (work / "CLAUDE.md").write_text("beta gamma")
    write_jsonl(str(claude / "projects" / "-demo" / "s.jsonl"), [assistant("hello", cwd=str(work))])
    (p,) = scan_projects(str(claude), days=7)
    assert p.rule_words == 3 + 10000 + 2
    assert any("10,005" in f.title and "words of CLAUDE.md" in f.title for f in check_projects([p], 7))


def test_demo_prints_what_the_readme_shows(monkeypatch):
    monkeypatch.chdir(ROOT)  # the demo names its hooks relative to the checkout
    found = [line for line in audit("examples/demo", 7).splitlines() if "**" in line]
    with open("README.md", encoding="utf-8") as fh:
        readme = fh.read()
    assert len(found) == 8 and "\n".join(found) in readme


def test_cli_report_ranked_and_help(tmp_path, capsys):
    claude = make_setup(tmp_path)
    write_jsonl(str(claude / "projects" / "-demo" / "s.jsonl"),
                [{"type": "system", "subtype": "compact_boundary", "timestamp": stamp()}] * 30)
    report = audit(str(claude), 7)
    assert "## Findings, ranked" in report and "Fix:" in report
    order = [line.split("**")[1] for line in report.splitlines() if line[:2].strip(". ").isdigit() and "**[" in line]
    sev = [o.split("]")[0] for o in order]
    assert sev == sorted(sev, key=["[HIGH", "[MEDIUM", "[LOW"].index)
    assert sev[0] == "[HIGH" and "[MEDIUM" in sev
    assert main(["audit", "--claude-dir", str(claude), "--days", "7"]) == 0
    assert "Anti-lobotomy audit" in capsys.readouterr().out
    res = subprocess.run([sys.executable, "-m", "anti_lobotomy", "audit", "--help"], cwd=ROOT,
                         capture_output=True, text=True, timeout=30, check=False)
    assert res.returncode == 0 and "--claude-dir" in res.stdout

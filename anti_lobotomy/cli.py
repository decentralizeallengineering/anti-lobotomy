"""Command line: anti-lobotomy audit [--claude-dir DIR] [--days N]."""

import argparse
import os
import sys

from . import __version__
from .hooks import check_hooks, list_hooks
from .report import render
from .settings import check_settings, load_settings
from .transcripts import check_projects, scan_projects


def audit(claude_dir, days):
    settings = load_settings(claude_dir)
    rows = list_hooks(settings)
    projects = scan_projects(claude_dir, days)
    findings = check_settings(settings) + check_hooks(rows) + check_projects(projects, days)
    return render(findings, rows, projects, days, claude_dir)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="anti-lobotomy",
        description="Audit a Claude Code setup for settings, hooks and habits that silently limit an agent.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("audit", help="print a ranked markdown report")
    p.add_argument("--claude-dir", default=os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude"),
                   help="Claude Code config directory (default: $CLAUDE_CONFIG_DIR or ~/.claude)")
    p.add_argument("--days", type=int, default=7, help="transcript window in days (default 7)")
    args = parser.parse_args(argv)
    claude_dir = os.path.expanduser(args.claude_dir)
    if not os.path.isdir(claude_dir):
        print(f"anti-lobotomy: no such directory: {claude_dir}", file=sys.stderr)
        return 2
    sys.stdout.write(audit(claude_dir, max(1, args.days)))
    return 0

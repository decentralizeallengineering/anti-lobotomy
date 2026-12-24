"""Context window of a model name, as Claude Code documents it.

Source, read 2026-12-23: https://code.claude.com/docs/en/model-config
"Extended context": Fable models, Sonnet 5 and later, Haiku 5.5, and Opus 4.7
and later run with the 1M window with no [1m] suffix; Opus 4.6 and Sonnet 4.6
reach it only through [1m]. "Pin models": any other Claude model has 200K.
A name these rules do not cover gives None: unknown, never a guess.

autocontext/autocontext/windows.py is a copy of this file; a test keeps them equal.
"""

import re

BASE_WINDOW = 200_000
BIG_WINDOW = 1_000_000
# Aliases that resolve to a model with the 1M window for every provider in that page's
# table. "haiku" and "default" are left out: they depend on the provider or the account.
BIG_ALIASES = ("opus", "sonnet", "fable", "best", "opusplan")
NAME = re.compile(r"claude-(opus|sonnet|haiku|fable)-(\d)(?:-(\d))?(?!\d)")


def native_window(model):
    """Window without a [1m] suffix, in tokens, or None when unknown."""
    name = (model or "").lower().replace("[1m]", "").strip()
    if name in BIG_ALIASES:
        return BIG_WINDOW
    hit = NAME.search(name)
    if not hit:
        return None
    family, version = hit[1], (int(hit[2]), int(hit[3] or 0))
    if family == "haiku":
        return BIG_WINDOW if version == (5, 5) else BASE_WINDOW if version < (5, 0) else None
    first_big = {"opus": (4, 7), "sonnet": (5, 0), "fable": (0, 0)}[family]
    return BIG_WINDOW if version >= first_big else BASE_WINDOW


def context_window(model):
    """Window of a model name as written, in tokens, or None when unknown."""
    return BIG_WINDOW if "[1m]" in (model or "").lower() else native_window(model)

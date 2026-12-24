# Recorded from Claude Code 2.1.357

Recorded on Linux on 2026-12-23. Claude Code was real. The model's replies were scripted by a stand-in API on localhost
([donegate/tests/fake_api.py](https://github.com/decentralizeallengineering/donegate/blob/main/tests/fake_api.py) with another script).

- `transcript.jsonl`: three file reads that came back cut or refused, one long Bash output, one `/compact`. Long texts are shortened, the user name is made up.
- `windows.json`: `context_window_size` from the Stop hook input, for each `--model` name. Claude Code assumes 1,000,000 for a name it does not know; the audit says "unknown".

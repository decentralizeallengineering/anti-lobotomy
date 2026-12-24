"""Demo of a hook that injects only the end of a file. The audit reads it and never runs it."""
with open("RULES.md", encoding="utf-8") as fh:
    print(fh.read()[-3000:])

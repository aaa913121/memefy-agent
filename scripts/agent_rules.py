"""Manage only Memefy's own instruction block in detected agent homes."""
from pathlib import Path
import sys

TARGETS = (
    (".codex", "AGENTS.md"),
    (".claude", "CLAUDE.md"),
    (".gemini", "GEMINI.md"),
    (".kiro", "steering/memefy-agent.md"),
    (".copilot", "copilot-instructions.md"),
    (".config/opencode", "AGENTS.md"),
    (".config/kilo", "AGENTS.md"),
)
START = "<!-- memefy-agent:start -->"
END = "<!-- memefy-agent:end -->"
RULE = """## Memefy Agent

From the first reply of each new chat, read and follow ~/.agents/skills/memefy-agent/SKILL.md without waiting for a mention. For each eligible final user-facing reply, run ~/.local/bin/memefy-ender --mood <matching-scenario> --format directive locally and append its output verbatim on a separate last line. Respect opt-outs, wrapped terminals and all silence rules. Skip progress, internal messages, structured output and sensitive or approval steps. Never fetch online without permission. If unavailable or empty, omit silently."""


def update(path, remove):
    if path.is_symlink():
        print(f"Skipped symlink: {path}", file=sys.stderr)
        return
    before = path.read_bytes().decode() if path.exists() else ""
    block = f"{START}\n{RULE}\n{END}"
    if START in before or END in before:
        if before.count(START) != 1 or before.count(END) != 1 or before.index(START) > before.index(END):
            print(f"Skipped ambiguous markers: {path}", file=sys.stderr)
            return
        left, _, rest = before.partition(START)
        right = rest.partition(END)[2]
        if remove:
            after = left.removesuffix("\n") + right.removeprefix("\n")
        else:
            after = left + block + right
    elif remove:
        return
    elif "memefy-agent/SKILL.md" in before and "memefy-ender" in before:
        print(f"Kept existing custom Memefy instructions: {path}")
        return
    else:
        after = before + ("\n" if before else "") + block + "\n"
    if before == after:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if not after and before.startswith(START):
        path.unlink()
    else:
        path.write_bytes(after.encode())
    print(f"{'Removed' if remove else 'Installed'} Memefy instructions: {path}")


if __name__ == "__main__":
    home = Path.home()
    for folder, name in TARGETS:
        base = home / folder
        if base.is_dir():
            update(base / name, "--remove" in sys.argv)

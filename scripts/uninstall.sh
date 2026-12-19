#!/usr/bin/env bash
set -euo pipefail

BIN_DIR="${HOME}/.local/bin"
SKILLS_DIR="${HOME}/.agents/skills"
MEME_BASE="${HOME}/.memefy/memes"

SCRIPT_PATH="$(python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$0")"
python3 "$(dirname "$SCRIPT_PATH")/agent_rules.py" --remove

removed=0
for target in \
  "${BIN_DIR}/memefy-ender" \
  "${BIN_DIR}/memefy-fetch" \
  "${BIN_DIR}/memefy-watch" \
  "${BIN_DIR}/memefy-hud" \
  "${BIN_DIR}/memefy-wrap" \
  "${SKILLS_DIR}/memefy-agent" \
  "${HOME}/.claude/skills/memefy-agent"
do
  if [ -L "${target}" ]; then
    rm -f "${target}"
    echo "Removed symlink: ${target}"
    removed=$((removed + 1))
  elif [ -e "${target}" ]; then
    echo "Skipped non-symlink path (remove manually if desired): ${target}" >&2
  fi
done

for rc in "${ZDOTDIR:-$HOME}/.zshrc" "${HOME}/.bashrc"; do
  if [ -f "${rc}" ] && grep -Fq "# >>> memefy-agent cli wrap >>>" "${rc}"; then
    python3 -c '
from pathlib import Path
import re
import sys

p = Path(sys.argv[1])
text = p.read_text(encoding="utf-8")
cleaned = re.sub(
    r"\n?# >>> memefy-agent cli wrap >>>.*?# <<< memefy-agent cli wrap <<<\n?",
    "\n",
    text,
    flags=re.DOTALL,
)
p.write_text(cleaned.lstrip("\n") if not text.startswith("\n") else cleaned, encoding="utf-8")
' "${rc}"
    echo "Removed 'agy' wrapper block from ${rc}"
    removed=$((removed + 1))
  fi
done

if [ "${removed}" -eq 0 ]; then
  echo "No memefy-agent symlinks found to remove."
fi

if [ -d "${MEME_BASE}" ]; then
  echo "Kept your personal memes folder intact: ${MEME_BASE}"
  echo "To remove personal memes/cache manually: rm -rf \"${HOME}/.memefy\""
fi

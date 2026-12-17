#!/usr/bin/env bash
set -euo pipefail

BIN_DIR="${HOME}/.local/bin"
SKILLS_DIR="${HOME}/.agents/skills"
MEME_BASE="${HOME}/.memefy/memes"

removed=0
for target in \
  "${BIN_DIR}/memefy-ender" \
  "${BIN_DIR}/memefy-fetch" \
  "${SKILLS_DIR}/memefy-agent"
do
  if [ -L "${target}" ]; then
    rm -f "${target}"
    echo "Removed symlink: ${target}"
    removed=$((removed + 1))
  elif [ -e "${target}" ]; then
    echo "Skipped non-symlink path (remove manually if desired): ${target}" >&2
  fi
done

if [ "${removed}" -eq 0 ]; then
  echo "No memefy-agent symlinks found to remove."
fi

if [ -d "${MEME_BASE}" ]; then
  echo "Kept your personal memes folder intact: ${MEME_BASE}"
  echo "To remove personal memes/cache manually: rm -rf \"${HOME}/.memefy\""
fi

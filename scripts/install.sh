#!/usr/bin/env bash
set -euo pipefail

SCRIPT_PATH="$(python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$0")"
REPO_ROOT="$(cd "$(dirname "$SCRIPT_PATH")/.." && pwd)"

BIN_DIR="${HOME}/.local/bin"
SKILLS_DIR="${HOME}/.agents/skills"
MEME_BASE="${HOME}/.memefy/memes"

mkdir -p "${BIN_DIR}" "${SKILLS_DIR}" \
  "${MEME_BASE}/fixed" "${MEME_BASE}/broken" "${MEME_BASE}/waiting" "${MEME_BASE}/claimed"

ln -sfn "${REPO_ROOT}/skills/memefy-agent/scripts/memefy-ender" "${BIN_DIR}/memefy-ender"
ln -sfn "${REPO_ROOT}/skills/memefy-agent/scripts/memefy-fetch" "${BIN_DIR}/memefy-fetch"
ln -sfn "${REPO_ROOT}/skills/memefy-agent" "${SKILLS_DIR}/memefy-agent"

echo "Installed memefy-agent globally:"
echo "  - ${BIN_DIR}/memefy-ender -> ${REPO_ROOT}/skills/memefy-agent/scripts/memefy-ender"
echo "  - ${BIN_DIR}/memefy-fetch -> ${REPO_ROOT}/skills/memefy-agent/scripts/memefy-fetch"
echo "  - ${SKILLS_DIR}/memefy-agent -> ${REPO_ROOT}/skills/memefy-agent"
echo "  - ${MEME_BASE}/{fixed,broken,waiting,claimed}"

case ":${PATH}:" in
  *":${BIN_DIR}:"*) ;;
  *)
    echo "Warning: ${BIN_DIR} is not currently in PATH. Add 'export PATH=\"${BIN_DIR}:\$PATH\"' to your shell profile." >&2
    ;;
esac

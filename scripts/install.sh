#!/usr/bin/env bash
set -euo pipefail

AUTO_RULES=1
OFFLINE=0
WRAP_CLI=0
PRELOAD_DOWNLOAD=0
for arg in "$@"; do
  case "${arg}" in
    --offline) OFFLINE=1 ;;
    --no-agent-rules) AUTO_RULES=0 ;;
    --wrap-cli) WRAP_CLI=1 ;;
    --no-wrap-cli) WRAP_CLI=0 ;;
    --preload-download) PRELOAD_DOWNLOAD=1 ;;
    *)
      echo "Unknown option: ${arg}" >&2
      exit 2
      ;;
  esac
done

if [ "$OFFLINE" -eq 1 ] && [ "$PRELOAD_DOWNLOAD" -eq 1 ]; then
  echo "Choose either --offline or --preload-download." >&2
  exit 2
fi

SCRIPT_PATH="$(python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$0")"
REPO_ROOT="$(cd "$(dirname "$SCRIPT_PATH")/.." && pwd)"

BIN_DIR="${HOME}/.local/bin"
SKILLS_DIR="${HOME}/.agents/skills"
# Claude Code reads only ~/.claude/skills, not the shared ~/.agents/skills.
CLAUDE_SKILLS_DIR="${HOME}/.claude/skills"
MEME_BASE="${HOME}/.memefy/memes"

mkdir -p "${BIN_DIR}" "${SKILLS_DIR}" \
  "${MEME_BASE}/greeting" "${MEME_BASE}/chat" "${MEME_BASE}/thinking" \
  "${MEME_BASE}/thanks" "${MEME_BASE}/laugh" "${MEME_BASE}/farewell" \
  "${MEME_BASE}/fixed" "${MEME_BASE}/broken" "${MEME_BASE}/waiting" "${MEME_BASE}/claimed"

ln -sfn "${REPO_ROOT}/skills/memefy-agent/scripts/memefy-ender" "${BIN_DIR}/memefy-ender"
ln -sfn "${REPO_ROOT}/skills/memefy-agent/scripts/memefy-fetch" "${BIN_DIR}/memefy-fetch"
ln -sfn "${REPO_ROOT}/skills/memefy-agent/scripts/memefy-watch" "${BIN_DIR}/memefy-watch"
ln -sfn "${REPO_ROOT}/skills/memefy-agent/scripts/memefy-hud" "${BIN_DIR}/memefy-hud"
ln -sfn "${REPO_ROOT}/skills/memefy-agent/scripts/memefy-wrap" "${BIN_DIR}/memefy-wrap"
ln -sfn "${REPO_ROOT}/skills/memefy-agent" "${SKILLS_DIR}/memefy-agent"

CLAUDE_LINKED=0
if [ -d "${HOME}/.claude" ]; then
  mkdir -p "${CLAUDE_SKILLS_DIR}"
  if [ -e "${CLAUDE_SKILLS_DIR}/memefy-agent" ] && [ ! -L "${CLAUDE_SKILLS_DIR}/memefy-agent" ]; then
    echo "Skipped existing non-symlink path: ${CLAUDE_SKILLS_DIR}/memefy-agent" >&2
  else
    ln -sfn "${REPO_ROOT}/skills/memefy-agent" "${CLAUDE_SKILLS_DIR}/memefy-agent"
    CLAUDE_LINKED=1
  fi
fi

if [ "${AUTO_RULES}" -eq 1 ]; then
  python3 "${REPO_ROOT}/scripts/agent_rules.py"
fi

echo "Installed memefy-agent globally:"
echo "  - ${BIN_DIR}/memefy-ender -> ${REPO_ROOT}/skills/memefy-agent/scripts/memefy-ender"
echo "  - ${BIN_DIR}/memefy-fetch -> ${REPO_ROOT}/skills/memefy-agent/scripts/memefy-fetch"
echo "  - ${BIN_DIR}/memefy-watch -> ${REPO_ROOT}/skills/memefy-agent/scripts/memefy-watch"
echo "  - ${BIN_DIR}/memefy-hud -> ${REPO_ROOT}/skills/memefy-agent/scripts/memefy-hud"
echo "  - ${BIN_DIR}/memefy-wrap -> ${REPO_ROOT}/skills/memefy-agent/scripts/memefy-wrap"
echo "  - ${SKILLS_DIR}/memefy-agent -> ${REPO_ROOT}/skills/memefy-agent (Codex, Gemini CLI, agy)"
if [ "${CLAUDE_LINKED}" -eq 1 ]; then
  echo "  - ${CLAUDE_SKILLS_DIR}/memefy-agent -> ${REPO_ROOT}/skills/memefy-agent (Claude Code; takes effect in new sessions)"
fi
echo "  - ${MEME_BASE}/{greeting,chat,thinking,thanks,laugh,farewell,fixed,broken,waiting,claimed}"

if [ "${PRELOAD_DOWNLOAD}" -eq 1 ]; then
  "${BIN_DIR}/memefy-fetch" preload --download --all --count 2 --background >/dev/null 2>&1 || true
  echo "  - Preloaded catalog images downloading in background to ~/.memefy/cache/catalog/"
else
  if [ "$OFFLINE" -eq 0 ]; then
    python3 "${REPO_ROOT}/scripts/starter.py"
  else
    echo "Offline installation: add your own images if the local library is empty."
  fi
fi

if [ "${WRAP_CLI}" -eq 1 ]; then
  ZSHRC="${ZDOTDIR:-$HOME}/.zshrc"
  BASHRC="${HOME}/.bashrc"
  if [[ "${SHELL:-}" == */zsh ]] || [ -f "${ZSHRC}" ]; then
    RC_FILE="${ZSHRC}"
  else
    RC_FILE="${BASHRC}"
  fi
  mkdir -p "$(dirname "${RC_FILE}")"
  touch "${RC_FILE}"

  MARKER="# >>> memefy-agent cli wrap >>>"
  SNIPPET=$(cat <<'EOF'

# >>> memefy-agent cli wrap >>>
agy() {
  if [ -t 0 ] && [ -t 1 ] && [ -z "${MEMEFY_WRAPPED:-}" ] && [ -z "${TMUX:-}" ] \
    && { [ "${TERM_PROGRAM:-}" = "iTerm.app" ] || [ -n "${KITTY_WINDOW_ID:-}" ] || [ -n "${WEZTERM_EXECUTABLE:-}" ]; } \
    && command -v memefy-wrap >/dev/null 2>&1; then
    MEMEFY_WRAPPED=1 memefy-wrap -- agy "$@"
  else
    command agy "$@"
  fi
}
# <<< memefy-agent cli wrap <<<
EOF
)
  if ! grep -Fq "${MARKER}" "${RC_FILE}"; then
    echo "Appending the following wrapper snippet to ${RC_FILE}:"
    printf '%s\n' "${SNIPPET}"
    printf '%s\n' "${SNIPPET}" >> "${RC_FILE}"
    echo "Added transparent 'agy' wrapper to ${RC_FILE}"
  else
    echo "Transparent 'agy' wrapper already present in ${RC_FILE}"
  fi
  echo "Run 'source ${RC_FILE}' (or open a new terminal) so typing 'agy' enables inline memes automatically."
else
  echo "Shell rc untouched (default; pass '--wrap-cli' to opt into experimental 'agy' iTerm2/Kitty inline wrapping)."
fi

case ":${PATH}:" in
  *":${BIN_DIR}:"*) ;;
  *)
    echo "Warning: ${BIN_DIR} is not currently in PATH. Add 'export PATH=\"${BIN_DIR}:\$PATH\"' to your shell profile." >&2
    ;;
esac

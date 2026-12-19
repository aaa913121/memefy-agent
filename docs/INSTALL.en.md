# Install, Uninstall & Compatibility Guide

**English** ｜ [繁體中文](INSTALL.md)

`memefy-agent` needs no background daemon, external database, or third-party Python packages. Depending on your AI host, you can install just the text Skill, or add Python 3.9+ (standard library only; packaged installs via `pipx` / `uv` need 3.10+) for the v0.2 multi-agent display layer and the v0.3 terminal fallback preview.

---

## 1. Installation

**Automatic replies in new chats.** Run `./scripts/install.sh` to add a marked block to detected Codex, Claude Code, Gemini, Kiro, Copilot CLI, OpenCode and Kilo user instructions. Rerun after adding an agent. Use `--no-agent-rules` to skip this step or `./scripts/uninstall.sh` to remove managed blocks. Copying SKILL.md or installing CLI tools via pipx alone does not add rules. The host must load instructions, allow tools and support images.

**Offline library.** The catalog contains URLs. Run `~/.local/bin/memefy-fetch preload --download --all --count 342` to fetch available images. For an empty library the installer downloads up to two starter images per mood from Imgflip and Memegen. Pass `--offline` to skip downloads. Rotation uses multiple tags per cached image, deduplicates identical content and avoids the last 12 picks when possible. The chaos setting controls text only.

### One-step global install (recommended: available in every project)
Run the install script from the repository root (no hard-coded home paths; safe to re-run):

```bash
./scripts/install.sh
```

It creates these symlinks and personal meme folders:
- `~/.local/bin/memefy-ender` (end-of-reply meme entry point, usable from any project)
- `~/.local/bin/memefy-fetch` (import / sync / cache-pruning entry point)
- `~/.local/bin/memefy-watch`, `~/.local/bin/memefy-hud` (experimental split-pane viewer; not a recommended setup)
- `~/.local/bin/memefy-wrap` (experimental inline terminal wrapper)
- `~/.agents/skills/memefy-agent` (lets Codex, Gemini CLI and agy find this Skill from any project)
- `~/.claude/skills/memefy-agent` (created when `~/.claude` exists; Claude Code does not read `~/.agents/skills`, and picks it up in new sessions)
- `~/.memefy/memes/{greeting,chat,thinking,thanks,laugh,farewell,fixed,broken,waiting,claimed}`

Your shell rc is **not** modified by default. To try the experimental `agy` iTerm2 / Kitty inline wrapper, run `./scripts/install.sh --wrap-cli` instead. You can also install with `pipx install .` or `uv tool install .` (Python 3.10+).

### A. Antigravity (`agy`)
- **Workspace discovery**: this repository ships [`.agents/skills.json`](../.agents/skills.json), so `memefy-agent` can be invoked directly inside this project.
- **Cross-project use**: run `./scripts/install.sh` (links `~/.agents/skills/memefy-agent`), or additionally link `~/.gemini/config/skills/memefy-agent` if your environment reads that path.

### B. Claude Code / Codex / Gemini CLI (shared Skill directory)
`./scripts/install.sh` already creates `~/.agents/skills/memefy-agent`. If a CLI reads its own directory, add a symlink:

```bash
mkdir -p ~/.codex/skills
ln -sfn "$(pwd)/skills/memefy-agent" ~/.codex/skills/memefy-agent
```

> It is on by default after install (image-first: one meme at the end of a work reply, subject to the hard silence gates). For text roasting too, say "turn on the deadpan persona (`冷面笑匠`) for `memefy-agent`"; to pause, say "turn off `memefy-agent`".

### C. Chat interfaces without Skill support
Paste the prompt from [`prompts/standalone.md`](../prompts/standalone.md) at the start of the conversation.

### D. v0.2 display layer, v0.3 fallback preview & real-meme CLI (optional)
Only the **Python 3.9+** standard library is required; no `pip install`:

```bash
# Attach a meme at the end of a reply (works from any project directory)
memefy-ender --mood fixed --format directive
memefy-ender --mood fixed --source auto --allow-online --format directive

# Import a Meta Muse / Grok Bot list, add one meme, sync offline, or prune the cache
memefy-fetch import muse-memes.json
memefy-fetch add --mood broken https://example.com/this-is-fine.gif
memefy-fetch sync --mood fixed --provider auto --count 3
memefy-fetch prune --ttl-days 30 --max-mb 100

# Multi-agent display layer (v0.2) and terminal / image fallback preview (v0.3)
# Persona names are Chinese: 冷面笑匠 = deadpan, 熱血隊友 = hype teammate, 厭世社畜 = jaded office worker
PYTHONPATH=src python3 -m memefy_agent.cli --input examples/standalone_events.json --source standalone --enable --mode normal --persona 冷面笑匠
PYTHONPATH=src python3 -m memefy_agent.preview --scenario fix_passed --env ssh --images
```

### E. Connecting real community meme sources and local folders
1. **Local folders (no setup)**: put `.png` / `.jpg` / `.gif` / `.webp` files in `~/.memefy/memes/<mood>/` (or set `MEMEFY_MEME_DIR`). `fixed/`, `broken/`, `waiting/`, `claimed/`, and any custom folder are supported.
2. **Meta Muse / Grok Bot curated import**: copy [`prompts/muse-grok-curator.md`](../prompts/muse-grok-curator.md) so your bot finds memes and returns JSON, then import it with `memefy-fetch import`.
3. **Public APIs (optional)**:
   - `export KLIPY_API_KEY=...` (free key from KLIPY Developers; preferred source of real reaction GIFs)
   - `export GIPHY_API_KEY=...` (second-choice reaction GIF source)
   - With neither key set, `--allow-online` uses the keyless `classic` reaction library (Imgflip + Memegen: Absolute Cinema, This Is Fine, Waiting Skeleton, Stonks, …). About 35% of background `memefy-fetch sync` runs fetch an animated GIF from keyless `r/reactiongifs` instead (≤ 6MB per file, NSFW-filtered); tune the share with `MEMEFY_CLASSIC_GIF_RATIO=0..1`. The 800ms foreground latency budget only fetches static templates. Use `--source meme-api` to pull from `r/ProgrammerHumor` explicitly. For a specific meme (e.g. Giga Chad), save it with `memefy-fetch add` into `~/.memefy/memes/`, or set `KLIPY_API_KEY` to search animated GIFs. Note: Google's Tenor external API was shut down on 2026-06-30—use KLIPY or GIPHY instead.

---

## 2. Uninstall

1. **Disable in conversation**: say "turn off `memefy-agent`".
2. **Remove the global symlinks in one step** (your personal memes in `~/.memefy/memes/` are kept):
   ```bash
   ./scripts/uninstall.sh
   ```
3. **Remove workspace discovery or personal folders (optional)**: delete `.agents/skills.json`, or run `rm -rf ~/.memefy` manually.

---

## 3. Compatibility Matrix

### Agent hosts (text v0.1)

| Host | Load path | Status | Notes |
|---|---|---|---|
| **Meta Muse** | `hosts/muse/skill.yaml` + `SKILL.md` | **Tested (mobile card)** | Defaults to `240×180px` with `≤ 150KB` thumbnails; see [`hosts/muse/INSTALL.md`](../hosts/muse/INSTALL.md) |
| **Grok Bot (chat only)** | Paste [`hosts/grok/PROMPT_ONLY.md`](../hosts/grok/PROMPT_ONLY.md) | **Prompt-Only** | No filesystem; uses small Markdown image URLs. See the [MCP evaluation](MCP_EVALUATION.md) |
| **Antigravity (`agy 1.6.0`)** | `.agents/skills.json` → `skills/memefy-agent/` | **Tested 12/12 PASS** | See the [eval log](EVAL_LOG.md); the `agy` inline wrapper is an experimental opt-in (`./scripts/install.sh --wrap-cli`) |
| Claude Code | `~/.claude/skills/` only (linked by the install script) | Full support (CLI) | Standard `SKILL.md` YAML frontmatter |
| Codex CLI | `~/.codex/skills/` or `~/.agents/skills/` | Full support (CLI) | Standard `SKILL.md` YAML frontmatter |
| Gemini CLI | `~/.gemini/skills/` or `~/.agents/skills/` | Full support (CLI) | Standard `SKILL.md` YAML frontmatter |
| Generic web / chat rooms | Paste `prompts/standalone.md` | Plain text | No filesystem access needed |

### Windows support

- `memefy-ender`, `memefy-fetch`, and the core Python modules support **Windows (Python 3.10+)**. Install the console entry points with `pipx install .` or `uv tool install .`.
- `scripts/install.sh` (bash + symlinks) and `memefy-wrap` (POSIX `pty`/`termios`) are macOS / Linux / WSL2 only; in native Windows PowerShell, use `memefy-ender` / `memefy-fetch` directly.

### Terminals & output environments (v0.3 fallback rules)

| Environment | Behavior with images enabled | Emits escape codes | Fallback on failure / missing file |
|---|---|---|---|
| Plain-text CLI | Falls back to a short `kaomoji` | No (0 escape codes) | Plain-text work report |
| Narrow screen (`< 60` columns) / mobile SSH | Emits `short_text` only, never truncating commands | No | Plain-text work report |
| SSH (`SSH_CONNECTION` / `SSH_TTY`) | Forced to `text_only` | No | Plain-text work report |
| tmux (`TMUX`) | Forced to `text_only` | No | Plain-text work report |
| Local iTerm2 | `protocol_ready`; `--emit-protocol` emits OSC 1337 | Only with `--emit-protocol` | `kaomoji` if the file is missing |
| Local Kitty | `protocol_ready`; `--emit-protocol` emits APC | Only with `--emit-protocol` | `kaomoji` if the file is missing |
| Conclave board | Keeps the original message, `@recipient` / `[blocked]`, plus `alt_text` and Markdown | No | Plain text + alt text |

---

## 4. Pre-release Checklist

- [x] Add the root [`LICENSE`](../LICENSE) (MIT) and sync the `license` field in [`assets/manifest.json`](../assets/manifest.json).
- [x] Finish the [`docs/BLIND_TEST.md`](BLIND_TEST.md) blind-test conclusion and public default (`frequency = "notable"`).
- [x] Confirm no personal BYO offline meme packs or real project logs are committed.

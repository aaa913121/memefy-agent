# memefy-agent

[![CI](https://github.com/aaa913121/memefy-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/aaa913121/memefy-agent/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**English** ｜ [繁體中文 README](README.md)

Add one reaction meme or GIF to the end of a reply. Your agent picks a local image for the occasion, whether the tests finally passed, a merge hit a conflict, or you just said hello. Text commentary is optional.

## Quick start

On macOS or Linux, install Git, Bash and Python 3.9 or later, then run the following commands.

```bash
git clone https://github.com/aaa913121/memefy-agent.git
cd memefy-agent
./scripts/install.sh
```

**Open a new Orca chat and say “Good morning!”** You can leave the skill name out. Plain terminals stay silent by default. Keep the cloned directory in place because the installer links to files inside it.

The installer adds instructions to the agent profiles it finds. If your local library is empty, it downloads up to two starter images for each of 31 automatic scenarios from Imgflip and Memegen. No API key is required.

| Goal | Run from the repository root |
|---|---|
| Update an older install and enable automatic replies | `git pull --ff-only && ./scripts/install.sh` |
| Add an agent installed later | Launch the agent once, then rerun `./scripts/install.sh` |
| Skip image downloads during installation | `./scripts/install.sh --offline` |
| Leave agent instructions untouched | `./scripts/install.sh --no-agent-rules` |
| Remove links and managed rules while keeping personal images | `./scripts/uninstall.sh` |

## How to update

If you installed with `./scripts/install.sh`, **run this command in your original clone for routine updates**:

```bash
git pull --ff-only
```

The installer links the global skill and commands to that working directory. Skip the pull if you already updated through a Git app or edited the files yourself. Local changes take effect even before you commit or push.

| What changed | When it takes effect |
|---|---|
| Picker code, scenarios, weights or built-in catalog | On the next command invocation. Restart any running `memefy-wrap` or `memefy-watch` processes. Updating the catalog does not download new images. |
| `SKILL.md` | When the agent next reads the skill. Start a new chat to avoid using cached instructions. |
| Installer-managed instructions, new command links or a newly installed agent | Rerun `./scripts/install.sh` from the repository root, then open a new chat. |

If you move or rename the repository, rerun the installer from its new location to repair the links. A standalone `pipx install .` uses a separate environment. After updating the source, run `pipx install --force .` to reinstall that CLI.

## Which agents get automatic replies?

The installer checks the default user directories for these seven agents. Copying `SKILL.md` or running `pipx install .` alone leaves agent instructions untouched.

| Agent | User instructions |
|---|---|
| Codex | `~/.codex/AGENTS.md` |
| Claude Code | `~/.claude/CLAUDE.md` |
| Gemini CLI | `~/.gemini/GEMINI.md` |
| Kiro | `~/.kiro/steering/memefy-agent.md` |
| Copilot CLI | `~/.copilot/copilot-instructions.md` |
| OpenCode | `~/.config/opencode/AGENTS.md` |
| Kilo | `~/.config/kilo/AGENTS.md` |

The agent needs to read its instructions and run local tools. The chat interface also needs image support. Orca renders native cards. IDEs that support local Markdown images can display them inline. For mobile chat, see the [Muse guide](hosts/muse/INSTALL.md) or [Grok prompt](hosts/grok/PROMPT_ONLY.md).

## No image in chat?

Run this local check in a terminal. Expect Markdown text containing an image path. The terminal itself will not render the card.

```bash
~/.local/bin/memefy-ender --mood greeting --host markdown --no-history --format directive
```

| Result | What to check |
|---|---|
| Command missing | Check that the cloned directory still exists and rerun the installer there. |
| Empty output | Check that `greeting` is enabled. Put an image in `~/.memefy/memes/greeting/` and retry. |
| Valid path but no image in chat | Check the instruction file above and the agent’s tool permissions. Open a new chat in an interface that supports images. |
| Only some replies lack images | The skill stays silent for command-only or JSON output, sensitive events, pending approvals and repeated errors. |

<details>
<summary>Want images in a terminal?</summary>

`./scripts/install.sh --wrap-cli` adds an experimental `agy` wrapper to your shell startup file. Reopen iTerm2, Kitty or WezTerm and run outside tmux. Redraws may flicker and older images can revert to text tags in scrollback. The default installer leaves shell startup files alone. See the [compatibility guide](docs/INSTALL.en.md).

</details>

## Use your existing meme folder

Point the agent at your collection without moving or copying files. For example, try this in a terminal if your library lives in `~/Pictures/My Memes`:

```bash
export MEMEFY_MEME_DIR="$HOME/Pictures/My Memes"
~/.local/bin/memefy-ender --mood fixed --list-candidates
```

Replace the example path with your library root. The default folders and download cache remain available. The second command lists all matching candidates for `fixed` without advancing rotation.

**How does matching work?** Scenario tags in folder names and filenames take priority. Enable local recognition below for untagged pictures.

| Path inside your library | How it matches |
|---|---|
| `fixed/clapping-cat.gif` | The subfolder matches a successful fix. |
| `laugh-cat.jpg` | The filename tag matches `laugh`. |
| `cats/IMG_1234.png` | Use `--mood cats` manually. Rename it to `cats/fixed-1234.png` to include it after a fix. |

**For future sessions**, put the `export` line in `~/.zshrc` or `~/.bashrc`, then launch the agent from a new terminal. Desktop apps may not inherit shell variables. Set `MEMEFY_MEME_DIR` in the app’s agent launch environment or place selected images in `~/.memefy/memes/<mood>/`.

**For a single run**, pass `--meme-dir` once per folder. This replaces the default search paths for that invocation. Add `--cache-dir "$HOME/.memefy/cache"` to include the download cache too. Only include images you are comfortable showing in chat.

### Automatically classify untagged images

After the standard installation on macOS or Linux, run these commands from the repository root. Use Python 3.10 or later. To select a version, use `PYTHON=python3.12 ./scripts/setup-vision.sh`.

```bash
./scripts/setup-vision.sh
~/.local/bin/memefy-fetch classify
```

Setup downloads dependencies from PyPI and the [CLIP model](https://huggingface.co/Xenova/clip-vit-base-patch32) and tokenizer from Hugging Face. The isolated environment used about 345 MB on an Apple Silicon Mac. Classification runs locally without uploading, moving or renaming images.

- `classify` reports sources and tags for `~/.memefy/memes/` and `MEMEFY_MEME_DIR`. Use `--dir "/path/to/memes"` for a one-time scan without changing folder settings.
- Normal picks schedule background indexing for new and changed images. Subsequent picks use the results in `~/.memefy/vision/`. Set `MEMEFY_VISION=0` to disable background indexing and automatic tags during selection.
- Results distinguish existing labels (`manual`), downloaded template matches (`template`), model guesses (`clip` or `clip-title`) and uncertain images (`review`, excluded from automatic scenarios). Override a guess with a scenario folder or filename tag. Run `classify --force` to rescan after updating reference images.
- JPG, PNG, WebP, BMP and GIF are supported. Animated images use up to three frames. Sarcasm and captions may be misread. Only index folders you are comfortable showing in chat.

## Want more variety?

The built-in catalog lists **342 image URLs**. Check download coverage with the first command. The second downloads all available entries. Some URLs may expire or point to identical images. Browse every entry in the [built-in image catalog](docs/CATALOG.md).

```bash
~/.local/bin/memefy-fetch preload --status
~/.local/bin/memefy-fetch preload --download --all --count 342
```

Downloads live in `~/.memefy/cache/`. You can also put your own GIF, JPG, PNG or WebP files in scenario folders such as `~/.memefy/memes/fixed/`. The picker uses multiple tags per image, groups identical files and avoids the last 12 picks when alternatives exist.

**`chaos` changes only the intensity of text commentary.** Add images to your most-used scenarios for more variety. Run `~/.local/bin/memefy-ender --list-scenarios` to see available categories.

| Category | Scenarios |
|---|---|
| Conversation | `greeting`, `chat`, `thinking`, `thanks`, `laugh`, `farewell` |
| Work | `fixed`, `broken`, `waiting`, `claimed`, `shipped` |
| Development | `merge_conflict`, `flaky_test`, `docs_done`, `refactor_done` |
| Conversation cues | `choice`, `skeptical`, `confused`, `surprised`, `awkward`, `facepalm`, `insight`, `applause`, `exhausted` |
| Troubleshooting and explanation | `investigating`, `root_cause`, `retry`, `regression`, `relief`, `workaround`, `explain` |

### How the agent picks an image

A confirmed cause (`root_cause`), a temporary fix (`workaround`) and a verified fix (`fixed`) use different pools. Unclassified templates are available on explicit request via `wildcard`. Older installations with a small library can use the download command above to fill missing scenarios.

The local picker chooses between rotation (60), the agent’s suggestion (25) and a remembered preference or liked image (15). These are relative weights for available modes. All three stay within the scenario and can overlap. A suggestion can appear in a normal draw too.

```bash
~/.local/bin/memefy-ender --mood investigating --list-candidates
~/.local/bin/memefy-ender --mood investigating --agent-pick Fry --memory-pick cat --format directive
```

The agent may pass a short template keyword like `cat` if you have shared that preference and allow its use. The CLI does not read your chats or retrieve your assistant’s memory. It uses these hints locally and keeps them out of search requests and rotation history. Omit either option if unavailable.


Say “Skip the meme this time” for one reply. “Turn off memefy-agent” pauses images in this chat until you turn them back on. For commentary, try “Enable the deadpan persona (冷面笑匠) at light intensity.”

## Muse One-Line Install

> Give https://github.com/aaa913121/memefy-agent to your Muse and say: "Install this skill"

Muse reads the built-in [`hosts/muse/`](hosts/muse/INSTALL.md) package ([`skill.yaml`](hosts/muse/skill.yaml) + [`SKILL.md`](hosts/muse/SKILL.md)) and sets up a workspace-local meme pool with mobile card sizing (≤ 240×180px, ≤ 150KB thumbnails).

## Start Here

- [Skill definition](skills/memefy-agent/SKILL.md) — end-of-reply meme flow, hard silence gates, and optional text persona.
- [Muse host package & install guide](hosts/muse/INSTALL.md) — Muse-specific `skill.yaml`, `SKILL.md`, and one-line install.
- [Grok Prompt-Only mode](hosts/grok/PROMPT_ONLY.md) and [MCP evaluation](docs/MCP_EVALUATION.md) — usage for hosts without a filesystem, and interface evaluation.
- [Muse / Grok Bot curator prompt](prompts/muse-grok-curator.md) — resolves real memes via `title + query + post_url`.
- [Install, uninstall & compatibility guide](docs/INSTALL.en.md) — KLIPY / GIPHY key setup, Windows notes, and the environment fallback matrix.
- [Standalone text prompt](prompts/standalone.md) — single-conversation prompt to paste into hosts without Skill support.
- [Optional persona voice examples](skills/memefy-agent/references/voices.md) — style reference when text roasting is enabled.
- [Source code](src/memefy_agent) ([`sources.py`](src/memefy_agent/sources.py) / [`fetch.py`](src/memefy_agent/fetch.py) / [`library.py`](src/memefy_agent/library.py) / [`ender.py`](src/memefy_agent/ender.py)) and [tests](tests).
- [Product plan](docs/PLAN.md), [conversation scenarios](docs/SCENARIOS.md), [v0.1 eval log](docs/EVAL_LOG.md), [TODO](TODO.md), and [License](LICENSE).

## Copyright & Attribution

- Source code and original sticker assets in `assets/` are licensed under [MIT](LICENSE).
- Third-party memes/GIFs fetched from KLIPY, GIPHY, Imgflip, Memegen, or Reddit remain the property of their respective owners and platforms. They are cached locally for personal use only, never committed to this repo, and include `*.meta.json` attribution sidecars (`Powered By GIPHY`, `Powered By KLIPY`, etc.).

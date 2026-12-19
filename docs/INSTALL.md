# 安裝、移除與相容性指南

[English](INSTALL.en.md) ｜ **繁體中文（本頁）**

`memefy-agent` 不需要背景常駐程序、外部資料庫或第三方 Python 套件。你可以依使用的 AI 宿主只安裝純文字 Skill，或搭配 Python 3.9+（僅標準函式庫；以 `pipx` / `uv` 打包安裝需 3.10+）使用 v0.2 多代理顯示層與 v0.3 終端降級預覽。

---

## 1. 安裝方式

**新對話自動貼圖**　執行 `./scripts/install.sh` 會在已偵測到的 Codex、Claude Code、Gemini、Kiro、Copilot CLI、OpenCode 和 Kilo 使用者指示檔加入標記區塊，保留手寫規則。新增代理後重跑一次即可。用 `--no-agent-rules` 可略過寫入，`./scripts/uninstall.sh` 會移除受管理區塊。只複製 SKILL.md 或用 pipx 安裝 CLI 不會寫入這些規則。實際顯示仍取決於代理是否讀取指示、可否執行工具及介面能否顯示圖片。

**離線圖庫**　內建目錄是網址清單。要下載全部可用圖片，執行 `~/.local/bin/memefy-fetch preload --download --all --count 342`。圖庫空白時安裝器預設從 Imgflip 和 Memegen 下載每種情境最多兩張起始圖。加上 `--offline` 可完全離線安裝。離線輪替會讀取目錄的多情境標籤，合併同內容圖片並盡量避開最近 12 次出圖。文字設定 `chaos` 不影響圖片。

### 一鍵全域安裝（推薦：所有專案立即可用）
於本專案根目錄執行安裝腳本（不寫死個人家目錄路徑，可重複執行）：

```bash
./scripts/install.sh
```

會自動建立以下軟連結與個人梗圖資料夾：
- `~/.local/bin/memefy-ender`（跨專案結尾出圖入口）
- `~/.local/bin/memefy-fetch`（跨專案匯入／同步／清理快取入口）
- `~/.local/bin/memefy-watch`、`~/.local/bin/memefy-hud`（實驗性分屏小窗，不列入建議用法）
- `~/.local/bin/memefy-wrap`（實驗性終端 inline 包裝）
- `~/.agents/skills/memefy-agent`（讓 Codex、Gemini CLI、agy 在任意專案都能找到本 Skill）
- `~/.claude/skills/memefy-agent`（偵測到 `~/.claude` 時建立；Claude Code 不讀 `~/.agents/skills`，新開的 session 才生效）
- `~/.memefy/memes/{greeting,chat,thinking,thanks,laugh,farewell,fixed,broken,waiting,claimed}`

預設**不會**修改 shell rc；要試用實驗性的 `agy` iTerm2／Kitty inline 插圖包裝，請改執行 `./scripts/install.sh --wrap-cli`。也可改用 `pipx install .` 或 `uv tool install .`（Python 3.10+）。

### A. Antigravity（`agy`）
- **工作區探索**：本儲存庫內建 [`.agents/skills.json`](../.agents/skills.json)，於本專案內可直接呼叫 `memefy-agent`。
- **跨專案使用**：已執行 `./scripts/install.sh`（連結至 `~/.agents/skills/memefy-agent`），或可視環境額外連結至 `~/.gemini/config/skills/memefy-agent`。

### B. Claude Code / Codex / Gemini CLI（通用 Skill 目錄）
執行 `./scripts/install.sh` 即已建立 `~/.agents/skills/memefy-agent`；若個別 CLI 另讀獨立目錄，可再補建 symlink：

```bash
mkdir -p ~/.codex/skills
ln -sfn "$(pwd)/skills/memefy-agent" ~/.codex/skills/memefy-agent
```

> 安裝後即預設開啟（Image-First，工作回覆結尾自動貼 1 張迷因圖並遵守硬性靜默閘門）；想加文字吐槽可說「`memefy-agent` 加冷面笑匠」，想暫停可說「先關掉 `memefy-agent`」。

### C. 無 Skill 支援的聊天介面
直接複製 [`prompts/standalone.md`](../prompts/standalone.md) 中的提示詞貼在對話開頭。

### D. v0.2 顯示層、v0.3 降級預覽與真實迷因來源 CLI（選配）
僅需 **Python 3.9+** 標準函式庫，免 `pip install`：

```bash
# 結尾自動貼迷因圖（任意專案目錄皆可直接執行）
memefy-ender --mood fixed --format directive
memefy-ender --mood fixed --source auto --allow-online --format directive

# 從 Meta Muse / Grok Bot 清單匯入，或單筆收圖／離線同步／清理快取
memefy-fetch import muse-memes.json
memefy-fetch add --mood broken https://example.com/this-is-fine.gif
memefy-fetch sync --mood fixed --provider auto --count 3
memefy-fetch prune --ttl-days 30 --max-mb 100

# 多代理顯示層（v0.2）與終端／圖片降級預覽（v0.3）
PYTHONPATH=src python3 -m memefy_agent.cli --input examples/standalone_events.json --source standalone --enable --mode normal --persona 冷面笑匠
PYTHONPATH=src python3 -m memefy_agent.preview --scenario fix_passed --env ssh --images
```

### E. 串接真實社群迷因來源與本機資料夾
1. **本機資料夾（免設定）**：把 `.png` / `.jpg` / `.gif` / `.webp` 放進 `~/.memefy/memes/<情境>/`（或設定 `MEMEFY_MEME_DIR`），支援 `fixed/`、`broken/`、`waiting/`、`claimed/` 與任何自訂分類資料夾。
2. **Meta Muse / Grok Bot 策展匯入**：複製 [`prompts/muse-grok-curator.md`](../prompts/muse-grok-curator.md) 讓你的社群 Bot 找圖並回傳 JSON，再用 `memefy_agent.fetch import` 收進本機。
3. **公開 API（選配）**：
   - `export KLIPY_API_KEY=...`（於 KLIPY Developers 申請免費 key，優先作為真實反應 GIF 來源）
   - `export GIPHY_API_KEY=...`（次順位反應 GIF 來源）
   - 未設定以上金鑰時，開啟 `--allow-online` 預設會使用免 Key 的 `classic` 經典反應圖庫（Imgflip + Memegen：Absolute Cinema、This Is Fine、Waiting Skeleton、Stonks 等；背景 `memefy-fetch sync` 約 35% 會改抓免 Key 的 `r/reactiongifs` 動態 GIF（單檔上限 6MB，已過濾 NSFW），`MEMEFY_CLASSIC_GIF_RATIO=0~1` 可調整比例；前台 800ms 延遲預算內只抓靜態圖；亦可用 `--source meme-api` 顯式改抓 `r/ProgrammerHumor`）。特定自選梗圖（如 Giga Chad）可用 `memefy-fetch add` 收進 `~/.memefy/memes/` 或設 `KLIPY_API_KEY` 搜動態 GIF。注意 Google Tenor 外部 API 已於 2026-06-30 停用，請改用 KLIPY 或 GIPHY。

---

## 2. 完整移除方式

1. **停用對話內角色**：在對話中說「先關掉 `memefy-agent`」。
2. **一鍵移除全域軟連結**（保留 `~/.memefy/memes/` 個人梗圖不被誤刪）：
   ```bash
   ./scripts/uninstall.sh
   ```
3. **移除工作區探索或個人資料夾（選配）**：刪除 `.agents/skills.json`，或手動執行 `rm -rf ~/.memefy`。

---

## 3. 相容性矩陣

### 代理宿主（純文字 v0.1）

| 宿主 | 載入路徑 | 驗證狀態 | 備註 |
|---|---|---|---|
| **Meta Muse** | `hosts/muse/skill.yaml` + `SKILL.md` | **已實測（手機小卡）** | 預設 `240×180px`、`≤ 150KB` 縮圖，見 [`hosts/muse/INSTALL.md`](../hosts/muse/INSTALL.md) |
| **Grok Bot（純對話）** | 貼入 [`hosts/grok/PROMPT_ONLY.md`](../hosts/grok/PROMPT_ONLY.md) | **Prompt-Only** | 無檔案系統，採 Markdown 小圖 URL；[MCP 評估見此](MCP_EVALUATION.md) |
| **Antigravity (`agy 1.6.0`)** | `.agents/skills.json` → `skills/memefy-agent/` | **已實測 12/12 PASS** | 見 [驗收紀錄](EVAL_LOG.md)；`agy` inline 插圖包裝為實驗性 opt-in（`./scripts/install.sh --wrap-cli`） |
| Claude Code | 只讀 `~/.claude/skills/`（安裝腳本會自動連結） | 完整支援（CLI） | 採標準 `SKILL.md` YAML frontmatter |
| Codex CLI | `~/.codex/skills/` 或 `~/.agents/skills/` | 完整支援（CLI） | 採標準 `SKILL.md` YAML frontmatter |
| Gemini CLI | `~/.gemini/skills/` 或 `~/.agents/skills/` | 完整支援（CLI） | 採標準 `SKILL.md` YAML frontmatter |
| 一般網頁／聊天室 | 貼入 `prompts/standalone.md` | 通用純文字 | 無需檔案系統存取 |

### Windows 支援說明

- `memefy-ender`、`memefy-fetch` 與核心 Python 模組支援 **Windows（Python 3.10+）**，建議使用 `pipx install .` 或 `uv tool install .` 安裝 console entry points。
- `scripts/install.sh`（bash + symlinks）與 `memefy-wrap`（POSIX `pty`/`termios`）僅限 macOS／Linux／WSL2；原生 Windows PowerShell 請直接使用 `memefy-ender`／`memefy-fetch`。

### 終端與輸出環境（v0.3 降級規則）

| 環境 | 預設圖片開啟時行為 | 實際輸出控制碼 | 失敗／缺失保底 |
|---|---|---|---|
| 純文字 CLI | 降級為 `kaomoji` 短顏文字 | 否（0 控制碼） | 純文字工作回報 |
| 窄螢幕（`< 60` 欄）／手機 SSH | 僅輸出 `short_text`，不切斷指令 | 否 | 純文字工作回報 |
| SSH（`SSH_CONNECTION`／`SSH_TTY`） | 強制降級為 `text_only` | 否 | 純文字工作回報 |
| tmux（`TMUX`） | 強制降級為 `text_only` | 否 | 純文字工作回報 |
| 本機 iTerm2 | `protocol_ready`；加 `--emit-protocol` 輸出 OSC 1337 | 僅 `--emit-protocol` 時輸出 | 缺檔改 `kaomoji` |
| 本機 Kitty | `protocol_ready`；加 `--emit-protocol` 輸出 APC | 僅 `--emit-protocol` 時輸出 | 缺檔改 `kaomoji` |
| Conclave 看板 | 保留原訊息與 `@收件人`/`[blocked]`，附 `alt_text` 與 Markdown | 否 | 純文字＋替代文字 |

---

## 4. 公開開源前檢查項

- [x] 確認並建立根目錄 [`LICENSE`](../LICENSE)（MIT），並同步更新 [`assets/manifest.json`](../assets/manifest.json) 的 `license` 欄位。
- [x] 完成 [`docs/BLIND_TEST.md`](BLIND_TEST.md) 盲測結論與公開版預設（`frequency = "notable"`）。
- [x] 確認沒有將個人 BYO 離線梗包或真實專案日誌加入版本控制。

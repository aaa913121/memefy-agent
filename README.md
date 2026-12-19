# memefy-agent Skill

[![CI](https://github.com/aaa913121/memefy-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/aaa913121/memefy-agent/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[English README](README.en.md) ｜ **繁體中文（本頁）**

讓 AI 同事在回報工作時，附上一張大家真的在用的反應迷因圖（偶爾也可以加一句你會想截圖的吐槽）。

**目前進度（v0.5.0）**　支援 **Cache-first 零等待出圖**（`< 150ms`、800ms 延遲預算）、**手機小卡縮圖渲染**（`--host muse` 預設 `240×180px`、`≤ 150KB`）、`~/.memefy/config.toml` **頻率控制**（公開版預設 `notable`）、持久化輪替不重複與 `like/dislike` 權重、**15 個內建場景**（含 `shipped`、`merge_conflict`、`flaky_test`、`docs_done`、`refactor_done`）、Meta Muse／Grok Bot `title + query + post_url` 策展匯入、出處 sidecar（`*.meta.json`）、`pipx` / `uv` 安裝與 [MIT 授權](LICENSE)。

## 實際效果 Demo

```text
> 開發  找到原因了。死亡時清掉了移動輸入，但攻擊佇列還在。
>       已補上清除邏輯，回歸測試 8/8 通過，手機尚未測試。
```

- **原生圖片桌面／GUI 宿主（Orca / IDE / Antigravity App，推薦）**：結尾直接原生內嵌反應 GIF／梗圖卡片，捲動歷史完整保留、不遮擋主回覆與指令複製。
- **手機聊天（Meta Muse / Grok）**：自動偏好橫式並裁成 `4:3`、`≤ 240×180px` 小卡（縮圖 `≤ 150KB`），點擊再看大圖，不撐滿整個對話泡泡。
- **終端機 CLI（`agy` / iTerm2，實驗性）**：透過 `memefy-wrap` 與 `[memefy:<情境>]` 7 行預留區塊，在**當前可見畫面內**近零延遲（~4ms）inline 顯示圖片；但被 TUI 推入終端機歷史捲動區（scrollback）的較舊回合可能退回顯示為標籤文字（見下方適用場景與已知限制）。
- 拿掉圖片後，工作資訊、數字與未測項目仍然完整。

## 適用場景與宿主支援矩陣

> **建議優先使用原生支援圖片渲染的宿主**（Orca、Meta Muse、Antigravity App／IDE 聊天面板）。全畫面重繪型終端機 TUI（如 `agy` 的 Ink 介面）受限於 VT100／iTerm2 無法回頭修改已捲入 scrollback 的舊行，終端 `inline` 模式定位為**實驗性體驗**。

| 宿主 | 支援等級 | 安裝／使用方式 | 適用說明與已知限制 |
|---|---|---|---|
| **Orca 聊天介面** | **推薦・完整支援（原生圖卡）** | `./scripts/install.sh` 或 `pipx install .` | 原生 `::orca-visual` 內嵌圖卡，捲動歷史完整保留 |
| **Meta Muse** | **推薦・完整支援（手機小卡）** | 一句話：`把 https://github.com/aaa913121/memefy-agent 交給你的 Muse，說：「安裝這個 skill」` | 使用 [`hosts/muse/`](hosts/muse/INSTALL.md)，workspace 本機圖池 + 手機小卡 |
| **支援 Markdown 圖片的 GUI / IDE** | **推薦・完整支援** | `pipx install .` 或 `./scripts/install.sh` | 採標準 `SKILL.md` 輸出 `![...](/路徑)`，由宿主原生渲染 |
| **終端機 TUI CLI（`agy` / Claude Code / Codex / Gemini CLI + iTerm2）** | **實驗性（opt-in）** | `./scripts/install.sh --wrap-cli`（預設不包裝 shell rc；僅在 iTerm2 / Kitty / WezTerm 且非 `tmux` 時自動啟用） | 可見畫面內透過 `[memefy:<情境>]` 零工具延遲（~4ms）顯示；**限制**：捲入終端機 scrollback 的較舊回合會退回 `[memefy:...]` 文字。若要避免可改用分屏 `memefy-hud` 或 `memefy-wrap --mode overlay` |
| **Grok Bot（純對話）** | **Prompt-Only** | 貼上 [`hosts/grok/PROMPT_ONLY.md`](hosts/grok/PROMPT_ONLY.md) | 無需檔案系統，採 Markdown 小圖 URL |
| **一般網頁／聊天室** | **純文字／策展** | 貼上 [`prompts/standalone.md`](prompts/standalone.md) | 零環境依賴 |

### 終端機 CLI 常見問題與已知限制

在一般終端機 CLI（例如 `agy`、Claude Code、Codex、Gemini CLI）中使用時，會遇到以下終端機協定本身的限制：

1. **終端機模擬器必須支援圖片協定**：`inline` 圖片需要支援 iTerm2 Inline Images（`OSC 1337`）或 Kitty Graphics 協定的終端機（如 iTerm2、WezTerm、Kitty）。macOS 內建 `Terminal.app`、一般 SSH、或未開啟 passthrough 的 `tmux` 會自動降級為純文字／路徑提示，無法顯示圖片。
2. **全畫面重繪型 TUI 的歷史捲動（scrollback）限制**：像 `agy` 這類 Ink TUI 內部只保存純文字；當新訊息把較舊的回合推離第 0 行進入終端機 scrollback 後，VT100／iTerm2 協定無法回頭改寫 scrollback 內的舊行，因此往上滑時較舊的圖片可能退回顯示為 `[memefy:...]` 標籤文字（當前可見畫面內的最新圖片則正常顯示）。
3. **重繪時的短暫閃爍**：每當輸入框換行、開啟 `/` 選單或 TUI 觸發全畫面重繪時，宿主 CLI 會先畫出原始標籤文字，再由 `memefy-wrap` 於 ~25ms 後補畫回圖片，視覺上可能出現極短暫的閃動。
4. **自動偵測與靜默保護（從 Orca 退回一般終端機不會出問題）**：
   - `memefy-ender --host auto` 內建環境白名單：只有在偵測到 **Orca**（`ORCA_CHAT_SCRATCH_DIR`）、**原生圖片 IDE / App**（`TERM_PROGRAM=vscode|cursor|windsurf`、`ANTIGRAVITY_IDE`／`ANTIGRAVITY_APP`）、明確設定 `MEMEFY_HOST`（優先於自動偵測，在 Orca 內也能強制指定其他宿主）、或明確啟用 `memefy-wrap`（`MEMEFY_WRAPPED=1`）時才輸出；其餘一般純終端機會自動回傳 `emitted: false`（`reason: unsupported_terminal`）並**完全靜默**（不印圖片、不印標籤、不寫暫存檔）。若要強制輸出可顯式指定 `--host markdown` 或 `MEMEFY_ALLOW_PLAIN_TERMINAL=1`。
   - `./scripts/install.sh` 預設**不會**修改 shell rc；即使顯式加上 `--wrap-cli`，產生的 `agy()` 函式也會在 macOS `Terminal.app` 或 `tmux` 內自動退回原始 `command agy`。
5. **設計決議：終端機預設靜默**：因上述終端協定限制持續造成零碎問題，一般終端機一律維持靜默，不提供貼圖。要看迷因圖請在 **Orca、Meta Muse 或支援 Markdown 圖片的 IDE / App** 中使用。`memefy-wrap`／`memefy-hud` 僅保留為實驗性 opt-in，不列入建議用法。

## 真實迷因的 3 種取得方式（無 AI 生成圖）

1. **請你自己的 Meta Muse／Grok Bot 找熱門真圖再匯入**（最貼近當下社群流行）：
   用 [`prompts/muse-grok-curator.md`](prompts/muse-grok-curator.md) 的提示詞讓 Muse／Grok 回傳直連網址 JSON，再一鍵收進本機：
   ```bash
   memefy-fetch import muse-memes.json
   ```
2. **直接丟進 `~/.memefy/memes/`（免設定）** 或單筆收圖：
   ```text
   ~/.memefy/memes/
   ├── fixed/      # 修好了、測試通過、收工慶祝
   ├── broken/     # 報錯、重現失敗、崩潰現場
   ├── waiting/    # 卡住 [blocked]、等別人回、交接還沒領
   └── <自訂名>/   # 任何自訂分類資料夾（支援 .gif / .jpg / .png / .webp）
   ```
   ```bash
   memefy-fetch add --mood broken https://example.com/this-is-fine.gif
   ```
3. **接公開真實反應 GIF / 迷因 API（自動快取至 `~/.memefy/cache/`）**：
   - 有設 `KLIPY_API_KEY` → 優先走 **KLIPY** 反應 GIF 搜尋
   - 有設 `GIPHY_API_KEY` → 走 **GIPHY** 反應 GIF 搜尋
   - 兩者都沒設 → 走免 Key **`classic`**（Imgflip + Memegen 精選一眼秒懂反應圖，如 Absolute Cinema、Leonardo Cheers、Stonks、This Is Fine、Waiting Skeleton；背景同步約 35% 會改抓免 Key 的 `r/reactiongifs` **動態 GIF** 存進快取，之後秒出，可用 `MEMEFY_CLASSIC_GIF_RATIO=0~1` 調整、設 `0` 關閉；想搜特定圖如 Giga Chad 可用 `memefy-fetch add` 存進 `~/.memefy/memes/` 或設定 `KLIPY_API_KEY`；亦可用 `--source meme-api` 顯式改抓 Reddit）

## 預期用法

**新對話自動貼圖**　執行 `./scripts/install.sh` 會在已偵測到的 Codex、Claude Code、Gemini、Kiro、Copilot CLI、OpenCode 和 Kilo 使用者指示檔加入標記區塊，保留手寫規則。新增代理後重跑一次即可。用 `--no-agent-rules` 可略過寫入，`./scripts/uninstall.sh` 會移除受管理區塊。只複製 SKILL.md 或用 pipx 安裝 CLI 不會寫入這些規則。實際顯示仍取決於代理是否讀取指示、可否執行工具及介面能否顯示圖片。

**離線圖庫**　內建目錄是網址清單。要下載全部可用圖片，執行 `~/.local/bin/memefy-fetch preload --download --all --count 342`。圖庫空白時安裝器預設從 Imgflip 和 Memegen 下載每種情境最多兩張起始圖。加上 `--offline` 可完全離線安裝。離線輪替會讀取目錄的多情境標籤，合併同內容圖片並盡量避開最近 12 次出圖。文字設定 `chaos` 不影響圖片。

- **安裝後即預設開啟（Image-First，一般聊天與工作回覆皆可貼圖）**：完成一般聊天、打招呼或工作回覆後，結尾自動依場景貼 1 張真實迷因圖（純指令／JSON、資安高風險、權限邊界、已停用場景等閘門會自動不貼圖）。
- **內建 15 個預設場景，並可自行增修／開關**：
  - 日常聊天：`greeting`（打招呼）、`chat`（一般閒聊）、`thinking`（思考／疑問）、`thanks`（感謝／認同）、`laugh`（搞笑／吐槽）、`farewell`（道別／下班）
  - 工作開發：`fixed`（修好／通過）、`broken`（報錯／撞牆）、`waiting`（等待／阻塞）、`claimed`（已接手）、`shipped`（上線／發布）、`merge_conflict`（合併衝突）、`flaky_test`（不穩定測試）、`docs_done`（文件完成）、`refactor_done`（重構完成）
  - 可用 `memefy-ender --list-scenarios` 查看，或用 `memefy-fetch scenarios init|set|enable|disable|remove` 寫入 `~/.memefy/scenarios.json`。
- 「`memefy-agent` 順便開冷面笑匠，文字也吐槽一下。」（選配開啟文字人設）
- 「這次只給我指令。」（單次跳過貼圖與裝飾）
- 「先關掉 `memefy-agent`。」（當前對話持續關閉，直到說「開 `memefy-agent`」重開）

```bash
# 全域安裝（一次設定，所有專案目錄皆可直接用 memefy-ender / memefy-fetch 與全域 Skill）
./scripts/install.sh
# 本機無圖時允許向公開真實來源抓圖（Orca 自動顯示內嵌圖卡）
memefy-ender --mood fixed --source auto --allow-online --format directive
# 離線同步幾張真實社群梗圖進本機庫，或清理過期快取
memefy-fetch sync --mood broken --provider auto --count 3
memefy-fetch prune --ttl-days 30 --max-mb 100
# 檢查內建 340+ 高熱度迷因網址目錄與下載狀態（可選預先下載進本機加速）
memefy-fetch preload --status
memefy-fetch preload --download --all --count 2 --background
# 多代理事件流（v0.2）
PYTHONPATH=src python3 -m memefy_agent.cli --input examples/standalone_events.json --source standalone --enable --mode normal --persona 冷面笑匠
```

- **預載網址庫＋版權標示＋自動背景補新圖**：內建 340+ 高熱度經典反應圖網址（涵蓋全部 15 個情境），可直接使用或自選預先下載進本機快取加速；每次發出皆自動附上原始來源與出處標示（`show_attribution = true`）。開啟線上模式時，超過 `refresh_interval_hours = 24.0` 或該情境快輪完（`refresh_low_pool_threshold = 2`）時會在背景非同步補抓 1～2 張新圖並自動清理過期快取。

## Muse 一句話安裝

> 把 https://github.com/aaa913121/memefy-agent 交給你的 Muse，說：「安裝這個 skill」

Muse 會直接讀取內建的 [`hosts/muse/`](hosts/muse/INSTALL.md) 套件（[`skill.yaml`](hosts/muse/skill.yaml) + [`SKILL.md`](hosts/muse/SKILL.md)），設定 workspace 內圖池與手機小卡尺寸（≤ 240×180px、≤ 150KB 縮圖）。

## 從這裡開始

- [Skill 核心定義](skills/memefy-agent/SKILL.md) — 結尾貼圖流程、硬性靜默閘門與選配文字人設。
- [Muse 宿主套件與安裝指南](hosts/muse/INSTALL.md) — Muse 專用 `skill.yaml`、`SKILL.md` 與一句話安裝。
- [Grok Prompt-Only 模式](hosts/grok/PROMPT_ONLY.md) 與 [MCP 評估報告](docs/MCP_EVALUATION.md) — 無檔案系統宿主用法與介面評估。
- [Muse / Grok Bot 策展提示詞](prompts/muse-grok-curator.md) — 改採 `title + query + post_url` 解析真實圖庫。
- [安裝、移除與相容性指南](docs/INSTALL.md) — KLIPY／GIPHY Key 設定、Windows 說明與環境降級矩陣。
- [純文字獨立版提示詞](prompts/standalone.md) — 給無 Skill 宿主複製貼上使用的單對話提示。
- [選配：角色語氣範例](skills/memefy-agent/references/voices.md) — 若同時開啟文字吐槽時的風格對照。
- [原始碼](src/memefy_agent)（[`sources.py`](src/memefy_agent/sources.py) / [`fetch.py`](src/memefy_agent/fetch.py) / [`library.py`](src/memefy_agent/library.py) / [`ender.py`](src/memefy_agent/ender.py)）與測試（[`test_sources_and_fetch.py`](tests/test_sources_and_fetch.py) / [`test_library_and_ender.py`](tests/test_library_and_ender.py) / [`test_multi_agent.py`](tests/test_multi_agent.py) / [`test_media_and_packs.py`](tests/test_media_and_packs.py)）。
- [產品與技術規劃](docs/PLAN.md)、[對話驗收案例](docs/SCENARIOS.md)、[v0.1 文字驗收紀錄](docs/EVAL_LOG.md)、[工作清單](TODO.md) 與 [授權條款](LICENSE)。

## 版權與來源聲明（Copyright & Attribution）

- 本專案程式碼採用 [MIT 授權](LICENSE)，原創貼圖素材亦為 MIT。
- 透過 KLIPY、GIPHY、Imgflip、Memegen 或 Reddit 抓回本機的社群迷因圖，**版權皆屬於原作者與原平台**，僅供個人本機使用；本工具預設將快取圖片與 `*.meta.json` 來源 sidecar 存在本機，**不會**將第三方迷因圖納入公開 git repo，並於輸出 metadata 中保留 `attribution`（例如 `Powered By GIPHY` / `Powered By KLIPY`）。

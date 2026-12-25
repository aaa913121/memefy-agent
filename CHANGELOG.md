# 變更紀錄

## 未發布

- 內建圖庫新增 111 個反應 GIF 網址（Reddit，僅連結、不收檔案），清單在 `data/curated_gifs.json`，重建或更新圖庫時自動併入。圖庫共 467 筆。
- 新增專案規定：第三方媒體只能以網址進 repo（`AGENTS.md`、`tests/test_media_policy.py`）。
- 內建圖庫新增 14 張網路梗圖（Giga Chad 系列、Yes Chad、Virgin vs Chad、Faker 系列、Wojak、Soyjak Pointing），來源為 Imgflip 空白模板，已掛到對應情境；重新產生圖庫時由 `EXTRA_IMGFLIP_TEMPLATES` 補入。圖庫共 356 張。
- `memefy-fetch classify` 預設提供一次性代理看圖分類，選圖只讀索引。原本的 CLIP 辨識改用 `--local` 明確啟動。

- 自動情境由 15 種擴充至 31 種，另保留手動 `wildcard`。修正問候誤配、舊快取分類與同名模板重複問題。
- 本機選圖新增 `--list-candidates`、`--agent-pick`、`--memory-pick`，可在同一情境內混合輪替、代理提名和個人偏好。
- 安裝器會為七種代理加入新對話貼圖指示，空圖庫會下載起始圖片。可用 `--no-agent-rules` 略過指示，或用 `--offline` 停用下載。
- 離線選圖沿用目錄的多情境標籤，合併同內容圖片，並盡量避開最近 12 次使用的圖片。

- **Claude Code 安裝**：Claude Code 只讀 `~/.claude/skills`、不讀共用的 `~/.agents/skills`，過去只裝 Claude Code 的使用者無法觸發本 Skill。`install.sh` 偵測到 `~/.claude` 時另建 `~/.claude/skills/memefy-agent` 連結（遇到非連結的同名路徑則略過），`uninstall.sh` 一併移除；中英文 INSTALL 相容表同步更正。
- **英文文件**：新增 `docs/INSTALL.en.md`，`README.en.md` 補齊與中文版相同章節；修正中文 INSTALL 過時內容（安裝腳本實際建立的 5 個指令與 10 個資料夾、`agy` 包裝改為 `--wrap-cli` opt-in、打包安裝需 Python 3.10+）。README／INSTALL 明載「一般終端機預設靜默」為設計決議，`memefy-wrap`／`memefy-hud` 僅保留為實驗性 opt-in。
- **修正 CI**：`test_ender_publishes_state_and_watch_once_reads_it` 明確指定 `--host markdown`，不再因 CI 純終端被靜默保護擋下而失敗（自 `9fbbe9a` 起 CI 持續紅燈）。
- **classic 免 Key 動態 GIF 層**：`search_classic` 依 `MEMEFY_CLASSIC_GIF_RATIO`（預設 0.35，0 關閉、1 每次優先）從 `r/reactiongifs` 取 NSFW 過濾後的 `.gif` 排在靜態模板前，失敗自動降級；classic 下載的 GIF 單檔上限 6MB。前台 800ms 延遲預算路徑固定跳過 GIF 層（多 MB 的 GIF 會超時導致整張不出），改由背景 `memefy-fetch sync` 抓進快取後秒出。指定 `--query` 時不走 GIF 層。
- **修正宿主偵測優先序**：明確設定的 `MEMEFY_HOST` 現在優先於 Orca 自動偵測（`ORCA_CHAT_SCRATCH_DIR`），在 Orca 內也能強制指定 grok／muse 等宿主；修復在 Orca 中執行時 `test_host_profiles_registry_and_ender_muse_grok_json` 失敗的問題。

## v0.5.0（2026-12-18）

- **Issue 1 & 2（Host Profiles 與手機小圖渲染）**：新增 `hosts.py`、`image_info.py`（零依賴 PNG/GIF/JPEG/WebP 尺寸解析）與 `thumbnails.py`（`≤ 480px`、`≤ 150KB` 縮圖、`4:3` 裁切、動畫 GIF 縮放），新增 `--host muse|grok`、`--size small|medium|large`、`--max-width` 與橫式優先選圖。
- **Issue 3 & 4（Muse 內建套件與 Grok Prompt-Only / MCP 評估）**：新增 `hosts/muse/`（`skill.yaml`、`SKILL.md`、`INSTALL.md`）與一句話安裝、`hosts/grok/PROMPT_ONLY.md` 及 `docs/MCP_EVALUATION.md`。
- **Issue 5 & 10（策展 query 解析與版權 Attribution Sidecar）**：`prompts/muse-grok-curator.md` 與 `sources.py` 支援 `title + query + post_url` 解析（相容舊版 `url`）、逐筆失敗原因回報與 `*.meta.json` 來源 sidecar。
- **Issue 6（Cache-first 與延遲預算）**：`ender.py` 改為本機／快取優先選圖與 800ms 延遲預算；`sources.py` 為 classic 清單加上 24 小時 TTL 快取；`memefy-fetch sync` 新增 `--all` 與 `--background`。
- **Issue 7 & 12（頻率控制、持久化輪替與細分場景）**：新增 `config.py`（`~/.memefy/config.toml`、`notable` 預設）與 `history.py`（跨對話不重複輪替與 `like/dislike` 回饋），擴充 `shipped`、`merge_conflict`、`flaky_test`、`docs_done`、`refactor_done` 五個工程場景。
- **Issue 8, 9, 11（公開分發、雙語文件與下載安全）**：`install.sh` 的 shell rc 包裝改為 opt-in（`--wrap-cli`）；新增 `pyproject.toml`、GitHub Actions CI、中英雙語 `README.en.md`、Windows 說明、redirect SSRF 逐跳重驗證與圖片尺寸上限防護。

## 早期草創紀錄 [QA: Gemini-Pro]

- 建立 memefy-agent 規劃草案、分階段工作清單與 12 個驗收案例。尚未實作或安裝技能。
- 2026-12-18 恢復規劃文件，將專案與預定的 Skill 路徑統一改名為 memefy-agent。
- 2026-12-18 實作 v0.1 純文字 Skill（`skills/memefy-agent/SKILL.md`、`references/voices.md`）、無 Skill 獨立提示詞（`prompts/standalone.md`）與工作區探索設定（`.agents/skills.json`），並於 `agy 1.6.0` 完成 12 項合成驗收案例驗證（記錄於 `docs/EVAL_LOG.md`）。
- 2026-12-18 實作 v0.2 多代理唯讀顯示層（`src/memefy_agent/`）、Conclave 選配轉接器（`src/memefy_agent/adapters/conclave.py`）、合成測資（`examples/`）與自動化測試（`tests/test_multi_agent.py`）；補齊 v0.1 盲測包（`docs/BLIND_TEST.md`），並於 `docs/PLAN.md` 記錄 v0.3 BYO 離線社群熱梗策展界線。
- 2026-12-18 實作 v0.3 原創 128×128 PNG 貼圖產生器與清單（`scripts/generate_assets.py`、`assets/stickers/*.png`、`assets/manifest.json`）、終端／SSH／tmux／窄螢幕／Conclave 降級預覽（`src/memefy_agent/media.py`、`preview.py`）、BYO 離線梗包 Schema 與載入器（`schemas/local_pack.schema.json`、`packs.py`）、自動化測試（`tests/test_media_and_packs.py`）與安裝相容性指南（`docs/INSTALL.md`）；尚待確認開源授權。
- 2026-12-18 新增 MIT `LICENSE`，並將 `scripts/generate_assets.py` 與 `assets/manifest.json` 的素材授權同步更新為 `MIT`。
- 2026-12-18 依使用者需求將產品主軸調整為 **Image-First（結尾自動貼迷因圖，文字人設改為選配）**：完成免設定本機梗圖掃描與挑圖器（`src/memefy_agent/library.py`）、Orca／Markdown／終端結尾貼圖 CLI（`src/memefy_agent/ender.py`），並同步更新 `SKILL.md`、`standalone.md`、`README.md`、`PLAN.md`、`INSTALL.md` 與 `TODO.md`。
- 2026-12-18 移除早期 AI 生成迷因圖，改接真實社群迷因來源：新增 `src/memefy_agent/sources.py` 與 `fetch.py`（支援 Meta Muse／Grok Bot 策展提示與一鍵匯入 `prompts/muse-grok-curator.md`、KLIPY、GIPHY、免 Key `meme-api.com`、圖片檔頭檢驗、SHA-256 去重與快取清理）及離線單元測試 `tests/test_sources_and_fetch.py`。
- 2026-12-18 新增跨專案自定位包裝腳本（`skills/memefy-agent/scripts/memefy-ender`、`memefy-fetch`）與一鍵安裝／移除腳本（`scripts/install.sh`、`scripts/uninstall.sh`），並同步更新 `SKILL.md`、`README.md`、`docs/INSTALL.md` 及跨目錄單元測試。
- 2026-12-18 新增免 Key `classic` 經典反應迷因來源（Imgflip + Memegen：Absolute Cinema、Leonardo Cheers、Stonks、This Is Fine、Hide the Pain Harold、Waiting Skeleton 等）並將其設為無金鑰預設線上備案（取代較冗長的 Reddit 貼文截圖）。

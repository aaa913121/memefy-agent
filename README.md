# memefy-agent

[![CI](https://github.com/aaa913121/memefy-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/aaa913121/memefy-agent/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[English README](README.en.md) ｜ **繁體中文（本頁）**

讓 AI 在回覆結尾放一張符合當下情境的迷因圖或 GIF。測試終於全綠、合併又衝突了，或只是說聲早安，代理都能從本機圖庫選圖。預設只貼圖，想聽吐槽再開啟文字人設。

## Why not just prompt it?（直接叫 agent 貼不就好？）

你當然可以直接叫 agent 附 meme——然後它會附三天，第四天開始忘記，第五天在你處理資安事件時貼一張 This is Fine。

差別在四件事：

1. **它記得住。** 一句口頭交代會隨著 context 變長、換 session 慢慢淡掉；skill 是每次回覆前都被載入的規則，送出前還有檢查。
2. **圖是真的，而且不重複。** 叫 agent 自己貼，它只能貼它記得的幾個 URL，可能是死連結，或同一張連貼一週。memefy 有 342 張內建圖庫、挑圖器和出圖歷史，盡量避開最近用過的，來源標註自動附上。
3. **它知道什麼時候閉嘴。** 純 code、權限確認、安全事件這類場景自動安靜，不用你每次糾正。
4. **跨 agent 一致。** 裝一次，行為一致，不用在每個 host 各講一次、各養成不同習慣。

一句話：memefy 專門解決三件事——記得貼、貼對圖、該閉嘴時閉嘴。

## 為什麼一般 CLI／終端機不太適合

memefy 的本體是「貼一張圖」，但大多數終端機天生只顯示文字。agent 就算選好圖了，你在終端機裡也只會看到一行圖片路徑或 Markdown 語法，看不到圖本身——等於笑話講完了，梗圖沒送到。

所以它在不同環境會自動退一步：

- **純文字終端機**：不貼圖，改附一個短顏文字，至少有個表情。
- **SSH 連線、tmux 裡面**：圖片傳不過去或會把畫面弄亂，直接只給文字，保住工作回報乾淨。
- **手機 SSH、窄螢幕**：只留一句短話，不切斷你正在看的指令。
- **iTerm2、Kitty 這種支援圖片的終端機**：可以真的把圖顯示出來，但要另外開選項，畫面重繪時可能閃爍，捲上去之後圖也會變回文字標籤。

一句話總結：它最適合能顯示圖片的聊天介面（Orca、IDE、手機上的 Muse）。在純文字終端機裡它不會硬塞圖片路徑給你看，會自動降級成顏文字或純文字——該好笑的時候好笑，該乾淨的時候乾淨。

## 快速安裝

在 macOS 或 Linux 準備好 Git、Bash 和 Python 3.9 以上版本，再執行：

```bash
git clone https://github.com/aaa913121/memefy-agent.git
cd memefy-agent
./scripts/install.sh
```

**安裝後開一個新的 Orca 聊天，試著說「早安！」** 不必點名技能。一般終端機預設不顯示圖片。安裝器會建立指向這個專案的符號連結，請保留下載的資料夾。

安裝器會在偵測到的代理使用者指示檔加入貼圖規則。若本機完全沒有圖，會從 Imgflip 和 Memegen 為 31 種自動情境各下載最多 2 張起始圖，不需要 API 金鑰。

| 你的需求 | 在專案根目錄執行 |
|---|---|
| 已安裝舊版，想補上自動觸發規則 | `git pull --ff-only && ./scripts/install.sh` |
| 後來才安裝其他代理 | 先啟動該代理一次，再重跑 `./scripts/install.sh` |
| 安裝期間不下載圖片 | `./scripts/install.sh --offline` |
| 略過代理指示檔，保留現有設定 | `./scripts/install.sh --no-agent-rules` |
| 移除工具連結和安裝器管理的規則，保留個人圖庫 | `./scripts/uninstall.sh` |

## 如何更新

用 `./scripts/install.sh` 安裝後，**一般更新只需在原本的專案資料夾執行一次**：

```bash
git pull --ff-only
```

安裝器用符號連結把全域 Skill 和指令指向這份原始碼。如果你已經用 Git 圖形介面更新，或直接在這份原始碼上開發，就不用再執行上述指令。即使尚未提交或推送，本機修改也會生效。

| 更新內容 | 何時生效 |
|---|---|
| 選圖程式、情境、權重或內建目錄 | 下次執行指令時。已在執行的 `memefy-wrap` 或 `memefy-watch` 請重新啟動。更新目錄不會自動下載新圖。 |
| `SKILL.md` | 代理下次讀取時。開新對話可避免沿用舊指示。 |
| 安裝器管理的全域指示、新增的工具連結或新代理 | 在專案根目錄重跑 `./scripts/install.sh`，再開新對話。 |

如果移動或重新命名了專案資料夾，請在新位置重跑安裝器來修復連結。單獨用 `pipx install .` 安裝的 CLI 有獨立環境，請在更新原始碼後執行 `pipx install --force .` 重新安裝。

## 哪些代理會自動貼圖？

安裝器支援以下七種代理的預設使用者目錄。只複製 `SKILL.md` 或執行 `pipx install .` 不會加入自動觸發規則。

| 代理 | 使用者指示檔 |
|---|---|
| Codex | `~/.codex/AGENTS.md` |
| Claude Code | `~/.claude/CLAUDE.md` |
| Gemini CLI | `~/.gemini/GEMINI.md` |
| Kiro | `~/.kiro/steering/memefy-agent.md` |
| Copilot CLI | `~/.copilot/copilot-instructions.md` |
| OpenCode | `~/.config/opencode/AGENTS.md` |
| Kilo | `~/.config/kilo/AGENTS.md` |

代理需要能讀取指示並執行本機工具，聊天介面也要能顯示圖片。Orca 使用原生圖卡，支援本機 Markdown 圖片的 IDE 可顯示內嵌圖。手機聊天請看 [Muse 安裝指南](hosts/muse/INSTALL.md) 或 [Grok 提示詞](hosts/grok/PROMPT_ONLY.md)。

## 沒看到圖？

先在終端機測試本機選圖。這行會印出 Markdown 圖片語法，方便確認路徑，終端機本身不會顯示圖卡。

```bash
~/.local/bin/memefy-ender --mood greeting --host markdown --no-history --format directive
```

| 測試結果 | 下一步 |
|---|---|
| 找不到指令 | 確認原專案資料夾還在，從該目錄重跑安裝器。 |
| 沒有輸出 | 檢查 `greeting` 是否啟用，並在 `~/.memefy/memes/greeting/` 放一張圖片後重試。 |
| 有圖片路徑，聊天裡卻沒圖 | 確認代理讀到了上表的規則、有權執行工具，並在支援圖片的介面開新對話。 |
| 只有特定回覆沒圖 | 純指令、JSON、敏感事件、等待授權或重複報錯時，技能會保持安靜。 |

<details>
<summary>想在終端機裡看圖？</summary>

`./scripts/install.sh --wrap-cli` 會在 shell 設定檔加入實驗性的 `agy` 包裝函式。重開 iTerm2、Kitty 或 WezTerm，在 tmux 外使用。畫面重繪可能短暫閃爍，舊圖捲出視窗後可能變回文字標籤。預設安裝不修改 shell 設定。詳見[相容性指南](docs/INSTALL.md)。

</details>

## 沿用自己的迷因資料夾

已有圖庫的話，可以讓代理直接讀取原資料夾，無須搬移或複製。假設圖庫位於 `~/Pictures/My Memes`，先在終端機試用：

```bash
export MEMEFY_MEME_DIR="$HOME/Pictures/My Memes"
~/.local/bin/memefy-ender --mood fixed --list-candidates
```

把範例路徑換成你的圖庫根目錄。這個設定會保留預設圖庫和下載快取。第二行列出所有符合 `fixed` 的候選圖，不會消耗輪替次數。

**圖片如何配對？** 資料夾名稱和檔名中的情境標籤優先。沒有標籤的圖可用下方的代理看圖分類。

| 圖庫內的相對路徑 | 配對方式 |
|---|---|
| `fixed/貓咪拍手.gif` | 依子資料夾配對修復成功 |
| `laugh-cat.jpg` | 依檔名中的 `laugh` 配對笑場 |
| `cats/IMG_1234.png` | 可用 `--mood cats` 手動選取。若想在修好時使用，可改名為 `cats/fixed-1234.png` |

**長期使用**時，可把上面的 `export` 加進 `~/.zshrc` 或 `~/.bashrc`，再從新終端機啟動代理。從桌面開啟的 App 可能讀不到 shell 變數，請在該 App 的代理啟動環境設定 `MEMEFY_MEME_DIR`，或把選定的圖片放進 `~/.memefy/memes/<情境>/`。

**只想單次使用指定圖庫**時，可重複傳入 `--meme-dir` 指定多個資料夾。這會取代該次的預設搜尋路徑。若也要用下載快取，請加上 `--cache-dir "$HOME/.memefy/cache"`。只加入你願意在聊天中顯示的圖片。

### 讓代理看圖分類一次

在支援看圖和本機工具的代理裡說「請用 memefy-agent 幫我分類這個資料夾裡的迷因圖」，並指定路徑。**一般安裝就能用，無須下載額外模型。** 若使用雲端代理，圖片可能送往該代理的服務商處理，也可能使用模型額度。只選擇願意分享的圖片。

代理逐批看圖，替每張圖選 1 至 3 個情境。手動標籤優先，無把握的圖片標成 `review`，不自動配對。分類索引存於 `~/.memefy/vision/tags-v1.json`，原圖不搬移。平常選圖只查索引。新增、修改或移動圖片後，再請代理分類一次，已處理且未變動的圖片會略過。

以下指令只列出待看圖片，終端機本身不會判讀內容。預設讀取個人圖庫與 `MEMEFY_MEME_DIR`，指定 `--dir` 時請在寫入時也帶上同一路徑。要持續使用外部資料夾，請保留上面的環境變數設定。

```bash
~/.local/bin/memefy-fetch classify --limit 12
```

代理用 `classify --set "ID=fixed,relief"` 儲存結果，或用 `ID=review` 暫不配對。要重分舊圖可加 `--force`。如果圖片不能交給雲端代理，可手動標記，或自行安裝選配的本機 CLIP 模型（`./scripts/setup-vision.sh`，Python 3.10+，約 345 MiB），再執行 `~/.local/bin/memefy-fetch classify --local`。舊版分類索引仍然有效。設 `MEMEFY_VISION=0` 可停用選圖時的索引套用。

## 想讓圖片更多樣？

內建目錄收錄 **342 筆圖片網址**。先看本機下載進度，再按需要下載所有可用圖。網址可能失效，也可能指向同一張圖。在 [內建圖片目錄](docs/CATALOG.md) 可以直接預覽全部圖片。

```bash
~/.local/bin/memefy-fetch preload --status
~/.local/bin/memefy-fetch preload --download --all --count 342
```

圖片快取在 `~/.memefy/cache/`。你也可以把自己的 GIF、JPG、PNG 或 WebP 放進 `~/.memefy/memes/fixed/` 等情境資料夾。選圖時會讀取多個情境標籤、合併內容相同的圖片，並在有其他選擇時避開最近 12 次使用的圖片。

**`chaos` 只影響文字吐槽強度。** 想換圖，請擴充常用情境的圖庫，或用 `~/.local/bin/memefy-ender --list-scenarios` 查看可用分類。

| 類別 | 情境 |
|---|---|
| 日常聊天 | `greeting`、`chat`、`thinking`、`thanks`、`laugh`、`farewell` |
| 工作進度 | `fixed`、`broken`、`waiting`、`claimed`、`shipped` |
| 開發細節 | `merge_conflict`、`flaky_test`、`docs_done`、`refactor_done` |
| 對話語氣 | `choice`、`skeptical`、`confused`、`surprised`、`awkward`、`facepalm`、`insight`、`applause`、`exhausted` |
| 排查與解說 | `investigating`、`root_cause`、`retry`、`regression`、`relief`、`workaround`、`explain` |

### 代理怎麼挑圖？

「找到原因」用 `root_cause`，「先暫時繞過」用 `workaround`，「修好且驗證通過」才用 `fixed`。未分類模板留在 `wildcard`，只在明確要求時使用。舊版使用者若只有少量起始圖，可用上面的下載指令補齊新情境。

先篩出符合情境的本機圖，再以 **情境輪替 60、代理提名 25、記憶偏好或按讚 15** 的相對權重抽選。沒有候選的方式不參與。同一張圖可能同時符合多種方式，實際出現比例會隨圖庫而變。

```bash
~/.local/bin/memefy-ender --mood investigating --list-candidates
~/.local/bin/memefy-ender --mood investigating --agent-pick Fry --memory-pick cat --format directive
```

例如代理覺得瞇眼查案的 Fry 很適合，而你曾說喜歡貓圖，就能同時提名兩者。代理只在你允許時使用已知喜好，缺少偏好就省略該參數。工具不會自行讀取聊天或記憶，關鍵字只用於本機比對，不會送到線上搜尋或寫進輪替紀錄。


直接對代理說「這次不要貼圖」可略過一次。「關掉 memefy-agent」會在當前對話停用，直到你說「重新開啟 memefy-agent」。想加文字可以說「開啟冷面笑匠，強度 light」。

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

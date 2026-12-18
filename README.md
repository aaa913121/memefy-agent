# memefy-agent Skill

讓 AI 同事在回報工作時，偶爾講一句你會想截圖的話。

**目前進度**　已支援一鍵全域安裝（`./scripts/install.sh` → `memefy-ender`／`memefy-fetch` 可於任意專案目錄執行）、Meta Muse／Grok Bot 策展匯入、**KLIPY**（`KLIPY_API_KEY`）、**GIPHY**（`GIPHY_API_KEY`）、免 Key **`classic`** 經典一眼秒懂反應圖（Imgflip + Memegen：Absolute Cinema、This Is Fine、Waiting Skeleton、Stonks、Hide the Pain Harold 等）、選配 `meme-api.com` 與免設定本機資料夾（`~/.memefy/memes/`、`MEMEFY_MEME_DIR`），並在 Orca 直接內嵌顯示、保留 v0.2 多代理唯讀顯示層與 [MIT 授權](LICENSE)。

## 回覆結尾長什麼樣子

代理回答完正經工作結論後，依情境從本機資料夾或公開社群來源抓一張大家真的在用的反應 GIF／梗圖貼在結尾（文字保持乾淨俐落；想另外加文字吐槽時再開選配人設）：

> **開發**　找到原因了。死亡時清掉了移動輸入，但攻擊佇列還在。已補上清除邏輯，回歸測試 8/8 通過，手機尚未測試。
>
> `::orca-visual{file="memefy-card-xxxx.html"}` ← 在 Orca 裡會直接顯示為內嵌真實梗圖／動態 GIF

拿掉圖片後，工作資訊、數字與未測項目仍然完整。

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
   - 兩者都沒設 → 走免 Key **`classic`**（Imgflip + Memegen 精選一眼秒懂反應圖，如 Absolute Cinema、Leonardo Cheers、Stonks、This Is Fine、Waiting Skeleton；想搜特定圖如 Giga Chad 可用 `memefy-fetch add` 存進 `~/.memefy/memes/` 或設定 `KLIPY_API_KEY`；亦可用 `--source meme-api` 顯式改抓 Reddit）

## 預期用法

- **安裝後即預設開啟（Image-First）**：完成工作回覆後，結尾自動貼 1 張真實迷因圖（純打招呼、純指令／JSON、資安高風險等靜默閘門會自動不貼圖）。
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
# 多代理事件流（v0.2）
PYTHONPATH=src python3 -m memefy_agent.cli --input examples/standalone_events.json --source standalone --enable --mode normal --persona 冷面笑匠
```

## 從這裡開始

- [Skill 核心定義](skills/memefy-agent/SKILL.md) — 結尾貼圖流程、硬性靜默閘門與選配文字人設。
- [Muse / Grok Bot 策展提示詞](prompts/muse-grok-curator.md) — 讓社群 Bot 找熱門反應 GIF 並匯入本機。
- [安裝、移除與相容性指南](docs/INSTALL.md) — KLIPY／GIPHY Key 設定、跨宿主安裝與環境降級矩陣。
- [純文字獨立版提示詞](prompts/standalone.md) — 給無 Skill 宿主複製貼上使用的單對話提示。
- [選配：角色語氣範例](skills/memefy-agent/references/voices.md) — 若同時開啟文字吐槽時的風格對照。
- [原始碼](src/memefy_agent)（[`sources.py`](src/memefy_agent/sources.py) / [`fetch.py`](src/memefy_agent/fetch.py) / [`library.py`](src/memefy_agent/library.py) / [`ender.py`](src/memefy_agent/ender.py)）與測試（[`test_sources_and_fetch.py`](tests/test_sources_and_fetch.py) / [`test_library_and_ender.py`](tests/test_library_and_ender.py) / [`test_multi_agent.py`](tests/test_multi_agent.py) / [`test_media_and_packs.py`](tests/test_media_and_packs.py)）。
- [產品與技術規劃](docs/PLAN.md)、[對話驗收案例](docs/SCENARIOS.md)、[v0.1 文字驗收紀錄](docs/EVAL_LOG.md)、[工作清單](TODO.md) 與 [授權條款](LICENSE)。

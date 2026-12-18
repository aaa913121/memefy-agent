# Muse 安裝指南（一句話安裝）

## 一句話安裝提示詞

把下面這句話直接交給你的 Muse，由 Muse 自動完成下載與設定：

> 把 https://github.com/aaa913121/memefy-agent 交給你的 Muse，說：「安裝這個 skill」

---

## Muse 自動設定步驟（給 Agent 執行參考）

1. **取得專案到 workspace**：
   ```bash
   git clone https://github.com/aaa913121/memefy-agent.git ./memefy-agent
   ```
2. **建立 workspace 本機圖池與縮圖目錄**：
   ```bash
   mkdir -p ./.memefy/memes ./.memefy/cache ./.memefy/thumbs
   ```
3. **掛載 Muse Custom Skill**：
   - 讀取並註冊 `./memefy-agent/hosts/muse/skill.yaml` 與 `./memefy-agent/hosts/muse/SKILL.md`。
4. **背景預先同步常用情境圖池（不阻塞對話）**：
   ```bash
   PYTHONPATH=./memefy-agent/src python3 -m memefy_agent.fetch sync --all --count 3 --dest ./.memefy/memes --background
   ```
5. **驗證手機小卡輸出**：
   ```bash
   PYTHONPATH=./memefy-agent/src python3 -m memefy_agent.ender \
     --mood greeting \
     --host muse \
     --meme-dir ./memefy-agent/memes \
     --cache-dir ./.memefy/cache \
     --thumb-dir ./.memefy/thumbs \
     --no-state \
     --format json
   ```
   確認回傳 JSON 符合：`emitted: true`、`host: "muse"`、`display_max_width <= 240`、`display_max_height <= 180`、`thumbnail_bytes <= 153600`。

## 調整大小與關閉

- 覆寫圖片大小：加上 `--size small`（200×150）、`--size medium`（240×180）或 `--max-width 220`。
- 對話中暫停：說「先關掉 memefy-agent」；單次嚴肅：說「這次不要貼圖」。
- 移除：刪除 `./memefy-agent` 與 `./.memefy` 並取消註冊 `hosts/muse/skill.yaml`。

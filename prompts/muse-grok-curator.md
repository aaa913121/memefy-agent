# Meta Muse / Grok Bot 真實社群迷因策展提示詞

如果你想讓 `memefy-agent` 貼的是大家現在在 X、Threads、IG、Reddit 上**真的在用的反應迷因圖或 GIF**，可以直接把下方提示詞貼給你的 **Meta Muse** 或 **Grok Bot**，讓它回傳結構化的「標題＋搜尋關鍵字＋原文連結」，再交給 `memefy-fetch import` 解析出穩定的真實圖片（避免 LLM 幻覺捏造圖片直連網址、CDN 簽名過期或防盜連失敗）。

> **隱私與版權界線**：不要把任何專案原始碼、錯誤日誌或私有對話貼給 Muse／Grok Bot，只傳抽象工程情境；匯入後的圖片與來源 sidecar（`*.meta.json`）只存在本機，不進專案公開 git。

---

## 複製貼給 Meta Muse / Grok Bot 的提示詞

```text
幫我搜尋現在在 X、Threads、IG 或 Reddit 上，工程師／網友回覆討論時最常拿來當反應圖的經典迷因圖或 GIF（不要 AI 生成圖，也不要文字笑話）。

請幫我對應以下情境，每種各找 3–5 個經典反應梗圖，並只輸出成一個 JSON 陣列（不要捏造圖片直連網址，改給搜尋關鍵字 query 與原文連結 post_url）：

1. fixed（修好 bug、測試全過、如釋重負或慶祝）
2. broken（越改越壞、看到報錯原地崩潰、This is fine 類型）
3. waiting（等別人回覆、外部依賴卡住、盯著螢幕發呆）
4. claimed（接下任務、比讚開工）
5. shipped / merge_conflict / flaky_test（選配：上線發布、合併衝突、時好時壞測試）

JSON 格式如下：
[
  {
    "mood": "fixed",
    "title": "Leonardo DiCaprio Cheers",
    "query": "leonardo dicaprio cheers",
    "post_url": "https://knowyourmeme.com/memes/leonardo-dicaprio-laughing",
    "source": "meta-muse"
  }
]
```

*(如果使用的是 Grok Bot，可把 `"source"` 改為 `"grok-bot"`。若使用的是有工具能力的 Muse，也可以直接請 Muse 下載圖片存進 `./.memefy/memes/<mood>/` 并附上來源記錄。)*

---

## 一鍵匯入與解析（相容舊版直連 URL）

把 Muse／Grok 回傳的 JSON 存成 `muse-memes.json`（或貼進標準輸入），執行：

```bash
# 自動依 query 向 KLIPY / GIPHY / classic 解析出穩定圖片，並保存 *.meta.json 出處資訊
# 舊版直連 "url" 格式仍可匯入；若失敗會列出逐筆 reason（error_details）
memefy-fetch import muse-memes.json

# 或者看到喜歡的單張圖直接收進來（支援本機路徑或 https:// 圖片網址）
memefy-fetch add --mood broken https://example.com/this-is-fine.gif

# 背景預先補滿所有啟用場景的本機圖池
memefy-fetch sync --all --count 3 --background
```

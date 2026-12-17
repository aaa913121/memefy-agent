# Meta Muse / Grok Bot 真實社群迷因策展提示詞

如果你想讓 `memefy-agent` 貼的是大家現在在 X、Threads、IG、Reddit 上**真的在用的反應迷因圖或 GIF**，可以直接把下方提示詞貼給你的 **Meta Muse** 或 **Grok Bot** 訂閱帳號，讓它幫你撈清單再一鍵匯入本機。

> **隱私與版權界線**：不要把任何專案原始碼、錯誤日誌或私有對話貼給 Muse／Grok Bot，只傳抽象工程情境；匯入後的圖片只存在你自己的 `~/.memefy/memes/` 本機資料夾，不進專案公開 git。

---

## 複製貼給 Meta Muse / Grok Bot 的提示詞

```text
幫我搜尋現在在 X、Threads、IG 或 Reddit 上，工程師／網友回覆討論時最常拿來當反應圖的經典迷因圖或 GIF（不要 AI 生成圖，也不要文字笑話）。

請幫我對應以下 4 種情境，每種各找 3–5 個「直連圖片或 GIF 網址」（網址必須直接是 .gif / .jpg / .png / .webp 檔案，不要頁面連結），並只輸出成一個 JSON 陣列方便我腳本匯入：

1. fixed（修好 bug、測試全過、如釋重負或慶祝）
2. broken（越改越壞、看到報錯原地崩潰、This is fine 類型）
3. waiting（等別人回覆、外部依賴卡住、盯著螢幕發呆）
4. claimed（接下任務、比讚開工）

JSON 格式如下（請確保網址可用且不含 NSFW）：
[
  {
    "mood": "fixed",
    "url": "https://example.com/reaction.gif",
    "title": "簡短描述這張梗圖",
    "source": "meta-muse"
  }
]
```

*(如果使用的是 Grok Bot，可把 `"source"` 改為 `"grok-bot"`。)*

---

## 一鍵匯入本機梗圖庫

把 Muse／Grok 回傳的 JSON 存成 `muse-memes.json`（或貼進標準輸入），執行：

```bash
# 從 JSON 檔匯入（自動驗證真實圖片檔頭、SHA-256 去重並存入 ~/.memefy/memes/<mood>/）
PYTHONPATH=src python3 -m memefy_agent.fetch import muse-memes.json

# 或者看到喜歡的單張圖直接收進來（支援本機路徑或 https:// 圖片網址）
PYTHONPATH=src python3 -m memefy_agent.fetch add --mood broken https://example.com/this-is-fine.gif

# 也可以直接讓 KLIPY / GIPHY / meme-api.com 先離線存幾張到本地資料夾
PYTHONPATH=src python3 -m memefy_agent.fetch sync --mood fixed --provider auto --count 3
```

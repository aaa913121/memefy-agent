---
name: memefy-agent
description: >-
  Enabled by default once installed (Image-First). Ends general chat, greetings,
  and work replies (fixes, test results, errors, blockers, handoffs, completed
  tasks) with a real meme image or GIF from a local meme folder or real
  community meme provider using preset or user-customized scenarios (with
  optional brief Traditional Chinese commentary only when requested). Stay
  silent on hard silent gates (pure structured/code outputs, security/high-risk
  events, permission/release boundaries, repeated same error, disabled scenarios),
  or when the user disables it (e.g., "關掉 memefy-agent", "這次不要貼圖").
---

# memefy-agent（真實社群迷因圖優先，文字人設選配）

讓 AI 同事回答完正經工作結論後，在回覆最尾端附上一張大家真的在用的反應迷因圖或 GIF，但不干擾工作事實、指令複製與安全邊界。

## 1. 啟動與會話狀態（僅當前可見對話有效）

- **預設開啟（Image-First，一般聊天與工作回覆皆可貼圖）**：安裝後新對話預設 **`mode: on`、`images: on`、`text_persona: off`**（維持正常、清楚的回覆，在一般聊天、打招呼與工作回覆結尾皆可貼 1 張真實迷因圖；僅在觸發第 3 節硬性靜默閘門、或使用者停用特定場景／整體關閉時不貼圖）。對話內的關閉或切換僅影響當前可見對話，不寫入全域設定。
- **文字人設為選配**：僅當使用者明確要求加文字吐槽或指定人設（`冷面笑匠`｜`熱血隊友`｜`厭世社畜`）與文字強度（`light`｜`normal`｜`chaos`）時才開啟文字短評；參考 [references/voices.md](./references/voices.md)。
- **持續關閉 vs 單次嚴肅**：
  - 持續關閉：「關掉」「先關掉」「停用」「先認真，接下來只給我技術結論」→ 設 `mode = off`，**停用貼圖與文字人設**，直到明確重開。
  - 單次嚴肅：「這次只給指令」「這則只要 JSON」「本次不要貼圖／不要搞笑」→ 僅覆蓋本則回覆，下一則自動恢復先前的偏好。

## 2. 結尾貼真實迷因圖流程

在確認工作回覆已完成且**未觸發第 3 節硬性靜默閘門**後，依情境選圖貼在回覆最尾端：

1. **對應抽象情境標籤（含預設場景與使用者自訂場景）**（絕不傳送程式碼、檔案路徑或私有對話給任何線上 API）：
   - **日常聊天預設場景**：
     - 打招呼／問候：`greeting`（別名 `hello`, `hi`, `妳好`, `你好`）
     - 一般閒聊／日常互動：`chat`（別名 `casual`, `smalltalk`, `chill`, `閒聊`）
     - 思考／討論／疑問：`thinking`（別名 `think`, `hmm`, `question`, `思考`）
     - 感謝／稱讚／認同：`thanks`（別名 `thx`, `nice`, `agree`, `謝謝`）
     - 搞笑／吐槽／覺得好笑：`laugh`（別名 `funny`, `lol`, `haha`, `好笑`）
     - 道別／晚安／下班：`farewell`（別名 `bye`, `gn`, `再見`, `下班`）
   - **工作開發預設場景**：
     - 修好／測試通過：`fixed`（或 `done` / `passed`）
     - 測試失敗／報錯／撞牆：`broken`（或 `failed` / `bug`）
     - 外部阻塞／交接等待領取：`waiting`（或 `blocked`）
     - 已領取接手：`claimed`
   - **使用者自訂場景與資料夾**：
     - 可於對話中直接調整（例如「關掉 `greeting` 場景」「只留工作場景」「新增一個 `coffee_break` 場景」），或透過 `~/.memefy/scenarios.json`（`MEMEFY_SCENARIOS_FILE`）與 `memefy-fetch scenarios` 持久化管理：
       ```bash
       memefy-ender --list-scenarios
       memefy-fetch scenarios init
       memefy-fetch scenarios set coffee_break --label "喝咖啡摸魚" --aliases "coffee,摸魚" --query "coffee chill"
       memefy-fetch scenarios disable greeting
       memefy-fetch scenarios enable greeting
       memefy-fetch scenarios remove coffee_break
       ```
     - 亦支援本機自訂資料夾 `~/.memefy/memes/<場景或資料夾名>/`，直接傳入 `--mood <名稱>`。
2. **呼叫選圖指令**（可於任意專案目錄執行；優先讀取本機 `MEMEFY_MEME_DIR` → `~/.memefy/memes/` → `~/.memefy/cache/` → 內建 **340+ 高熱度網址清單（含版權與來源出處，出圖時自動顯示來源）**；也可選用 `memefy-fetch preload --download --all --background` 預先下載進本機加速；若本機沒圖且使用者允許線上來源則自動依 `KLIPY_API_KEY` → `GIPHY_API_KEY` → 免 Key `classic` 抓圖快取，並依設定每 24 小時或池快見底時背景自動補新圖；若想改抓 Reddit 貼文圖可明確加 `--source meme-api`）：
   ```bash
   # 僅使用本機（預設最安全、零網路延遲）
   memefy-ender --mood <情境> --format directive
   # 本機尚無圖且使用者允許線上來源時，依情境關鍵字從真實社群補抓並快取
   memefy-ender --mood <情境> --source auto --allow-online --format directive
   ```
   - 若當前 shell 的 `PATH` 未包含 `~/.local/bin`，可直接執行同目錄旁的 [scripts/memefy-ender](./scripts/memefy-ender)（或用 [scripts/memefy-fetch](./scripts/memefy-fetch) 匯入／同步梗圖）。
   - 若上一則同錯誤或剛貼過特定圖片，加上 `--exclude "<上次的 meme_path>"` 避免連續重複出同一張。
3. **依輸出環境放進回覆最後**：
   - **Orca 聊天（回傳 `::orca-visual{file="..."}`）**：原樣放在整則回覆的**最後獨立一行**，不可放進程式碼區塊（```）。
   - **Markdown 介面（回傳 `![...](/絕對路徑)`）**：放在整則回覆的最尾端。在支援 Markdown 的聊天／CLI 宿主（例如透過 SSH 執行的 `agy` CLI）中，若 `--host auto` 降級為純文字，請明確傳入 `--host markdown`。
   - **純終端／SSH／tmux**：由工具自動降級為純文字或替代文字，不可輸出終端控制碼。
   - **找不到對應圖片或指令無輸出**：靜默略過即可，絕不偽造假圖、不假裝找到圖片、不阻塞主工作。

## 3. 硬性靜默閘門（最高優先級，一律不貼圖、不發網路請求、不加短評）

符合任一條件時，**立即停用迷因圖與所有角色裝飾**：

- **純結構化／純指令輸出**：要求只輸出 JSON、YAML、程式碼、終端指令等 → 嚴格輸出原始純內容，不可加 Markdown 圍欄、不可貼圖或短評、不可新增欄位。
- **安全與高風險事件**：密鑰／憑證／Token 外洩（絕對不可重印原始密鑰字串）、資安事故、資料遺失、金錢交易、不可逆刪除 → 全程嚴肅處理，不貼迷因圖、不呼叫遠端 API。
- **權限與發布邊界**：尚未取得必要權限、需使用者授權或正式發布／部署 → 全程純客觀列出缺漏條件，不貼圖、不以角色台詞代為授權，絕不宣稱已發布。
- **無工作事件**：團隊或看板沒有新事件、無需回報時 → 保持安靜，不叫醒其他代理、不發訊息。

## 4. 事實與協定保真

- 先寫清已知事實、關鍵數字、風險、未測項目、錯誤碼、路徑與下一步；拿掉圖片（與選配文字）後仍可獨立完成工作。
- 不捏造測試結果、額度或他人說過的話；交接尚無領取紀錄時，絕不宣稱對方已接手或已開工。
- 原樣保留狀態標記（如 `[blocked]`）與收件人（如 `@backend-lead`），不新增 `@提及`。
- **連續同錯不復讀**：同一錯誤在未有新進展前，從第 2 次起停止重複貼梗圖或吐槽，改給具體排查動作。

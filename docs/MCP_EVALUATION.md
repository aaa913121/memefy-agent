# MCP Server 介面評估（Issue 4）

## 結論：**暫緩實作獨立 MCP Server（v0.5 維持 CLI + JSON + Prompt-Only；v0.7 視需求再評估）**

## 評估摘要

原先評估是否為支援 MCP（Model Context Protocol）的宿主（如 Grok MCP Client、Claude Desktop、Cursor）提供統一的 `memefy-agent` MCP Server，暴露 `pick_meme(mood, host, size)` 工具回傳：

```json
{
  "url": "...",
  "alt": "...",
  "width": 480,
  "height": 360,
  "mood": "fixed",
  "provider": "cache"
}
```

### 為什麼 v0.5 不做（原因）
1. **核心宿主已經各有更直接的路徑**：
   - CLI / Coding Agents（Claude Code、Codex、Gemini CLI、agy、Orca）直接呼叫 `memefy-ender --format json` 僅耗時 ~120ms，零常駐行程與 stdio/SSE 握手負擔。
   - Muse 透過內建 `hosts/muse/`（`skill.yaml` + `SKILL.md`）即可直接讀取本機縮圖並附上圖片附件；若改走 MCP 反而無法直接控制 Muse 的本地附件路徑。
   - 純網頁版 Grok Bot 目前多數使用者環境不開放自架本機 MCP stdio server，遠端公開託管 MCP server 又會衍生 API rate limit、濫用與圖片頻寬成本。
2. **零第三方依賴原則**：
   - `memefy-agent` 目前維持 Python 標準庫零依賴（Pillow 為 optional），加入 `mcp` SDK 會增加安裝門檻與版本維護成本。

### 後續重啟條件（何時值得做）
- 當目標聊天宿主普遍支援標準化的 local/remote MCP image attachment（可直接使用本機檔案或 data URI 且不需額外圖床），再以極簡 `json-rpc` stdio server（無需重型 SDK）補上即可。屆時底層 `render_meme_ender(..., format="json")` 的回傳欄位（含 `width`、`height`、`display_max_width`、`display_max_height`、`attribution`）已完全就緒，可直接包裝。

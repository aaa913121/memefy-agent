# 專案規定

## 媒體只推網址

第三方的迷因圖、GIF、影片**只能以網址形式進 repo**，不得 commit 下載下來的檔案。

- 加 GIF：寫進 `src/memefy_agent/data/curated_gifs.json`（網址、情境、來源頁），併入 `preloaded_catalog.json`，再執行 `python3 scripts/build_catalog_gallery.py`。
- 下載的檔案只放在本機 `~/.memefy/`。
- `tests/test_media_policy.py` 會擋下 `assets/` 以外的已追蹤圖片與影片檔；`assets/` 只放本專案自製素材。

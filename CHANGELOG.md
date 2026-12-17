# Changelog

## 2026.12.17 21:49 changelogkit 0.18.5 發佈

**類型**: 改善 · **檔案**: `apidocs.py`

### 問題 - 點 API 文件入口（例如 `/api-docs/pydoc/`）會覆蓋目前的 changelogkit 頁面，需手動返回

### 修改 - API 文件連結改開新分頁

- 本機掛載與外部 `url` 的 API 文件入口都加上 `target="_blank" rel="noopener"`。
- 靜態站的 API 文件導覽同步套用。
- 補導覽連結測試；共 115 個測試通過。

---

## 2026.12.16 14:55 changelogkit 0.18.4 發佈

**類型**: 功能 · **檔案**: `server.py`

### 問題 - `serve` 啟動日誌無法直接看出實際執行的 changelogkit 版本與 Python 環境

### 修改 - 啟動時檢查執行環境

- 啟動第一行印出 `changelogkit <版本> (<commit>) · Python <版本> (<直譯器路徑>)`。
- 可從同一個終端確認實際載入的是哪個安裝與哪個 Python。
- 補啟動資訊測試；共 115 個測試通過。

---

## 2026.12.16 14:42 changelogkit 0.18.3 發佈

**類型**: 修復 · **檔案**: `config.py`、`__init__.py`

### 問題 - LSP 在 Python 3.11+ 對條件式相依 `tomli` 顯示無法解析匯入

### 根因 - 原始碼的 `except ModuleNotFoundError` fallback 仍以靜態 import 表示，LSP 不知道 `tomli` 只在 Python 3.10 安裝

### 修改 - 以 importlib 載入 3.10 fallback

- `tomllib`（3.11+）維持標準庫直接 import；`tomli` 改用 `importlib.import_module("tomli")`。
- `pyproject.toml` 保留 `tomli>=2; python_version < '3.11'` 條件式相依，功能與 3.10/3.13 相容性不變。
- 實測 Python 3.10 載入 `tomli`、Python 3.13 載入 `tomllib`；共 114 個測試通過。

---

## 2026.12.16 14:34 changelogkit 0.18.2 發佈

**類型**: 修復 · **檔案**: `workflows.py`、`backfill.py`、`buildinfo.py`、`history.py`

### 問題 - 在 Windows cp950 環境開啟 workflow 健康檢查時出現 UnicodeDecodeError，隨後變成 json.loads(None) 的 TypeError

### 根因 - `gh api` 的 UTF-8 輸出被 subprocess 以系統預設 cp950 解碼，reader thread 拋出 UnicodeDecodeError，`stdout` 變成 None

### 修改 - 子流程輸出統一以 UTF-8 解碼並容錯

- `gh` 與 `git` 子流程改用 `encoding="utf-8", errors="replace"`，不再依賴系統 locale。
- `_gh_json` 對 None／非 JSON 輸出回傳 None；`_latest_release` 將例外降級為 `release-network`，不讓單一查詢讓整個頁面失敗。
- 修正 `buildinfo._from_direct_url` 的 `raw` 可能為 None 的型別問題。
- 以 Oryx 實測 `workflows` 可完整輸出；共 114 個測試通過。

---

## 2026.12.13 19:20 changelogkit 0.18.1 發佈

**類型**: 修復 · **檔案**: `server.py`

### 問題 - 舊 server 仍占用的 8710 沒有被偵測，新 server 看起來仍啟動在 8710

### 根因 - 只依 bind 結果判斷，Windows 可能允許 `0.0.0.0` 與 `127.0.0.1` 同時綁同一埠

### 修改 - 啟動前檢查整個連接埠

- `serve` 啟動前以獨占 socket 探測 `0.0.0.0:<port>`；已被任何介面占用就改用系統自動配置。
- Windows 的 server socket 設 `SO_EXCLUSIVEADDRUSE`，避免與舊 process 共存。
- 新增連接埠占用測試；共 112 個測試通過。

---

## 2026.12.11 06:55 changelogkit 0.18.0 發佈

**類型**: 功能 · **檔案**: `workflows.py`

### 問題 - `uses: ./.github/actions/...` 只顯示本地參照，沒有展開 action.yml 內的 action

### 修改 - 本地 action 展開

- 讀取本地 action 的 `action.yml`／`action.yaml`，顯示 `composite`／`docker`／Node runtime。
- 遞迴展開本地 action 內的 `uses`，最多 5 層，含循環與缺失警告。
- 本地 reusable workflow 不再被誤當 action 重複展開。
- workflow digest 納入 `.github/actions/**/action.yml`，本地 action 變更也會觸發頁面更新。
- 測試涵蓋巢狀 local action、缺失 action 與本地 reusable workflow；共 111 個測試通過。

---

## 2026.12.07 05:50 changelogkit 0.17.0 發佈

**類型**: 功能 · **檔案**: `workflows.py`、`server.py`、`index.py`、`assets/workflows.html`

### 問題 - 本地 workflow 檔變更後，頁面不會自動更新，反覆重新整理又可能重掃 GitHub

### 修改 - 本地 digest 監看與 report cache

- 新增 `workflows.digest(cfg)`：只讀 workflow 檔與 `.changelog.toml`，不呼叫網路。
- 新增 `/api/workflows`：只回傳本地 digest，供頁面判斷是否 reload。
- 動態 `/workflows` 加 `↻` 與 5 秒 polling；分頁隱藏時暫停，檔案變更後 debounce reload。
- `workflows.report()` 以 digest 為 key 快取結果，同一份 workflow 不重複查詢 runtime／latest。
- 遠端查詢加上 100 次上限；超過的 action 標記 `lookup-limit`，不讓大量 action 卡死頁面。
- 測試涵蓋 digest 變更與 report cache；共 108 個測試通過。

---

## 2026.12.07 05:31 changelogkit 0.16.0 發佈

**類型**: 功能 · **檔案**: `workflows.py`、`config.py`、`assets/dev.css`、`lang/*.json`

### 問題 - workflow 頁只顯示 runtime，沒有 ref 類型、最新版本或 releases 入口

### 修改 - action 版本探測與 releases 連結

- 本地判斷 ref 類型：主要標籤、精確版本、固定 SHA、分支／未知。
- 有 GitHub 認證時查詢 latest release，顯示目前版本／有修補版／有主要版本／已固定／未知。
- 每個 action 旁新增 releases 連結；沒有認證時仍可自行查看。
- `[tool.changelog.workflows] latest = false` 可關閉最新版本查詢。
- 表格新增最新版本欄位與窄螢幕水平捲動；CLI 文字輸出同步顯示最新版本。
- 補 ref 類型、版本比較與 releases 連結測試；全部 106 個測試通過。

---

## 2026.11.30 09:35 changelogkit 0.15.1 發佈

**類型**: 功能 · **檔案**: `info.py`、`Docs/usage.md`

### 問題 - `info` 只說讀哪個 repo，卻沒說目前是哪個 Python／module 在執行

### 修改 - 補上 install 診斷

- `info` 新增 `install`：實際版本、Python 執行檔、套件 module 目錄、PATH 上的 command 與 argv[0]。
- 人類輸出同步顯示，方便區分「目前這個命令」與其他 Python 環境的安裝。
- 補 `install.python` 斷言；`changelogkit-setup` 改用 discovery 腳本處理多個 Python 環境。

---

## 2026.11.30 09:20 changelogkit 0.15.0 發佈

**類型**: 功能 · **檔案**: `info.py`、`cli.py`、`capabilities.py`、`Docs/usage.md`

### 問題 - 無法確認目前工作目錄實際讀哪個 config／history／features／sources

### 修改 - 新增 `changelogkit info`

- 印出 repo root、實際找到的 `.changelog.toml`（找不到顯示 defaults）、解析後的 history 與 features 路徑及存在狀態。
- 分別顯示 assets 的 override 與套件預設目錄。
- 列出全部 sources，包含不存在者並標記 `missing`，不默默略過。
- `info --json` 提供 schema 1 的穩定欄位，供技能與腳本判斷。
- capabilities 新增 `repo.info`（since 0.15.0）；補三個路徑解析測試與 CLI JSON 測試。

---

## 2026.11.30 08:57 changelogkit 0.14.5 發佈

**類型**: 修正 · **檔案**: `assets/dev.js`、`assets/static_commit.html`

### 問題 - hunk 從 JSDoc 中間截斷時，後續程式碼被誤染成註解

### 修改 - 每個 diff hunk 重設區塊註釋狀態

- diff context 可能只包含 `/**` 與前幾行，結尾 `*/` 不在同一 hunk；原本狀態會延續，讓後續程式碼被當成註解。
- 動態與靜態 diff 都在 `@@` hunk 邊界重設 `block` 狀態；JSDoc 行本身仍正常顯示為註解，後續程式碼恢復一般顏色。
- 實測 `packages/cli/src/index.mjs` 的 `--source` 差異：`@returns` 後接 hunk header，`options.errors` 之後不再是註解色。

---

## 2026.11.30 08:44 changelogkit 0.14.4 發佈

**類型**: 修正 · **檔案**: `assets/dev.css`、`assets/dev.js`、`assets/static_commit.html`、`export.py`

### 問題 - diff 整行綠／紅底色太濃，且所有檔案都用 Swift 規則上色

### 修改 - 淡化差異底色並依檔案語言上色

- `.d-add`／`.d-del` 底色降到 `.09`，另加左側 3px 色條，避免壓過語法顏色。
- 動態 diff 依 `+++ b/...` 判斷檔案，使用 `HL.code` 與對應語言，並為每個檔案保留註釋狀態。
- 靜態 commit 頁同步輸出 `data-file`，前端使用相同語言感知上色。
- 新增 `_diff_html` 的 `data-file` 回歸測試；全部 100 個測試通過。

---

## 2026.11.30 08:36 changelogkit 0.14.3 發佈

**類型**: 修正 · **檔案**: `assets/theme.js`、`assets/dev.js`、`assets/static_*.html`

### 問題 - 開發索引的「回到頂端」按鈕沒有反應

### 修改 - 將按鈕綁定移到 DOMContentLoaded

- `#totop` 在模板中排在 script 之後，原本 inline script 與 `dev.js` 執行時查不到元素，事件永遠沒綁上。
- 改由 `theme.js` 在 `DOMContentLoaded` 統一綁定點擊與捲動顯示；動態與靜態頁共用。
- 移除各頁重複且無效的 inline `#totop` 綁定，新增模板回歸測試。

---

## 2026.11.27 17:10 changelogkit 0.14.2 發佈

**類型**: 修正 · **檔案**: `pyproject.toml`、`Docs/usage.md`、`capabilities.py`

### 問題 - 已安裝的使用者沒有 `Docs/usage.md`，技能只能假設需要原始碼

### 修改 - wheel 隨附使用者文件

- wheel 透過 hatch `force-include` 打包 `Docs/usage.md` 與 `Docs/pages.md` 到 `changelogkit/docs/`，不複製來源檔。
- 安裝版可用 `python -c "import changelogkit, pathlib; ..."` 找到文件；舊版或讀不到時仍以 `--help`／`capabilities` 為準。
- 新增 `docs.bundled` 能力標記，技能可判斷 0.14.2+ 是否隨附文件。

---

## 2026.11.27 14:49 changelogkit 0.14.1 發佈

**類型**: 修正 · **檔案**: `server.py`

### 問題 - 瀏覽器中斷請求時，socketserver 印出 WinError 10053 traceback

### 修改 - 安靜處理 client disconnect

- `_send()` 捕捉 `ConnectionAbortedError`、`ConnectionResetError`、`BrokenPipeError`，設定 `close_connection` 後返回。
- 瀏覽器重新整理、關閉分頁或網路中斷不再印出整段 socketserver traceback；不影響其他請求。

---

## 2026.11.27 13:45 changelogkit 0.14.0 發佈

**類型**: 功能 · **檔案**: `workflows.py`、`config.py`、`index.py`、`server.py`、`export.py`、`cli.py`、`assets/workflows.html`

### 問題 - GitHub Actions 的 action runtime 不在 workflow 裡，舊 Node action 難以可視化追蹤

### 修改 - Workflow 健康檢查頁與 CLI

- 新增 `/workflows` 動態頁與 `development/workflows.html` 靜態頁，列出 workflow／行號／action／ref／runtime／狀態。
- 本地掃描不需要 token；runtime 透過已登入的 `gh api` 或 CI 的 `GITHUB_TOKEN` 查詢，沒有認證時顯示 `unknown`，不中斷頁面。
- `node12`／`node16`／`node20` 標成 EOL Node；支援 composite、Docker、本地 action 與重用 workflow。
- 新增 `changelogkit workflows [--json] [--check]`；`--check` 在 EOL runtime 時回傳 1。
- `.changelog.toml` 可用 `[tool.changelog.workflows]` 設定 `enabled`／`runtime`／`path`；不提供 token 欄位。

---

## 2026.11.27 11:52 changelogkit 0.13.4 發佈

**類型**: 建置 · **檔案**: `.changelog.toml`、`.github/workflows/pages.yml`、`pyproject.toml`、`Docs/usage.md`

### 問題 - 自己的靜態站只有 API 宣告，沒有完整的 Python API 參考

### 修改 - 用 pdoc 產生並掛載 Python API

- `dev` extra 加入 `pdoc>=15,<16`。
- Pages workflow 先執行 `pdoc -o build/api src/changelogkit`，再匯出靜態站。
- `.changelog.toml` 新增 `[[tool.changelog.api]]`，以 `embed = true` 掛到 `/api-docs/python/`。
- 實測導覽「Python API」可開啟 `pdoc` 頁面與模組文件。

---

## 2026.11.27 11:40 changelogkit 0.13.3 發佈

**類型**: 功能 · **檔案**: `capabilities.py`、`cli.py`、`Docs/usage.md`、skills

### 問題 - 功能持續增加，技能無法可靠知道目前安裝版本具備哪些能力

### 修改 - `capabilities --json` 能力清單與技能探測步驟

- 新增 `changelogkit capabilities [--json]`：列出已知功能、命令與設定鍵。
- `features` 含 `since` 的項目可判斷最低版本；清單明確標示不是完整規格。
- setup 技能改為先執行 `capabilities --json`；缺少功能時改查 `--help`／Docs／原始碼，不假設支援。
- 舊版沒有 `capabilities` 時，技能會退回 `--help`／Docs 並提示升級。

---

## 2026.11.27 11:27 changelogkit 0.13.2 發佈

**類型**: 功能 · **檔案**: `assets/theme.js`、`export.py`、`Docs/pages.md`、`Docs/usage.md`

### 問題 - 靜態頁尾時間只能依建置機器或設定時區顯示，無法依觀看者裝置呈現

### 修改 - 頁尾時間由瀏覽器本地化

- 頁尾改為 `<time datetime="…Z" data-ck-time>`；`theme.js` 用 `Intl.DateTimeFormat` 轉成觀看者本地時間。
- 沒有 JS 時仍顯示伺服器端含 UTC 位移的 fallback。
- 設定 `[tool.changelog] timezone` 時視為固定時區，瀏覽器不再覆寫。
- 保留 `SOURCE_DATE_EPOCH` 可重現輸出能力。

---

## 2026.11.27 11:19 changelogkit 0.13.1 發佈

**類型**: 修正 · **檔案**: `config.py`、`export.py`、`pyproject.toml`、`Docs/usage.md`、`Docs/pages.md`

### 問題 - 靜態頁尾時間沒有時區，在 UTC CI 產生時看起來像本地時間

### 修改 - 頁尾一律帶 UTC 位移，並可設定時區

- `[tool.changelog] timezone` 支援 `local`（預設）、`UTC`、IANA 名稱（如 `Asia/Taipei`）與 `±HH:MM`。
- 頁尾改為 `YYYY-MM-DD HH:MM +08:00` 形式，CI 與本機時間不會再被誤讀。
- `SOURCE_DATE_EPOCH` 仍可固定時間；轉換會套用設定的時區。
- Windows 加上 `tzdata` 相依，讓 IANA 時區可用。

---

## 2026.11.27 10:16 changelogkit 0.13.0 發佈

**類型**: 功能 · **檔案**: `server.py`、`cli.py`、`assets/index.js`、`export.py`、`Docs/usage.md`、`Docs/pages.md`

### 問題 - 預設只綁 loopback，平板／其他裝置無法開啟；靜態站沒有 CI 快取原則

### 修改 - 可選 LAN 綁定與唯讀安全預設

- `serve` 新增 `--host`（預設 `127.0.0.1`）；`--host 0.0.0.0` 會列出區網網址並提示防火牆與安全限制。
- 非 loopback 綁定預設唯讀，新增／編輯／刪除回 403；需要時加 `--allow-write`。
- 前端 POST 會顯示伺服器錯誤，不再把唯讀失敗誤認為儲存成功。
- 靜態頁尾時間可用 `SOURCE_DATE_EPOCH` 固定，為 CI 快取／可重現輸出鋪路；`Docs/pages.md` 補上快取與增量原則，明確說明 Pages 仍是完整 artifact。

---

## 2026.11.22 20:33 changelogkit 0.12.12 發佈

**類型**: 修正 · **檔案**: `assets/todo.html`、`assets/static_todo.html`、`server.py`、`export.py`

### 問題 - TODO 項目中的相對連結以網站根目錄解析，點擊後跳到錯誤位置

### 修改 - 以 TODO 檔所在目錄解析連結

- 動態 `/todo` 與靜態 `development/todo.html` 都注入 TODO 的來源 repo／路徑，改用共用的 `markdownResolver`／`markdownStaticResolver`。
- `./文件.md`、`../CHANGES.md` 等相對連結現在會接到正確的檔案檢視或站內文件頁；靜態站找不到文件頁時退回 GitHub blob。
- 補上靜態 TODO 的 `CK_DOC_PAGES`／`CK_BLOB_BASE`／`CK_SITE_BASE` 脈絡，與文件頁一致。

---

## 2026.11.21 07:55 changelogkit 0.12.11 發佈

**類型**: 功能 · **檔案**: `apidocs.py`、`config.py`、`server.py`、`export.py`、`index.py`

### 問題 - 外部 API 文件（Doxygen／Sphinx／Go doc 等）只能另開網站，無法從 changelogkit 進入

### 修改 - 可選的多個 API 文件站掛載

- 新增 `[[tool.changelog.api]]`，可同時設定多個 API 文件站；`html` 掛載本機 HTML，`url` 直連外部站。
- 動態站提供 `/api-docs/<mount>/...` 唯讀路由；靜態站可外連或在 `embed = true` 時複製到 `api-docs/`。
- 多個站點收成「API 文件」下拉；`kind` 為選填的 adapter 提示，不影響純掛載。
- 拒絕 API 產物位於匯出目錄內，避免靜態匯出清理時刪掉 Doxygen 產物。
- 路徑逃逸、重複 id／mount、缺檔與不合法設定都會被阻擋或警告，不影響其他頁面。

---

## 2026.11.21 changelogkit 0.12.10 發佈

**類型**: 修正 · **檔案**: `history.py`、`backfill.py`、`Docs/usage.md`

### 問題 - 新增紀錄的內文若含 `##` 標題，會被解析成多筆紀錄

### 修改 - 內文標題自動降為 `###`，紀錄邊界只認日期

- `build_block` 會把問題／根因內文與修改細節中的 `#`／`##` 轉成 `###`，並補上標題前後空行。
- `parse_entries`、`_heading_indices` 與 `backfill` 只把 `## YYYY.MM.DD` 當成紀錄邊界；內文的 `## 子標題` 留在同一筆 `raw` 中，不再拆成日期為空的紀錄。
- 完全沒有日期標題的舊檔仍 fallback 到所有 `##`，讓 `backfill` 可以補日期。
- 文件與四語系表單提示同步說明子標題會自動轉為 `###`。

---

## 2026.11.15 changelogkit 0.12.9 發佈

**類型**: 修正 · **檔案**: `assets/markdown.js`、`assets/file.js`、`assets/file.css`

### 問題 - 點目錄會累積瀏覽器歷史，返回鍵要逐段退；目錄高亮可能停在錯的章節

### 修改 - 目錄跳轉不進歷史，scroll-spy 以最近可見章節為準

- 目錄連結改用 `scrollIntoView` ＋ `history.replaceState`；連續點多個章節後，返回鍵直接回上一頁。
- 修正初次載入時在 `rendered` 尚未顯示前量測標題、導致最後一項被誤判為目前章節。
- scroll-spy 改取「最接近頂端門檻」的可視標題；點擊的章節會暫時鎖定，直到使用者真正滾動或按鍵才交還自動判斷。
- 檔案檢視的 `.wrap` 不再套用 appbar 高度的 `scroll-margin`，避免跳轉停在上一段。

---

## 2026.11.14 changelogkit 0.12.8 發佈

**類型**: 修正 · **檔案**: `index.py`、`server.py`、`export.py`、`assets/todo.html`、`assets/static_todo.html`

### 問題 - 找到 TODO 檔但沒有任務語法時，入口完全消失，使用者無從得知原因

### 修改 - 顯示入口與格式提示

- TODO 檔存在就顯示導覽連結；沒有 `- [ ]`／`- [x]` 時，`/todo` 與靜態頁顯示格式提示，不再靜默隱藏。
- 靜態站同樣產生 `development/todo.html`；動態頁在檔案變更後也會同步顯示／隱藏提示。

---

## 2026.11.11 changelogkit 0.12.7 發佈

**類型**: 修正 · **檔案**: `history.py`、`Docs/usage.md`

### 問題 - add 的摘要結尾標點被帶進 Markdown 標題，觸發 markdownlint MD026

### 修改 - 組標題時自動移除結尾標點

- `history.build_block` 產生的 `##`／`### 問題`／`### 根因`／`### 修改` 標題會移除末尾的 `.,;:!?。，；：！？`；內文與條列維持原樣。
- `…`、`—` 不在 MD026 範圍內，保留不動；CLI `add` 與網頁 GUI 共用同一條路徑。

---

## 2026.11.09 changelogkit 0.12.6 發佈

**類型**: 修正 · **檔案**: `index.py`、`assets/dev.js`

### 問題 - 功能清單引用失效檔案時只顯示「檔案不在索引範圍」，且整個開發索引空白

### 修改 - 明確錯誤與局部失敗

- `safe_file` 現在區分來源不存在、檔案不存在、超出來源根目錄、超過 2 MB、副檔名不支援、未納入索引（可能被 `.gitignore`／exclude 排除）。
- 功能驗證會帶上功能名稱與路徑；單一功能設定失效時，功能分頁顯示警告，其他分頁照常載入。

---

## 2026.11.09 changelogkit 0.12.5 發佈

**類型**: 功能 · **檔案**: `assets/markdown.js`、`assets/todo.html`、`assets/static_todo.html`、`todo.py`、`theme.css`、`dev.css`

### 問題 - 排版模式不解析 `[x]`；TODO 分類只能在頁面頂端選

### 修改 - GFM task list 與 sticky appbar 分類

- 排版／歷史／文件／檔案檢視支援 `- [ ]`／`- [x]`，顯示唯讀 checkbox 與完成樣式；原始碼模式仍保留原文。
- TODO 分類移到 sticky appbar 的「分類 (N)」下拉；面板可捲動、點擊跳轉、active 高亮；篩選／搜尋同步隱藏分類並更新數量；靜態頁同樣有。

---

## 2026.11.08 changelogkit 0.12.4 發佈

**類型**: 功能 · **檔案**: `todo.py`、`server.py`、`assets/todo.html`、`backfill.py`、`cli.py`

### 問題 - TODO 頁不會反映檔案變更；變更歷史缺少獨立排序工具

### 修改 - TODO 自動更新／刷新與 changelog 排序

- `/todo` 每 5 秒檢查內容 digest，更新清單、進度與篩選按鈕數量；新增／完成時顯示提示；右上角可手動重新整理。靜態頁仍是匯出快照。
- 新增 `changelogkit sort [--apply]`，依標題日期／時間由新到舊；沒時間視為 `00:00`，無日期殿後。
- 修正 `backfill-dates --sort --apply` 純排序不寫檔；排序忽略 HTML 註解與程式碼區塊內的 `##`。

---

## 2026.11.06 changelogkit 0.12.3 發佈

**類型**: 改善 · **檔案**: `assets/index.html`、`assets/index.js`、`history.py`、`cli.py`、`server.py`

### 問題 - Web 新增紀錄的「修改」多行語意不清，細節會被當成獨立條列

### 修改 - 修改摘要／修改細節／其他修改三欄

- Web 表單拆成「修改摘要」（單行）、「修改細節」（段落，保留換行）、「其他修改」（每行一項）。
- 只填細節或其他修改、未填摘要時提示，不送出。
- CLI 新增 `--change-detail`，可在修改摘要下補多行說明。
- `history.build_block` 支援 `change_detail`；輸出順序為摘要 → 細節 → 其他修改條列。

---

## 2026.11.06 changelogkit 0.12.2 發佈

**類型**: 改善 · **檔案**: `docs.py`

### 問題 - 既有設定使用 `orange`／`gray` 等常見名稱會被警告並退回 slate

### 修改 - 顏色別名

- `orange`→`amber`、`gray`／`grey`→`slate`、`purple`→`violet`、`red`→`rose`、`teal`→`cyan`、`yellow`→`amber`。
- 仍然是固定色票；任意 hex／rgb 尚未開放。

---

## 2026.11.06 changelogkit 0.12.1 發佈

**類型**: 改善 · **檔案**: `config.py`、`Docs/usage.md`、`README.md`

### 問題 - 每個要顯示待辦的 repo 都得手動加 `todo = "TODO.md"`

### 修改 - TODO 自動偵測

- 未設定 `todo` 時自動找根目錄 `TODO.md`（大小寫不拘）→ `Docs/TODO.md` → `docs/TODO.md`。
- `todo = "..."` 可覆寫；`todo = false` 可關閉。
- changelogkit 自己的設定移除多餘的 `todo`。

---

## 2026.11.06 changelogkit 0.12.0 發佈

**類型**: 功能 · **檔案**: `todo.py`、`config.py`、`assets/todo.html`、`assets/static_todo.html`、`server.py`、`export.py`

### 問題 - 待辦只存在 `TODO.md`，沒有入口與進度檢視

### 修改 - 可設定的待辦頁

- `.changelog.toml` 新增選填 `todo = "TODO.md"`；設定且檔案存在時，導覽列顯示「待辦」。
- 動態 `/todo` 與靜態 `development/todo.html`：解析 `- [ ]`／`- [x]`（忽略程式碼區塊），顯示進度、全部／未完成／已完成、搜尋、原始檔連結；任務文字支援行內 Markdown。
- 修正篩選：`.todo-item` 的 `display: flex` 會蓋過 `hidden`，以 `[hidden]` 規則修正。

---

## 2026.11.05 changelogkit 0.11.2 發佈

**類型**: 功能 · **檔案**: `config.py`、`assets/i18n.js`、`assets/*.html`、`export.py`

### 問題 - 同時開多個 repo 時，瀏覽器分頁只看得到「變更歷史」／「開發索引」

### 修改 - 分頁標題加上專案名

- `.changelog.toml` 新增選填 `project`（預設 repo 目錄名）；分頁標題統一為 `專案 · 頁面`。
- 動態頁（歷史／開發／關於／檔案）與靜態頁（首頁、`symbols`、`repos`、`about`、文件、commit）都套用。
- 切換 UI 語系時只換頁面名稱，專案名保留。
- changelogkit 自身設定 `project = "changelogkit"`。

---

## 2026.10.29 changelogkit 0.11.1 發佈

**類型**: 修正／維護 · **檔案**: `index.py`、`pyproject.toml`、`tools/check_version.py`、`.github/workflows/*`、`CHANGELOG.md`

### 問題 - `.d.ts`／`.js` 重複卡片；缺少 lint 與發版版本檢查；工具 changelog 不在標準位置

同一模組的型別宣告與實作會各出一張 API 卡；CI 沒有 lint／format 檢查，發版時也沒有 tag 與版本一致性檢查；工具自己的 changelog 放在 `Docs/ChangeHistory.md`，不符根目錄 `CHANGELOG.md` 的慣例。

### 修改 - 去重、lint、版本檢查與 changelog 搬家

- 同 repo／同目錄／同檔名基底的 `.d.ts` 與 `.js`／`.mjs`／`.cjs`，同名同種類只留 `.d.ts`。
- 新增 `lint.yml`（ruff check／format check）、`tools/check_version.py`，publish 前檢查版本與 tag。
- 工具自身 changelog 移至根目錄 `CHANGELOG.md`（`.changelog.toml` 指向它）；目標 repo 預設仍是 `Docs/ChangeHistory.md`。
- 修正 markdownlint MD038／MD028／MD036／MD040；新增 `.markdownlint.json`（關閉 MD013）。
- 以 ruff format 統一 Python 格式（行為不變）。

---

## 2026.10.29 changelogkit 0.11.0 發佈

**類型**: 功能 · **檔案**: `docs.py`、`config.py`、`export.py`、`assets/markdown.js`、`assets/static_*.html`

### 問題 - 多來源同名文件會互撞；分類標題只有單語系；靜態站缺少搜尋與 API 折疊

兩個 source 若有相同的 `Docs/x.md`，靜態文件頁與 `doc_pages` 會互相覆蓋；群組 title／note 只有單一字串；靜態站沒有文件搜尋，API 頁一次渲染所有宣告。

### 修改 - 來源感知文件 URL、每語系標題、靜態搜尋、API 折疊

- 文件頁改為 `docs/<來源>/<路徑>.html`；`CK_DOC_PAGES` 以 `來源:路徑` 為 key，`markdownResolver` 依 `CK_DOC_REPO` 查詢；`sources.path` 正確相對 repo 根目錄解析。
- `groups`／`entries` 的 `title`／`note` 支援語系對照表；動態依 UI 語系、靜態依 `--locale`，缺值退 `en` → 第一個值。
- 靜態開發首頁加文件搜尋（標題／路徑／備註／摘要），同步隱藏空群組與更新數量。
- `symbols.html` 依檔案 `<details>` 折疊；展開時才上色／渲染註釋，附展開／收合全部。
- 文件 TOC 擴充到 h2–h4（h4 縮排）。
- **Breaking**：舊的 `docs/Docs/...` 文件 URL 失效，改用 `docs/<來源>/Docs/...`。

---

## 2026.10.29 changelogkit 0.10.1 發佈

**類型**: 修正／功能 · **檔案**: `export.py`、`assets/static_commit.html`、`assets/dev.js`、`config.py`、`index.py`

### 問題 - 靜態近期改動頁塞滿 diff；功能檔案連結寫死 repo=app

`repos.html` 一次內嵌 20 筆完整 diff（VideoServer 1.46 MB、約一萬行），載入與上色都重；多來源時功能卡片的檔案連結固定指向 `app`。

### 修改 - 每筆 commit 獨立頁、recent_commits 設定、來源修正

- `repos.html` 改為列表；完整 diff 移到 `development/commits/<repo>/<hash>.html`（VideoServer 1.46 MB → 55.7 KB）。
- 新增 `recent_commits`（預設 20、1–200）；靜態頁提供「更舊的提交 → GitHub／變更歷史」。
- `dev.js` 功能檔案連結改用 `contexts.features.repo`，不再寫死 `repo=app`。
- 動態／靜態近期改動都顯示目前筆數。

---

## 2026.10.28 changelogkit 0.10.0 發佈

**類型**: 功能 · **檔案**: `cli.py`、`docs.py`、`index.py`、`assets/dev.js`、`buildinfo.py`、`tools/dev.py`

### 問題 - 文件分類只能靠畫面看，難以在 CI 驗證；來源 commit 會讀到舊蓋章

`docs` 設定沒有命令列檢查，`docs-init` 也要手寫；`buildinfo.commit()` 在原始碼 checkout 先讀 `_buildinfo.py`，會顯示舊的建置 commit。

### 修改 - docs --check／docs-init、文件群組 chips、來源 commit 優先 git HEAD

- `changelogkit docs --check`：列出群組／文件與警告；重疊、未知群組／顏色等設定錯誤 exit 1；`--summary` 只看群組數。
- `changelogkit docs-init`：依現有資料夾印出可貼上的 `[tool.changelog.docs]` 範本（stdout 乾淨、不改檔）。
- Documents 分頁加群組 chips（顏色／數量、記住選擇）。
- `buildinfo.commit()`：原始碼 checkout 優先 git HEAD，`_buildinfo.py` 只用於 wheel。
- `tools/dev.py`：`--help` 加範例與 `--` 轉發子命令說明；診斷訊息改走 stderr，`docs-init > docs.toml` 不被污染。

---

## 2026.10.28 changelogkit 0.9.0 發佈

**類型**: 功能 · **檔案**: `export.py`、`assets/static_*.html`、`assets/markdown.js`、`assets/file.js`、`assets/file.css`

### 問題 - 靜態站一次載入所有 diff；文件頁缺少脈絡與導覽

靜態 `development/index.html` 把 API、文件與 20 筆完整 diff 全部塞在同一頁（VideoServer 實測 1.8 MB），文件被埋在後面；文件頁只有原始路徑，沒有群組、備註、目錄，長文件難以跳轉。

### 修改 - 靜態站三頁化、穩定文件 URL、文件頁脈絡與 sticky 目錄

- 開發索引拆成 `development/index.html`（文件＋功能）、`symbols.html`（API）、`repos.html`（近期改動／diff）；VideoServer 首頁 1.8 MB → 56 KB。
- 文件頁改用穩定的 `docs/<原路徑>.html`（不再使用排序編號），巢狀路徑的 assets／導覽與文件互連一併修正。
- 文件頁顯示標題、群組色 badge（連回群組）、來源路徑、備註；標題產生 anchor id 與目錄（TOC）。
- TOC 桌面為 sticky 側欄、手機為浮動「目錄」抽屜；只收 h2–h3；隨捲動高亮目前章節（`aria-current`）。
- 動態檔檢視與靜態文件頁共用 `renderTOC`／`bindTOC`／`watchTOC`；切到原始碼模式自動隱藏目錄。

---

## 2026.10.28 changelogkit 0.8.0 發佈

**類型**: 功能 · **檔案**: `docs.py`、`config.py`、`index.py`、`export.py`、`globs.py`、`assets/dev.js`、`tools/dev.py`

### 問題 - 文件分頁平鋪，沒有分類；本機開發難以指向目標 repo

`/development` 的「文件」分頁把所有 Markdown 平鋪，`api/`、`development/` 這類用途無法區分，也沒有備註與顏色；要測工作區改動時，`changelogkit` 指令永遠是安裝版，必須手動設 `PYTHONPATH` 與工作目錄。

### 修改 - 可設定的文件群組＋資料夾自動 fallback；tools/dev.py 開發啟動器

- `.changelog.toml` 新增 `[tool.changelog.docs]`：`groups`（id／title／color／note／order／paths）、`entries`（path／title／note／group）、`unlisted`（other／folder／hidden）、`auto`。
- 判定序：entries → groups → 資料夾自動分類 → unlisted；`api`／`development` 等常見資料夾會自動歸類，設定群組永遠優先；`auto = false` 可關閉。
- Documents 分頁與靜態匯出都依群組分節（色點／數量／備註）；設定錯誤（重疊、未知群組／顏色、未命中的 pattern）以警告呈現，不丟文件。
- 新增 `tools/dev.py`／`tools/dev.ps1`：把 `src/` 接到 `PYTHONPATH`、切到目標 repo，再轉發給 `python -m changelogkit`；啟動前印出 source／target／config。
- glob 邏輯抽到 `globs.py`，`files()` 與文件分類共用；補齊文件與測試。

---

## 2026.10.26 changelogkit 0.7.5 發佈

**類型**: 功能 · **檔案**: `cli.py`、`lang/*.json`、`tests/test_changelogkit.py`

### 問題 - CLI 只能給標題，無法帶入問題／根因／修改

`changelogkit add` 只有位置參數 `title`；`history.build_block` 雖支援 `problem`／`root_cause`／`changes`，`cmd_add` 卻完全沒接，內文只能事後用網頁 GUI 補。

### 修改 - 新增 --problem／--cause／--change（可重複）

- `--problem`／`--cause` 的第一行成為 `### 問題 - …`／`### 根因 - …` 的摘要，其餘行是細節。
- `--change` 可重複；第一筆當 `### 修改 - …` 摘要，其餘轉成條列；多行值會逐行拆開。
- 同步更新 `--help`、`Docs/usage.md`、README 與測試。

---

## 2026.10.18 changelogkit 0.7.4 發佈

**類型**: 修正 · **檔案**: `assets/highlight.js`、`assets/file.js`、`assets/theme.css`

### 問題 - 程式碼區塊漏字、註釋誤判且首行多縮

檔案檢視的排版模式中，PowerShell 區塊的 `pwsh scripts/tools/forward-quick-test.ps1` 路徑被吃掉一部分；`# 快樂路徑` 等註釋沒有上色，`http://localhost:882` 反而被當成註釋；程式碼區塊首行又比其餘行多縮約一個字元。

### 根因 - 標點規則未錨定、上色器只認 Swift 註釋、行內 code 樣式滲入 pre

- `highlight.js` 的標點／空白正規式 `^[^\s…]+|\s+` 第二個分支沒有 `^`：遇到 `/` 會從後方的空白開始匹配，`i` 一次跳過中間字元。
- 上色器只認 `//` 與 `/* */`，沒有語言概念：PowerShell 的 `#` 不是註釋，URL 的 `//` 卻被當成註釋。
- `theme.css` 的 `code { padding: 1px 6px }` 也套到 `pre.code > code`；行內元素跨行時 `padding-left` 只作用在第一行。

### 修改 - 語言感知的無損上色；pre 內的 code 取消行內樣式

- 以語言設定（行／區塊註釋、字串引號、關鍵字）驅動掃描，新增 `HL.code`／`HL.langFromPath`；檔案檢視依副檔名、Markdown 區塊依 fence 語言上色。
- 修正標點正規式錨定，並保留「去標籤後等於原字串」的無損保證（含區塊註釋跨行狀態）。
- `pre.code > code` 重設 `padding`／`background`／`border-radius`，首行不再多縮。

---

## 2026.10.15 changelogkit 0.7.3 發佈

**類型**: 功能 · **檔案**: `assets/index.js`、`assets/index.css`

### 問題 - 編輯器無法 Tab 縮排，且 Markdown 只能單色

在網頁編輯變更歷史時，Tab 只會移動焦點（無法縮排、Shift-Tab 無法反縮排）；`<textarea>` 又是單色，看不出 Markdown 結構。

### 修改 - Tab／Shift-Tab 縮排＋以透明 textarea 疊上色 `<pre>`

- Tab 插入 2 空白、Shift-Tab 反縮排；多行選取逐行處理（游標與選取範圍依縮排量校正），以 `execCommand("insertText")` 保留原生復原（Ctrl+Z）。
- 編輯器改為「透明 `<textarea>` 疊在上色後的 `<pre>` 上」：`<pre>` 由 `HL.markdownLine` 逐行上色（標題／引言／行內程式碼／連結），零依賴；兩者字體與尺寸一致、捲動同步，且 `markdownLine` 無損，不影響輸入內容。

---

## 2026.10.14 changelogkit 0.7.2 發佈

**類型**: 修正 · **檔案**: `assets/highlight.js`、`assets/file.js`

### 問題 - 檔案檢視底部的連結失效，無法點擊跳轉

Markdown 檔（如 `Docs/development/METRICKIT.md`）底部「參考」行在排版檢視中，`[文字](URL)` 的方括號消失、也生不出可點的連結。

### 根因 - 上色器會改字，且來源取自「已上色」的 DOM

`highlight.js` 的 `markdownLine` 把 `[文字](URL)` 換成 `<span>文字</span>(URL)`（吃掉 `[` `]`）；而 `file.js` 又以「已上色」逐行 span 的 `textContent` 當作 markdown 來源，連結語法因此被破壞，`renderMarkdown` 解析不到連結。

### 修改 - 上色只加色不改字；來源改取上色前的原文

- `markdownLine` 的連結規則保留方括號（輸出純文字必須等於原字串）。
- `file.js` 先保留原始逐行文字、再上色；排版檢視改用該原文。

---

## 2026.10.14 changelogkit 0.7.1 發佈

**類型**: 修正 · **檔案**: `community.py`、`tests/test_changelogkit.py`

### 問題 - `community-init` 產生的範本不符 markdownlint

預設範本的 `##` 標題後沒有空行，觸發 markdownlint MD022。

### 根因 - 範本字串的 `##` 與說明之間少了空行

`_TEMPLATE` 在每個 `##` 標題後直接接說明段落。

### 修改 - 補上標題後空行並加測試

- `_TEMPLATE` 的每個 `##` 標題後補空行（MD022）。
- 新增測試檢查範本符合 MD041／MD022／MD047。

---

## 2026.10.14 changelogkit 0.7.0 發佈

**類型**: 功能 · **檔案**: `community.py`、`config.py`、`server.py`、`export.py`、`cli.py`、`buildinfo.py`、`__init__.py`、`assets/about.html`、`assets/static_about.html`、`assets/theme.css`、`lang/*.json`

### 問題 - 無法展示維護者的社群／開發管道

想在「關於」頁放一組社群卡片（Discord／Twitch／原始碼…），但工具只呈現變更歷史與開發索引，沒有可配置的展示區塊。

### 根因 - 缺少可配置的展示內容與對應渲染

沒有 `community` 設定，也沒有把一段 markdown 轉成卡片版面的慣例與樣式。

### 修改 - 新增 `community` 設定與「關於」頁社群區塊

- `config.py` 新增 `community`（預設 `Docs/community.md`）；`community.py` 以慣例解析（`#` 標題／`##` 卡片／說明／獨立成行的連結＝行動），組成 `<section class="community">`，說明與行動連結都交給 `markdown.js` 就地渲染，沿用同一套相對連結改寫。
- `server.py`／`export.py` 於「關於」頁注入區塊與來源脈絡（動態 `CK_COMMUNITY`、靜態 `CK_DOC_PATH` 等）；`about.html`／`static_about.html` 加上渲染腳本；`theme.css` 新增卡片樣式。
- 新增 CLI `community-init`：明示產生 `Docs/community.md` 範本（已存在不覆蓋）；`serve`／`export` 仍唯讀，未設定或無檔時該區塊不顯示。
- `buildinfo.py` 抽出 `origin_slug()`，`export.py` 改為共用（去除重複）。
- `__init__.py` 版號來源優先序改為「原始碼 `pyproject.toml` → 已安裝中介資料 → 字面值」：以 `PYTHONPATH=src` 直接跑時「所見即所跑」，不再被環境中殘留的舊安裝版號誤導。

---

## 2026.10.14 changelogkit 0.6.0 發佈

**類型**: 修正 · **檔案**: `assets/markdown.js`、`assets/index.js`、`assets/index.html`、`assets/dev.js`、`assets/file.js`、`assets/static_history.html`、`assets/static_doc.html`、`assets/static_dev.html`、`index.py`、`server.py`、`export.py`

### 問題 - 變更歷史的「相關文件」相對連結在站內找不到

歷史／文件內的相對連結（如 `development/RECORDING_COMPRESSION.md`）被瀏覽器對站根解析成 `/development/RECORDING_COMPRESSION.md`，落入開發索引的 404；在 GitHub 上可用的連結，進了 changelogkit 反而打不開（動態 404、靜態相對路徑也算錯）。

### 根因 - 連結改寫只接在檔案檢視一處

`markdown.js` 早有 `resolveHref` 機制，但只有 `file.js` 接了；變更歷史頁另寫一套 `mdToHtml`、靜態歷史／文件／開發頁與 `dev.js` 的 `mdInline` 都原樣輸出 href。

### 修改 - 抽出共用解析器，所有渲染點統一接上

- `markdown.js`：`resolve` 改為顯式傳參（不再用模組級狀態）；新增 `window.markdownResolver(repo, docPath, options)`（動態：相對路徑 → `/development/file?…`）與 `window.markdownStaticResolver(docPath)`（靜態：命中匯出的文件頁，否則 GitHub blob）。
- `file.js` 改用共用解析器（移除本地重複實作）；`dev.js` 的功能摘要與符號註釋也接上。
- 變更歷史頁改用 `markdown.js` 渲染（移除自寫的 `mdToHtml`），並由 `server.py` 注入 `window.CK_HISTORY`（歷史檔的 repo 相對路徑）作為相對基準；`index.py` 新增 `rel_path` 並在 `snapshot()` 提供 `contexts`。
- 靜態匯出由 `export.py` 注入 `CK_SITE_BASE`／`CK_DOC_PAGES`／`CK_BLOB_BASE`／`CK_DOC_PATH`，歷史／文件／開發頁與符號註釋皆以來源文件路徑為基準改寫。
- 文件：`usage.md`／`architecture.md` 說明相對連結語意（以文件所在目錄為基準，與 GitHub 相同）；`history.py` 格式範例一併更正。

---

## 2026.10.11 changelogkit 0.5.0 發佈

**類型**: 功能 · **檔案**: `assets/markdown.js`、`assets/dev.js`、`assets/static_dev.html`、`assets/dev.css`、`export.py`、`lang/*.json`

### 問題 - JSDoc 註釋未結構化，參數擠成一團

API 宣告卡片的註釋原本整段當 markdown 渲染；`@param {Object} options …` 這類 JSDoc 標籤會與相鄰行併成同一段，難以閱讀。

### 根因 - 只有純 markdown 渲染，沒有標籤解析

掃描器只把整段 doc comment 存成 `comment`，前端以 `renderMarkdown` 原樣輸出，未解析 JSDoc 標籤。

### 修改 - 新增 renderDoc：描述＋參數表＋回傳＋其他標籤

- `markdown.js` 新增 `window.renderDoc(text)`：描述用 markdown；`@param {型別} 名稱 說明` → 參數表（參數／型別／說明）；`@returns` → 回傳列；其他標籤（`@example`／`@throws`…）逐項列出；型別以**巢狀大括號平衡掃描**解析（如 `{{post: Function}}`）；**無標籤時退回 `renderMarkdown`**（向後相容）。
- 動態（`dev.js`）改用 `renderDoc`；靜態頁把原始註釋放進 `data-raw`、由 `static_dev.html` 前端渲染。
- `dev.css` 新增參數表／回傳／標籤樣式；`lang/*.json` 新增 `dev.p_name`／`dev.p_type`／`dev.p_desc`／`dev.returns`（4 語系）。

---

## 2026.10.11 changelogkit 0.4.2 發佈

**類型**: 修正 · **檔案**: `assets/dev.js`、`assets/static_dev.html`

### 問題 - API 宣告卡片的簽名沒有語法上色

符號卡片（尤其被收進「成員」的 `.d.ts` 宣告）的簽名以 `<pre class="sig">` 呈現，但只做 HTML 轉義、沒有上色，閱讀不佳。

### 根因 - 簽名未經 highlight.js

`dev.js` 的 `symbolCard` 對 `r.signature` 只做 `esc()`；靜態頁的簽名也未經前端上色（`export.py` 同）。

### 修改 - 簽名套用 highlight.js

- 動態：`symbolCard` 改用 `window.HL.block(r.signature)`。
- 靜態：`static_dev.html` 載入後對 `pre.sig` 逐一套用 `window.HL.block()`。
- 與檔案檢視／diff 共用同一套上色（Swift 近似掃描），各語言簽名也能大致分色（關鍵字／型別／呼叫）。

---

## 2026.10.11 changelogkit 0.4.1 發佈

**類型**: 修復 · **檔案**: `assets/dev.css`、`assets/dev.js`、`assets/static_dev.html`

### 問題 - 分頁列蓋住 appbar，且三層固定吃掉太多高度

0.4.0 讓分頁列與 appbar 都 `sticky; top: 0`，但分頁列 z-index 更高 → 捲動時**蓋住 appbar**（搜尋列被遮）；且 appbar＋分頁＋篩選三層都固定，固定高度過大。

### 根因 - 固定列各自貼頂、偏移寫死

分頁列未考慮 appbar 已固定；偏移用寫死的 px，而 appbar 會換行、高度並不固定。

### 修改 - 固定列改為堆疊、以實測高度計算，篩選列改為不固定

- 分頁列改貼在 appbar 之下（`top: var(--appbar-h)`），分組小標題再往下堆疊。
- `dev.js` 量測 appbar／分頁列高度寫入 CSS 變數（換行也正確）並監聽 resize；靜態頁同理（量 appbar → `--appbar-h`）。
- 篩選列改為**不固定**（往下捲時捲出），減少固定佔位；appbar 與分頁列仍固定、隨時可切換。

---

## 2026.10.11 changelogkit 0.4.0 發佈

**類型**: 功能 · **檔案**: `assets/dev.js`、`assets/dev.css`、`assets/dev.html`、`assets/static_dev.html`、`export.py`、`lang/*.json`

### 問題 - API 宣告一多，導覽就難用

捲到深處時分頁列早已滑出畫面（要拉回頂端才切得了）；清單是一條平的卡片流、看不出結構；且超過 250 筆就直接截斷、看不到。

### 修改 - 分頁固定、記住瀏覽狀態、依檔案分組、lazy 載入、回到頂端

- **分頁列／篩選列 sticky**：捲到哪都在上方可切換。
- **記住上次瀏覽**（`localStorage`）：分頁、語言、種類、分組下次自動還原。
- **API 宣告預設依檔案分組**：每個檔案一個 sticky 小標題，可切「不分組」。
- **lazy 載入**：每次先渲染 80 筆，捲到底自動追加（移除原本 250 筆上限與提示）。
- **回到頂端**浮動鈕。
- 靜態匯出同步受益：`_render_symbols` 依檔案分組；靜態頁加回到頂端鈕（共用 `dev.css`，sticky 生效）。
- 移除已無用的 `dev.more` 文案；新增 `filter.group`／`filter.by_file`／`filter.no_group`／`dev.showing`。

---

## 2026.10.11 changelogkit 0.3.2 發佈

**類型**: 修復 · **檔案**: `backfill.py`

### 問題 - 回填後殘留連續空行（markdownlint MD012）

`backfill-dates` 轉換條目時會移除 `**時間**：` 宣告行，但只刪了那一行——它前後的兩個空行於是相鄰，變成**連續空行**（MD012）。

### 根因 - 只移除宣告行，未一併收斂緊鄰空行

原始格式為「空行／`**時間**：…`／空行」；刪掉中間那行後，上下兩個空行就黏在一起。

### 修改 - 移除宣告行時同時去掉緊鄰的一個空行

- 轉換時，刪除 `**時間**：` 行的同時也移除其前（或後）緊鄰的空行，避免留下連續空行。
- 補測試（含 `**時間**` 的條目 → 轉換後不得出現連續空行）。

---

## 2026.10.11 changelogkit 0.3.1 發佈

**類型**: 修復 · **檔案**: `backfill.py`

### 修改 - `--strip-number` 也處理「數字點數字」的子編號

- `### 4.1`／`### 11.3` 這類子編號（第一段其實是舊條目編號）現在也會被去除；原本只認得 `### 73a.` 的「字母」寫法。
- `--strip-number` 改為**對所有條目的子標題**生效（含已日期式的條目），並改以「內容是否變動」決定是否寫入（先前只在有條目被轉換時才寫）。

---

## 2026.10.11 changelogkit 0.3.0 發佈

**類型**: 功能 · **檔案**: `backfill.py`、`cli.py`、`lang/*.json`

### 修改 - 新增 `backfill-dates`：從 git 回填缺少日期的條目

- 收編既有 changelog 用：對「標題沒有日期」的條目，找出它**首次出現的 commit**，補成 `## YYYY.MM.DD HH:MM 標題`。
- 日期來源優先序：條目緊接的 `**時間**：<date>` 宣告行 → git 首次加入的 commit（編號式用穩定的 `## N.` 當搜尋字串，標題被改過也找得到）。
- 預設**試跑**（只列出每筆 before→after），加 `--apply` 才寫入；**找不到日期者保持原樣**並列出，不填假日期。
- 選項：`--strip-number`（去掉 `## N.`／`### Na.` 編號）、`--sort`（依日期由新到舊重排；**預設保留原順序**）。
- 補測試（暫存 repo：無日期條目 → 從 git 補上）。

---

## 2026.10.11 changelogkit 0.2.0 發佈

**類型**: 修復 · **檔案**: `history.py`

### 問題 - 產出的 ChangeHistory 有 markdownlint 警告

`changelogkit add` 產生的紀錄檔第一行是 `## …`（沒有 top-level 標題），多筆「相關文件」的清單前也少一個空行，觸發 markdownlint MD041／MD032。

### 根因 - 建檔與組版未顧及 H1 與清單空行

`insert_block` 直接把新區塊插在第一筆 `##` 標題之前、`add` 建檔時也沒寫 H1；`build_block` 在 `**相關文件**:` 標籤行後直接接清單。

### 修改 - 寫入時確保 H1，清單前補空行

- `_write` 統一確保內容以 `# ChangeHistory` 開頭（MD041；已有 H1 則不覆寫）。
- `build_block` 在多筆「相關文件」的標籤行與清單之間補空行（MD032）。
- 補測試（`test_history_starts_with_h1`、更新多筆相關文件斷言）。

---

## 2026.10.11 changelogkit 0.1.9 發佈

**類型**: 功能 · **檔案**: `scanners/javascript.py`

### 修改 - 正確解析 `.d.ts`（TypeScript 型別宣告檔）

- **支援 `declare`**：`declare class`／`function`／`const`／`namespace`／`module` 皆納入掃描（前綴修飾接受 `declare`）。
- **支援 `;` 結尾的簽名成員**：`.d.ts` 中沒有實作的方法／屬性簽名（`name(args): T;`、`readonly x: T;`）也抓成成員，配合既有的依縮排收納。
- 一般原始碼不受影響：`.js`／`.ts` 的 `declare` 同樣可用；**`;` 簽名僅在 `.d.ts` 啟用**，避免誤判。
- 實測：TTWChat 的 `.d.ts` → 463 個頂層符號；`WebSocketManager` → 18 個成員、`KickWebSocket` → 6 個、`EventEmitter` → 11 個。

---

## 2026.10.11 changelogkit 0.1.8 發佈

**類型**: 優化 · **檔案**: `lang/*.json`、`assets/dev.js`、`Docs/*.md`

### 修改

- `--locale` 的說明改為**泛用描述**（「介面語系（預設跟隨系統；用 changelogkit locales 查詢）」），**不再逐一列出語系**——避免日後新增語系時說明越堆越長、與實際不同步。
- 移除 `dev.js` 中已被 `markdown.js` 取代的 `mdDoc`（死碼）。
- 文件（`architecture.md`／`usage.md`）的語系清單更新為四個，並修正語系判定說明（`zh*` 依 Hant／Hans 判 zh-TW／zh-CN、`ja*` → ja）。

---

## 2026.10.11 changelogkit 0.1.7 發佈

**類型**: 功能 · **檔案**: `index.py`、`scanners/javascript.py`、`assets/dev.js`、`assets/dev.css`、`export.py`

### 修改 - API 宣告新增「類別成員」（依縮排收納、可展開）

- **掃描器新增類別成員**：JS/TS 原本只抓 `function`／`export const`，新增抓類別方法（`name(args) {`）；其餘語言本就允許縮排宣告，故成員已被抓到。
- `index._nest()`：依符號所在行的**縮排**把成員收進所屬型別（型別符號帶 `members`，遞迴巢狀）；新增 `iter_symbols()` 走訪全部。
- 型別卡片內新增可展開的「**成員 (N)**」區塊（動態 GUI 與靜態站一致）；成員卡片縮排並以左側 accent 邊條標示。
- **搜尋**會命中成員（資料結構即含 `members`）；**種類篩選**也涵蓋「含有該種類成員的型別」。
- CLI `symbols` 改走 `iter_symbols`，成員可被查詢。
- 實測：TTWChat 的 `WebSocketManager` → 33 個成員、`KickWebSocket` → 5 個（`onAllEvents`…）；全 repo `top-level 1120 / 全部 1753`。

---

## 2026.10.11 changelogkit 0.1.6 發佈

**類型**: 修復 · **檔案**: `assets/dev.js`、`assets/dev.html`、`assets/theme.css`、`assets/file.css`

### 問題 - 符號註釋的程式碼區塊沒被渲染

開發索引頁的 API 註釋（例如 JS 的 JSDoc 內含 ```typescript 範例）會以**純文字**呈現，連程式碼圍籬標記都露出來。

### 根因 - 動態 dev 頁用簡化的 mdDoc，且未載入樣式

`dev.js` 的 `mdDoc` 只處理段落與 `-` 條列，**不支援 ``` 程式碼區塊**；dev 頁也沒有載入 `markdown.js`；而 `.rendered` 的**內容樣式**僅放在 `file.css`（dev 頁未載入）。

### 修改 - 改用完整 markdown 並共用樣式

- `dev.js` 的註釋改用 `window.renderMarkdown`（完整 markdown：程式碼區塊／表格／清單…），wrapper 加上 `.rendered`。
- `dev.html` 載入 `markdown.js`。
- 把 `.rendered` 的**內容樣式**由 `file.css` 移到共用的 `theme.css`（外框版面仍留在 `file.css`）。
- 驗證：TTWChat 的 `KickWebSocket` JSDoc → 已渲染為 `<pre class="code"><code>`（含語法上色），不再出現裸 ```

---

## 2026.10.11 changelogkit 0.1.5 發佈

**類型**: 優化 · **檔案**: `assets/i18n.js`、`assets/theme.css`

### 修改 - 語系切換改為下拉選單

- 頂列 `🌐` 鈕由「**循環切換**」改為「**下拉選單**」：展開列出**全部語系**、目前生效者高亮、點選即切換；點選單外或按 Esc 關閉。語系一多也不必一再點擊輪替。
- 關於頁的語系 chips 仍可直接點選（同一套 `data-locale` 機制）。

---

## 2026.10.11 changelogkit 0.1.4 發佈

**類型**: 功能 · **檔案**: `lang/zh-CN.json`、`lang/ja.json`、`i18n.py`、`assets/i18n.js`、`assets/theme.css`

### 修改 - 新增簡中／日文語系；「UI 語系」改為可點選 chips

- 新增 `lang/zh-CN.json`（簡體）與 `lang/ja.json`（日文），key 與其他語系**完全對齊**（測試把關）。
- 語系判定細分中文：`zh-TW`／`zh-Hant`／`zh-HK`／`zh-MO` → zh-TW，其餘 `zh*` → zh-CN；`ja*` → ja；`<html lang>` 對應 `zh-Hant`／`zh-Hans`。
- 關於頁「UI 語系」由空格串接的長字串改為**可點選的 chips**（自動換行）；點擊即切換語系，目前生效者高亮。避免未來語系變多時擠成一大行。

---

## 2026.10.11 changelogkit 0.1.3 發佈

**類型**: 功能 · **檔案**: `assets/index.html`、`assets/dev.html`、`assets/file.html`、`assets/about.html`、`assets/i18n.js`

### 修改 - 本機 GUI 也能切換語系

- 動態 GUI（變更歷史／開發索引／檔案檢視／關於）頂列新增**語系切換鈕**；頁面內嵌全部語系（`CK_LOCALES`），依 `navigator.language`＋localStorage 選擇（與靜態站相同機制）。
- 動態頁介面文字加 `data-i18n`（含 placeholder 的 `data-i18n-ph`）；切換語系後**重新載入**以重繪 JS 產生的內容。
- `i18n.js`：`CK_setLocale` 僅在**使用者主動切換**時發出 `ck-locale-change`（初始載入不發，避免無限重載）。

---

## 2026.10.11 changelogkit 0.1.2 發佈

**類型**: 功能 · **檔案**: `assets/i18n.js`、`export.py`、`assets/static_about.html`

### 修改 - 靜態站跟隨訪客語系 + 新增「關於」頁

- 前端 i18n 改為**執行期**：頁面內嵌**全部語系**，載入時依 `navigator.language`（＋ localStorage）選擇，右上角新增**語系切換鈕**；不再固定為建置機器（CI＝en）的語系。
- 靜態匯出新增 **about 頁**（`about/`）：顯示 changelogkit 版本、網站來源 commit（連 GitHub）、UI 語系清單；導覽列加「關於」。
- `i18n.subs()` 內嵌 `CK_LOCALES`／`CK_LOCALE`；`STATIC_ASSETS` 納入 `i18n.js`；靜態頁文字加上 `data-i18n`。

---

## 2026.10.11 changelogkit 0.1.1 發佈

**類型**: 功能 · **檔案**: `pyproject.toml`、`src/changelogkit/__init__.py`

### 修改 - 發佈 0.1.1（含建置蓋章）

- `__version__` 改為讀取**安裝中介資料**（單一來源＝`pyproject.toml`），避免版本雙軌。
- 自此版起，**從 PyPI 安裝**的版本 `changelogkit --version` 會附上來源 commit（建置蓋章）。

---

## 2026.10.11 建置蓋章：`--version` 可報來源 commit

**類型**: 功能 · **檔案**: `hatch_build.py`、`src/changelogkit/buildinfo.py`、`.github/workflows/publish.yml`

### 問題 - 從 PyPI 安裝的版本無法得知來源 commit

`--version` 只在「套件目錄是 git checkout」或「pip 記錄了來源目錄（direct_url）」時才報得出 commit；從 PyPI 裝的 wheel 兩者皆無，於是只顯示版本號。

### 根因 - wheel 是自包含的，不帶來源資訊

安裝後既不是 git、也沒有 `direct_url.json`；除非在**建置時**就把 commit 寫進套件，否則安裝端無從得知。

### 修改 - 建置時把 commit 蓋章進套件

- 新增 `hatch_build.py`（hatchling build hook）：打包時將 `COMMIT`／`DIRTY`／`BUILT_AT` 寫入 `src/changelogkit/_buildinfo.py`（列入 `.gitignore`），並以 `force_include` 帶進 wheel（被 gitignore 的檔預設不會納入）。
- `buildinfo.commit()` 優先讀蓋章（`_buildinfo`），其次 git、再次 `direct_url`。
- `publish.yml` 改為**分別從原始碼**建 `--sdist` 與 `--wheel`（`python -m build` 預設會「從 sdist 再建 wheel」，那裡沒有 git，蓋章會是空的）。
- 驗證：本地 wheel 安裝後 `changelogkit --version` → `0.1.0 (1754080)`。

---

## 2026.10.11 changelogkit 0.1.0 首度發佈 PyPI

**類型**: 功能 · **檔案**: `pyproject.toml`、`.github/workflows/publish.yml`

### 修改 - 正式上架 PyPI（Trusted Publishing）

- `pyproject.toml` metadata 收斂：作者由 `ReplyKit` 改為 `TwhomeGH`、補齊 classifiers（12 條）與 `project.urls`。
- PyPI 端設定 pending publisher（OIDC：Owner／Repo／Workflow／Environment）。
- 推 `v0.1.0` tag 觸發 `publish.yml`，以 OIDC 換短效權杖上傳；`python -m build` 與 `twine check` 皆通過。
- 已上架：`changelogkit 0.1.0`（wheel + sdist）。

---

## 2026.10.11 changelogkit 0.1.0 初次抽離

**類型**: 功能 · **檔案**: `src/changelogkit/`

### 修改 - 自 ReplyKit 抽離為通用套件

- `config.py`：以 `.changelog.toml` 提供各 repo 差異（title／history／features／assets／sources）。
- `history.py`／`index.py`／`server.py`／`cli.py`／`assets.py`：移除硬編碼專案路徑。
- 預設網頁資產置於 `src/changelogkit/assets/`，可於設定的 assets 目錄逐一覆寫。
- `publish.yml` 採 PyPI Trusted Publishing（OIDC）。

---

## 2026.10.11 開發索引：近期改動可展開檢視 diff

**類型**: 功能 · **檔案**: `src/changelogkit/index.py`

### 修改 - 結構化提交與 lazy diff

- `git log` 改為結構化提交；新增 `/development/diff` 路由（防注入、防路徑穿越、大小截斷）。
- 前端提交卡片可展開、unified diff 語法上色。

---

# Search Crawler

English version: [README.en.md](README.en.md)

用來抓職缺站搜尋結果的 Python 爬蟲專案，目前已完成四個 provider：`Cake`、`104`、`Yourator` 與 `WWR`（We Work Remotely，手動執行）。

這個專案目前已經打通：

- 依關鍵字搜尋職缺
- 多頁抓取
- 結構化欄位解析
- 同步到 Google Sheets
- 以 `job_url` 去重
- 寄送人類可讀摘要信
- 額外寄送 machine-readable JSON 信

## 快速開始

### 1. 安裝

```bash
git clone https://github.com/VanessaLin9/crawler.git
cd crawler
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

### 2. 建立本地設定

```bash
cp .env.sample .env
```

然後編輯 `.env`，至少填這些：

- `GOOGLE_SHEET_ID`
- `GOOGLE_SERVICE_ACCOUNT_JSON`
- `SMTP_HOST`
- `SMTP_PORT`
- `SMTP_USERNAME`
- `SMTP_PASSWORD`
- `SMTP_FROM_EMAIL`
- `SMTP_TO_EMAIL`

如果你要另外寄一封 JSON 格式通知給其他系統，再加：

- `MACHINE_EMAIL_ENABLED=true`
- `MACHINE_EMAIL_TO=machine-consumer@example.com`

如果你目前不需要寄信，可以先不填 `SMTP_*`。
只有在使用 `--send-email-notification` 時，才需要 SMTP 相關設定。

### `.env` 欄位說明

- `GOOGLE_SHEET_ID`: Google Sheet 的 spreadsheet ID
  可以從 Google Sheet URL 中間那段拿到
- `GOOGLE_SHEET_NAME`: 可選，自訂要寫入的工作表名稱
  如果不填，程式會依站台自動分流，例如 `cake_jobs`、`104_jobs`、`yourator_jobs`、`wwr_jobs`
- `ENABLED_SITES`: 可選，用逗號分隔指定 `all` 模式要跑哪些 provider
  例如 `cake,104,yourator`
  只影響 `crawl-site all ...`，單獨跑 `crawl-site <provider> ...` 不受影響
- `GOOGLE_SERVICE_ACCOUNT_JSON`: Google service account JSON 檔案路徑
  例如 `secrets/google-service-account.json`
- `SMTP_HOST`: SMTP 伺服器位址
  Gmail 通常是 `smtp.gmail.com`
- `SMTP_PORT`: SMTP port
  Gmail STARTTLS 通常是 `587`
- `SMTP_USERNAME`: SMTP 登入帳號
  通常就是寄件信箱
- `SMTP_PASSWORD`: SMTP 密碼
  如果是 Gmail，通常要填 app password，不是一般登入密碼
- `SMTP_FROM_EMAIL`: 寄件者 email
- `SMTP_TO_EMAIL`: 人類可讀摘要信的收件者
- `MACHINE_EMAIL_ENABLED`: 是否額外寄一封 JSON 通知信
- `MACHINE_EMAIL_TO`: JSON 通知信的收件者

### 3. 準備 Google Sheet

你需要：

1. 建一份 Google Sheet
2. 建立 Google service account JSON
3. 把那份 Sheet 分享給 service account email，權限給 `Editor`
4. 把 JSON 檔放到本機，例如：
   `secrets/google-service-account.json`

`.env` 對應範例：

```env
GOOGLE_SHEET_ID=your_google_sheet_id
GOOGLE_SERVICE_ACCOUNT_JSON=secrets/google-service-account.json
```

如果你不特別指定 worksheet，程式會自動用站台名稱分流：

- `cake` -> `cake_jobs`
- `104` -> `104_jobs`
- `yourator` -> `yourator_jobs`
- `wwr` -> `wwr_jobs`

## 最常用指令

下面指令都假設你已經先：

```bash
cd /path/to/search
source .venv/bin/activate
```

### 列出可用站點

```bash
crawl-site --list-sites
```

### 只爬，不更新表單、不寄信

```bash
crawl-site cake "後端"
```

也可以直接跑 104：

```bash
crawl-site 104 "後端"
```

也可以直接跑 Yourator：

```bash
crawl-site yourator "後端"
```

### WWR（We Work Remotely，手動執行）

`wwr` 使用 [We Work Remotely 官方 RSS feed](https://weworkremotely.com/remote-job-rss-feed) 抓遠端職缺，目前**只支援手動 CLI**，尚未加入 `all` 模式或 GitHub Actions 排程。

支援的 keyword groups：

- 後端 / backend
- 全端 / fullstack
- 前端 / frontend
- AI group（例如 `AI`、`LLM`、`RAG`、`GenAI`、`Prompt Engineering`）

範例：

```bash
crawl-site wwr "後端"
crawl-site wwr --keywords "後端,AI"
crawl-site wwr "AI" --sync-google-sheet
```

`AI` keyword 會同時讀 Backend 與 Full-Stack RSS，並在 item 層做 AI 相關過濾；其他 category keyword 則直接使用對應 category feed。

欄位對應重點：

- Posted on → `content_updated_at`（`YYYY-MM-DD`）
- Apply before → `application_deadline`（來自 RSS `expires_at`，`YYYY-MM-DD`）
- `tags` = Category + 非空 Skills（Category 在前；Skills 稀疏是 WWR 來源資料現實）
- 仍是 RSS-only、manual-only，不抓詳情頁

### 爬完後同步到 Google Sheet

```bash
crawl-site cake "後端" --sync-google-sheet
```

對 `104` 也是同樣用法，預設會寫到 `104_jobs`：

```bash
crawl-site 104 "後端" --sync-google-sheet
```

對 `yourator` 也是同樣用法，預設會寫到 `yourator_jobs`：

```bash
crawl-site yourator "後端" --sync-google-sheet
```

### 爬完後同步到 Google Sheet，並寄通知信

```bash
crawl-site cake "後端" --sync-google-sheet --send-email-notification
```

`104` 也可以直接同步後寄通知信：

```bash
crawl-site 104 "後端" --sync-google-sheet --send-email-notification
```

`yourator` 也可以直接同步後寄通知信：

```bash
crawl-site yourator "後端" --sync-google-sheet --send-email-notification
```

### 一次跑多個 provider

如果你想一次跑完目前支援的主要 provider，可以用：

```bash
crawl-site all "後端" --sync-google-sheet --send-email-notification --send-machine-email-notification
```

這會：

- 先跑 `cake`
- 再跑 `104`
- 再跑 `yourator`
- 分別寫入 `cake_jobs`、`104_jobs` 與 `yourator_jobs`
- `wwr` 目前不在 `all` 模式內；要抓 WWR 請直接跑 `crawl-site wwr ...`
- 各自寄出人類摘要信與 JSON 通知信
- 最後在 terminal 印出 total summary

第一版限制：

- `all` 模式不支援共用 `--google-sheet-name`
- 如果其中一個 provider 失敗，另一個 provider 仍會繼續跑
- 只要任一 provider 失敗，整體 CLI exit code 會是 `1`

### 一次跑多個 keyword

除了單一 positional keyword，也可以一次搜尋多個 keyword：

```bash
crawl-site all --keywords "後端,全端,AI"
crawl-site cake --keywords "後端,全端"
crawl-site 104 --keywords "後端,AI"
```

注意：

- 舊用法 `crawl-site all "後端"` 仍然可用
- positional keyword 與 `--keywords` 不能同時使用
- multi-keyword 會依序跑 `keyword × provider`，請求量與 email 數量都會增加
- `--reset-google-sheet` 支援 multi-keyword：每輪執行中，每個 worksheet（`spreadsheet_id` + `sheet_name`）最多 reset 一次，後續 keyword 只追加並以 `job_url` 去重，不會清掉本輪先前 keyword 的資料
- 第一次 reset 仍會清除該 worksheet 的歷史資料；若 keyword 有 crawl issues，會跳過仍需 reset 的同步，保留 reset 給後續成功的 keyword。已 reset 後，後續 keyword 即使有 crawl issues，仍會追加有效職缺；只有 issues、沒有有效職缺時仍跳過同步
- Google Sheet 仍以 `job_url` 去重；同一職缺只保留第一個成功寫入的 `keyword`

如果你想限制 `all` 只跑部分 provider，可以在 `.env` 裡設定：

```env
ENABLED_SITES=cake,yourator
```

這樣：

- `crawl-site all "後端"` 只會跑 `cake` 和 `yourator`
- `crawl-site 104 "後端"` 仍然可以單獨跑，不受 `ENABLED_SITES` 影響

補充規則：

- `ENABLED_SITES` 沒設定時，`all` 會跑目前所有支援的 provider
- `ENABLED_SITES` 如果包含未知 provider，CLI 會直接報錯
- `ENABLED_SITES` 如果解析後是空的，`all` 也會直接報錯

### 強制重建 Google Sheet 後重跑

這條會清空工作表再重建，平常不要亂下：

```bash
crawl-site cake "後端" \
  --sync-google-sheet \
  --reset-google-sheet \
  --send-email-notification
```

如果你要重建 `104_jobs` 工作表，也是一樣的用法：

```bash
crawl-site 104 "後端" \
  --sync-google-sheet \
  --reset-google-sheet \
  --send-email-notification
```

如果你要重建 `all` 模式下的 provider worksheet，也可以直接加在 `all` 指令上：

```bash
crawl-site all "後端" \
  --sync-google-sheet \
  --reset-google-sheet \
  --send-email-notification \
  --send-machine-email-notification
```

### 換關鍵字搜尋

例如改成搜尋前端：

```bash
crawl-site cake "前端" --sync-google-sheet --send-email-notification
```

### 手動指定 worksheet

平常你不用管這個，只有你想故意寫到另一張工作表時才需要：

```bash
crawl-site 104 "後端" --sync-google-sheet --google-sheet-name my_custom_jobs
```

## 預設設定

目前集中在 [crawler/settings.py](crawler/settings.py)：

- `max_pages = 9`
- `per_page = 20`
- `delay_seconds = 0.5`
- `timeout_seconds = 10.0`

也就是說，預設會抓：

- 最多 `9` 頁
- 每頁 `20` 筆

如果你想暫時覆寫：

```bash
crawl-site cake "後端" --max-pages 5 --per-page 30
```

## 寄信行為

如果有加 `--send-email-notification`：

- 會先同步到 Google Sheet
- 這次有新增職缺時，寄人類可讀摘要信；若有開 machine email，再額外寄 `[Crawler JSON]` 信
- 若爬到的職缺都已在表裡（去重後沒有新列），就不寄摘要信或 JSON 信
- 若某站點執行失敗，或該站點／關鍵字爬到 0 筆，會另外寄一封 `[Crawler Alert]` 給 `SMTP_TO_EMAIL`，說明是哪個站、什麼原因。告警信不會改 JSON 信的格式或寄送條件
- 全部站點都硬錯誤失敗時，行程會以非 0 結束（GitHub Actions job 會標成失敗）；只有 0 筆結果不會因此讓 job 失敗

目前支援的通知：

- 人類可讀摘要信
- machine-readable JSON 信
- 失敗／零結果時的 `[Crawler Alert]` 告警信（仍走既有 `SMTP_*`，不加新 secret）

JSON 信是可選功能，預設關閉。  
開啟方式：

```env
MACHINE_EMAIL_ENABLED=true
MACHINE_EMAIL_TO=machine-consumer@example.com
```

## GitHub Actions

如果你不想在本機跑 `cron`，這個 repo 也可以直接用 GitHub Actions 來跑爬蟲。

目前已提供 workflow：

- [.github/workflows/crawl-jobs.yml](.github/workflows/crawl-jobs.yml)

這個 workflow 目前同時支援：

- `workflow_dispatch`：手動按 Run workflow
- `schedule`：每天自動跑一次

目前排程時間是：

- 台灣時間每天 `09:00`
- GitHub Actions `cron` 對應 `UTC 01:00`

請記得定期合併 Dependabot PR，維持 repo 活動，避免公開 repo 的排程 workflow 因連續 60 天沒有活動而被自動停用；只有排程執行本身不算 repo 活動。

### 需要設定的 GitHub Secrets

請到 GitHub repo 的 Settings -> Secrets and variables -> Actions，建立這些 secrets：

- `GOOGLE_SHEET_ID`
- `GOOGLE_SERVICE_ACCOUNT_JSON_CONTENT`
- `SMTP_HOST`
- `SMTP_PORT`
- `SMTP_USERNAME`
- `SMTP_PASSWORD`
- `SMTP_FROM_EMAIL`
- `SMTP_TO_EMAIL`
- `MACHINE_EMAIL_ENABLED`
- `MACHINE_EMAIL_TO`

其中：

- `GOOGLE_SERVICE_ACCOUNT_JSON_CONTENT` 要放的是整份 service account JSON 內容，不是檔案路徑
- workflow 執行時會把它寫成 runner 上的暫存檔，再設定給 `GOOGLE_SERVICE_ACCOUNT_JSON`

### Workflow 目前會做什麼

- checkout repo
- 安裝 Python 與套件
- 把 Google service account JSON secret 寫成暫存檔
- 執行：

```bash
python -m crawler.cli all --keywords "<keywords>" \
  --sync-google-sheet \
  --send-email-notification \
  --send-machine-email-notification
```

### 手動與排程的差異

- 手動觸發時：
  - 可以自訂 `keywords`，例如 `後端` 或 `後端,全端,AI`
  - 可以選擇是否加 `reset_google_sheet`
  - multi-keyword 會增加請求量與 email 數量；建議先小範圍測試

- 排程觸發時：
  - 固定用單一 keyword `後端`
  - 不會自動加 `--reset-google-sheet`

### 觀察重點

雖然輸出都在雲端，理論上很適合搬到 GitHub Actions，但 `104`、`Cake` 與 `Yourator` 對 GitHub runner IP 的接受度還是值得持續觀察。  
建議先看幾天：

1. Google Sheet 是否都有正常新增資料
2. email 是否穩定寄出
3. `104` 是否偶爾因 session / cookie 行為變動而告警
4. `yourator_jobs` 的新增量是否長期偏低

## Google Sheet 去重規則

同步到 Google Sheets 時，會先把搜尋頁結果 flatten 成「一職缺一列」，然後用 `job_url` 去重。

所以這條：

```bash
crawl-site cake "後端" --sync-google-sheet --send-email-notification
```

在 Google Sheet 已經有相同職缺時：

- 不會重複寫入
- 不會重複寄信

只有你加上 `--reset-google-sheet`，才會在本輪第一次 reset 時清除該 worksheet 的歷史資料；同一輪後續 keyword 不會再次清表。

## 目前支援的站點

- `104`
- `cake`
- `yourator`
- `wwr`
- `generic`

### 104

`104` 目前走搜尋頁對應的 API：

`https://www.104.com.tw/jobs/search/api/jobs?page={page}&pagesize={per_page}&keyword={keyword}`

直接請求公開搜尋 API，保留瀏覽器 UA 與搜尋頁 Referer；不依賴可能回傳 403 的 HTML 搜尋頁或 cookie/session。
目前預設會把結果寫到 `104_jobs` worksheet。

例如：

- `後端`
- `前端`
- `python`
- `react`

備註：

- `104` 的結構化欄位沒有 Cake 那麼完整，像 `employment_type`、`seniority_level`、`experience_required_years` 等欄位目前可能為空
- 薪資資料會盡量保守保留原始數字，不會主動猜測月薪或年薪單位

### Cake

`cake` 目前針對這種搜尋頁：

`https://www.cake.me/jobs/{keyword}/for-it`

例如：

- `後端`
- `前端`
- `python`
- `react`

### Yourator

`yourator` 目前以公開職缺列表 API 搭配公開職缺 detail page 補欄位：

- list source: `https://www.yourator.co/api/v4/jobs?page={page}`
- detail source: `https://www.yourator.co/companies/{company}/jobs/{job_id}`

目前預設會把結果寫到 `yourator_jobs` worksheet。

例如：

- `後端`
- `前端`
- `python`
- `react`

備註：

- 目前 V1 主要是從 jobs list 做本地 keyword match，屬於較保守的 matching 策略
- `content_updated_at` 目前統一收斂成 `YYYY-MM-DD`
- `面議（經常性薪資達X萬元）` 會保留 `negotiable`，同時把 `salary_min` 正規化成對應下限數字

### WWR

`wwr` 使用 We Work Remotely 官方 category RSS feed，不走 HTML 搜尋頁或職缺詳情頁。

資料來源：

- [We Work Remotely RSS Feed](https://weworkremotely.com/remote-job-rss-feed)

目前預設會把結果寫到 `wwr_jobs` worksheet，欄位沿用共同 schema（含 `application_deadline`）。

備註：

- Posted on → `content_updated_at`
- Apply before → `application_deadline`（RSS `expires_at`）
- `tags` = Category + 非空 Skills；Skills 稀疏屬來源資料現實

- 目前只支援手動 CLI，不在 `all` 模式或 GitHub Actions 排程內
- category keyword（後端 / 全端 / 前端）直接使用對應 RSS feed
- `AI` keyword 會讀 Backend + Full-Stack feed，並在 item 層做 AI 相關過濾
- 不支援的 keyword 會 fail closed，不會靜默 fallback 到其他 feed

### Generic

`generic` 是快速模板，適合先接其他網站：

```bash
crawl-site generic "openai" \
  --search-url-template "https://example.com/search?q={keyword}" \
  --max-pages 10 \
  --output data/example.jsonl
```

## 輸出格式

原始輸出是 `.jsonl`，每一行是一頁搜尋結果，欄位大致包含：

- `url`
- `status_code`
- `title`
- `meta_description`
- `matches`
- `links`

同步到 Google Sheets 時，會轉成一職缺一列。

目前主要欄位包含：

- `job_url`
- `title`
- `company_name`
- `company_url`
- `keyword`
- `location`
- `salary_min`
- `salary_max`
- `salary_currency`
- `salary_type`
- `salary_display`
- `openings_count`
- `employment_type`
- `seniority_level`
- `experience_required_years`
- `management_responsibility`
- `tags`
- `matched_fields`
- `matched_terms`
- `summary`

## 專案結構

- `crawler/core/`: 共用抓取流程與輸出
- `crawler/sites/`: 各網站 adapter
- `crawler/sites/template.py`: 新網站模板
- `crawler/google_sheets.py`: Google Sheets 同步
- `crawler/emailer.py`: email 通知
- `crawler/settings.py`: 預設設定集中管理

## 自己擴充新網站

1. 以 [template.py](crawler/sites/template.py) 為基礎建立新的 adapter
2. 實作 `build_start_urls()`
3. 實作 `parse_page()`
4. 視需要調整 `should_visit()`
5. 在 [registry.py](crawler/sites/registry.py) 註冊站點名稱

## 注意事項

- `.env` 不會進 git
- `secrets/` 不會進 git
- `.env.sample` 只是範例，請自己填自己的 Google Sheet 和 SMTP 設定
- 如果你 clone 這個 repo 給別人用，對方必須用自己的 `.env` 和自己的 service account

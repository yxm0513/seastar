# API 參考

所有介面均使用 JSON。除公開介面（`/installed`、`/login`、`/register`、`/healthz`）外，請求需攜帶 `Authorization: Bearer <token>`，多數寫入操作需要管理員令牌。成功回應通常為 `{"status":"ok", ...}`，失敗為 `{"status":"fail","code":"...","msg":"..."}`（可能帶 `errors`）。

## 認證與帳號

| 方法 | 路徑 | 權限 | 說明 |
|---|---|---|---|
| GET | `/installed` | 公開 | 安裝與註冊狀態（`installed`、`setup_required`、`registration_enabled`） |
| POST | `/login` | 公開 | 使用 `username`、`password` 登入，回傳 JWT |
| POST | `/register` | 公開（開啟註冊時） | 自助註冊，僅建立一般使用者 |
| POST | `/logout` | 已登入 | 登出目前令牌 |
| GET | `/me` | 使用者 | 目前帳號資訊 |
| POST | `/me/password` | 使用者 | 修改本人密碼（`current_password`、`new_password`） |

## 使用者管理（管理員）

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/user` | 使用者列表 |
| POST | `/user` | 建立使用者（`username`、`password`、`admin`） |
| PATCH | `/user/<name>` | 修改角色（`admin`） |
| POST | `/user/<name>` | 重設密碼 |
| DELETE | `/user/<name>` | 刪除使用者 |

## 影片庫

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/rtsps` 或 `/rtsps/<page>` | 列出全部或分頁影片 |
| GET | `/rtsp/<id>` | 影片詳情 |
| PUT | `/rtsps` | 批次更新 `tags`/`comments` |
| PUT | `/rtsp/<id>` | 更新單筆影片 |
| DELETE | `/rtsp/<id>` | 將檔案移入回收桶並刪除紀錄（管理員） |
| GET | `/tags`、`/tag/<tag>` | 標籤分組 / 依標籤查詢 |
| GET | `/search?q=&page=` | 搜尋影片庫 |
| GET | `/md5/<md5>` | 依內容雜湊查詢同源影片 |
| GET | `/video/<id>` | 播放/下載影片（Bearer 或 `?jwt=`） |
| GET | `/thumbnail/<name>` | 縮圖（Bearer 或 `?jwt=`） |

## 掃描與上傳（寫入操作需管理員）

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/scans`、`/scans/active`、`/scans/<id>`、`/scans/schedule` | 掃描歷史與排程狀態 |
| POST | `/scans/start`、`/scans/stop` | 啟動/停止掃描 |
| POST | `/uploads` | 建立可續傳上傳會話 |
| GET | `/uploads`、`/uploads/<id>` | 查詢上傳會話 |
| PATCH | `/uploads/<id>` | 追加分片（`Upload-Offset`、`application/octet-stream`） |
| POST | `/uploads/<id>/complete` | 完成上傳並進入匯入佇列 |
| DELETE | `/uploads/<id>` | 取消/刪除上傳會話 |

## 引擎、設定、統計與稽核

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/engine-instances` | 引擎例項、容量與 Agent 線上狀態（舊路徑 `/ffservers` 仍相容） |
| POST | `/engine-instances/actions` | `start` / `stop` / `restart` / `drain` / `cancel_drain` / `merge` |
| DELETE | `/engine-instances/<id>` | 刪除已停止的引擎例項 |
| GET | `/settings/interfaces` | 本機可用 IPv4、推薦位址與目前 `network.public_ip`（管理員） |
| GET/PUT | `/settings` | 讀取/更新型別化設定（管理員），更新時攜帶 `revision` |
| GET | `/stats` | 快取的系統指標與容量資訊 |
| GET | `/audit` | 稽核日誌（管理員） |
| GET | `/alerts` | 告警中心：活動告警、已處理與歷史紀錄 |
| POST | `/alerts/<id>/ack`、`/alerts/<id>/unack` | 標記已處理 / 取消處理（管理員） |

## 系統

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/sysinfo` | 相容用管理員摘要 |
| GET | `/healthz` | 存活探針 |

# TixCraft 搶票助手

> ⚠️ **法律聲明**：本工具僅供學術研究與個人合法使用。台灣《文化創意產業發展法》第10-1條規定，以不正方式利用電腦購票可處三年以下有期徒刑。請勿用於商業牟利或惡意囤票。

## 功能特色

- **FB 登入整合**：透過 Selenium 開啟真實瀏覽器完成 Facebook 登入，自動擷取並儲存 Session Cookie。
- **雙模式搶票**：
  - `Requests` 模式：速度快，適合低強度防護場次。
  - `Selenium` 模式：使用真實 Chrome 瀏覽器，繞過大部分 bot 偵測。
- **區域智慧選擇**：支援隨機、最高價、最低價、指定名稱、指定價格等策略。
- **OCR 驗證碼**：整合 `ddddocr` 自動辨識圖形驗證碼。
- **即時日誌**：網頁介面提供 Server-Sent Events 即時日誌串流。
- **任務持久化**：任務與 Session 自動儲存，重啟後可繼續使用。

## 專案結構

```
tix/
├── server.py              # Flask 網頁伺服器與 API
├── tix.py                 # 搶票核心邏輯、FB 登入、Session 管理
├── config.py              # 全域設定與常數
├── requirements.txt       # Python 相依套件
├── templates/
│   └── index.html         # 前端操作介面
├── sessions/              # 儲存的登入 Session (自動建立)
├── task_logs/             # 任務設定檔 (自動建立)
└── captcha_images/        # 驗證碼截圖 (自動建立)
```

## 安裝與啟動

### 1. 安裝相依套件

```bash
pip install -r requirements.txt
```

> 若 `ddddocr` 安裝失敗，可選擇不安裝，驗證碼將改為手動處理。

### 2. 啟動伺服器

```bash
python server.py
```

開啟瀏覽器進入：http://127.0.0.1:5000

## 使用流程

### 第一次使用：建立 Session

1. 點選「🌐 開啟瀏覽器 FB 登入」
2. 在彈出的 Chrome 視窗中，點選 **Facebook 登入** 按鈕
3. 完成 FB 登入流程（可能需要輸入帳號密碼、通過驗證）
4. 回到網頁介面，點選「💾 儲存目前 Session」
5. 輸入 Session 名稱（例如：我的帳號）

### 建立搶票任務

1. 輸入**活動網址**（例如 `https://tixcraft.com/activity/detail/19_XXXXX`）
2. 設定場次索引（0 表示第一個場次）
3. 設定購票張數
4. （選填）輸入目標區域名稱關鍵字或價格
5. 選擇區域選擇規則
6. 選擇執行模式：
   - `Requests`：速度較快，但若被擋會失敗
   - `Selenium`：較穩定，會開啟真實瀏覽器操作
7. 選擇要使用的 Session
8. 點選「➕ 新增任務」

### 執行任務

1. 在任務列表中點選「▶ 開始」
2. 點選「📄 日誌」查看即時執行過程
3. 若成功進入付款頁面，程式會停止並提示你手動完成付款

## API 端點

| 方法 | 路徑 | 說明 |
|------|------|------|
| GET | `/api/sessions` | 列出所有 Session |
| DELETE | `/api/sessions/<name>` | 刪除指定 Session |
| POST | `/api/fb_login/start` | 啟動瀏覽器進行 FB 登入 |
| POST | `/api/fb_login/save` | 儲存目前瀏覽器的 Cookie |
| POST | `/api/fb_login/close` | 關閉瀏覽器 |
| GET | `/api/tasks` | 列出所有任務 |
| POST | `/api/tasks` | 建立新任務 |
| DELETE | `/api/tasks/<id>` | 刪除任務 |
| POST | `/api/tasks/<id>/start` | 啟動任務 |
| POST | `/api/tasks/<id>/stop` | 停止任務 |
| GET | `/api/tasks/<id>/logs` | 取得任務日誌 |
| GET | `/api/tasks/<id>/logs/stream` | 即時日誌 SSE |

## 核心欄位說明 (tix.py)

### TicketTask

| 欄位 | 說明 |
|------|------|
| `activity_url` | 活動詳情頁網址 |
| `activity_index` | 場次索引，從 0 開始 |
| `ticket_number` | 購買張數 |
| `area_name` | 目標區域名稱關鍵字 |
| `area_price` | 目標區域價格 |
| `rule` | 區域選擇規則：random / highest / lowest / specific_name / specific_price |
| `session_name` | 使用的登入 Session 名稱 |
| `mode` | 執行模式：requests / selenium |

### 搶票流程 (TixCraftBot)

```
activity/detail → activity/game → ticket/verify → ticket/area → ticket/ticket → ticket/order → ticket/check → ticket/payment
```

## 常見問題

**Q: 出現 "尚未登入" 或 Cookie 無效？**  
A: Session 可能已過期，請重新執行 FB 登入流程並儲存新的 Session。

**Q: Requests 模式被擋怎麼辦？**  
A: 切換為 `Selenium` 模式，使用真實瀏覽器操作。

**Q: 驗證碼辨識失敗？**  
A: 確保已安裝 `ddddocr`。若仍失敗，程式會在日誌中提示，你可以手動在瀏覽器中完成。

**Q: 如何同時搶多個場次？**  
A: 建立多個任務，設定不同的 `activity_index`，但請注意同時執行多個 Selenium 任務會開啟多個瀏覽器視窗。

## 技術棧

- **Backend**: Flask + threading
- **HTTP**: requests + lxml
- **Browser Automation**: Selenium + webdriver-manager
- **OCR**: ddddocr
- **Frontend**: Vanilla HTML/JS + SSE

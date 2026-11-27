# 臺南開放資料 → LINE 廣播（Gradio / PWA / RWD）

## 本機執行
    pip install -r requirements.txt
    python app.py        # http://localhost:7860

## 部署到 Render
1. 將此資料夾推上 GitHub。
2. Render → New → Blueprint（自動讀取 render.yaml），或 New Web Service：
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `uvicorn app:app --host 0.0.0.0 --port $PORT`
3. 部署完成後用手機瀏覽器開啟網址 →「加入主畫面」即可安裝為 PWA。

Channel Access Token 由使用者在網頁上輸入，不會寫入檔案或日誌。

"""臺南開放資料 → LINE 廣播｜Gradio + PWA + RWD（可部署 Render）"""
import io
import os
import re

import gradio as gr
import pandas as pd
import requests
import urllib3
import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from linebot.v3.messaging import (
    ApiClient, BroadcastRequest, Configuration, MessagingApi, TextMessage,
)

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PWA_DIR = os.path.join(BASE_DIR, "pwa")
DEFAULT_URL = "https://data.tainan.gov.tw/File/ResourceCsvDownload/24b8d897-7971-45f9-8489-b4918ee41ed7"
LINE_TEXT_MAX = 5000      # LINE 單則文字上限
LINE_BATCH_MAX = 5        # 每次 broadcast 最多 5 則
STYLES = ["卡片式", "條列式", "精簡單行"]


# ───────────────────────── 資料 ─────────────────────────
def fetch_df(url: str, verify_ssl: bool) -> pd.DataFrame:
    r = requests.get(url.strip(), verify=verify_ssl, timeout=30)
    r.raise_for_status()
    df = pd.read_csv(io.BytesIO(r.content), encoding="utf-8-sig")
    return df.dropna().reset_index(drop=True)


def load_data(url, verify_ssl):
    try:
        df = fetch_df(url, verify_ssl)
    except Exception as e:
        return f"❌ 讀取失敗：{e}", None, gr.update(choices=[], value=[]), None
    cols = list(df.columns)
    return (
        f"✅ 已載入 {len(df)} 筆、{len(cols)} 個欄位",
        df.head(20),
        gr.update(choices=cols, value=cols[:4]),
        df,
    )


# ───────────────────────── 排版 ─────────────────────────
def clean(v, limit=80) -> str:
    s = re.sub(r"\s+", " ", str(v)).strip()
    return s if len(s) <= limit else s[: limit - 1] + "…"


def fmt_row(row, cols, style, idx, emoji):
    vals = [clean(row[c]) for c in cols]
    if style == "精簡單行":
        return f"{idx}. " + "｜".join(vals)
    if style == "條列式":
        head = f"{idx}. {vals[0]}"
        rest = [f"　• {c}：{v}" for c, v in zip(cols[1:], vals[1:])]
        return "\n".join([head] + rest)
    # 卡片式
    pin = "📌 " if emoji else ""
    lines = [f"{pin}第 {idx} 筆", "─" * 12]
    lines += [f"{c}：{v}" for c, v in zip(cols, vals)]
    return "\n".join(lines)


def build_messages(df, cols, n_msgs, per_msg, style, title, footer, emoji):
    if df is None or len(df) == 0:
        raise ValueError("請先載入資料")
    if not cols:
        raise ValueError("請至少選擇一個欄位")
    n_msgs, per_msg = int(n_msgs), int(per_msg)
    sep = "\n\n" if style != "精簡單行" else "\n"
    msgs, pos = [], 0
    for i in range(n_msgs):
        chunk = df.iloc[pos: pos + per_msg]
        if chunk.empty:
            break
        head = f"{'📢 ' if emoji else ''}{title}".strip()
        if n_msgs > 1:
            head += f"（{i + 1}/{n_msgs}）"
        body = sep.join(
            fmt_row(r, cols, style, pos + k + 1, emoji) for k, (_, r) in enumerate(chunk.iterrows())
        )
        text = "\n".join(x for x in [head, body, footer.strip()] if x)
        if len(text) > LINE_TEXT_MAX:
            text = text[: LINE_TEXT_MAX - 1] + "…"
        msgs.append(text)
        pos += per_msg
    return msgs


def preview(df, cols, n_msgs, per_msg, style, title, footer, emoji):
    try:
        msgs = build_messages(df, cols, n_msgs, per_msg, style, title, footer, emoji)
    except Exception as e:
        return f"❌ {e}"
    out = [f"【預覽 第 {i} 則｜{len(m)} 字】\n{m}" for i, m in enumerate(msgs, 1)]
    return f"共 {len(msgs)} 則\n\n" + "\n\n━━━━━━━━━━\n\n".join(out)


# ───────────────────────── LINE ─────────────────────────
def send(token, df, cols, n_msgs, per_msg, style, title, footer, emoji, confirm):
    token = (token or "").strip()
    if not token:
        return "❌ 請輸入 Channel Access Token"
    if not confirm:
        return "⚠️ 請先勾選「我確認要廣播給所有好友」"
    try:
        msgs = build_messages(df, cols, n_msgs, per_msg, style, title, footer, emoji)
    except Exception as e:
        return f"❌ {e}"
    sent = 0
    try:
        with ApiClient(Configuration(access_token=token)) as client:
            api = MessagingApi(client)
            for i in range(0, len(msgs), LINE_BATCH_MAX):
                batch = [TextMessage(text=m) for m in msgs[i: i + LINE_BATCH_MAX]]
                api.broadcast(BroadcastRequest(messages=batch))
                sent += len(batch)
    except Exception as e:
        return f"❌ 已成功 {sent} 則後失敗：{getattr(e, 'body', None) or e}"
    return f"✅ 已廣播 {sent} 則訊息給所有好友"


# ───────────────────────── UI（RWD + PWA）─────────────────────────
HEAD = """
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#06C755">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="LINE 廣播">
<link rel="manifest" href="/manifest.json">
<link rel="apple-touch-icon" href="/pwa/icon-192.png">
<link rel="icon" href="/pwa/icon-192.png">
<script>
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js", {scope: "/"}).catch(() => {}));
}
</script>
"""

CSS = """
.gradio-container { max-width: 960px !important; margin: 0 auto !important;
  padding-bottom: env(safe-area-inset-bottom, 0); }
#preview textarea { font-family: ui-monospace, "Noto Sans TC", monospace; font-size: 14px; line-height: 1.5; }
.primary-btn button { min-height: 48px; font-size: 16px; }
@media (max-width: 640px) {
  .gradio-container { padding: 8px !important; }
  .stack-mobile { flex-direction: column !important; }
  .stack-mobile > * { min-width: 100% !important; }
  h1 { font-size: 1.4rem !important; }
}
"""

with gr.Blocks(title="臺南資料 LINE 廣播", theme=gr.themes.Soft(primary_hue="green"),
               css=CSS, head=HEAD) as demo:
    df_state = gr.State(None)

    gr.Markdown("# 臺南資料 LINE 廣播\n擷取開放資料 → 調整排版 → 預覽 → 廣播給官方帳號好友")

    with gr.Accordion("① 資料來源", open=True):
        url = gr.Textbox(label="CSV 網址", value=DEFAULT_URL)
        verify = gr.Checkbox(label="驗證 SSL 憑證（若政府站台憑證錯誤請取消勾選）", value=False)
        load_btn = gr.Button("載入資料", elem_classes="primary-btn")
        status = gr.Markdown()
        table = gr.Dataframe(label="資料預覽（前 20 筆）", interactive=False, wrap=True)

    with gr.Accordion("② 投放設定與排版", open=True):
        token = gr.Textbox(label="LINE Channel Access Token", type="password",
                           placeholder="貼上長期 Channel Access Token（不會被儲存）")
        with gr.Row(elem_classes="stack-mobile"):
            n_msgs = gr.Number(label="投放則數", value=1, precision=0, minimum=1, maximum=50)
            per_msg = gr.Number(label="每則包含筆數", value=5, precision=0, minimum=1, maximum=50)
        cols = gr.CheckboxGroup(label="要顯示的欄位（依勾選順序以資料欄位順序排列）", choices=[])
        with gr.Row(elem_classes="stack-mobile"):
            style = gr.Radio(STYLES, value="卡片式", label="排版樣式")
            emoji = gr.Checkbox(label="加入 Emoji", value=True)
        title = gr.Textbox(label="訊息標題", value="臺南市最新資料")
        footer = gr.Textbox(label="結尾文字（選填）", lines=2, placeholder="例如：資料來源：臺南市政府資料開放平台")

    with gr.Accordion("③ 預覽與發送", open=True):
        preview_btn = gr.Button("產生預覽")
        preview_box = gr.Textbox(label="訊息預覽", lines=14, interactive=False,
                                 show_copy_button=True, elem_id="preview")
        confirm = gr.Checkbox(label="我確認要廣播給所有好友（會消耗官方帳號訊息額度）")
        send_btn = gr.Button("發送廣播", variant="primary", elem_classes="primary-btn")
        result = gr.Markdown()

    load_btn.click(load_data, [url, verify], [status, table, cols, df_state])
    fmt_inputs = [df_state, cols, n_msgs, per_msg, style, title, footer, emoji]
    preview_btn.click(preview, fmt_inputs, preview_box)
    send_btn.click(send, [token, *fmt_inputs, confirm], result)
    for comp in (cols, n_msgs, per_msg, style, title, footer, emoji):
        comp.change(preview, fmt_inputs, preview_box)

demo.queue()

# ───────────────────────── FastAPI：PWA 路由 + 掛載 Gradio ─────────────────────────
app = FastAPI()


@app.get("/manifest.json")
def manifest():
    return FileResponse(os.path.join(PWA_DIR, "manifest.json"), media_type="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    return FileResponse(os.path.join(PWA_DIR, "sw.js"), media_type="application/javascript",
                        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"})


app.mount("/pwa", StaticFiles(directory=PWA_DIR), name="pwa")
app = gr.mount_gradio_app(app, demo, path="/")

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 7860)))

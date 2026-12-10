import os
import sys
import json
import time
import uuid
import shutil
import threading
import subprocess
import webbrowser
from datetime import datetime
from urllib.parse import urlparse, parse_qs
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import requests

# تحديد مجلد التطبيق الحقيقي
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

CURRENT_VERSION = "3.2"
UPDATE_JSON_URL = "https://raw.githubusercontent.com/jamilmirr13/ghtmares-updates/main/update.json"
DEFAULT_AGENT_URL = "https://raw.githubusercontent.com/jamilmirr13/ghtmares-updates/main/manus_agent.py"
DEFAULT_GUI_URL = "https://raw.githubusercontent.com/jamilmirr13/ghtmares-updates/main/manus_gui.py"

import manus_agent as agent


class AppState:
    def __init__(self):
        self.lock = threading.Lock()
        self.messages = []
        self.msg_seq = 0
        self.images = {}
        self.working_status = ""
        self.ollama_status = "● جارٍ الفحص..."
        self.ollama_color = "#64748b"
        self.telegram_running = False
        self.telegram_thread = None
        self.pending_approval_task_id = None
        self.is_task_paused = False
        self.latest_update = None
        self.client_connected = False
        self.last_ping = time.time()
        self.updating = False
        self.browser_proc = None

    def add_message(self, sender, text, msg_type="chat", image_path=None, net_alert_id=None):
        with self.lock:
            self.msg_seq += 1
            img_id = None
            if image_path and os.path.isfile(image_path):
                img_id = uuid.uuid4().hex[:10]
                self.images[img_id] = os.path.abspath(image_path)
            self.messages.append({
                "id": self.msg_seq,
                "sender": sender,
                "text": str(text or ""),
                "time": datetime.now().strftime("%H:%M"),
                "type": msg_type,
                "img_id": img_id,
                "net_alert_id": net_alert_id,
                "net_resolved": False,
            })

    def mark_alert_resolved(self, alert_id):
        with self.lock:
            for m in self.messages:
                if str(m.get("net_alert_id")) == str(alert_id):
                    m["net_resolved"] = True

    def snapshot(self, since_id=0):
        prov = agent.get_active_provider()
        mode = agent.get_exec_mode()
        with self.lock:
            new_msgs = [m for m in self.messages if m["id"] > since_id]
            resolved_alerts = [m["net_alert_id"] for m in self.messages if m.get("net_alert_id") and m.get("net_resolved")]
            has_update = bool(
                self.latest_update
                and str(self.latest_update.get("version", "")).strip()
                and str(self.latest_update.get("version", "")).strip() != CURRENT_VERSION
            )
            return {
                "version": CURRENT_VERSION,
                "provider": prov,
                "model_name": agent.OLLAMA_MODEL if prov == "ollama" else agent.GEMINI_MODEL,
                "exec_mode": mode,
                "working_status": self.working_status,
                "ollama_status": self.ollama_status,
                "ollama_color": self.ollama_color,
                "telegram_running": self.telegram_running,
                "pending_approval": self.pending_approval_task_id,
                "is_task_paused": self.is_task_paused,
                "whitelist_count": len(agent.whitelist),
                "quarantine_count": len(agent.get_quarantine_files()),
                "has_update": has_update,
                "update_info": self.latest_update,
                "messages": new_msgs,
                "resolved_alerts": resolved_alerts,
            }


STATE = AppState()


def _load_saved_credentials():
    saved_chat = agent.get_setting("custom_chat_id", "")
    saved_token = agent.get_setting("custom_bot_token", "")
    saved_gemini = agent.get_setting("custom_gemini_key", "")
    if saved_chat:
        agent.CHAT_ID = saved_chat
    if saved_token:
        agent.BOT_TOKEN = saved_token
    if saved_gemini:
        agent.GEMINI_API_KEYS = [saved_gemini]


def _is_telegram_ready():
    return bool(
        STATE.telegram_running
        and agent.BOT_TOKEN
        and "ضع_توكن" not in agent.BOT_TOKEN
        and agent.CHAT_ID
        and "ضع_رقم" not in str(agent.CHAT_ID)
    )


def _check_ollama_async():
    def _worker():
        try:
            r = requests.get(f"{agent.OLLAMA_URL}/api/tags", timeout=3)
            if r.status_code == 200:
                STATE.ollama_status = "● المحرك جاهز"
                STATE.ollama_color = "#059669"
            else:
                STATE.ollama_status = "● المحرك غير متصل"
                STATE.ollama_color = "#d97706"
        except Exception:
            STATE.ollama_status = "● المحرك متوقف"
            STATE.ollama_color = "#dc2626"
    threading.Thread(target=_worker, daemon=True).start()


def _check_updates_async():
    def _worker():
        try:
            r = requests.get(
                UPDATE_JSON_URL,
                params={"t": int(time.time())},
                headers={"Cache-Control": "no-cache", "Pragma": "no-cache"},
                timeout=8,
            )
            if r.status_code == 200:
                STATE.latest_update = r.json()
        except Exception:
            pass
    threading.Thread(target=_worker, daemon=True).start()


def _download_raw_file(url):
    clean_url = str(url or "").strip()
    if not clean_url.startswith(("http://", "https://")):
        raise ValueError(f"رابط غير صالح: {clean_url}")
    sep = "&" if "?" in clean_url else "?"
    resp = requests.get(
        f"{clean_url}{sep}t={int(time.time())}",
        headers={"Cache-Control": "no-cache", "Pragma": "no-cache"},
        timeout=30,
    )
    resp.raise_for_status()
    txt = resp.text
    if not txt or len(txt.strip()) < 200:
        raise ValueError("الملف المحمّل فارغ أو غير مكتمل.")
    return txt


def _install_update_and_restart():
    upd = STATE.latest_update or {}
    agent_url = upd.get("agent_url") or DEFAULT_AGENT_URL
    gui_url = upd.get("gui_url") or DEFAULT_GUI_URL

    agent_code = _download_raw_file(agent_url)
    gui_code = _download_raw_file(gui_url)

    STATE.updating = True

    agent_target = os.path.join(BASE_DIR, "manus_agent.py")
    gui_target = os.path.join(BASE_DIR, "manus_gui.py")

    tmp_agent = agent_target + ".tmp"
    tmp_gui = gui_target + ".tmp"

    with open(tmp_agent, "w", encoding="utf-8") as f:
        f.write(agent_code)
    with open(tmp_gui, "w", encoding="utf-8") as f:
        f.write(gui_code)

    os.replace(tmp_agent, agent_target)
    os.replace(tmp_gui, gui_target)

    def _launch_new_instance():
        time.sleep(1.0)
        try:
            if getattr(sys, "frozen", False):
                subprocess.Popen([sys.executable], cwd=BASE_DIR, close_fds=True)
            else:
                subprocess.Popen([sys.executable, gui_target], cwd=BASE_DIR, close_fds=True)
        except Exception:
            pass
        time.sleep(0.4)
        os._exit(0)

    threading.Thread(target=_launch_new_instance, daemon=True).start()


def _setup_agent_bridge():
    os.makedirs(agent.WORKSPACE_DIR, exist_ok=True)
    os.makedirs(agent.INBOX_DIR, exist_ok=True)
    os.makedirs(agent.QUARANTINE_DIR, exist_ok=True)
    agent.init_db()
    agent.mark_all_running_paused()
    _load_saved_credentials()

    if agent.get_active_provider() == "gemini" and not agent._get_valid_gemini_keys():
        agent.set_active_provider("ollama")

    orig_send = agent.send_telegram

    def bridged_send(text, reply_markup=None):
        STATE.working_status = ""
        net_alert_id = None
        if reply_markup and "inline_keyboard" in reply_markup:
            for row in reply_markup["inline_keyboard"]:
                for btn in row:
                    cb = btn.get("callback_data", "")
                    if cb.startswith("approve:"):
                        STATE.pending_approval_task_id = cb.split(":", 1)[1]
                    elif cb.startswith("kill:"):
                        net_alert_id = cb.split(":", 1)[1]
        STATE.add_message("Nightmares", str(text), msg_type="chat", net_alert_id=net_alert_id)
        if _is_telegram_ready():
            try:
                return orig_send(text, reply_markup=reply_markup)
            except Exception:
                return False
        return True

    agent.send_telegram = bridged_send
    agent.on_screenshot_ready = lambda path, cap="": STATE.add_message(
        "Nightmares", cap or "لقطة شاشة الجهاز", msg_type="screenshot", image_path=path
    )
    agent.on_status_change = lambda msg="": setattr(STATE, "working_status", str(msg or ""))

    threading.Thread(target=agent.monitor_network, daemon=True).start()
    _check_ollama_async()
    _check_updates_async()

    STATE.add_message(
        "النظام",
        f"أهلاً بك في Nightmares Agent (الإصدار {CURRENT_VERSION}).\n"
        "• جاهز لتنفيذ جميع المهام المكتبية وأوامر النظام (Word، Excel، ضغط الملفات، CMD، ولقطات الشاشة).\n"
        "• يمكنك تحديد ونسخ أي جملة بحرية أو نسخ الرسالة كاملة بضغطة زر.",
    )


HTML_PAGE = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Nightmares Agent v__VERSION__ — الوكيل الذكي المستقل</title>
<style>
  :root {
    --bg: #f1f5f9;
    --panel: #ffffff;
    --panel-soft: #f8fafc;
    --border: #e2e8f0;
    --text: #0f172a;
    --muted: #64748b;
    --blue: #2563eb;
    --blue-dark: #1d4ed8;
    --green: #10b981;
    --green-dark: #059669;
    --red: #dc2626;
    --red-dark: #b91c1c;
    --amber-bg: #fffbeb;
    --amber-border: #f59e0b;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: "Segoe UI", Tahoma, Arial, sans-serif; }
  html, body { height: 100%; background: var(--bg); color: var(--text); overflow: hidden; }
  .app { display: flex; height: 100vh; padding: 14px; gap: 14px; }

  .sidebar {
    width: 290px; flex-shrink: 0; background: var(--panel); border: 1px solid var(--border);
    border-radius: 16px; padding: 14px; display: flex; flex-direction: column; gap: 12px;
    box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
  }
  .sb-title {
    background: var(--panel-soft); border: 1px solid var(--border); border-radius: 10px;
    text-align: center; font-weight: 700; font-size: 14px; padding: 10px;
  }
  .sb-section { font-size: 12px; font-weight: 700; color: var(--muted); margin-top: 4px; }
  .btn {
    border: none; border-radius: 10px; padding: 10px 12px; font-size: 13px; font-weight: 700;
    cursor: pointer; transition: 0.15s ease; display: inline-flex; align-items: center; justify-content: center; gap: 6px;
  }
  .btn:active { transform: scale(0.98); }
  .btn:disabled { opacity: 0.65; cursor: not-allowed; }
  .btn-blue { background: var(--blue); color: #fff; }
  .btn-blue:hover { background: var(--blue-dark); }
  .btn-green { background: var(--green); color: #fff; }
  .btn-green:hover { background: var(--green-dark); }
  .btn-red { background: var(--red); color: #fff; }
  .btn-red:hover { background: var(--red-dark); }
  .btn-soft { background: var(--panel-soft); color: #1e293b; border: 1px solid var(--border); }
  .btn-soft:hover { background: #e2e8f0; }
  .btn-row { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  .seg-active { background: var(--blue) !important; color: #fff !important; border-color: var(--blue) !important; }
  .sb-spacer { flex: 1; }

  .main {
    flex: 1; min-width: 0; background: var(--panel); border: 1px solid var(--border);
    border-radius: 16px; display: flex; flex-direction: column; overflow: hidden;
    box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
  }
  .topbar {
    background: var(--panel-soft); border-bottom: 1px solid var(--border);
    padding: 10px 16px; display: flex; align-items: center; justify-content: space-between; gap: 10px;
  }
  .top-right, .top-left { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .pill {
    padding: 5px 12px; border-radius: 8px; font-size: 12px; font-weight: 700;
    border: 1px solid transparent; display: inline-flex; align-items: center; gap: 6px;
  }
  .pill-local { background: #eff6ff; border-color: #bfdbfe; color: #1d4ed8; }
  .pill-cloud { background: #f5f3ff; border-color: #ddd6fe; color: #6d28d9; }
  .pill-direct { background: #ecfdf5; border-color: #a7f3d0; color: #047857; }
  .pill-silent { background: #fffbeb; border-color: #fde68a; color: #b45309; }
  .working-badge { font-size: 12px; font-weight: 700; color: var(--blue); }
  .ollama-status { font-size: 12px; font-weight: 700; }
  .notif-btn { padding: 6px 12px; font-size: 12px; border-radius: 8px; }

  .chat-list {
    flex: 1; overflow-y: auto; padding: 16px; background: var(--panel-soft);
    display: flex; flex-direction: column; gap: 12px;
  }
  .card {
    background: #fff; border: 1px solid var(--border); border-radius: 14px;
    padding: 12px 16px; max-width: 92%; box-shadow: 0 1px 3px rgba(15, 23, 42, 0.03);
  }
  .card-user { background: #eff6ff; border-color: #bfdbfe; align-self: flex-start; min-width: 240px; }
  .card-agent { background: #ffffff; border-color: #e2e8f0; align-self: stretch; max-width: 100%; }
  .card-sys { background: #f1f5f9; border-color: #cbd5e1; align-self: stretch; max-width: 100%; }
  .card-hdr {
    display: flex; align-items: center; justify-content: space-between; margin-bottom: 6px;
    user-select: none;
  }
  .sender-wrap { display: flex; align-items: center; gap: 8px; }
  .sender { font-size: 12px; font-weight: 700; }
  .sender-user { color: #1d4ed8; }
  .sender-agent { color: #059669; }
  .sender-sys { color: #475569; }
  .time { font-size: 11px; color: #94a3b8; }
  .copy-btn {
    background: transparent; border: 1px solid transparent; border-radius: 6px;
    color: var(--muted); font-size: 11px; font-weight: 700; padding: 3px 8px; cursor: pointer;
  }
  .copy-btn:hover { background: #e2e8f0; color: var(--text); }
  .msg-body {
    font-size: 14px; line-height: 1.7; color: #0f172a;
    white-space: pre-wrap; word-break: break-word;
    user-select: text; -webkit-user-select: text; direction: rtl; unicode-bidi: plaintext;
  }
  .shot-img {
    max-width: 520px; width: 100%; border-radius: 10px; border: 1px solid var(--border);
    margin: 8px 0; display: block;
  }
  .card-actions { display: flex; gap: 8px; margin-top: 10px; }

  .approval-bar {
    display: none; background: var(--amber-bg); border-top: 1px solid var(--amber-border);
    border-bottom: 1px solid var(--amber-border); padding: 10px 16px;
    align-items: center; justify-content: space-between; gap: 10px;
  }
  .approval-bar.show { display: flex; }
  .approval-txt { font-size: 13px; font-weight: 700; color: #92400e; }

  .input-bar {
    padding: 12px 14px; background: #fff; border-top: 1px solid var(--border);
    display: flex; align-items: flex-end; gap: 10px;
  }
  .chat-input {
    flex: 1; min-height: 46px; max-height: 140px; resize: none;
    border: 1px solid #cbd5e1; border-radius: 12px; padding: 11px 14px;
    font-size: 14px; line-height: 1.5; background: var(--panel-soft); color: var(--text);
    outline: none; direction: rtl;
  }
  .chat-input:focus { border-color: var(--blue); background: #fff; box-shadow: 0 0 0 3px rgba(37,99,235,0.12); }
  .send-btn { height: 46px; padding: 0 22px; font-size: 14px; border-radius: 12px; }

  .modal-bg {
    display: none; position: fixed; inset: 0; background: rgba(15, 23, 42, 0.45);
    align-items: center; justify-content: center; z-index: 100;
  }
  .modal-bg.show { display: flex; }
  .modal {
    background: #fff; width: 470px; max-width: 92vw; border-radius: 16px; padding: 20px;
    box-shadow: 0 18px 40px rgba(15, 23, 42, 0.22); display: flex; flex-direction: column; gap: 12px;
  }
  .modal h3 { font-size: 16px; color: var(--text); }
  .field label { display: block; font-size: 12px; font-weight: 700; color: #334155; margin-bottom: 5px; }
  .field input {
    width: 100%; padding: 9px 12px; border: 1px solid #cbd5e1; border-radius: 8px;
    font-size: 13px; direction: ltr; text-align: left; outline: none;
  }
  .field input:focus { border-color: var(--blue); }
  .modal-box {
    background: var(--panel-soft); border: 1px solid var(--border); border-radius: 10px;
    padding: 12px; max-height: 240px; overflow-y: auto; font-size: 13px; line-height: 1.6; white-space: pre-wrap;
  }
  .modal-footer { display: flex; justify-content: flex-end; gap: 8px; margin-top: 6px; }
</style>
</head>
<body>
<div class="app">
  <aside class="sidebar">
    <div class="sb-title">لوحة التحكم والإعدادات</div>

    <button class="btn btn-blue" onclick="openCredsModal()">🔗 ربط تيليغرام / API</button>
    <button id="tgBtn" class="btn btn-green" onclick="toggleTelegram()">▶️ تشغيل بوت تيليغرام</button>

    <div class="sb-section">العقل النشط:</div>
    <div class="btn-row">
      <button id="btnLocal" class="btn btn-soft" onclick="setProvider('ollama')">🧠 محلي</button>
      <button id="btnCloud" class="btn btn-soft" onclick="setProvider('gemini')">⚡ سحابي</button>
    </div>

    <div class="sb-section">وضع التنفيذ:</div>
    <div class="btn-row">
      <button id="btnDirect" class="btn btn-soft" onclick="setExecMode('direct')">🖥️ مباشر</button>
      <button id="btnSilent" class="btn btn-soft" onclick="setExecMode('silent')">🔄 في الخلفية</button>
    </div>

    <div class="sb-section">الأمان والحماية:</div>
    <button id="btnWhitelist" class="btn btn-soft" onclick="showSecurityList('whitelist')">✅ القائمة البيضاء (0)</button>
    <button id="btnQuarantine" class="btn btn-soft" onclick="showSecurityList('quarantine')">🔒 الحجر (0)</button>

    <div class="sb-spacer"></div>
    <button id="taskToggleBtn" class="btn btn-red" onclick="toggleTask()">⏹️ إيقاف المهمة</button>
  </aside>

  <main class="main">
    <header class="topbar">
      <div class="top-right">
        <div id="modelPill" class="pill pill-local">🧠 محلي • qwen3:8b</div>
        <div id="modePill" class="pill pill-direct">🖥️ مباشر</div>
        <span id="workBadge" class="working-badge"></span>
      </div>
      <div class="top-left">
        <span id="ollamaStatus" class="ollama-status">● جارٍ الفحص...</span>
        <button id="notifBtn" class="btn btn-soft notif-btn" onclick="openUpdateModal()">🔔 الإشعارات</button>
      </div>
    </header>

    <section id="chatList" class="chat-list"></section>

    <div id="approvalBar" class="approval-bar">
      <span class="approval-txt">🛡️ فلتر الأمان ينتظر قرارك لتنفيذ الأمر الحساس:</span>
      <div style="display:flex; gap:8px;">
        <button class="btn btn-green" onclick="sendApproval('approve')">✅ موافق (نفّذ)</button>
        <button class="btn btn-red" onclick="sendApproval('reject')">❌ رفض (إلغاء)</button>
      </div>
    </div>

    <footer class="input-bar">
      <textarea id="msgInput" class="chat-input" rows="1" placeholder="اكتب أمرك أو رسالتك هنا... (Enter للإرسال، Shift+Enter لسطر جديد)"></textarea>
      <button class="btn btn-blue send-btn" onclick="sendMessage()">إرسال ◀</button>
    </footer>
  </main>
</div>

<div id="credsModal" class="modal-bg">
  <div class="modal">
    <h3>🔗 ربط تيليغرام وإعدادات API</h3>
    <div class="field">
      <label>رقم المعرّف (Telegram Chat ID):</label>
      <input id="inChatId" type="text" placeholder="مثال: 123456789">
    </div>
    <div class="field">
      <label>توكن البوت (Telegram Bot Token):</label>
      <input id="inBotToken" type="password" placeholder="123456:ABC-DEF...">
    </div>
    <div class="field">
      <label>مفتاح Gemini API (للوضع السحابي):</label>
      <input id="inGeminiKey" type="password" placeholder="AIza...">
    </div>
    <div class="modal-footer">
      <button class="btn btn-soft" onclick="closeModal('credsModal')">إلغاء</button>
      <button class="btn btn-blue" onclick="saveCredentials()">💾 حفظ الإعدادات</button>
    </div>
  </div>
</div>

<div id="updateModal" class="modal-bg">
  <div class="modal">
    <h3 id="updTitle">🔔 الإشعارات والتحديثات</h3>
    <div id="updBody" class="modal-box">لا توجد تحديثات جديدة حالياً.</div>
    <div class="modal-footer">
      <button class="btn btn-soft" onclick="closeModal('updateModal')">إغلاق</button>
      <button id="updCheckBtn" class="btn btn-blue" onclick="recheckUpdates()">🔄 فحص الآن</button>
      <button id="updApplyBtn" class="btn btn-green" style="display:none;" onclick="applyUpdate()">⬇️ تحميل وتثبيت التحديث الآن</button>
    </div>
  </div>
</div>

<div id="secModal" class="modal-bg">
  <div class="modal">
    <h3 id="secTitle">الأمان والحماية</h3>
    <div id="secBody" class="modal-box"></div>
    <div class="modal-footer">
      <button class="btn btn-blue" onclick="closeModal('secModal')">إغلاق</button>
    </div>
  </div>
</div>

<script>
let lastMsgId = 0;
let renderedIds = new Set();
let currentState = null;
let isInstallingUpdate = false;

async function api(path, payload) {
  const opts = payload !== undefined
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) }
    : { method: "GET" };
  const res = await fetch(path, opts);
  return await res.json();
}

function escapeHtml(s) {
  return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
}

function copyText(text, btn) {
  navigator.clipboard.writeText(text).then(() => {
    const old = btn.textContent;
    btn.textContent = "✓ تم النسخ";
    btn.style.color = "#059669";
    setTimeout(() => { btn.textContent = old; btn.style.color = ""; }, 1400);
  });
}

function appendMessageCard(m) {
  if (renderedIds.has(m.id)) return;
  renderedIds.add(m.id);

  const list = document.getElementById("chatList");
  const card = document.createElement("div");
  const isUser = m.sender === "أنت";
  const isAgent = m.sender === "Nightmares";
  card.className = "card " + (isUser ? "card-user" : (isAgent ? "card-agent" : "card-sys"));

  const hdr = document.createElement("div");
  hdr.className = "card-hdr";

  const senderWrap = document.createElement("div");
  senderWrap.className = "sender-wrap";
  const senderCls = isUser ? "sender-user" : (isAgent ? "sender-agent" : "sender-sys");
  const icon = isUser ? "👤" : (isAgent ? "🤖" : "ℹ️");
  senderWrap.innerHTML = `<span class="sender ${senderCls}">${icon} ${escapeHtml(m.sender)}</span><span class="time">${escapeHtml(m.time)}</span>`;
  hdr.appendChild(senderWrap);

  if (m.type !== "screenshot") {
    const copyBtn = document.createElement("button");
    copyBtn.className = "copy-btn";
    copyBtn.textContent = "📋 نسخ";
    copyBtn.onclick = () => copyText(m.text, copyBtn);
    hdr.appendChild(copyBtn);
  }
  card.appendChild(hdr);

  if (m.type === "screenshot" && m.img_id) {
    const cap = document.createElement("div");
    cap.className = "msg-body";
    cap.textContent = m.text;
    card.appendChild(cap);

    const img = document.createElement("img");
    img.className = "shot-img";
    img.src = "/api/image?id=" + encodeURIComponent(m.img_id);
    card.appendChild(img);

    const act = document.createElement("div");
    act.className = "card-actions";
    const openBtn = document.createElement("button");
    openBtn.className = "btn btn-soft";
    openBtn.textContent = "🔍 فتح الصورة بالحجم الكامل";
    openBtn.onclick = () => api("/api/open_image", { id: m.img_id });
    act.appendChild(openBtn);
    card.appendChild(act);
  } else {
    const body = document.createElement("div");
    body.className = "msg-body";
    body.textContent = m.text;
    card.appendChild(body);
  }

  if (m.net_alert_id && !m.net_resolved) {
    const act = document.createElement("div");
    act.className = "card-actions";
    act.id = "alert-btns-" + m.net_alert_id;

    const allowBtn = document.createElement("button");
    allowBtn.className = "btn btn-green";
    allowBtn.textContent = "✅ سماح دائم";
    allowBtn.onclick = async () => {
      await api("/api/net_alert", { action: "allow", id: m.net_alert_id });
      act.remove();
    };

    const killBtn = document.createElement("button");
    killBtn.className = "btn btn-red";
    killBtn.textContent = "🔒 حجر نهائي";
    killBtn.onclick = async () => {
      await api("/api/net_alert", { action: "kill", id: m.net_alert_id });
      act.remove();
    };

    act.appendChild(allowBtn);
    act.appendChild(killBtn);
    card.appendChild(act);
  }

  list.appendChild(card);
  list.scrollTop = list.scrollHeight;
}

function updateUI(st) {
  currentState = st;

  const modelPill = document.getElementById("modelPill");
  if (st.provider === "ollama") {
    modelPill.className = "pill pill-local";
    modelPill.textContent = `🧠 محلي • ${st.model_name}`;
  } else {
    modelPill.className = "pill pill-cloud";
    modelPill.textContent = `⚡ سحابي • ${st.model_name}`;
  }

  const modePill = document.getElementById("modePill");
  if (st.exec_mode === "silent") {
    modePill.className = "pill pill-silent";
    modePill.textContent = "🔄 في الخلفية";
  } else {
    modePill.className = "pill pill-direct";
    modePill.textContent = "🖥️ مباشر";
  }

  document.getElementById("workBadge").textContent = st.working_status || "";
  const ol = document.getElementById("ollamaStatus");
  ol.textContent = st.ollama_status;
  ol.style.color = st.ollama_color;

  document.getElementById("btnLocal").classList.toggle("seg-active", st.provider === "ollama");
  document.getElementById("btnCloud").classList.toggle("seg-active", st.provider === "gemini");
  document.getElementById("btnDirect").classList.toggle("seg-active", st.exec_mode === "direct");
  document.getElementById("btnSilent").classList.toggle("seg-active", st.exec_mode === "silent");

  document.getElementById("btnWhitelist").textContent = `✅ القائمة البيضاء (${st.whitelist_count})`;
  document.getElementById("btnQuarantine").textContent = `🔒 الحجر (${st.quarantine_count})`;

  const tgBtn = document.getElementById("tgBtn");
  tgBtn.textContent = st.telegram_running ? "✅ بوت تيليغرام متصل" : "▶️ تشغيل بوت تيليغرام";

  const tBtn = document.getElementById("taskToggleBtn");
  if (st.is_task_paused) {
    tBtn.className = "btn btn-green";
    tBtn.textContent = "▶️ استكمال المهمة";
  } else {
    tBtn.className = "btn btn-red";
    tBtn.textContent = "⏹️ إيقاف المهمة";
  }

  const notifBtn = document.getElementById("notifBtn");
  if (st.has_update) {
    notifBtn.className = "btn btn-red notif-btn";
    notifBtn.textContent = "🔔 تحديث جديد (1)";
  } else {
    notifBtn.className = "btn btn-soft notif-btn";
    notifBtn.textContent = "🔔 الإشعارات";
  }

  document.getElementById("approvalBar").classList.toggle("show", Boolean(st.pending_approval));

  (st.resolved_alerts || []).forEach(aid => {
    const el = document.getElementById("alert-btns-" + aid);
    if (el) el.remove();
  });

  (st.messages || []).forEach(m => {
    appendMessageCard(m);
    if (m.id > lastMsgId) lastMsgId = m.id;
  });
}

async function pollState() {
  if (isInstallingUpdate) return;
  try {
    const st = await api("/api/state?since=" + lastMsgId);
    updateUI(st);
  } catch (e) {}
}

async function sendMessage() {
  const inp = document.getElementById("msgInput");
  const text = inp.value.trim();
  if (!text) return;
  inp.value = "";
  inp.style.height = "46px";
  await api("/api/send", { text });
  pollState();
}

async function setProvider(p) {
  const res = await api("/api/provider", { provider: p });
  if (!res.ok && res.error) alert(res.error);
  pollState();
}

async function setExecMode(m) {
  await api("/api/exec_mode", { mode: m });
  pollState();
}

async function toggleTask() {
  await api("/api/toggle_task", {});
  pollState();
}

async function sendApproval(decision) {
  await api("/api/approval", { decision });
  pollState();
}

async function toggleTelegram() {
  const res = await api("/api/telegram_toggle", {});
  if (!res.ok && res.message) alert(res.message);
  pollState();
}

async function openCredsModal() {
  const data = await api("/api/credentials");
  document.getElementById("inChatId").value = data.chat_id || "";
  document.getElementById("inBotToken").value = data.bot_token || "";
  document.getElementById("inGeminiKey").value = data.gemini_key || "";
  document.getElementById("credsModal").classList.add("show");
}

async function saveCredentials() {
  await api("/api/credentials", {
    chat_id: document.getElementById("inChatId").value.trim(),
    bot_token: document.getElementById("inBotToken").value.trim(),
    gemini_key: document.getElementById("inGeminiKey").value.trim(),
  });
  closeModal("credsModal");
  pollState();
}

async function showSecurityList(kind) {
  const data = await api("/api/security?kind=" + kind);
  document.getElementById("secTitle").textContent = kind === "whitelist" ? "✅ القائمة البيضاء" : "🔒 الملفات المحجورة";
  document.getElementById("secBody").textContent = (data.items && data.items.length)
    ? data.items.map(x => "• " + x).join("\n")
    : "القائمة فارغة حالياً.";
  document.getElementById("secModal").classList.add("show");
}

function openUpdateModal() {
  const st = currentState;
  const applyBtn = document.getElementById("updApplyBtn");
  const checkBtn = document.getElementById("updCheckBtn");
  applyBtn.disabled = false;
  applyBtn.textContent = "⬇️ تحميل وتثبيت التحديث الآن";
  if (st && st.has_update && st.update_info) {
    document.getElementById("updTitle").textContent = `🔔 ${st.update_info.title || "تحديث جديد"} (v${st.update_info.version})`;
    document.getElementById("updBody").textContent = st.update_info.message || "يتوفر إصدار جديد جاهز للتثبيت.";
    applyBtn.style.display = "inline-flex";
    checkBtn.style.display = "none";
  } else {
    document.getElementById("updTitle").textContent = "🔔 الإشعارات والتحديثات";
    document.getElementById("updBody").textContent = `أنت تستخدم أحدث إصدار حالياً (v${st ? st.version : ""}).`;
    applyBtn.style.display = "none";
    checkBtn.style.display = "inline-flex";
  }
  document.getElementById("updateModal").classList.add("show");
}

async function recheckUpdates() {
  await api("/api/check_updates", {});
  closeModal("updateModal");
  setTimeout(pollState, 1200);
}

async function applyUpdate() {
  const btn = document.getElementById("updApplyBtn");
  btn.disabled = true;
  btn.textContent = "⏳ جارٍ التحميل والتثبيت...";
  isInstallingUpdate = true;
  try {
    const res = await api("/api/apply_update", {});
    if (res.ok) {
      document.getElementById("updBody").textContent = "تم تثبيت التحديث بنجاح! جارٍ إعادة التشغيل...";
      setTimeout(() => {
        window.open("", "_self");
        window.close();
      }, 1100);
    } else {
      isInstallingUpdate = false;
      alert("فشل التحديث: " + (res.error || "خطأ غير معروف"));
      btn.disabled = false;
      btn.textContent = "⬇️ تحميل وتثبيت التحديث الآن";
    }
  } catch (e) {
    setTimeout(() => {
      window.open("", "_self");
      window.close();
    }, 1000);
  }
}

function closeModal(id) {
  document.getElementById(id).classList.remove("show");
}

const msgInput = document.getElementById("msgInput");
msgInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
});
msgInput.addEventListener("input", () => {
  msgInput.style.height = "46px";
  msgInput.style.height = Math.min(140, msgInput.scrollHeight) + "px";
});

window.addEventListener("beforeunload", () => {
  if (isInstallingUpdate) return;
  try { navigator.sendBeacon("/api/closing", "{}"); } catch (e) {}
});

setInterval(pollState, 750);
setInterval(() => {
  if (isInstallingUpdate) return;
  fetch("/api/ping").catch(() => {});
}, 2500);
pollState();
</script>
</body>
</html>
""".replace("__VERSION__", CURRENT_VERSION)


class RequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send_json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            return {}

    def do_GET(self):
        parsed = urlparse(self.path)
        p = parsed.path
        qs = parse_qs(parsed.query)

        if p == "/":
            STATE.client_connected = True
            STATE.last_ping = time.time()
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if p == "/api/ping":
            if not STATE.updating:
                STATE.client_connected = True
                STATE.last_ping = time.time()
            self._send_json({"ok": True})
            return

        if p == "/api/state":
            if not STATE.updating:
                STATE.client_connected = True
                STATE.last_ping = time.time()
            since = int((qs.get("since") or ["0"])[0])
            self._send_json(STATE.snapshot(since_id=since))
            return

        if p == "/api/image":
            img_id = (qs.get("id") or [""])[0]
            fpath = STATE.images.get(img_id)
            if not fpath or not os.path.isfile(fpath):
                self.send_error(404)
                return
            with open(fpath, "rb") as f:
                raw = f.read()
            ctype = "image/png" if fpath.lower().endswith(".png") else "image/jpeg"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        if p == "/api/credentials":
            valid_keys = agent._get_valid_gemini_keys()
            self._send_json({
                "chat_id": str(agent.CHAT_ID) if "ضع_رقم" not in str(agent.CHAT_ID) else "",
                "bot_token": agent.BOT_TOKEN if "ضع_توكن" not in agent.BOT_TOKEN else "",
                "gemini_key": valid_keys[0] if valid_keys else "",
            })
            return

        if p == "/api/security":
            kind = (qs.get("kind") or ["whitelist"])[0]
            items = sorted(agent.whitelist) if kind == "whitelist" else agent.get_quarantine_files()
            self._send_json({"items": items})
            return

        self.send_error(404)

    def do_POST(self):
        p = urlparse(self.path).path
        data = self._read_json()

        if p == "/api/send":
            text = (data.get("text") or "").strip()
            if text:
                STATE.is_task_paused = False
                STATE.working_status = "⏳ جارٍ التفكير والتنفيذ..."
                STATE.add_message("أنت", text)
                threading.Thread(target=agent.start_or_resume_task, args=(text,), daemon=True).start()
            self._send_json({"ok": True})
            return

        if p == "/api/provider":
            prov = data.get("provider", "ollama")
            if prov == "gemini" and not agent._get_valid_gemini_keys():
                self._send_json({"ok": False, "error": "أضف مفتاح Gemini API أولاً من زر «ربط تيليغرام / API»."})
                return
            agent.set_active_provider(prov)
            self._send_json({"ok": True})
            return

        if p == "/api/exec_mode":
            mode = data.get("mode", "direct")
            agent.set_exec_mode(mode)
            self._send_json({"ok": True})
            return

        if p == "/api/toggle_task":
            if not STATE.is_task_paused:
                if agent.current_task_thread and agent.current_task_thread.is_alive():
                    agent.task_cancel_event.set()
                STATE.is_task_paused = True
                STATE.working_status = ""
            else:
                agent.task_cancel_event.clear()
                STATE.is_task_paused = False
                STATE.working_status = "⏳ جارٍ استكمال المهمة..."
                threading.Thread(target=agent.start_or_resume_task, args=("كمل",), daemon=True).start()
            self._send_json({"ok": True})
            return

        if p == "/api/approval":
            decision = data.get("decision", "reject")
            tid = STATE.pending_approval_task_id
            STATE.pending_approval_task_id = None
            STATE.working_status = "⚙️ جارٍ التنفيذ..." if decision == "approve" else ""
            threading.Thread(target=agent.resume_approval_decision, args=(decision, tid), daemon=True).start()
            self._send_json({"ok": True})
            return

        if p == "/api/net_alert":
            res_msg = agent.resolve_network_alert(data.get("action", ""), data.get("id", 0))
            STATE.mark_alert_resolved(data.get("id", 0))
            STATE.add_message("الأمان", res_msg)
            self._send_json({"ok": True})
            return

        if p == "/api/open_image":
            fpath = STATE.images.get(data.get("id", ""))
            if fpath and os.path.isfile(fpath):
                try:
                    os.startfile(fpath)
                except Exception:
                    pass
            self._send_json({"ok": True})
            return

        if p == "/api/credentials":
            cid = (data.get("chat_id") or "").strip()
            tok = (data.get("bot_token") or "").strip()
            gkey = (data.get("gemini_key") or "").strip()
            if cid:
                agent.CHAT_ID = cid
                agent.set_setting("custom_chat_id", cid)
            if tok:
                agent.BOT_TOKEN = tok
                agent.set_setting("custom_bot_token", tok)
            if gkey:
                agent.GEMINI_API_KEYS = [gkey]
                agent.set_setting("custom_gemini_key", gkey)
            self._send_json({"ok": True})
            return

        if p == "/api/telegram_toggle":
            if STATE.telegram_running:
                self._send_json({"ok": False, "message": "بوت تيليغرام يعمل بالفعل في الخلفية."})
                return
            if not agent.BOT_TOKEN or "ضع_توكن" in agent.BOT_TOKEN or not agent.CHAT_ID or "ضع_رقم" in str(agent.CHAT_ID):
                self._send_json({"ok": False, "message": "أدخل رقم Chat ID وتوكن البوت أولاً من زر «ربط تيليغرام / API»."})
                return
            STATE.telegram_running = True
            STATE.telegram_thread = threading.Thread(target=agent.listen_telegram, daemon=True)
            STATE.telegram_thread.start()
            self._send_json({"ok": True})
            return

        if p == "/api/check_updates":
            _check_updates_async()
            self._send_json({"ok": True})
            return

        if p == "/api/apply_update":
            try:
                _install_update_and_restart()
                self._send_json({"ok": True})
            except Exception as e:
                STATE.updating = False
                self._send_json({"ok": False, "error": str(e)})
            return

        if p == "/api/closing":
            if not STATE.updating:
                STATE.last_ping = time.time() - 5.0
            self._send_json({"ok": True})
            return

        self.send_error(404)


def _find_app_browser():
    candidates = [
        shutil.which("msedge"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        shutil.which("chrome"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def _watchdog_exit():
    while True:
        time.sleep(2)
        if STATE.updating:
            continue
        if STATE.client_connected and (time.time() - STATE.last_ping > 8.0):
            os._exit(0)


def run_app():
    _setup_agent_bridge()

    server = ThreadingHTTPServer(("127.0.0.1", 0), RequestHandler)
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}"

    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=_watchdog_exit, daemon=True).start()

    browser = _find_app_browser()
    if browser:
        profile_dir = os.path.join(BASE_DIR, "ui_profile")
        os.makedirs(profile_dir, exist_ok=True)
        STATE.browser_proc = subprocess.Popen(
            [
                browser,
                f"--app={url}",
                f"--user-data-dir={profile_dir}",
                "--window-size=1180,740",
                "--disable-extensions",
                "--no-first-run",
                "--no-default-browser-check",
            ]
        )
    else:
        webbrowser.open(url)

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        os._exit(0)


if __name__ == "__main__":
    run_app()

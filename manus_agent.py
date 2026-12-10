import os
import sys
import io
import re
import json
import time
import uuid
import math
import random
import base64
import ctypes
import shutil
import zipfile
import difflib
import sqlite3
import pathlib
import traceback
import subprocess
import threading
from datetime import datetime
import requests
import psutil

try:
    import winreg
except ImportError:
    winreg = None

try:
    from PIL import Image, ImageDraw, ImageFont, ImageGrab
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

try:
    import pyautogui
    import pyperclip
    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.12
    GUI_AVAILABLE = True
except ImportError:
    GUI_AVAILABLE = False

try:
    import docx
    from docx.oxml import OxmlElement
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    DOCX_AVAILABLE = True
except ImportError:
    DOCX_AVAILABLE = False

try:
    import openpyxl
    from openpyxl.styles import Font, Alignment
    OPENPYXL_AVAILABLE = True
except ImportError:
    OPENPYXL_AVAILABLE = False

# ===================== الإعدادات الأساسية =====================
BOT_TOKEN = ""
CHAT_ID = ""

DEFAULT_PROVIDER = "ollama"   # "ollama" (محلي) أو "gemini" (سحابي)
DEFAULT_EXEC_MODE = "direct"  # "direct" (مباشر) أو "silent" (في الخلفية)

OLLAMA_URL = "http://127.0.0.1:11434"
OLLAMA_MODEL = "qwen3:8b"

GEMINI_API_KEYS = [""]
GEMINI_MODEL = "gemini-3.5-flash-lite"

MAX_TASK_STEPS = 25
MAX_PROMISE_NUDGES = 3
MAX_SELF_HEAL = 4
SHELL_TIMEOUT = 180
OLLAMA_TIMEOUT = 360
RECENT_MEMORY_LIMIT = 4


# ===================== تحديد المسارات الحقيقية بدقة =====================
def _get_real_desktop_dir():
    if winreg is not None:
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
            ) as key:
                val, _ = winreg.QueryValueEx(key, "Desktop")
                expanded = os.path.expandvars(str(val))
                if expanded and os.path.isdir(expanded):
                    return os.path.abspath(expanded)
        except Exception:
            pass
    try:
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(0, 0x0010, 0, 0, buf) == 0 and buf.value:
            if os.path.isdir(buf.value):
                return os.path.abspath(buf.value)
    except Exception:
        pass
    return os.path.abspath(os.path.join(os.path.expanduser("~"), "Desktop"))


def _refresh_windows_desktop():
    try:
        shell32 = ctypes.windll.shell32
        shell32.SHChangeNotify(0x00001000, 0x0005, DESKTOP_DIR, None)
        shell32.SHChangeNotify(0x08000000, 0x0000, None, None)
    except Exception:
        pass


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DESKTOP_DIR = _get_real_desktop_dir()
WORKSPACE_DIR = os.path.join(BASE_DIR, "workspace")
INBOX_DIR = os.path.join(BASE_DIR, "ملفات_تيليغرام")
QUARANTINE_DIR = os.path.join(BASE_DIR, "الحجر")
QUARANTINE_LOG = os.path.join(QUARANTINE_DIR, "سجل_الحجر.txt")
WHITELIST_FILE = os.path.join(BASE_DIR, "whitelist.json")
STATE_DB = os.path.join(BASE_DIR, "manus_state.db")

on_screenshot_ready = None
on_status_change = None


def _notify_status(msg=""):
    if callable(on_status_change):
        try:
            on_status_change(msg)
        except Exception:
            pass


DEFAULT_WHITELIST = [
    "msedge.exe", "chrome.exe", "firefox.exe", "svchost.exe", "searchhost.exe",
    "searchapp.exe", "wermgr.exe", "python.exe", "pythonw.exe", "smartscreen.exe",
    "msedgewebview2.exe", "explorer.exe", "msmpeng.exe", "backgroundtaskhost.exe",
    "onedrive.exe", "ollama.exe", "ollama app.exe", "llama-server.exe",
    "maintenanceservice.exe", "nightmaresagent.exe", "powershell.exe", "cmd.exe", "conhost.exe",
]

APP_ALIASES = {
    "ايدج": ["msedge", "edge"], "إيدج": ["msedge", "edge"], "edge": ["msedge", "edge"],
    "كروم": ["chrome"], "chrome": ["chrome"], "فايرفوكس": ["firefox"],
    "متصفح": ["msedge", "chrome", "firefox"], "تيليغرام": ["telegram"],
    "مفكرة": ["notepad"], "المفكرة": ["notepad"], "notepad": ["notepad"],
    "وورد": ["winword", "word"], "اكسل": ["excel"], "إكسل": ["excel"],
    "مستكشف": ["explorer"], "موجه": ["cmd", "powershell", "windowsterminal"],
    "حاسبة": ["calc", "calculator"], "الآلة الحاسبة": ["calc", "calculator"],
}

FOLDER_ALIASES = {
    "desktop": DESKTOP_DIR, "سطح المكتب": DESKTOP_DIR, "المكتب": DESKTOP_DIR, "البيرو": DESKTOP_DIR,
    "workspace": WORKSPACE_DIR, "مجلد العمل": WORKSPACE_DIR, "العمل": WORKSPACE_DIR,
    "inbox": INBOX_DIR, "ملفات تيليغرام": INBOX_DIR, "ملفات_تيليغرام": INBOX_DIR,
    "downloads": os.path.join(os.path.expanduser("~"), "Downloads"),
    "التنزيلات": os.path.join(os.path.expanduser("~"), "Downloads"),
    "documents": os.path.join(os.path.expanduser("~"), "Documents"),
    "المستندات": os.path.join(os.path.expanduser("~"), "Documents"),
}

DANGEROUS_SHELL_RULES = [
    (r"\b(remove-item|rm|del|erase|rd|rmdir)\b", "حذف ملفات أو مجلدات"),
    (r"(?:^|[;&|\s])(format(\.com)?\s+[a-z]:|diskpart|clear-disk|format-volume)\b", "تهيئة أو تعديل أقراص التخزين"),
    (r"\b(reg\s+(delete|add|import)|remove-itemproperty|set-itemproperty|new-itemproperty)\b", "تعديل سجل النظام (Registry)"),
    (r"\b(stop-computer|restart-computer|shutdown)\b", "إيقاف أو إعادة تشغيل الحاسوب"),
    (r"\b(stop-service|disable-service|set-service)\b", "إيقاف أو تعطيل خدمة نظام"),
    (r"\bsc(\.exe)?\s+(delete|config|stop)\b", "تعديل أو حذف خدمة ويندوز"),
    (r"\b(bcdedit|icacls|takeown|net\s+user|net\s+localgroup|netsh\s+advfirewall)\b", "تعديل صلاحيات أو إعدادات أمان حساسة"),
    (r"\b(stop-process|taskkill)\b.*(explorer|winlogon|lsass|csrss|svchost|services)", "إنهاء عملية حساسة في النظام"),
]

DANGEROUS_PYTHON_RULES = [
    (r"\bwinreg\b", "تعديل سجل النظام (Registry) عبر بايثون"),
    (r"\bshutil\.rmtree\b", "حذف مجلد بالكامل مع محتوياته"),
    (r"\b(os\.remove|os\.unlink|os\.rmdir|\.unlink\s*\()", "حذف ملفات أو مجلدات عبر بايثون"),
    (r"\b(ExitWindows|shutdown|stop-computer|restart-computer|diskpart|reg\s+delete|bcdedit)\b", "استدعاء أمر نظام حساس"),
]

SENSITIVE_PATH_PREFIXES = (
    "c:\\windows",
    "c:\\program files",
    "c:\\programdata",
    "c:\\users\\default",
)

ACTION_GOAL_REGEX = re.compile(
    r"(افتح|فتح|دير|اصنع|اخدم|اعمل|انشئ|أنشئ|انشأ|أنشأ|انشاء|إنشاء|احذف|حذف|امسح|اغلق|أغلق|غلق|سكر|"
    r"صغر|كبر|صور|لقطة|سكرين|افحص|فحص|ابعث|ارسل|أرسل|شغل|شغّل|تشغيل|اطفئ|اكتب|أكتب|عدل|عدّل|صلح|"
    r"مستند|مفكرة|اكسل|إكسل|وورد|تقرير|اضغط|رتب|نظم|خلفية|مواصفات|تحقق|غير|غيّر|حط|لعبة|برنامج|"
    r"اعرض|محتوى|محتويات|وش كاين|ماذا يوجد|داخله|نفذ|نفّذ|امر|أمر|cmd|powershell|excel|word|notepad|zip|pdf|ملف|مجلد)",
    re.IGNORECASE,
)

PROMISE_OR_FAKE_DONE_REGEX = re.compile(
    r"(تم\s+إنشاء|تم\s+انشاء|تم\s+فتح|تم\s+إغلاق|تم\s+حذف|تم\s+تنفيذ|تم\s+تشغيل|تم\s+إرسال|تم\s+التقاط|"
    r"سأقوم|سأفتح|سأنشئ|سأحاول|بتصحيحه|حاول\s+إنشاء|دقيقة\s+برك|راني\s+رايح|راح\s+ندير|درتهولك|صاوبتلك)",
    re.IGNORECASE,
)

db_lock = threading.Lock()
state_lock = threading.Lock()
api_key_lock = threading.Lock()
exec_cwd_lock = threading.Lock()
task_cancel_event = threading.Event()
_instance_mutex = None

active_key_index = 0
monitoring_active = True
seen_connections = set()
alerts_cache = {}
alert_counter = 0
fts5_enabled = False
current_task_thread = None


class _ThreadLocalStream:
    def __init__(self, orig_stream):
        self._orig = orig_stream
        self._local = threading.local()

    def set_buffer(self, buf):
        self._local.buf = buf

    def write(self, data):
        buf = getattr(self._local, "buf", None)
        if buf is not None:
            return buf.write(data)
        if self._orig:
            try:
                return self._orig.write(data)
            except Exception:
                pass
        return len(data)

    def flush(self):
        buf = getattr(self._local, "buf", None)
        if buf is not None:
            return buf.flush()
        if self._orig:
            try:
                return self._orig.flush()
            except Exception:
                pass


_stdout_router = _ThreadLocalStream(sys.stdout)
_stderr_router = _ThreadLocalStream(sys.stderr)
sys.stdout = _stdout_router
sys.stderr = _stderr_router


def _has_valid_telegram():
    return bool(
        BOT_TOKEN
        and "ضع_توكن" not in BOT_TOKEN
        and CHAT_ID
        and "ضع_رقم" not in str(CHAT_ID)
    )


def _emit_screenshot_to_gui(photo_path, caption=""):
    if callable(on_screenshot_ready) and photo_path and os.path.exists(photo_path):
        try:
            on_screenshot_ready(photo_path, caption)
        except Exception:
            pass


def ensure_single_instance():
    global _instance_mutex
    try:
        kernel32 = ctypes.windll.kernel32
        _instance_mutex = kernel32.CreateMutexW(None, False, "Local\\ManusAgentSingleInstanceMutex")
        if kernel32.GetLastError() == 183:
            sys.exit(0)
    except Exception:
        pass


# ===================== قاعدة البيانات والإعدادات =====================
def init_db():
    global fts5_enabled
    with db_lock:
        conn = sqlite3.connect(STATE_DB)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS memory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS skills (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                goal TEXT NOT NULL,
                code TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                goal TEXT NOT NULL,
                status TEXT NOT NULL,
                step_count INTEGER DEFAULT 0,
                messages_json TEXT NOT NULL,
                pending_calls_json TEXT,
                last_error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        try:
            conn.execute("ALTER TABLE tasks ADD COLUMN pending_calls_json TEXT")
        except Exception:
            pass
        try:
            conn.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts
                USING fts5(msg_id UNINDEXED, timestamp UNINDEXED, role UNINDEXED, content)
            """)
            fts5_enabled = True
        except Exception:
            fts5_enabled = False
        conn.commit()
        conn.close()


def clear_memory_db():
    with db_lock:
        conn = sqlite3.connect(STATE_DB)
        conn.execute("DELETE FROM memory")
        if fts5_enabled:
            try:
                conn.execute("DELETE FROM memory_fts")
            except Exception:
                pass
        conn.commit()
        conn.close()


def get_setting(key, default_val):
    with db_lock:
        conn = sqlite3.connect(STATE_DB)
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        conn.close()
    return row[0] if row else default_val


def set_setting(key, val):
    with db_lock:
        conn = sqlite3.connect(STATE_DB)
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(val)))
        conn.commit()
        conn.close()


def get_active_provider():
    val = get_setting("provider", DEFAULT_PROVIDER)
    return val if val in ("ollama", "gemini") else DEFAULT_PROVIDER


def set_active_provider(mode):
    set_setting("provider", mode)


def get_exec_mode():
    val = get_setting("exec_mode", DEFAULT_EXEC_MODE)
    return val if val in ("direct", "silent") else DEFAULT_EXEC_MODE


def set_exec_mode(mode):
    set_setting("exec_mode", mode)


def save_memory(role, content):
    text = (content or "").strip()
    if not text:
        return
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with db_lock:
        conn = sqlite3.connect(STATE_DB)
        cur = conn.execute("INSERT INTO memory (timestamp, role, content) VALUES (?, ?, ?)", (now, role, text))
        if fts5_enabled:
            try:
                conn.execute(
                    "INSERT INTO memory_fts (msg_id, timestamp, role, content) VALUES (?, ?, ?, ?)",
                    (cur.lastrowid, now, role, text),
                )
            except Exception:
                pass
        conn.commit()
        conn.close()


def get_recent_chat_turns(limit=RECENT_MEMORY_LIMIT, max_age_minutes=30):
    with db_lock:
        conn = sqlite3.connect(STATE_DB)
        rows = conn.execute(
            "SELECT timestamp, role, content FROM memory ORDER BY id DESC LIMIT ?",
            (limit * 2,),
        ).fetchall()
        conn.close()
    now = datetime.now()
    turns = []
    for ts, role, content in reversed(rows):
        if role not in ("user", "assistant") or not content:
            continue
        try:
            age_sec = (now - datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")).total_seconds()
            if age_sec > max_age_minutes * 60:
                continue
        except Exception:
            continue
        turns.append({"role": role, "content": content[:450]})
    while turns and turns[-1]["role"] == "user":
        turns.pop()
    return turns


def save_task_checkpoint(task_id, goal, status, step_count, messages, pending_calls=None, last_error=""):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    msg_json = json.dumps(messages, ensure_ascii=False)
    calls_json = json.dumps(pending_calls, ensure_ascii=False) if pending_calls else None
    with db_lock:
        conn = sqlite3.connect(STATE_DB)
        exists = conn.execute("SELECT 1 FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if exists:
            conn.execute("""
                UPDATE tasks SET status=?, step_count=?, messages_json=?, pending_calls_json=?,
                last_error=?, updated_at=? WHERE id=?
            """, (status, step_count, msg_json, calls_json, last_error, now, task_id))
        else:
            conn.execute("""
                INSERT INTO tasks (id, goal, status, step_count, messages_json, pending_calls_json, last_error, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (task_id, goal, status, step_count, msg_json, calls_json, last_error, now, now))
        conn.commit()
        conn.close()


def get_latest_active_task():
    with db_lock:
        conn = sqlite3.connect(STATE_DB)
        row = conn.execute("""
            SELECT id, goal, status, step_count, messages_json, pending_calls_json, last_error
            FROM tasks WHERE status IN ('running', 'waiting_user', 'waiting_approval', 'paused_error', 'cancelled')
            ORDER BY updated_at DESC LIMIT 1
        """).fetchone()
        conn.close()
    if not row:
        return None
    return {
        "id": row[0], "goal": row[1], "status": row[2], "step_count": row[3],
        "messages": json.loads(row[4]),
        "pending_calls": json.loads(row[5]) if row[5] else [],
        "last_error": row[6],
    }


def mark_all_running_paused():
    with db_lock:
        conn = sqlite3.connect(STATE_DB)
        conn.execute("UPDATE tasks SET status='paused_error', last_error='أُعيد تشغيل البرنامج' WHERE status='running'")
        conn.commit()
        conn.close()


# ===================== تيليغرام =====================
def send_telegram(text, reply_markup=None):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    chunks = [text[i:i + 3900] for i in range(0, len(text), 3900)] or [""]
    ok_all = True
    for idx, chunk in enumerate(chunks):
        payload = {"chat_id": CHAT_ID, "text": chunk}
        if reply_markup and idx == len(chunks) - 1:
            payload["reply_markup"] = reply_markup
        try:
            r = requests.post(url, json=payload, timeout=15)
            if r.status_code != 200:
                ok_all = False
        except Exception:
            ok_all = False
    return ok_all


def send_typing():
    if not _has_valid_telegram():
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendChatAction",
            json={"chat_id": CHAT_ID, "action": "typing"}, timeout=5,
        )
    except Exception:
        pass


def download_telegram_file(file_id, suggested_name):
    os.makedirs(INBOX_DIR, exist_ok=True)
    try:
        info = requests.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getFile", params={"file_id": file_id}, timeout=15).json()
        tg_path = info["result"]["file_path"]
        data = requests.get(f"https://api.telegram.org/file/bot{BOT_TOKEN}/{tg_path}", timeout=120).content
        safe = os.path.basename(suggested_name or os.path.basename(tg_path))
        dest = os.path.join(INBOX_DIR, safe)
        if os.path.exists(dest):
            dest = os.path.join(INBOX_DIR, f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{safe}")
        with open(dest, "wb") as f:
            f.write(data)
        return dest
    except Exception:
        return None


# ===================== الأمن (القائمة البيضاء والحجر) =====================
def load_whitelist():
    items = set(DEFAULT_WHITELIST)
    if os.path.exists(WHITELIST_FILE):
        try:
            with open(WHITELIST_FILE, "r", encoding="utf-8") as f:
                items.update(x.lower() for x in json.load(f))
        except Exception:
            pass
    return items


def save_whitelist(items):
    with open(WHITELIST_FILE, "w", encoding="utf-8") as f:
        json.dump(sorted(list(items)), f, indent=2)


whitelist = load_whitelist()


def get_quarantine_files():
    os.makedirs(QUARANTINE_DIR, exist_ok=True)
    return [f for f in os.listdir(QUARANTINE_DIR) if f.endswith(".locked")]


def kill_and_quarantine(pid=None, proc_path=None):
    pid_int = int(pid) if (pid is not None and str(pid).isdigit()) else None
    if pid_int and not proc_path:
        try:
            proc_path = psutil.Process(pid_int).exe()
        except Exception:
            pass
    killed = 0
    for p in psutil.process_iter(["pid", "exe"]):
        try:
            if (pid_int and p.info["pid"] == pid_int) or (proc_path and p.info.get("exe") and p.info["exe"].lower() == proc_path.lower()):
                p.kill()
                killed += 1
        except Exception:
            pass
    time.sleep(0.4)
    if not proc_path or not os.path.exists(proc_path):
        return {"ok": False, "killed": killed, "error": f"الملف غير موجود: {proc_path}"}
    try:
        os.makedirs(QUARANTINE_DIR, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        locked = f"{stamp}_{os.path.basename(proc_path)}.locked"
        dest = os.path.join(QUARANTINE_DIR, locked)
        shutil.move(proc_path, dest)
        with open(QUARANTINE_LOG, "a", encoding="utf-8") as log:
            log.write(f"[{stamp}] {locked} <-- {proc_path}\n")
        return {"ok": True, "quarantined": dest}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def resolve_network_alert(action, alert_id):
    info = alerts_cache.get(int(alert_id))
    if not info:
        return "هذا التنبيه قديم أو تمت معالجته مسبقاً."
    if action == "kill":
        r = kill_and_quarantine(info["pid"], info["path"])
        return "🔒 تم إيقاف البرنامج وحجره بنجاح." if r.get("ok") else f"⚠️ تعذر الحجر: {r.get('error')}"
    if action == "allow":
        with state_lock:
            whitelist.add(info["name"].lower())
            save_whitelist(whitelist)
        return f"✅ تمت إضافة {info['name']} إلى القائمة البيضاء بشكل دائم."
    return "إجراء غير معروف."


# ===================== حل المسارات الذكي =====================
def resolve_smart_path(path_str, default_location="desktop"):
    raw = str(path_str or "").strip().strip('"').strip("'")
    if not raw:
        return DESKTOP_DIR if default_location == "desktop" else WORKSPACE_DIR

    low = raw.lower()
    if low in FOLDER_ALIASES:
        return os.path.abspath(FOLDER_ALIASES[low])

    for prefix in ("desktop\\", "desktop/", "سطح المكتب\\", "سطح المكتب/"):
        if low.startswith(prefix):
            return os.path.abspath(os.path.join(DESKTOP_DIR, raw[len(prefix):]))

    if os.path.isabs(raw):
        return os.path.abspath(raw)

    search_roots = [
        DESKTOP_DIR,
        WORKSPACE_DIR,
        INBOX_DIR,
        os.path.join(os.path.expanduser("~"), "Downloads"),
        os.path.join(os.path.expanduser("~"), "Documents"),
    ]
    for base in search_roots:
        cand = os.path.join(base, raw)
        if os.path.exists(cand):
            return os.path.abspath(cand)

    base_dir = DESKTOP_DIR if default_location == "desktop" else (
        FOLDER_ALIASES.get(str(default_location).lower(), WORKSPACE_DIR)
    )
    return os.path.abspath(os.path.join(base_dir, raw))


def _is_inside_workspace(path_str):
    try:
        abs_p = os.path.abspath(path_str).lower()
        abs_ws = os.path.abspath(WORKSPACE_DIR).lower()
        return abs_p == abs_ws or abs_p.startswith(abs_ws + os.sep)
    except Exception:
        return False


def _is_on_desktop(path_str):
    try:
        abs_p = os.path.abspath(path_str).lower()
        abs_d = os.path.abspath(DESKTOP_DIR).lower()
        return abs_p == abs_d or abs_p.startswith(abs_d + os.sep)
    except Exception:
        return False


# ===================== فلتر الأمان الاستباقي =====================
def check_safety(fn_name, fn_args):
    if fn_name in ("run_cmd", "run_shell"):
        cmd = (fn_args.get("command") or "").strip()
        for pattern, reason in DANGEROUS_SHELL_RULES:
            if re.search(pattern, cmd, re.IGNORECASE):
                return False, reason, f"أمر النظام:\n{cmd[:700]}"
        return True, "", ""

    if fn_name == "run_python":
        code = (fn_args.get("code") or "").strip()
        for pattern, reason in DANGEROUS_PYTHON_RULES:
            if re.search(pattern, code, re.IGNORECASE):
                return False, reason, f"كود بايثون:\n{code[:700]}"
        return True, "", ""

    if fn_name == "file_manager":
        act = (fn_args.get("action") or "").lower().strip()
        raw_path = (fn_args.get("path") or "").strip()
        loc = (fn_args.get("location") or "desktop").lower().strip()
        target = resolve_smart_path(raw_path, default_location=loc)
        target_low = target.lower()
        if act == "delete" and not _is_inside_workspace(target):
            return False, "حذف ملف أو مجلد من الجهاز", f"المسار المطلوب حذفه:\n{target}"
        if act in ("create", "write", "append") and any(target_low.startswith(pref) for pref in SENSITIVE_PATH_PREFIXES):
            return False, "الكتابة داخل مجلد حساس للنظام", f"المسار:\n{target}"
        return True, "", ""

    if fn_name == "security_control" and (fn_args.get("action") or "").lower() == "quarantine":
        return False, "إيقاف وحجر برنامج على الجهاز", f"الهدف:\n{fn_args.get('target', '')}"

    return True, "", ""


# ===================== إنشاء ملفات Word و Excel سليمة 100% =====================
def _write_valid_docx(target_path, content_text):
    if not DOCX_AVAILABLE:
        raise RuntimeError("مكتبة python-docx غير متوفرة في الحزمة.")
    doc = docx.Document()
    lines = str(content_text or "").splitlines() or [""]
    for idx, raw_line in enumerate(lines):
        line = raw_line.strip()
        if not line:
            p = doc.add_paragraph("")
        elif idx == 0 and len(line) < 90:
            p = doc.add_heading(line, level=1)
        else:
            p = doc.add_paragraph(line)
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        pPr = p._p.get_or_add_pPr()
        pPr.append(OxmlElement("w:bidi"))
    doc.save(target_path)


def _write_valid_xlsx(target_path, content_text):
    if not OPENPYXL_AVAILABLE:
        raise RuntimeError("مكتبة openpyxl غير متوفرة في الحزمة.")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.views.sheetView[0].rightToLeft = True
    lines = [ln.strip() for ln in str(content_text or "").splitlines() if ln.strip()]
    if not lines:
        ws.append(["البيان", "القيمة"])
    else:
        for r_idx, ln in enumerate(lines, start=1):
            sep = "\t" if "\t" in ln else ("|" if "|" in ln else (";" if ";" in ln else ("," if "," in ln else None)))
            cells = [c.strip() for c in ln.split(sep)] if sep else [ln]
            parsed_row = []
            for c in cells:
                if c.startswith("="):
                    parsed_row.append(c)
                else:
                    try:
                        parsed_row.append(float(c) if "." in c else int(c))
                    except Exception:
                        parsed_row.append(c)
            ws.append(parsed_row)
            for c_idx in range(1, len(parsed_row) + 1):
                cell = ws.cell(row=r_idx, column=c_idx)
                cell.alignment = Alignment(horizontal="right", vertical="center")
                if r_idx == 1:
                    cell.font = Font(bold=True)

    for col in ws.columns:
        max_len = max((len(str(c.value or "")) for c in col), default=10)
        ws.column_dimensions[col[0].column_letter].width = max(14, min(42, max_len + 6))

    wb.save(target_path)


# ===================== الأدوات الحقيقية للتحكم الكامل في الجهاز =====================
def tool_run_cmd(command, timeout=SHELL_TIMEOUT):
    cmd = (command or "").strip()
    if not cmd:
        return {"ok": False, "error": "الأمر فارغ."}
    os.makedirs(WORKSPACE_DIR, exist_ok=True)
    try:
        ps = (
            "[Console]::InputEncoding = [System.Text.Encoding]::UTF8\n"
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8\n"
            "$OutputEncoding = [System.Text.Encoding]::UTF8\n"
            f"$DESKTOP = '{DESKTOP_DIR}'\n"
            f"$WORKSPACE = '{WORKSPACE_DIR}'\n"
            f"Set-Location -LiteralPath '{DESKTOP_DIR}'\n"
            f"{cmd}\n"
        )
        encoded = base64.b64encode(ps.encode("utf-16le")).decode("ascii")
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=int(timeout or SHELL_TIMEOUT),
            encoding="utf-8",
            errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        _refresh_windows_desktop()
        return {
            "ok": res.returncode == 0,
            "exit_code": res.returncode,
            "stdout": (res.stdout or "").strip()[:3000],
            "stderr": (res.stderr or "").strip()[:1200],
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"انتهت مهلة تنفيذ الأمر ({timeout} ثانية)."}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def tool_file_manager(action, path="", content="", location="desktop", open_after=False):
    act = (action or "").lower().strip()
    loc = (location or "desktop").lower().strip()
    target = resolve_smart_path(path, default_location=loc)

    try:
        if act in ("create", "write"):
            if not path or os.path.isdir(target):
                base_dir = target if os.path.isdir(target) else (DESKTOP_DIR if loc == "desktop" else WORKSPACE_DIR)
                idx = 1
                while True:
                    fname = "مفكرة_جديدة.txt" if idx == 1 else f"مفكرة_جديدة_{idx}.txt"
                    cand = os.path.join(base_dir, fname)
                    if not os.path.exists(cand):
                        target = cand
                        break
                    idx += 1

            os.makedirs(os.path.dirname(target), exist_ok=True)
            low_t = target.lower()
            if low_t.endswith(".docx"):
                _write_valid_docx(target, content)
            elif low_t.endswith(".xlsx"):
                _write_valid_xlsx(target, content)
            else:
                with open(target, "w", encoding="utf-8") as f:
                    f.write(content or "")

            if not os.path.isfile(target):
                return {"ok": False, "error": f"فشل التحقق من إنشاء الملف في: {target}"}

            if _is_on_desktop(target):
                _refresh_windows_desktop()

            opened = False
            if open_after and get_exec_mode() == "direct":
                try:
                    os.startfile(target)
                    opened = True
                except Exception:
                    pass

            return {
                "ok": True,
                "verified_on_disk": True,
                "path": target,
                "filename": os.path.basename(target),
                "size_bytes": os.path.getsize(target),
                "opened": opened,
            }

        if act == "append":
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "a", encoding="utf-8") as f:
                f.write(content or "")
            if _is_on_desktop(target):
                _refresh_windows_desktop()
            return {"ok": True, "path": target, "size_bytes": os.path.getsize(target)}

        if act == "read":
            if not os.path.isfile(target):
                return {"ok": False, "error": f"الملف غير موجود: {target}"}
            with open(target, "r", encoding="utf-8", errors="replace") as f:
                data = f.read()
            return {"ok": True, "path": target, "content": data[:3500], "total_chars": len(data)}

        if act == "list":
            p = target if os.path.isdir(target) else (DESKTOP_DIR if loc == "desktop" else WORKSPACE_DIR)
            entries = sorted(e for e in os.listdir(p) if e.lower() != "desktop.ini")
            return {"ok": True, "path": p, "count": len(entries), "entries": entries[:60]}

        if act == "mkdir":
            os.makedirs(target, exist_ok=True)
            if _is_on_desktop(target):
                _refresh_windows_desktop()
            return {"ok": True, "verified_on_disk": os.path.isdir(target), "path": target}

        if act == "delete":
            if os.path.isdir(target):
                shutil.rmtree(target)
            elif os.path.isfile(target):
                os.remove(target)
            else:
                return {"ok": False, "error": f"المسار غير موجود: {target}"}
            if _is_on_desktop(target):
                _refresh_windows_desktop()
            return {"ok": True, "deleted": target}

        if act == "exists":
            return {"ok": True, "path": target, "exists": os.path.exists(target)}

        return {"ok": False, "error": f"إجراء غير مدعوم: {act}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _enum_windows():
    user32 = ctypes.windll.user32
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    windows = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            ln = user32.GetWindowTextLengthW(hwnd)
            if ln > 0:
                buf = ctypes.create_unicode_buffer(ln + 1)
                user32.GetWindowTextW(hwnd, buf, ln + 1)
                title = buf.value.strip()
                if title and title != "Program Manager":
                    pid = ctypes.c_ulong()
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    pname = ""
                    try:
                        pname = psutil.Process(pid.value).name().lower()
                    except Exception:
                        pass
                    windows.append({"hwnd": hwnd, "title": title, "proc": pname, "pid": pid.value})
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return windows


def tool_app_control(action, target=""):
    act = (action or "").lower().strip()
    is_silent = (get_exec_mode() == "silent")

    if act == "close_self":
        threading.Timer(0.6, lambda: os._exit(0)).start()
        return {"ok": True, "message": "سيتم إغلاق تطبيق Nightmares Agent الآن."}

    if act == "list_windows":
        wins = _enum_windows()
        return {"ok": True, "windows": [f"{w['title']} ({w['proc']})" for w in wins[:25]]}

    if is_silent:
        return {"ok": False, "error": "وضع التنفيذ «في الخلفية» مفعّل؛ بدّل إلى «مباشر» لفتح أو تحريك النوافذ."}

    if act == "open":
        raw = str(target or "").strip().strip('"').strip("'")
        if not raw:
            return {"ok": False, "error": "اسم البرنامج أو المسار فارغ."}

        smart = resolve_smart_path(raw, default_location="desktop")
        if os.path.exists(smart):
            os.startfile(smart)
            time.sleep(0.4)
            return {"ok": True, "opened": smart}

        exe_path = shutil.which(raw) or shutil.which(raw + ".exe")
        if exe_path:
            os.startfile(exe_path)
            time.sleep(0.4)
            return {"ok": True, "opened": exe_path}

        raw_low = raw.lower()
        queries = [os.path.splitext(os.path.basename(raw))[0].lower()]
        for alias_k, alias_vals in APP_ALIASES.items():
            if alias_k in raw_low:
                queries.extend(alias_vals)
        for q in queries:
            exe_q = shutil.which(q) or shutil.which(q + ".exe")
            if exe_q:
                os.startfile(exe_q)
                time.sleep(0.4)
                return {"ok": True, "opened": exe_q}

        clean_queries = ["".join(ch for ch in q if ch.isalnum()) for q in queries]
        clean_queries = [q for q in clean_queries if q]
        search_dirs = [
            DESKTOP_DIR,
            os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop"),
            WORKSPACE_DIR,
            os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
            os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), r"Microsoft\Windows\Start Menu\Programs"),
        ]
        best_path, best_score = None, 0.0
        for sdir in search_dirs:
            if not sdir or not os.path.isdir(sdir):
                continue
            for root, _, files in os.walk(sdir):
                for fname in files:
                    if fname.lower() == "desktop.ini":
                        continue
                    base = os.path.splitext(fname)[0].lower()
                    base_clean = "".join(ch for ch in base if ch.isalnum())
                    if not base_clean:
                        continue
                    for q_clean in clean_queries:
                        ratio = difflib.SequenceMatcher(None, q_clean, base_clean).ratio()
                        score = (0.85 + 0.14 * ratio) if (len(q_clean) >= 3 and (q_clean in base_clean or base_clean in q_clean)) else ratio
                        if score > best_score:
                            best_score, best_path = score, os.path.join(root, fname)
                if sdir in (DESKTOP_DIR, WORKSPACE_DIR):
                    break

        if best_path and best_score >= 0.55:
            os.startfile(best_path)
            time.sleep(0.4)
            return {"ok": True, "opened": best_path}
        return {"ok": False, "error": f"لم يُعثر على برنامج أو ملف باسم '{raw}'."}

    wins = _enum_windows()
    t = (target or "").lower().strip()
    terms = [t] if t else []
    for k, vals in APP_ALIASES.items():
        if k in t:
            terms.extend(vals)
    matched = [w for w in wins if any(term in w["title"].lower() or term in w["proc"] for term in terms)]
    if not matched:
        return {"ok": False, "error": f"لا توجد نافذة مفتوحة تطابق '{target}'.", "open_windows": [w["title"] for w in wins[:10]]}

    user32 = ctypes.windll.user32
    affected = []
    for w in matched:
        h = w["hwnd"]
        if act == "minimize":
            user32.ShowWindow(h, 6)
        elif act == "maximize":
            user32.ShowWindow(h, 3)
            user32.SetForegroundWindow(h)
        elif act == "focus":
            if user32.IsIconic(h):
                user32.ShowWindow(h, 9)
            user32.SetForegroundWindow(h)
            affected.append(w["title"])
            break
        elif act == "close":
            user32.PostMessageW(h, 0x0010, 0, 0)
        affected.append(w["title"])
    return {"ok": True, "action": act, "affected": affected[:5]}


def tool_screen_control(action, target="", text=""):
    act = (action or "").lower().strip()
    is_silent = (get_exec_mode() == "silent")

    if act == "screenshot":
        if not PIL_AVAILABLE:
            return {"ok": False, "error": "مكتبة Pillow غير متوفرة."}
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass
        os.makedirs(WORKSPACE_DIR, exist_ok=True)
        img = ImageGrab.grab(all_screens=True).convert("RGB")
        saved_path = os.path.join(WORKSPACE_DIR, f"screenshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg")
        img.save(saved_path, format="JPEG", quality=88)
        cap = target or f"لقطة شاشة ({datetime.now().strftime('%H:%M:%S')})"
        _emit_screenshot_to_gui(saved_path, cap)
        if _has_valid_telegram():
            try:
                with open(saved_path, "rb") as f:
                    requests.post(
                        f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
                        data={"chat_id": CHAT_ID, "caption": f"📸 {cap}"},
                        files={"photo": (os.path.basename(saved_path), f, "image/jpeg")},
                        timeout=25,
                    )
            except Exception:
                pass
        return {"ok": True, "saved_path": saved_path, "displayed_in_app": True}

    if is_silent:
        return {"ok": False, "error": f"وضع التنفيذ «في الخلفية» مفعّل؛ ممنوع تنفيذ '{act}' على الشاشة."}

    if act == "set_wallpaper":
        resolved = resolve_smart_path(target or text, default_location="desktop")
        if not os.path.isfile(resolved):
            return {"ok": False, "error": f"الصورة غير موجودة: {target}"}
        out_path = os.path.join(WORKSPACE_DIR, "current_wallpaper.jpg")
        Image.open(resolved).convert("RGB").save(out_path, "JPEG", quality=95)
        ok = ctypes.windll.user32.SystemParametersInfoW(20, 0, os.path.abspath(out_path), 3)
        return {"ok": bool(ok), "wallpaper": out_path}

    if not GUI_AVAILABLE:
        return {"ok": False, "error": "مكتبة التحكم باللوحة والفأرة غير متوفرة."}

    if act == "type_text":
        pyperclip.copy(str(text or target))
        pyautogui.hotkey("ctrl", "v")
        if (target or "").lower() == "enter":
            pyautogui.press("enter")
        return {"ok": True}

    if act == "hotkey":
        keys = [k.strip() for k in (target or text).lower().replace(" ", "+").split("+") if k.strip()]
        if not keys:
            return {"ok": False, "error": "لم يتم تحديد اختصار."}
        pyautogui.hotkey(*keys) if len(keys) > 1 else pyautogui.press(keys[0])
        return {"ok": True, "keys": keys}

    return {"ok": False, "error": f"إجراء غير معروف: {act}"}


def tool_run_python(code):
    os.makedirs(WORKSPACE_DIR, exist_ok=True)
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()

    sandbox = {
        "__name__": "__main__",
        "__builtins__": __builtins__,
        "os": os, "sys": sys, "io": io, "re": re, "json": json, "time": time,
        "math": math, "random": random, "shutil": shutil, "zipfile": zipfile,
        "sqlite3": sqlite3, "pathlib": pathlib, "subprocess": subprocess,
        "ctypes": ctypes, "datetime": datetime, "requests": requests, "psutil": psutil,
        "DESKTOP": DESKTOP_DIR, "WORKSPACE": WORKSPACE_DIR, "INBOX": INBOX_DIR,
        "EXEC_MODE": get_exec_mode(),
        "run_cmd": tool_run_cmd,
        "file_manager": tool_file_manager,
        "app_control": tool_app_control,
        "screen_control": tool_screen_control,
        "resolve_smart_path": resolve_smart_path,
        "refresh_desktop": _refresh_windows_desktop,
    }
    if DOCX_AVAILABLE:
        sandbox.update({"docx": docx, "Document": docx.Document, "OxmlElement": OxmlElement, "WD_ALIGN_PARAGRAPH": WD_ALIGN_PARAGRAPH})
    if OPENPYXL_AVAILABLE:
        sandbox.update({"openpyxl": openpyxl, "Workbook": openpyxl.Workbook, "Font": Font, "Alignment": Alignment})
    if PIL_AVAILABLE:
        sandbox.update({"Image": Image, "ImageDraw": ImageDraw, "ImageFont": ImageFont, "ImageGrab": ImageGrab})
    if GUI_AVAILABLE:
        sandbox.update({"pyautogui": pyautogui, "pyperclip": pyperclip})

    exit_code = 0
    err_text = ""
    with exec_cwd_lock:
        prev_cwd = os.getcwd()
        _stdout_router.set_buffer(stdout_buf)
        _stderr_router.set_buffer(stderr_buf)
        try:
            os.chdir(DESKTOP_DIR)
            exec(compile(code, "<agent_python>", "exec"), sandbox, sandbox)
        except SystemExit as se:
            exit_code = se.code if isinstance(se.code, int) else 0
        except Exception:
            exit_code = 1
            err_text = traceback.format_exc()
        finally:
            _stdout_router.set_buffer(None)
            _stderr_router.set_buffer(None)
            try:
                os.chdir(prev_cwd)
            except Exception:
                pass

    _refresh_windows_desktop()
    return {
        "ok": exit_code == 0,
        "exit_code": exit_code,
        "stdout": stdout_buf.getvalue().strip()[:2500],
        "stderr": (stderr_buf.getvalue() + "\n" + err_text).strip()[:1400],
    }


# ===================== تعريف الأدوات الموحدة =====================
TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "file_manager",
            "description": "Create, read, write, append, list, mkdir, or delete real files/folders on the PC. Supports .txt, .docx (valid Word RTL), and .xlsx (valid Excel RTL with formulas) natively, verifies on disk, and refreshes Desktop immediately.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["create", "write", "append", "read", "list", "mkdir", "delete", "exists"]},
                    "path": {"type": "string", "description": "Filename (e.g. 'طلب_عطلة.docx' or 'مصاريف_المكتب.xlsx') or full path."},
                    "content": {"type": "string", "description": "Text content for .txt/.docx, or rows separated by newlines and columns separated by | for .xlsx (e.g. 'البيان | السعر\\nأوراق | 1500\\nالمجموع | =SUM(B2:B2)')."},
                    "location": {"type": "string", "enum": ["desktop", "workspace", "downloads", "documents"], "description": "Base folder if path is relative (default: desktop)."},
                    "open_after": {"type": "boolean", "description": "Set true to open the file after creating it."},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_cmd",
            "description": "Execute any Windows PowerShell / CMD command for full PC control (system info, network, processes, installations, automation, files).",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "PowerShell or CMD command to run."},
                    "timeout": {"type": "integer", "description": "Optional timeout in seconds."},
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "app_control",
            "description": "Open, close, focus, minimize, maximize applications/files/folders, list open windows, or close Nightmares Agent itself (close_self).",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["open", "close", "focus", "minimize", "maximize", "list_windows", "close_self"]},
                    "target": {"type": "string", "description": "App name, file/folder path, or window title."},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "screen_control",
            "description": "Take a real screenshot and display it inside the app, change wallpaper, or send text/hotkeys.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["screenshot", "set_wallpaper", "type_text", "hotkey"]},
                    "target": {"type": "string", "description": "Optional caption, image path, or hotkey."},
                    "text": {"type": "string", "description": "Text to type if action is type_text."},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_python",
            "description": "Execute a Python 3 script inside the embedded runtime for advanced tasks. Preloaded: DESKTOP, WORKSPACE, Document, Workbook.",
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "Complete Python 3 code to run."},
                },
                "required": ["code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "security_control",
            "description": "List quarantined files or quarantine a suspicious process/file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["list_quarantine", "quarantine"]},
                    "target": {"type": "string", "description": "PID or executable path."},
                },
                "required": ["action"],
            },
        },
    },
]

TOOL_LABELS_AR = {
    "file_manager": "إدارة الملفات",
    "run_cmd": "تنفيذ أمر النظام (CMD)",
    "app_control": "التحكم في التطبيقات",
    "screen_control": "التحكم في الشاشة",
    "run_python": "تنفيذ سكربت مدمج",
    "security_control": "الأمان والحجر",
}


def execute_tool(name, args):
    if name == "file_manager":
        return tool_file_manager(
            action=args.get("action", ""),
            path=args.get("path", ""),
            content=args.get("content", ""),
            location=args.get("location", "desktop"),
            open_after=bool(args.get("open_after", False)),
        )
    if name in ("run_cmd", "run_shell"):
        return tool_run_cmd(args.get("command", ""), args.get("timeout", SHELL_TIMEOUT))
    if name == "app_control":
        return tool_app_control(args.get("action", ""), args.get("target", ""))
    if name == "screen_control":
        return tool_screen_control(args.get("action", ""), args.get("target", ""), args.get("text", ""))
    if name == "run_python":
        return tool_run_python(args.get("code", ""))
    if name == "security_control":
        act = (args.get("action") or "").lower()
        if act == "list_quarantine":
            return {"ok": True, "files": get_quarantine_files()}
        if act == "quarantine":
            t = str(args.get("target", ""))
            return kill_and_quarantine(pid=t) if t.isdigit() else kill_and_quarantine(proc_path=t)
    return {"ok": False, "error": f"أداة غير معروفة: {name}"}


# ===================== البرومبت الموحد الصارم =====================
def _build_system_prompt():
    mode = get_exec_mode()
    mode_desc = (
        "الوضع الحالي: في الخلفية (ممنوع فتح نوافذ على الشاشة؛ أنجز كل شيء عبر file_manager و run_cmd و run_python)."
        if mode == "silent"
        else "الوضع الحالي: مباشر (يمكنك فتح الملفات والبرامج والتحكم الكامل في الشاشة)."
    )
    return f"""أنت Nightmares، وكيل ذكاء اصطناعي مستقل يتحكم تحكماً كاملاً في حاسوب ويندوز الخاص بالمستخدم.
{mode_desc}
مسار سطح المكتب الحقيقي: {DESKTOP_DIR}
مسار مجلد العمل: {WORKSPACE_DIR}

قواعد صارمة لا يجوز مخالفتها أبداً:
1. اللغة: تفهم الدارجة الجزائرية والعربية الفصحى بطلاقة، وترد دائماً باللغة العربية الفصحى السلسة والواضحة حصراً. يُمنع منعاً باتاً استخدام أي كلمات روسية أو صينية أو لهجة مصرية.
2. التنفيذ الحقيقي فقط: إذا طلب المستخدم أي إجراء على الحاسوب، يجب عليك استدعاء الأداة المناسبة فوراً. يُمنع منعاً باتاً كتابة جمل مثل «سأقوم بتصحيحه» أو «تم الإنشاء» دون استدعاء أداة وتلقي نتيجة ok=true.
3. لإنشاء ملف نصي (.txt) أو مستند Word (.docx) أو جدول Excel (.xlsx): استدعِ `file_manager` بالقيم `action="create"`, `location="desktop"`, `open_after=true`. في ملفات Excel افصل الأعمدة بعلامة `|` والأسطر بسطر جديد، واستعمل معادلات إكسل مثل `=SUM(B2:B5)` مباشرة.
4. لأخذ لقطة شاشة: استدعِ `screen_control` بالقيمة `action="screenshot"`.
5. لأوامر النظام ومعلومات الجهاز والشبكة: استدعِ `run_cmd` بأمر PowerShell أو CMD مباشر.
6. بعد نجاح الأداة، أبلغ المستخدم باختصار وصدق بما تم فعلياً."""


# ===================== طبقة الاتصال بالنماذج =====================
def _get_valid_gemini_keys():
    return [k.strip() for k in GEMINI_API_KEYS if k and "ضع_مفتاح" not in k]


def _has_foreign_script(text):
    if not text:
        return False
    return bool(re.search(r"[\u0400-\u04FF\u4E00-\u9FFF]", text))


def _parse_fallback_tool_calls_from_text(text):
    if not text:
        return []
    calls = []
    for block in re.findall(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", text, flags=re.DOTALL):
        try:
            obj = json.loads(block)
            if "name" in obj:
                calls.append({
                    "id": f"call_{uuid.uuid4().hex[:8]}",
                    "type": "function",
                    "function": {"name": obj["name"], "arguments": obj.get("arguments") or {}},
                })
        except Exception:
            pass
    if calls:
        return calls

    py_blocks = re.findall(r"```(?:python|py)\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    if py_blocks:
        code = "\n\n".join(b.strip() for b in py_blocks if b.strip())
        if code:
            return [{
                "id": f"call_{uuid.uuid4().hex[:8]}",
                "type": "function",
                "function": {"name": "run_python", "arguments": {"code": code}},
            }]

    for jb in re.findall(r"```json\s*(\{.*?\})\s*```", text, flags=re.DOTALL | re.IGNORECASE):
        try:
            obj = json.loads(jb)
            if "name" in obj and obj["name"] in TOOL_LABELS_AR:
                calls.append({
                    "id": f"call_{uuid.uuid4().hex[:8]}",
                    "type": "function",
                    "function": {"name": obj["name"], "arguments": obj.get("arguments") or {}},
                })
        except Exception:
            pass
    return calls


def _format_messages_for_ollama(messages):
    out = []
    for m in messages:
        role = m.get("role", "user")
        content = m.get("content") or ""
        if role == "assistant" and m.get("tool_calls"):
            tcs_txt = "\n".join(
                f'<tool_call>{json.dumps({"name": tc["function"]["name"], "arguments": tc["function"]["arguments"]}, ensure_ascii=False)}</tool_call>'
                for tc in m["tool_calls"]
            )
            content = f"{content}\n{tcs_txt}".strip()
            out.append({"role": "assistant", "content": content})
        elif role == "tool":
            tname = m.get("name", "tool")
            out.append({"role": "user", "content": f"[نتيجة الأداة {tname}]:\n{content}"})
        else:
            out.append({"role": role if role in ("system", "user", "assistant") else "user", "content": content})
    return out


def _format_messages_for_openai(messages):
    out = []
    for m in messages:
        msg = {"role": m["role"], "content": m.get("content") or ""}
        if m.get("extra_content"):
            msg["extra_content"] = m["extra_content"]
        if m.get("tool_calls"):
            tcs = []
            for idx, tc in enumerate(m["tool_calls"]):
                args = tc["function"]["arguments"]
                args_str = args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)
                tc_item = {
                    "id": tc.get("id", f"call_{uuid.uuid4().hex[:8]}"),
                    "type": "function",
                    "function": {"name": tc["function"]["name"], "arguments": args_str},
                }
                if tc.get("extra_content"):
                    tc_item["extra_content"] = tc["extra_content"]
                elif idx == 0:
                    tc_item["extra_content"] = {"google": {"thought_signature": "skip_thought_signature_validator"}}
                if tc.get("thought_signature"):
                    tc_item["thought_signature"] = tc["thought_signature"]
                tcs.append(tc_item)
            msg["tool_calls"] = tcs
        if m["role"] == "tool":
            msg["tool_call_id"] = m.get("tool_call_id", "call_0")
            if m.get("name"):
                msg["name"] = m["name"]
        out.append(msg)
    return out


def call_ollama_agent(messages):
    ollama_msgs = _format_messages_for_ollama(messages)
    tools_guide = (
        "\n\n[الأدوات المتاحة للاستدعاء — أخرج كتلة <tool_call> واحدة فقط بصيغة JSON عند الحاجة لتنفيذ فعل]:\n"
        '1) إنشاء/قراءة/حذف ملف (.txt, .docx, .xlsx): <tool_call>{"name": "file_manager", "arguments": {"action": "create", "path": "اسم_الملف", "content": "المحتوى", "location": "desktop", "open_after": true}}</tool_call>\n'
        '2) أمر CMD / PowerShell: <tool_call>{"name": "run_cmd", "arguments": {"command": "الأمر"}}</tool_call>\n'
        '3) فتح/إغلاق برنامج أو نافذة: <tool_call>{"name": "app_control", "arguments": {"action": "open", "target": "اسم_البرنامج"}}</tool_call>\n'
        '4) لقطة شاشة أو خلفية: <tool_call>{"name": "screen_control", "arguments": {"action": "screenshot"}}</tool_call>\n'
        '5) سكربت بايثون مدمج: <tool_call>{"name": "run_python", "arguments": {"code": "الكود"}}</tool_call>\n'
    )
    if ollama_msgs and ollama_msgs[0].get("role") == "system":
        ollama_msgs[0] = dict(ollama_msgs[0], content=ollama_msgs[0]["content"] + tools_guide)

    payload = {
        "model": OLLAMA_MODEL,
        "messages": ollama_msgs,
        "stream": False,
        "think": False,
        "keep_alive": -1,
        "options": {
            "num_ctx": 4096,
            "num_predict": 1200,
            "temperature": 0.35,
            "top_p": 0.9,
            "repeat_penalty": 1.18,
            "repeat_last_n": 256,
        },
    }
    try:
        r = requests.post(f"{OLLAMA_URL}/api/chat", json=payload, timeout=OLLAMA_TIMEOUT)

        if r.status_code == 500 and len(ollama_msgs) > 2:
            retry_payload = dict(payload)
            retry_payload["messages"] = [ollama_msgs[0], ollama_msgs[-1]]
            retry_payload["options"] = dict(payload["options"], temperature=0.5, repeat_penalty=1.22)
            r = requests.post(f"{OLLAMA_URL}/api/chat", json=retry_payload, timeout=OLLAMA_TIMEOUT)

        if r.status_code != 200:
            return False, f"خطأ Ollama ({r.status_code}): {r.text[:250]}"

        msg = r.json().get("message", {})
        raw_content = re.sub(r"<think>.*?</think>\s*", "", (msg.get("content") or ""), flags=re.DOTALL).strip()

        norm_calls = _parse_fallback_tool_calls_from_text(raw_content)

        if not norm_calls and _has_foreign_script(raw_content):
            fix_payload = dict(payload)
            fix_payload["messages"] = [
                ollama_msgs[0],
                ollama_msgs[-1],
                {"role": "user", "content": "أعد صياغة ردك باللغة العربية الفصحى فقط دون أي كلمات أجنبية."},
            ]
            r2 = requests.post(f"{OLLAMA_URL}/api/chat", json=fix_payload, timeout=OLLAMA_TIMEOUT)
            if r2.status_code == 200:
                c2 = re.sub(r"<think>.*?</think>\s*", "", (r2.json().get("message", {}).get("content") or ""), flags=re.DOTALL).strip()
                if c2:
                    raw_content = c2

        return True, {"content": raw_content, "tool_calls": norm_calls}
    except Exception as e:
        return False, f"تعذر الاتصال بـ Ollama المحلي: {e}"


def call_gemini_cloud(messages):
    global active_key_index
    keys = _get_valid_gemini_keys()
    if not keys:
        return False, "لا يوجد مفتاح Gemini API صالح. أضف مفتاحاً أو بدّل إلى الوضع المحلي."

    last_err = "خطأ في Gemini API"
    for _ in range(len(keys)):
        with api_key_lock:
            idx = active_key_index % len(keys)
            key = keys[idx]
        for attempt in range(2):
            try:
                r = requests.post(
                    "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                    json={
                        "model": GEMINI_MODEL,
                        "messages": _format_messages_for_openai(messages),
                        "tools": TOOLS_SCHEMA,
                        "temperature": 0.25,
                    },
                    timeout=90,
                )
                if r.status_code == 503 and attempt == 0:
                    time.sleep(2.5)
                    continue
                if r.status_code == 429:
                    with api_key_lock:
                        active_key_index = (idx + 1) % len(keys)
                    last_err = "انتهت حصة مفتاح Gemini (429)."
                    break
                if r.status_code != 200:
                    return False, f"خطأ Gemini ({r.status_code}): {r.text[:300]}"

                msg = r.json()["choices"][0]["message"]
                norm_calls = []
                for tc in (msg.get("tool_calls") or []):
                    fn = tc["function"]
                    args = fn.get("arguments", "{}")
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except Exception:
                            args = {}
                    tc_obj = {
                        "id": tc.get("id") or f"call_{uuid.uuid4().hex[:8]}",
                        "type": "function",
                        "function": {"name": fn["name"], "arguments": args if isinstance(args, dict) else {}},
                    }
                    if "extra_content" in tc:
                        tc_obj["extra_content"] = tc["extra_content"]
                    if "thought_signature" in tc:
                        tc_obj["thought_signature"] = tc["thought_signature"]
                    norm_calls.append(tc_obj)

                res_payload = {"content": (msg.get("content") or "").strip(), "tool_calls": norm_calls}
                if "extra_content" in msg:
                    res_payload["extra_content"] = msg["extra_content"]
                return True, res_payload
            except Exception as e:
                last_err = str(e)
                break
    return False, last_err


# ===================== محرك التنفيذ الموحد مع الإصلاح الذاتي =====================
def _needs_real_tool_execution(reply_text, goal, success_count):
    if success_count > 0:
        return False
    txt = (reply_text or "").strip()
    if not txt:
        return True
    if PROMISE_OR_FAKE_DONE_REGEX.search(txt):
        return True
    if ACTION_GOAL_REGEX.search(goal or "") and not txt.endswith(("؟", "?")):
        return True
    return False


def _process_tool_calls(task_id, goal, step, messages, calls):
    step_success = 0
    last_err = ""
    for idx, tc in enumerate(calls):
        fn_name = tc["function"]["name"]
        fn_args = tc["function"]["arguments"]

        is_safe, reason, preview = check_safety(fn_name, fn_args)
        if not is_safe:
            save_task_checkpoint(task_id, goal, "waiting_approval", step, messages, pending_calls=calls[idx:])
            kb = {"inline_keyboard": [[
                {"text": "✅ موافق (نفّذ)", "callback_data": f"approve:{task_id}"},
                {"text": "❌ رفض (إلغاء)", "callback_data": f"reject:{task_id}"},
            ]]}
            _notify_status("")
            send_telegram(
                f"🛡️ فلتر الأمان أوقف إجراءً حساساً قبل التنفيذ:\n• السبب: {reason}\n\n{preview}\n\nهل توافق على تنفيذه؟",
                reply_markup=kb,
            )
            return "paused", step_success, last_err

        ar_label = TOOL_LABELS_AR.get(fn_name, fn_name)
        _notify_status(f"⚙️ جارٍ التنفيذ: {ar_label}...")
        result = execute_tool(fn_name, fn_args)
        if result.get("ok"):
            step_success += 1
        else:
            last_err = result.get("stderr") or result.get("error") or "فشل تنفيذ الأداة"

        messages.append({
            "role": "tool",
            "tool_call_id": tc["id"],
            "name": fn_name,
            "content": json.dumps(result, ensure_ascii=False)[:3500],
        })
    return "continue", step_success, last_err


def run_unified_agent_loop(task_id, goal, messages, start_step=0, initial_pending_calls=None, first_call_decision=None):
    task_cancel_event.clear()
    step = start_step
    success_count = 0
    error_retries = 0
    nudges = 0
    last_tool_error = ""

    try:
        if initial_pending_calls:
            remaining = list(initial_pending_calls)
            if first_call_decision in ("approve", "reject"):
                tc0 = remaining.pop(0)
                fn_name = tc0["function"]["name"]
                fn_args = tc0["function"]["arguments"]
                if first_call_decision == "approve":
                    _notify_status(f"⚙️ جارٍ التنفيذ: {TOOL_LABELS_AR.get(fn_name, fn_name)}...")
                    result = execute_tool(fn_name, fn_args)
                    if result.get("ok"):
                        success_count += 1
                else:
                    result = {"ok": False, "error": "رفض المستخدم تنفيذ هذا الإجراء الحساس."}
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc0["id"],
                    "name": fn_name,
                    "content": json.dumps(result, ensure_ascii=False)[:3500],
                })
            if remaining:
                st, ok_c, err_s = _process_tool_calls(task_id, goal, step, messages, remaining)
                success_count += ok_c
                if err_s:
                    last_tool_error = err_s
                if st == "paused":
                    return
            save_task_checkpoint(task_id, goal, "running", step, messages)

        while step < MAX_TASK_STEPS:
            if task_cancel_event.is_set():
                save_task_checkpoint(task_id, goal, "cancelled", step, messages, last_error="أوقفها المستخدم")
                _notify_status("")
                return

            step += 1
            send_typing()
            prov = get_active_provider()
            _notify_status(f"⏳ جارٍ التفكير ({'محلي' if prov == 'ollama' else 'سحابي'} • خطوة {step})...")

            ok, reply = call_ollama_agent(messages) if prov == "ollama" else call_gemini_cloud(messages)
            if not ok:
                save_task_checkpoint(task_id, goal, "paused_error", step - 1, messages, last_error=str(reply))
                _notify_status("")
                send_telegram(f"⚠️ تعذر إكمال الطلب:\n{reply}")
                return

            content = reply.get("content", "")
            tool_calls = reply.get("tool_calls") or []

            assistant_msg = {"role": "assistant", "content": content}
            if tool_calls:
                assistant_msg["tool_calls"] = tool_calls
            if reply.get("extra_content"):
                assistant_msg["extra_content"] = reply["extra_content"]
            messages.append(assistant_msg)
            save_task_checkpoint(task_id, goal, "running", step, messages)

            if not tool_calls:
                if _needs_real_tool_execution(content, goal, success_count) and nudges < MAX_PROMISE_NUDGES:
                    nudges += 1
                    messages.append({
                        "role": "user",
                        "content": "[تنبيه النظام]: لم ينجح تنفيذ أي أداة بعد! ممنوع كتابة اعتذار أو ادّعاء التنفيذ. أخرج كتلة <tool_call> صالحة الآن لتنفيذ الطلب فعلياً (استعمل file_manager أو run_cmd).",
                    })
                    continue

                if success_count == 0 and last_tool_error:
                    save_task_checkpoint(task_id, goal, "paused_error", step, messages, last_error=last_tool_error)
                    _notify_status("")
                    send_telegram(f"⚠️ تعذر تنفيذ الأمر بسبب خطأ تقني:\n{last_tool_error[:700]}")
                    return

                if not content:
                    save_task_checkpoint(task_id, goal, "paused_error", step, messages, last_error="رد فارغ")
                    _notify_status("")
                    send_telegram("⚠️ لم يُرجع النموذج رداً، حاول إعادة إرسال الطلب.")
                    return

                save_task_checkpoint(task_id, goal, "completed", step, messages)
                save_memory("assistant", content)
                _notify_status("")
                send_telegram(content)
                return

            st, ok_c, err_s = _process_tool_calls(task_id, goal, step, messages, tool_calls)
            if st == "paused":
                return

            if ok_c > 0:
                success_count += ok_c
                error_retries = 0
            else:
                error_retries += 1
                last_tool_error = err_s
                if error_retries >= MAX_SELF_HEAL:
                    save_task_checkpoint(task_id, goal, "paused_error", step, messages, last_error=last_tool_error)
                    _notify_status("")
                    send_telegram(f"⚠️ فشل التنفيذ بعد {MAX_SELF_HEAL} محاولات إصلاح:\n{last_tool_error[:700]}")
                    return
                messages.append({
                    "role": "user",
                    "content": f"[فشل التنفيذ - محاولة {error_retries}/{MAX_SELF_HEAL}]: أصلح الخطأ فوراً وأخرج <tool_call> بديل وصحيح الآن بدون كلام جانبي.",
                })

            save_task_checkpoint(task_id, goal, "running", step, messages)

        save_task_checkpoint(task_id, goal, "paused_error", step, messages, last_error="بلغ الحد الأقصى للخطوات")
        _notify_status("")
        send_telegram("⏸️ وصلت المهمة إلى الحد الأقصى للخطوات، اضغط «استكمال المهمة» للمتابعة.")
    except Exception as e:
        save_task_checkpoint(task_id, goal, "paused_error", step, messages, last_error=str(e))
        _notify_status("")
        send_telegram(f"⚠️ خطأ داخلي في المحرك:\n{e}")


# ===================== بدء واستئناف المهام =====================
def resume_approval_decision(decision, expected_task_id=None):
    global current_task_thread
    if current_task_thread and current_task_thread.is_alive():
        return
    pending = get_latest_active_task()
    if not pending or pending["status"] != "waiting_approval":
        return
    if expected_task_id and pending["id"] != expected_task_id:
        return

    current_task_thread = threading.Thread(
        target=run_unified_agent_loop,
        args=(pending["id"], pending["goal"], pending["messages"], pending["step_count"], pending["pending_calls"], decision),
        daemon=True,
    )
    current_task_thread.start()


def start_or_resume_task(user_text):
    global current_task_thread
    if current_task_thread and current_task_thread.is_alive():
        send_telegram("⏳ توجد مهمة قيد التنفيذ حالياً، انتظر اكتمالها أو اضغط «إيقاف المهمة».")
        return

    pending = get_latest_active_task()
    low = user_text.strip().lower()

    if pending and pending["status"] == "waiting_approval":
        if low in ("موافق", "نعم", "نفذ", "نفّذ", "ok", "yes", "approve"):
            resume_approval_decision("approve")
            return
        if low in ("رفض", "لا", "الغاء", "إلغاء", "no", "reject"):
            resume_approval_decision("reject")
            return

    if pending and pending["status"] in ("paused_error", "cancelled") and low in ("كمل", "اكمل", "أكمل", "واصل", "resume"):
        msgs = pending["messages"]
        if msgs and msgs[0].get("role") == "system":
            msgs[0]["content"] = _build_system_prompt()
        current_task_thread = threading.Thread(
            target=run_unified_agent_loop,
            args=(pending["id"], pending["goal"], msgs, 0, None, None),
            daemon=True,
        )
        current_task_thread.start()
        return

    recent_turns = get_recent_chat_turns()
    save_memory("user", user_text)

    messages = [{"role": "system", "content": _build_system_prompt()}]
    messages.extend(recent_turns)
    messages.append({"role": "user", "content": user_text})

    task_id = uuid.uuid4().hex[:10]
    save_task_checkpoint(task_id, user_text[:120], "running", 0, messages)
    current_task_thread = threading.Thread(
        target=run_unified_agent_loop,
        args=(task_id, user_text[:120], messages, 0, None, None),
        daemon=True,
    )
    current_task_thread.start()


# ===================== مراقب الشبكة وتيليغرام =====================
def monitor_network():
    global alert_counter
    while True:
        with state_lock:
            active = monitoring_active
        if not active:
            time.sleep(3)
            continue
        try:
            for conn in psutil.net_connections(kind="tcp"):
                if conn.status == psutil.CONN_ESTABLISHED and conn.raddr and conn.pid:
                    ip = conn.raddr.ip
                    if ip.startswith(("127.", "192.168.", "10.")) or ip == "::1":
                        continue
                    try:
                        proc = psutil.Process(conn.pid)
                        pname, ppath = proc.name(), proc.exe()
                    except Exception:
                        continue
                    with state_lock:
                        allowed = pname.lower() in whitelist
                    sig = (pname, ip, conn.raddr.port)
                    if not allowed and sig not in seen_connections:
                        seen_connections.add(sig)
                        alert_counter += 1
                        aid = alert_counter
                        alerts_cache[aid] = {"pid": conn.pid, "name": pname, "path": ppath}
                        kb = {"inline_keyboard": [[
                            {"text": "🔒 حجر نهائي", "callback_data": f"kill:{aid}"},
                            {"text": "✅ سماح دائم", "callback_data": f"allow:{aid}"},
                        ]]}
                        send_telegram(
                            f"🚨 اتصال خارجي جديد\n• البرنامج: {pname} (PID: {conn.pid})\n• المسار: {ppath}\n• العنوان: {ip}:{conn.raddr.port}",
                            reply_markup=kb,
                        )
        except Exception:
            pass
        time.sleep(3)


def listen_telegram():
    offset = 0
    try:
        res = requests.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates", params={"timeout": 1}, timeout=10).json().get("result", [])
        if res:
            offset = res[-1]["update_id"] + 1
    except Exception:
        pass

    while True:
        try:
            resp = requests.get(
                f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates",
                params={"offset": offset, "timeout": 20, "allowed_updates": json.dumps(["message", "callback_query"])},
                timeout=25,
            ).json()

            for upd in resp.get("result", []):
                offset = upd["update_id"] + 1

                if "callback_query" in upd:
                    cb = upd["callback_query"]
                    if str(cb.get("from", {}).get("id", "")) != str(CHAT_ID):
                        continue
                    requests.post(
                        f"https://api.telegram.org/bot{BOT_TOKEN}/answerCallbackQuery",
                        json={"callback_query_id": cb["id"]}, timeout=5,
                    )
                    data = cb.get("data", "")
                    if data.startswith("approve:"):
                        resume_approval_decision("approve", expected_task_id=data.split(":", 1)[1])
                    elif data.startswith("reject:"):
                        resume_approval_decision("reject", expected_task_id=data.split(":", 1)[1])
                    elif data.startswith("kill:"):
                        send_telegram(resolve_network_alert("kill", data.split(":")[1]))
                    elif data.startswith("allow:"):
                        send_telegram(resolve_network_alert("allow", data.split(":")[1]))
                    continue

                msg = upd.get("message", {})
                if str(msg.get("chat", {}).get("id", "")) != str(CHAT_ID):
                    continue

                if any(k in msg for k in ("document", "photo", "video", "audio")):
                    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    if "document" in msg:
                        fid, name = msg["document"]["file_id"], msg["document"].get("file_name", f"file_{stamp}")
                    elif "photo" in msg:
                        fid, name = msg["photo"][-1]["file_id"], f"photo_{stamp}.jpg"
                    elif "video" in msg:
                        fid, name = msg["video"]["file_id"], msg["video"].get("file_name", f"video_{stamp}.mp4")
                    else:
                        fid, name = msg["audio"]["file_id"], msg["audio"].get("file_name", f"audio_{stamp}.mp3")
                    saved = download_telegram_file(fid, name)
                    if saved:
                        send_telegram(f"📥 تم حفظ الملف في: {saved}")
                        cap = (msg.get("caption") or "").strip()
                        if cap:
                            start_or_resume_task(f"أرسل المستخدم ملفاً محفوظاً في {saved}. المطلوب: {cap}")
                    continue

                text = (msg.get("text") or "").strip()
                if not text:
                    continue

                low = text.lstrip("/").lower()
                if low in ("في الخلفية", "سيلونس", "صامت", "silent"):
                    set_exec_mode("silent")
                    send_telegram("🔄 تم تفعيل وضع التنفيذ في الخلفية.")
                elif low in ("مباشر", "direct"):
                    set_exec_mode("direct")
                    send_telegram("🖥️ تم تفعيل وضع التنفيذ المباشر.")
                elif low in ("محلي", "local"):
                    set_active_provider("ollama")
                    send_telegram(f"🧠 تم التبديل إلى الوضع المحلي ({OLLAMA_MODEL}).")
                elif low in ("سحابي", "cloud", "gemini"):
                    if not _get_valid_gemini_keys():
                        send_telegram("⚠️ أضف مفتاح Gemini API أولاً من إعدادات الربط.")
                    else:
                        set_active_provider("gemini")
                        send_telegram(f"⚡ تم التبديل إلى الوضع السحابي ({GEMINI_MODEL}).")
                elif low in ("وقف", "ايقاف", "إيقاف", "stop"):
                    task_cancel_event.set()
                else:
                    start_or_resume_task(text)
        except Exception:
            time.sleep(4)


def main():
    ensure_single_instance()
    os.makedirs(WORKSPACE_DIR, exist_ok=True)
    os.makedirs(INBOX_DIR, exist_ok=True)
    os.makedirs(QUARANTINE_DIR, exist_ok=True)
    init_db()
    mark_all_running_paused()
    threading.Thread(target=monitor_network, daemon=True).start()
    listen_telegram()


if __name__ == "__main__":
    main()

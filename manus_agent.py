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
import tempfile
import traceback
import subprocess
import threading
from datetime import datetime
import requests
import psutil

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

# ===================== الإعدادات الأساسية =====================
BOT_TOKEN = ""
CHAT_ID = ""

# الوضع الافتراضي للعقل: "ollama" (المحلي) أو "gemini" (السحابي)
DEFAULT_PROVIDER = "ollama"

# وضع التنفيذ الافتراضي: "direct" (مباشر) أو "silent" (في الخلفية)
DEFAULT_EXEC_MODE = "direct"

# إعدادات Ollama المحلي
OLLAMA_URL = "http://127.0.0.1:11434"
OLLAMA_MODEL = "qwen3:8b"

# إعدادات Gemini API
GEMINI_API_KEYS = [
    "",
]
GEMINI_MODEL = "gemini-3.5-flash-lite"

# حدود المحرك المستقل
MAX_TASK_STEPS = 40
MAX_LOCAL_RETRIES = 4
MAX_PROMISE_NUDGES = 3
SHELL_TIMEOUT = 180
OLLAMA_TIMEOUT = 360
RECENT_MEMORY_LIMIT = 3


def _get_real_desktop_dir():
    try:
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(0, 0x0010, 0, 0, buf) == 0 and buf.value:
            return buf.value
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DESKTOP_DIR = _get_real_desktop_dir()
WORKSPACE_DIR = os.path.join(BASE_DIR, "workspace")
INBOX_DIR = os.path.join(BASE_DIR, "ملفات_تيليغرام")
QUARANTINE_DIR = os.path.join(BASE_DIR, "الحجر")
QUARANTINE_LOG = os.path.join(QUARANTINE_DIR, "سجل_الحجر.txt")
WHITELIST_FILE = os.path.join(BASE_DIR, "whitelist.json")
STATE_DB = os.path.join(BASE_DIR, "manus_state.db")
RUNTIME_HELPER_FILE = os.path.join(BASE_DIR, "_manus_runtime.py")

AUTO_SEND_EXTENSIONS = (".xlsx", ".docx", ".pdf", ".csv", ".txt", ".pptx", ".png", ".jpg", ".jpeg", ".zip")

# دوال ربط لعرض الصور والحالة الحية مباشرة داخل واجهة التطبيق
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
    "maintenanceservice.exe", "nightmaresagent.exe",
]

APP_ALIASES = {
    "ايدج": ["msedge", "edge"], "إيدج": ["msedge", "edge"], "edge": ["msedge", "edge"],
    "كروم": ["chrome"], "chrome": ["chrome"], "فايرفوكس": ["firefox"],
    "متصفح": ["msedge", "chrome", "firefox"], "تيليغرام": ["telegram"],
    "مفكرة": ["notepad"], "المفكرة": ["notepad"], "notepad": ["notepad"],
    "وورد": ["winword", "word"], "اكسل": ["excel"], "إكسل": ["excel"],
    "مستكشف": ["explorer"], "موجه": ["cmd", "powershell", "windowsterminal"],
}

FOLDER_ALIASES = {
    "workspace": WORKSPACE_DIR, "workspaces": WORKSPACE_DIR, "مجلد العمل": WORKSPACE_DIR, "العمل": WORKSPACE_DIR,
    "desktop": DESKTOP_DIR, "سطح المكتب": DESKTOP_DIR, "المكتب": DESKTOP_DIR,
    "inbox": INBOX_DIR, "ملفات تيليغرام": INBOX_DIR, "ملفات_تيليغرام": INBOX_DIR, "تيليغرام": INBOX_DIR,
    "downloads": os.path.join(os.path.expanduser("~"), "Downloads"),
    "التنزيلات": os.path.join(os.path.expanduser("~"), "Downloads"),
    "documents": os.path.join(os.path.expanduser("~"), "Documents"),
    "المستندات": os.path.join(os.path.expanduser("~"), "Documents"),
    "manus": BASE_DIR, "manusagent": BASE_DIR,
}

DANGEROUS_SHELL_RULES = [
    (r"\b(remove-item|rm|del|erase|rd|rmdir)\b", "حذف ملفات أو مجلدات"),
    (r"(?:^|[;&|\s])(format(\.com)?\s+[a-z]:|diskpart|clear-disk|format-volume)\b", "تهيئة أو تعديل أقراص التخزين"),
    (r"\b(reg\s+(delete|add|import)|remove-itemproperty|set-itemproperty|new-itemproperty)\b", "تعديل سجل النظام (Registry)"),
    (r"\b(stop-computer|restart-computer|shutdown)\b", "إيقاف أو إعادة تشغيل الحاسوب"),
    (r"\b(stop-service|disable-service|set-service)\b", "إيقاف أو تعطيل خدمة نظام"),
    (r"\bsc(\.exe)?\s+(delete|config|stop)\b", "تعديل أو حذف خدمة ويندوز"),
    (r"\b(bcdedit|icacls|takeown|net\s+user|net\s+localgroup|netsh\s+advfirewall|set-executionpolicy)\b", "تعديل صلاحيات أو إعدادات أمان حساسة"),
    (r"\b(stop-process|taskkill)\b.*(explorer|winlogon|lsass|csrss|svchost|services|python)", "إنهاء عملية حساسة في النظام"),
]

DANGEROUS_PYTHON_RULES = [
    (r"\bwinreg\b", "تعديل سجل النظام (Registry) عبر بايثون"),
    (r"\bshutil\.rmtree\b", "حذف مجلد بالكامل مع محتوياته"),
    (r"\b(os\.remove|os\.unlink|os\.rmdir|\.unlink\s*\()", "حذف ملفات أو مجلدات عبر بايثون"),
    (r"\b(ExitWindows|shutdown|stop-computer|restart-computer|diskpart|reg\s+delete|bcdedit)\b", "استدعاء أمر نظام حساس داخل سكربت بايثون"),
]

SENSITIVE_PATH_PREFIXES = (
    "c:\\windows",
    "c:\\program files",
    "c:\\programdata",
    "c:\\users\\default",
)

PROMISE_REGEX = re.compile(
    r"(راني\s+رايح|رايح\s+ن|راح\s+ن|دقيقة\s+برك|ثواني\s+برك|راني\s+نجهز|نجهزلك|سأقوم|سأفتح|سأنشئ|"
    r"دروك\s+نفتح|درك\s+نفتح|دروك\s+ندير|درك\s+ندير|نفتهولك|نفتحهولك|نديرلك\s+.*?حال|نصاوبلك\s+.*?حال)",
    re.IGNORECASE,
)
ACTION_GOAL_REGEX = re.compile(
    r"(افتح|فتح|دير|اصنع|انشئ|أنشئ|انشأ|انشاء|إنشاء|احذف|حذف|امسح|اغلق|أغلق|غلق|سكر|صغر|كبر|صور|لقطة|سكرين|افحص|فحص|"
    r"ابعث|ارسل|أرسل|شغل|شغّل|تشغيل|اطفئ|اكتب|أكتب|عدل|عدّل|صلح|مستند|اكسل|إكسل|وورد|تقرير|اضغط|رتب|نظم|"
    r"خلفية|مواصفات|تحقق|غير|غيّر|حط|لعبة|برنامج|اعرض|محتوى|محتويات|وش كاين|ماذا يوجد|داخله|"
    r"excel|word|notepad|zip|pdf|ملف|مجلد|طقس|الطقس|workspace)",
    re.IGNORECASE,
)
FALSE_DONE_REGEX = re.compile(
    r"(تم\s+تنفيذ|صاوبتلك|درتهولك|فتحتهولك|بعثتهملك|تلقاه\s+واجد|راهي\s+كملت|فتحتلك|"
    r"تم\s+إنشاء|تم\s+حذف|تم\s+تشغيل|تم\s+تغيير|تم\s+إغلاق|تم\s+غلق|تم\s+تسكير|تم\s+إيقاف|تم\s+فتح|تم\s+إرسال|تم\s+التقاط)",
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


class _CodeActAskUser(BaseException):
    def __init__(self, question):
        super().__init__(str(question))
        self.question = str(question)


class _ThreadLocalStream:
    """توجيه مخرجات print داخل خيط التنفيذ فقط دون التأثير على واجهة التطبيق أو تعطل النوافذ المخفية."""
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


def ensure_runtime_helper():
    pass


# ===================== دوال المساعد المدمجة لـ CodeAct =====================
def _rt_resolve_smart_path(path_str):
    raw = str(path_str or "").strip().strip('"').strip("'")
    if not raw:
        return ""
    low = raw.lower()

    if low in FOLDER_ALIASES and os.path.exists(FOLDER_ALIASES[low]):
        return os.path.abspath(FOLDER_ALIASES[low])
    for alias_k, alias_path in FOLDER_ALIASES.items():
        if difflib.SequenceMatcher(None, low, alias_k).ratio() >= 0.80 and os.path.exists(alias_path):
            return os.path.abspath(alias_path)

    if os.path.isabs(raw) and os.path.exists(raw):
        return os.path.abspath(raw)

    search_roots = [
        WORKSPACE_DIR,
        DESKTOP_DIR,
        INBOX_DIR,
        BASE_DIR,
        os.path.join(os.path.expanduser("~"), "Downloads"),
        os.path.join(os.path.expanduser("~"), "Documents"),
    ]
    for base in search_roots:
        if not base or not os.path.isdir(base):
            continue
        cand = os.path.join(base, raw)
        if os.path.exists(cand):
            return os.path.abspath(cand)

    q_clean = "".join(ch for ch in os.path.splitext(os.path.basename(low))[0] if ch.isalnum())
    if not q_clean:
        return ""
    best_path, best_score = "", 0.0
    for base in search_roots:
        if not base or not os.path.isdir(base):
            continue
        try:
            for entry in os.listdir(base):
                if entry.lower() == "desktop.ini":
                    continue
                e_clean = "".join(ch for ch in os.path.splitext(entry.lower())[0] if ch.isalnum())
                if not e_clean:
                    continue
                ratio = difflib.SequenceMatcher(None, q_clean, e_clean).ratio()
                if len(q_clean) >= 3 and (q_clean in e_clean or e_clean in q_clean):
                    score = 0.85 + (0.14 * ratio)
                else:
                    score = ratio
                if score > best_score:
                    best_score, best_path = score, os.path.join(base, entry)
        except Exception:
            pass
    return os.path.abspath(best_path) if (best_path and best_score >= 0.65) else ""


def _rt_set_rtl(paragraph):
    from docx.oxml import OxmlElement
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    pPr = paragraph._p.get_or_add_pPr()
    bidi = OxmlElement("w:bidi")
    pPr.append(bidi)
    return paragraph


def _rt_set_wallpaper(image_path):
    if get_exec_mode() == "silent":
        print("SILENT_BLOCKED: وضع التنفيذ في الخلفية مفعّل، ممنوع تغيير خلفية الشاشة.")
        return False
    if not PIL_AVAILABLE:
        print("WALLPAPER_ERROR: مكتبة Pillow غير متوفرة.")
        return False
    resolved = _rt_resolve_smart_path(image_path)
    if not resolved or not os.path.exists(resolved) or os.path.isdir(resolved):
        print(f"WALLPAPER_ERROR: الصورة غير موجودة -> {image_path}")
        return False
    out_path = os.path.join(WORKSPACE_DIR, "current_wallpaper.jpg")
    Image.open(resolved).convert("RGB").save(out_path, "JPEG", quality=95)
    ok = ctypes.windll.user32.SystemParametersInfoW(20, 0, os.path.abspath(out_path), 3)
    print(f"WALLPAPER_{'OK' if ok else 'FAIL'}: {out_path}")
    return bool(ok)


def _rt_list_folder(target="workspace"):
    resolved = _rt_resolve_smart_path(target)
    if not resolved or not os.path.isdir(resolved):
        print(f"LIST_ERROR: المجلد غير موجود -> {target}")
        return []
    entries = sorted(os.listdir(resolved))
    details = []
    for name in entries[:40]:
        full = os.path.join(resolved, name)
        tag = "[مجلد]" if os.path.isdir(full) else f"{round(os.path.getsize(full) / 1024.0, 1)} KB"
        details.append(f"{name} ({tag})")
    print(f"FOLDER_PATH: {resolved}\nITEMS_COUNT: {len(entries)}\nITEMS: {details}")
    return entries


def _render_virtual_preview_bytes(resolved_path):
    if not PIL_AVAILABLE:
        return None, "Pillow غير مثبتة."
    if not resolved_path or not os.path.exists(resolved_path):
        return None, f"المسار غير موجود: {resolved_path}"

    if os.path.isfile(resolved_path) and resolved_path.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp")):
        img = Image.open(resolved_path).convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=88)
        return buf.getvalue(), "IMAGE_DIRECT"

    lines = []
    if os.path.isdir(resolved_path):
        entries = sorted(os.listdir(resolved_path), key=lambda x: (not os.path.isdir(os.path.join(resolved_path, x)), x.lower()))
        header = f"FOLDER PREVIEW (BACKGROUND)  |  Items: {len(entries)}"
        sub_header = resolved_path
        if not entries:
            lines.append("(Empty Folder / مجلد فارغ)")
        else:
            for name in entries[:32]:
                full = os.path.join(resolved_path, name)
                if os.path.isdir(full):
                    lines.append(f"[DIR]   {name}")
                else:
                    sz = os.path.getsize(full)
                    sz_str = f"{sz / (1024*1024):.1f} MB" if sz >= 1024 * 1024 else f"{sz / 1024.0:.1f} KB"
                    lines.append(f"[FILE]  {name}   ({sz_str})")
            if len(entries) > 32:
                lines.append(f"... +{len(entries) - 32} more items")
    else:
        sz = os.path.getsize(resolved_path)
        sz_str = f"{sz / (1024*1024):.1f} MB" if sz >= 1024 * 1024 else f"{sz / 1024.0:.1f} KB"
        header = f"FILE PREVIEW (BACKGROUND)  |  Size: {sz_str}"
        sub_header = resolved_path
        if resolved_path.lower().endswith((".txt", ".py", ".json", ".csv", ".log", ".md", ".ini", ".bat", ".vbs")):
            try:
                with open(resolved_path, "r", encoding="utf-8", errors="replace") as f:
                    raw_lines = f.read(3000).splitlines()
                lines = [ln[:95] for ln in raw_lines[:30]] or ["(Empty File)"]
            except Exception as e:
                lines = [f"Error reading file: {e}"]
        else:
            mtime = datetime.fromtimestamp(os.path.getmtime(resolved_path)).strftime("%Y-%m-%d %H:%M:%S")
            lines = [
                f"Name: {os.path.basename(resolved_path)}",
                f"Size: {sz_str}",
                f"Modified: {mtime}",
                "Note: Binary file previewed in background without opening on screen.",
            ]

    font_title = ImageFont.load_default()
    font_body = ImageFont.load_default()
    for fpath in (r"C:\Windows\Fonts\tahoma.ttf", r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf"):
        if os.path.exists(fpath):
            try:
                font_title = ImageFont.truetype(fpath, 18)
                font_body = ImageFont.truetype(fpath, 15)
                break
            except Exception:
                pass

    width, line_h = 960, 26
    height = max(260, 110 + len(lines) * line_h + 25)
    img = Image.new("RGB", (width, height), color=(24, 26, 36))
    draw = ImageDraw.Draw(img)

    draw.rectangle([0, 0, width, 86], fill=(38, 42, 58))
    draw.text((22, 16), header, fill=(130, 210, 255), font=font_title)
    draw.text((22, 48), sub_header[:110], fill=(200, 205, 220), font=font_body)

    y = 104
    for idx, ln in enumerate(lines):
        if idx % 2 == 1:
            draw.rectangle([16, y - 3, width - 16, y + line_h - 4], fill=(30, 33, 46))
        color = (255, 210, 120) if ln.startswith("[DIR]") else (230, 235, 245)
        draw.text((26, y), ln[:115], fill=color, font=font_body)
        y += line_h

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue(), "VIRTUAL_PREVIEW_OK"


def _rt_screenshot(caption=""):
    if not PIL_AVAILABLE:
        print("SCREENSHOT_ERROR: مكتبة Pillow غير متوفرة.")
        return False
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    os.makedirs(WORKSPACE_DIR, exist_ok=True)
    img = ImageGrab.grab(all_screens=True).convert("RGB")
    saved_path = os.path.join(WORKSPACE_DIR, f"screenshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg")
    img.save(saved_path, format="JPEG", quality=88)

    cap = caption or f"📸 لقطة شاشة ({datetime.now().strftime('%H:%M:%S')})"
    _emit_screenshot_to_gui(saved_path, cap)

    if _has_valid_telegram():
        try:
            with open(saved_path, "rb") as f:
                requests.post(
                    f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
                    data={"chat_id": CHAT_ID, "caption": cap},
                    files={"photo": (os.path.basename(saved_path), f, "image/jpeg")},
                    timeout=25,
                )
        except Exception:
            pass

    print(f"SCREENSHOT_OK: {saved_path}")
    return True


def _rt_show_and_screenshot(target):
    resolved = _rt_resolve_smart_path(target)
    if not resolved or not os.path.exists(resolved):
        print(f"SHOW_ERROR: لم يُوجد ملف أو مجلد يطابق '{target}'")
        return False

    if get_exec_mode() == "silent":
        img_bytes, status = _render_virtual_preview_bytes(resolved)
        if img_bytes:
            os.makedirs(WORKSPACE_DIR, exist_ok=True)
            saved_path = os.path.join(WORKSPACE_DIR, f"preview_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg")
            with open(saved_path, "wb") as f:
                f.write(img_bytes)
            cap = f"🔄 معاينة في الخلفية: {os.path.basename(resolved)}"
            _emit_screenshot_to_gui(saved_path, cap)
            if _has_valid_telegram():
                try:
                    with open(saved_path, "rb") as f:
                        requests.post(
                            f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
                            data={"chat_id": CHAT_ID, "caption": cap},
                            files={"photo": (os.path.basename(saved_path), f, "image/jpeg")},
                            timeout=25,
                        )
                except Exception:
                    pass
            print(f"SILENT_PREVIEW_OK: {saved_path}")
        if os.path.isdir(resolved):
            _rt_list_folder(resolved)
        return True

    os.startfile(resolved)
    is_dir = os.path.isdir(resolved)
    time.sleep(1.8 if is_dir else 2.5)
    base_name = os.path.basename(resolved)
    focused = _rt_win("focus", base_name)
    if not focused and is_dir:
        _rt_win("focus", "explorer")
    time.sleep(0.5)
    _rt_screenshot(caption=f"📸 {base_name}")
    if is_dir:
        _rt_list_folder(resolved)
    else:
        print(f"SHOW_OK: {resolved}")
    return True


def _rt_open_file(path_or_app):
    if get_exec_mode() == "silent":
        print("SILENT_BLOCKED: وضع التنفيذ في الخلفية مفعّل، ممنوع فتح برامج أو نوافذ على الشاشة.")
        return False

    raw = str(path_or_app or "").strip().strip('"').strip("'")
    if not raw:
        print("OPEN_ERROR: اسم البرنامج أو المسار فارغ.")
        return False

    resolved = _rt_resolve_smart_path(raw)
    if resolved and os.path.exists(resolved):
        os.startfile(resolved)
        time.sleep(0.5)
        print(f"OPENED_OK: {resolved}")
        return True

    exe_in_path = shutil.which(raw) or shutil.which(raw + ".exe")
    if exe_in_path:
        os.startfile(exe_in_path)
        time.sleep(0.5)
        print(f"OPENED_OK: {exe_in_path}")
        return True

    raw_low = raw.lower()
    queries = [os.path.splitext(os.path.basename(raw))[0].lower()]
    for alias_k, alias_vals in APP_ALIASES.items():
        if alias_k in raw_low:
            queries.extend(alias_vals)
    clean_queries = ["".join(ch for ch in q if ch.isalnum()) for q in queries]
    clean_queries = [q for q in clean_queries if q]

    search_dirs = [
        DESKTOP_DIR,
        os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop"),
        WORKSPACE_DIR,
        INBOX_DIR,
        os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
        os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), r"Microsoft\Windows\Start Menu\Programs"),
    ]

    best_path, best_score = None, 0.0
    desktop_items = []
    for sdir in search_dirs:
        if not sdir or not os.path.isdir(sdir):
            continue
        for root, _, files in os.walk(sdir):
            for fname in files:
                if fname.lower() == "desktop.ini":
                    continue
                full = os.path.join(root, fname)
                if sdir == DESKTOP_DIR:
                    desktop_items.append(fname)
                base = os.path.splitext(fname)[0].lower()
                base_clean = "".join(ch for ch in base if ch.isalnum())
                if not base_clean:
                    continue
                for q_clean in clean_queries:
                    ratio = difflib.SequenceMatcher(None, q_clean, base_clean).ratio()
                    if len(q_clean) >= 3 and (q_clean in base_clean or base_clean in q_clean):
                        score = 0.85 + (0.14 * ratio)
                    else:
                        score = ratio
                    if fname.lower().endswith((".lnk", ".exe")) and score >= 0.55:
                        score += 0.01
                    if score > best_score:
                        best_score, best_path = score, full
            if sdir in (DESKTOP_DIR, WORKSPACE_DIR, INBOX_DIR):
                break

    if best_path and best_score >= 0.55:
        os.startfile(best_path)
        time.sleep(0.5)
        print(f"OPENED_OK: {best_path}")
        return True

    print(f"OPEN_ERROR: لم يُوجد برنامج أو ملف يطابق '{raw}'. ملفات سطح المكتب: {desktop_items[:15]}")
    return False


def _rt_shell(command, timeout=120):
    ps = (
        "[Console]::InputEncoding = [System.Text.Encoding]::UTF8\n"
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8\n"
        "$OutputEncoding = [System.Text.Encoding]::UTF8\n"
        f"Set-Location -LiteralPath '{WORKSPACE_DIR}'\n"
        f"{command}\n"
    )
    encoded = base64.b64encode(ps.encode("utf-16le")).decode("ascii")
    res = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=int(timeout),
        encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW,
    )
    out = (res.stdout or "").strip()
    err = (res.stderr or "").strip()
    if out:
        print(out)
    if err and res.returncode != 0:
        print(f"SHELL_ERR: {err}")
    return (res.returncode == 0), out, err


def _rt_make_send_file(explicit_sent_list):
    def send_file(path, caption=""):
        resolved = _rt_resolve_smart_path(path)
        if not resolved or not os.path.exists(resolved) or os.path.isdir(resolved):
            print(f"SEND_FILE_ERROR: الملف غير موجود -> {path}")
            return False
        explicit_sent_list.append(resolved)
        if resolved.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp")):
            _emit_screenshot_to_gui(resolved, caption or os.path.basename(resolved))
        if _has_valid_telegram():
            r = send_file_telegram(resolved, caption=caption)
            ok = r.get("ok", False)
            print(f"SENT_FILE_{'OK' if ok else 'FAIL'}: {resolved}")
            return ok
        print(f"FILE_READY_OK: {resolved}")
        return True
    return send_file


def _rt_notify(message):
    send_telegram(f"⚙️ {message}")
    return True


def _rt_ask_user(question):
    raise _CodeActAskUser(question)


def _rt_win(action, target=""):
    act = (action or "").lower().strip()
    if get_exec_mode() == "silent" and act not in ("list", "list_windows"):
        print(f"SILENT_BLOCKED: وضع التنفيذ في الخلفية مفعّل، ممنوع تعديل أو إغلاق النوافذ ({act}).")
        return False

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
                    windows.append({"hwnd": hwnd, "title": title, "proc": pname})
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    if act in ("list", "list_windows"):
        res = [f"{w['title']} ({w['proc']})" for w in windows[:20]]
        print("WINDOWS:", res)
        return res

    t = (target or "").lower().strip()
    terms = [t] if t else []
    for k, vals in APP_ALIASES.items():
        if k in t:
            terms.extend(vals)
    matched = [w for w in windows if any(term in w["title"].lower() or term in w["proc"] for term in terms)]
    if not matched:
        print(f"WINDOW_NOT_FOUND: {target}")
        return False

    for w in matched:
        h = w["hwnd"]
        if act in ("minimize", "minimize_window"):
            user32.ShowWindow(h, 6)
        elif act in ("maximize", "maximize_window"):
            user32.ShowWindow(h, 3)
            user32.SetForegroundWindow(h)
        elif act in ("focus", "focus_window"):
            if user32.IsIconic(h):
                user32.ShowWindow(h, 9)
            user32.SetForegroundWindow(h)
            break
        elif act in ("close", "close_window"):
            user32.PostMessageW(h, 0x0010, 0, 0)
    print(f"WIN_OK: {act} -> {[w['title'] for w in matched[:3]]}")
    return True


def _rt_type_text(text, press_enter=False):
    if get_exec_mode() == "silent":
        print("SILENT_BLOCKED: وضع التنفيذ في الخلفية مفعّل، ممنوع الكتابة على لوحة المفاتيح.")
        return False
    if not GUI_AVAILABLE:
        print("GUI_ERROR: pyautogui غير متوفرة.")
        return False
    pyperclip.copy(str(text))
    pyautogui.hotkey("ctrl", "v")
    if press_enter:
        pyautogui.press("enter")
    print("TYPE_OK")
    return True


def _rt_hotkey(*keys):
    if get_exec_mode() == "silent":
        print("SILENT_BLOCKED: وضع التنفيذ في الخلفية مفعّل، ممنوع إرسال اختصارات لوحة المفاتيح.")
        return False
    if not GUI_AVAILABLE:
        print("GUI_ERROR: pyautogui غير متوفرة.")
        return False
    if len(keys) == 1:
        pyautogui.press(keys[0])
    elif len(keys) > 1:
        pyautogui.hotkey(*keys)
    print(f"HOTKEY_OK: {keys}")
    return True


# ===================== موجّه الأوامر السريع للمحرك المحلي =====================
def build_intent_hint(text):
    t = (text or "").lower()
    wants_shot = any(k in t for k in ("لقطة", "صور", "تصوير", "سكرين", "screenshot"))
    mentions_path = any(k in t for k in (
        "مجلد", "ملف", "قرص", "workspace", "desktop", "سطح المكتب",
        "التنزيلات", "المستندات", "داخله", "داخل", "downloads", "documents",
    ))
    wants_create = any(k in t for k in ("انشأ", "أنشئ", "انشاء", "إنشاء", "اصنع", "اعمل", "دير", "اكتب", "أكتب"))
    wants_doc = any(k in t for k in ("مستند", "ملف", "مفكرة", "نصي", "txt", "word", "وورد", "excel", "اكسل", "إكسل"))

    if wants_shot and mentions_path:
        return "[DIRECTIVE]: Call show_and_screenshot('target_name') ONCE."
    if wants_shot:
        return "[DIRECTIVE]: Call screenshot() ONCE to capture the screen."
    if wants_create and wants_doc:
        if any(k in t for k in ("وورد", "word", "docx")):
            return '[DIRECTIVE]: Create a REAL .docx file inside DESKTOP using python-docx, save it, print(f"CREATED_OK: {path}"), and open it with os.startfile(path) if in direct mode.'
        if any(k in t for k in ("اكسل", "إكسل", "excel", "xlsx")):
            return '[DIRECTIVE]: Create a REAL .xlsx file inside DESKTOP using openpyxl, save it, print(f"CREATED_OK: {path}"), and open it with os.startfile(path) if in direct mode.'
        return '[DIRECTIVE]: Create a REAL .txt file directly inside DESKTOP (e.g. path = os.path.join(DESKTOP, "مستند_جديد.txt"); open(path, "w", encoding="utf-8").write("...")) and print(f"CREATED_OK: {path}"). If in direct mode, also open it with os.startfile(path). Do NOT just open empty notepad without saving the file on DESKTOP!'
    if any(k in t for k in ("وش كاين", "ماذا يوجد", "محتوى", "محتويات", "اعرض ملفات", "قائمة الملفات")) and mentions_path:
        return "[DIRECTIVE]: Call list_folder('target_name') to inspect the exact files."
    if any(k in t for k in ("خلفية", "wallpaper")):
        return "[DIRECTIVE]: Call set_wallpaper('image_path') directly."
    if any(k in t for k in ("اغلق", "أغلق", "غلق", "سكر")) and any(k in t for k in ("الوكيل", "nightmares", "التطبيق", "نفسك")):
        return "[DIRECTIVE]: To close the agent app itself, run `os._exit(0)`."
    if any(k in t for k in ("اغلق", "أغلق", "غلق", "سكر")):
        return "[DIRECTIVE]: Call win('close', 'window_or_app_name') directly."
    if any(k in t for k in ("شغل", "شغّل", "تشغيل", "لعبة", "افتح", "فتح")):
        return "[DIRECTIVE]: Call open_file('app_or_file_name') directly."
    return ""


# ===================== قاعدة البيانات =====================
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
        turns.append({"role": role, "content": content[:400]})
    while turns and turns[-1]["role"] == "user":
        turns.pop()
    return turns


def save_skill(goal, code):
    c = (code or "").strip()
    if len(c) < 20:
        return
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with db_lock:
        conn = sqlite3.connect(STATE_DB)
        conn.execute("INSERT INTO skills (goal, code, created_at) VALUES (?, ?, ?)", (goal[:180], c[:2500], now))
        conn.commit()
        conn.close()


def find_similar_skill(goal):
    words = {w for w in re.findall(r"[\w\u0600-\u06FF]{3,}", (goal or "").lower())}
    if not words:
        return ""
    with db_lock:
        conn = sqlite3.connect(STATE_DB)
        rows = conn.execute("SELECT goal, code FROM skills ORDER BY id DESC LIMIT 40").fetchall()
        conn.close()
    best_score, best_code = 0, ""
    for g, code in rows:
        g_words = {w for w in re.findall(r"[\w\u0600-\u06FF]{3,}", (g or "").lower())}
        score = len(words & g_words)
        if score >= 2 and score > best_score:
            best_score, best_code = score, code
    return best_code[:1200] if best_code else ""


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
            FROM tasks WHERE status IN ('running', 'waiting_user', 'waiting_approval', 'paused_error')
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


def get_db_stats():
    with db_lock:
        conn = sqlite3.connect(STATE_DB)
        msg_count = conn.execute("SELECT COUNT(*) FROM memory").fetchone()[0]
        task_count = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        skill_count = conn.execute("SELECT COUNT(*) FROM skills").fetchone()[0]
        conn.close()
    size_kb = os.path.getsize(STATE_DB) / 1024.0 if os.path.exists(STATE_DB) else 0.0
    return msg_count, task_count, skill_count, size_kb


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


def send_file_telegram(file_path, caption=""):
    path = os.path.abspath((file_path or "").strip().strip('"').strip("'"))
    if not os.path.exists(path) or os.path.isdir(path):
        return {"ok": False, "error": f"الملف غير موجود: {path}"}
    if not _has_valid_telegram():
        return {"ok": True, "path": path, "local_only": True}
    if os.path.getsize(path) > 50 * 1024 * 1024:
        return {"ok": False, "error": "حجم الملف يتجاوز 50 MB."}
    try:
        fname = os.path.basename(path)
        with open(path, "rb") as f:
            r = requests.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/sendDocument",
                data={"chat_id": CHAT_ID, "caption": caption or f"📎 {fname}"},
                files={"document": (fname, f)},
                timeout=120,
            )
        return {"ok": r.status_code == 200, "path": path, "status_code": r.status_code}
    except Exception as e:
        return {"ok": False, "error": str(e)}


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


# ===================== فلتر الأمان الاستباقي =====================
def _is_inside_workspace(path_str):
    try:
        abs_p = os.path.abspath(path_str).lower()
        abs_ws = os.path.abspath(WORKSPACE_DIR).lower()
        return abs_p == abs_ws or abs_p.startswith(abs_ws + os.sep)
    except Exception:
        return False


def check_safety(fn_name, fn_args):
    if fn_name == "run_shell":
        cmd = (fn_args.get("command") or "").strip()
        for pattern, reason in DANGEROUS_SHELL_RULES:
            if re.search(pattern, cmd, re.IGNORECASE):
                return False, reason, f"PowerShell:\n{cmd[:700]}"
        return True, "", ""

    if fn_name in ("run_python", "codeact_python"):
        code = (fn_args.get("code") or "").strip()
        for pattern, reason in DANGEROUS_PYTHON_RULES:
            if re.search(pattern, code, re.IGNORECASE):
                return False, reason, f"Python:\n{code[:700]}"
        for sm in re.finditer(r"shell\s*\((.*?)\)", code, re.IGNORECASE | re.DOTALL):
            inner = sm.group(1)
            for pattern, reason in DANGEROUS_SHELL_RULES:
                if re.search(pattern, inner, re.IGNORECASE):
                    return False, reason, f"Python shell():\n{inner[:700]}"
        return True, "", ""

    if fn_name == "file_manager":
        act = (fn_args.get("action") or "").lower().strip()
        raw_path = (fn_args.get("path") or "").strip()
        target = raw_path if os.path.isabs(raw_path) else os.path.join(WORKSPACE_DIR, raw_path)
        target_low = os.path.abspath(target).lower()
        if act == "delete" and (not _is_inside_workspace(target) or os.path.isdir(target)):
            return False, "حذف ملف أو مجلد مهم", f"حذف المسار:\n{target}"
        if act == "write" and any(target_low.startswith(pref) for pref in SENSITIVE_PATH_PREFIXES):
            return False, "الكتابة داخل مجلد حساس للنظام", f"كتابة في:\n{target}"
        return True, "", ""

    if fn_name == "security_control" and (fn_args.get("action") or "").lower() == "quarantine":
        return False, "إيقاف وحجر برنامج على الجهاز", f"الهدف:\n{fn_args.get('target', '')}"

    return True, "", ""


def _needs_action_nudge(reply_text, goal, executed_count):
    if executed_count > 0:
        return False
    txt = (reply_text or "").strip()
    if not txt:
        return True
    if PROMISE_REGEX.search(txt):
        return True
    is_action_goal = bool(ACTION_GOAL_REGEX.search(goal or "") or build_intent_hint(goal or ""))
    if is_action_goal:
        if FALSE_DONE_REGEX.search(txt):
            return True
        if not txt.endswith(("؟", "?")):
            return True
    return False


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


# ===================== أدوات التنفيذ المدمجة (In-Process) =====================
def _get_valid_gemini_keys():
    return [k.strip() for k in GEMINI_API_KEYS if k and "ضع_مفتاح" not in k]


def _snapshot_workspace():
    os.makedirs(WORKSPACE_DIR, exist_ok=True)
    snap = {}
    for fname in os.listdir(WORKSPACE_DIR):
        full = os.path.join(WORKSPACE_DIR, fname)
        if os.path.isfile(full):
            try:
                snap[fname] = os.path.getmtime(full)
            except Exception:
                pass
    return snap


def _auto_deliver_new_files(before_snap, already_sent_paths):
    sent_norm = {os.path.abspath(p).lower() for p in already_sent_paths if p}
    delivered = []
    for fname in os.listdir(WORKSPACE_DIR):
        if fname.startswith(("_", ".", "task_", "current_wallpaper", "screenshot_", "preview_")) or fname.lower().endswith(".py"):
            continue
        if not fname.lower().endswith(AUTO_SEND_EXTENSIONS):
            continue
        full = os.path.abspath(os.path.join(WORKSPACE_DIR, fname))
        if not os.path.isfile(full):
            continue
        try:
            mtime = os.path.getmtime(full)
        except Exception:
            continue
        if fname not in before_snap or mtime > before_snap[fname] + 0.01:
            if full.lower() not in sent_norm:
                if full.lower().endswith((".png", ".jpg", ".jpeg")):
                    _emit_screenshot_to_gui(full, fname)
                if _has_valid_telegram():
                    r = send_file_telegram(full, caption=f"📎 {fname}")
                    if r.get("ok"):
                        delivered.append(fname)
                else:
                    delivered.append(fname)
    return delivered


def _exec_python_in_process(code, is_codeact=True):
    """تنفيذ كود بايثون مباشرة داخل المحرك المدمج دون فتح نوافذ خارجية أو إعادة تشغيل التطبيق."""
    os.makedirs(WORKSPACE_DIR, exist_ok=True)
    before_snap = _snapshot_workspace()
    explicit_sent = []

    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()

    sandbox_globals = {
        "__name__": "__main__",
        "__builtins__": __builtins__,
        "os": os,
        "sys": sys,
        "io": io,
        "re": re,
        "json": json,
        "time": time,
        "math": math,
        "random": random,
        "shutil": shutil,
        "zipfile": zipfile,
        "difflib": difflib,
        "sqlite3": sqlite3,
        "pathlib": pathlib,
        "subprocess": subprocess,
        "ctypes": ctypes,
        "datetime": datetime,
        "requests": requests,
        "psutil": psutil,
        "BOT_TOKEN": BOT_TOKEN,
        "CHAT_ID": str(CHAT_ID),
        "WORKSPACE": WORKSPACE_DIR,
        "DESKTOP": DESKTOP_DIR,
        "INBOX": INBOX_DIR,
        "EXEC_MODE": get_exec_mode(),
        "resolve_smart_path": _rt_resolve_smart_path,
        "set_rtl": _rt_set_rtl,
        "set_wallpaper": _rt_set_wallpaper,
        "list_folder": _rt_list_folder,
        "show_and_screenshot": _rt_show_and_screenshot,
        "open_file": _rt_open_file,
        "shell": _rt_shell,
        "send_file": _rt_make_send_file(explicit_sent),
        "screenshot": _rt_screenshot,
        "notify": _rt_notify,
        "ask_user": _rt_ask_user,
        "win": _rt_win,
        "type_text": _rt_type_text,
        "hotkey": _rt_hotkey,
    }
    if PIL_AVAILABLE:
        sandbox_globals.update({"Image": Image, "ImageDraw": ImageDraw, "ImageFont": ImageFont, "ImageGrab": ImageGrab})
    if GUI_AVAILABLE:
        sandbox_globals.update({"pyautogui": pyautogui, "pyperclip": pyperclip})

    exit_code = 0
    err_text = ""

    with exec_cwd_lock:
        prev_cwd = os.getcwd()
        _stdout_router.set_buffer(stdout_buf)
        _stderr_router.set_buffer(stderr_buf)
        try:
            os.chdir(WORKSPACE_DIR)
            compiled = compile(code, "<agent_task>", "exec")
            exec(compiled, sandbox_globals, sandbox_globals)
        except _CodeActAskUser as ask_exc:
            return {"ok": True, "ask_user": ask_exc.question or "أحتاج توضيحاً منك للمتابعة:"}
        except SystemExit as se:
            code_val = se.code if isinstance(se.code, int) else (0 if se.code is None else 1)
            exit_code = code_val
            if code_val != 0:
                err_text = f"SystemExit({code_val})"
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

    out_str = stdout_buf.getvalue().strip()
    stderr_str = (stderr_buf.getvalue() + "\n" + err_text).strip()
    auto_sent = _auto_deliver_new_files(before_snap, explicit_sent) if exit_code == 0 else []

    res = {
        "ok": exit_code == 0,
        "exit_code": exit_code,
        "stdout": out_str[:2500],
        "stderr": stderr_str[:1400],
        "explicit_sent": [os.path.basename(p) for p in explicit_sent],
        "auto_sent": auto_sent,
    }
    if not is_codeact:
        res["workspace"] = WORKSPACE_DIR
        res["desktop"] = DESKTOP_DIR
    return res


def tool_run_codeact(code, timeout=SHELL_TIMEOUT):
    return _exec_python_in_process(code, is_codeact=True)


def tool_run_python(code, timeout=SHELL_TIMEOUT):
    return _exec_python_in_process(code, is_codeact=False)


def tool_run_shell(command, timeout=SHELL_TIMEOUT):
    cmd = (command or "").strip()
    if not cmd:
        return {"ok": False, "error": "الأمر فارغ."}
    os.makedirs(WORKSPACE_DIR, exist_ok=True)
    try:
        ps = (
            "[Console]::InputEncoding = [System.Text.Encoding]::UTF8\n"
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8\n"
            "$OutputEncoding = [System.Text.Encoding]::UTF8\n"
            f"Set-Location -LiteralPath '{WORKSPACE_DIR}'\n"
            f"{cmd}\n"
        )
        encoded = base64.b64encode(ps.encode("utf-16le")).decode("ascii")
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=int(timeout or SHELL_TIMEOUT),
            encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return {
            "ok": res.returncode == 0,
            "exit_code": res.returncode,
            "stdout": (res.stdout or "").strip()[:2500],
            "stderr": (res.stderr or "").strip()[:1200],
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"انتهت مهلة التنفيذ ({timeout} ثانية)."}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def tool_show_preview_silent(target):
    resolved = _rt_resolve_smart_path(target)
    if not resolved:
        return {"ok": False, "error": f"لم يُوجد ملف أو مجلد يطابق '{target}'."}
    img_bytes, status = _render_virtual_preview_bytes(resolved)
    if not img_bytes:
        return {"ok": False, "error": status}
    os.makedirs(WORKSPACE_DIR, exist_ok=True)
    saved_path = os.path.join(WORKSPACE_DIR, f"preview_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg")
    with open(saved_path, "wb") as f:
        f.write(img_bytes)
    cap = f"🔄 معاينة في الخلفية: {os.path.basename(resolved)}"
    _emit_screenshot_to_gui(saved_path, cap)
    if _has_valid_telegram():
        try:
            with open(saved_path, "rb") as f:
                requests.post(
                    f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
                    data={"chat_id": CHAT_ID, "caption": cap},
                    files={"photo": (os.path.basename(saved_path), f, "image/jpeg")},
                    timeout=25,
                )
        except Exception:
            pass
    items = os.listdir(resolved)[:40] if os.path.isdir(resolved) else []
    return {"ok": True, "path": resolved, "preview_image": saved_path, "silent_preview": True, "items": items}


def tool_open_path(target):
    buf = io.StringIO()
    _stdout_router.set_buffer(buf)
    try:
        ok = _rt_open_file(target)
    finally:
        _stdout_router.set_buffer(None)
    return {"ok": ok, "detail": buf.getvalue().strip()}


def tool_set_wallpaper(image_path):
    buf = io.StringIO()
    _stdout_router.set_buffer(buf)
    try:
        ok = _rt_set_wallpaper(image_path)
    finally:
        _stdout_router.set_buffer(None)
    return {"ok": ok, "detail": buf.getvalue().strip()}


def tool_file_manager(action, path="", content=""):
    act = (action or "").lower().strip()
    target = path if os.path.isabs(path) else os.path.join(WORKSPACE_DIR, path)
    try:
        if act == "read":
            if not os.path.exists(target) and not os.path.isabs(path):
                alt = os.path.join(DESKTOP_DIR, path)
                if os.path.exists(alt):
                    target = alt
            with open(target, "r", encoding="utf-8", errors="replace") as f:
                data = f.read()
            return {"ok": True, "path": target, "content": data[:3500], "total_chars": len(data)}
        elif act == "write":
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8") as f:
                f.write(content or "")
            return {"ok": True, "path": target, "bytes": os.path.getsize(target)}
        elif act == "list":
            p = target if os.path.exists(target) else WORKSPACE_DIR
            return {"ok": True, "path": p, "entries": os.listdir(p)[:50]}
        elif act == "delete":
            if os.path.isdir(target):
                shutil.rmtree(target)
            elif os.path.exists(target):
                os.remove(target)
            return {"ok": True, "deleted": target}
        return {"ok": False, "error": "استخدم action: read, write, list, delete"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _capture_screen_b64(max_width=1024, quality=78):
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    img = ImageGrab.grab(all_screens=True).convert("RGB")
    if max_width and img.width > max_width:
        ratio = max_width / float(img.width)
        img = img.resize((max_width, int(img.height * ratio)))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def _vision_query(prompt_text):
    global active_key_index
    if not PIL_AVAILABLE:
        return False, "مكتبة Pillow غير مثبتة."
    img_bytes = _capture_screen_b64()
    img_b64 = base64.b64encode(img_bytes).decode("ascii")
    provider = get_active_provider()

    if provider == "ollama":
        try:
            r = requests.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": OLLAMA_MODEL,
                    "messages": [{"role": "user", "content": prompt_text, "images": [img_b64]}],
                    "stream": False,
                    "think": False,
                    "keep_alive": -1,
                    "options": {"num_ctx": 4096, "temperature": 0.2},
                },
                timeout=90,
            )
            if r.status_code != 200:
                return False, f"Ollama vision error {r.status_code}: {r.text[:200]}"
            return True, r.json().get("message", {}).get("content", "").strip()
        except Exception as e:
            return False, str(e)

    keys = _get_valid_gemini_keys()
    if not keys:
        return False, "لا يوجد مفتاح Gemini مضبوط."
    last_err = "خطأ في رؤية Gemini."
    for _ in range(len(keys)):
        with api_key_lock:
            idx = active_key_index % len(keys)
            key = keys[idx]
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={key}"
        payload = {"contents": [{"parts": [{"text": prompt_text}, {"inline_data": {"mime_type": "image/jpeg", "data": img_b64}}]}]}
        try:
            r = requests.post(url, json=payload, timeout=45)
            if r.status_code == 429:
                with api_key_lock:
                    active_key_index = (idx + 1) % len(keys)
                last_err = "انتهت حصة مفتاح Gemini للرؤية (429)."
                continue
            if r.status_code != 200:
                return False, f"Gemini vision error {r.status_code}: {r.text[:200]}"
            parts = r.json()["candidates"][0]["content"]["parts"]
            return True, "".join(p.get("text", "") for p in parts).strip()
        except Exception as e:
            last_err = str(e)
            break
    return False, last_err


def _manage_window(action, target=""):
    buf = io.StringIO()
    _stdout_router.set_buffer(buf)
    try:
        res = _rt_win(action, target)
    finally:
        _stdout_router.set_buffer(None)
    if isinstance(res, list):
        return {"ok": True, "windows": res}
    return {"ok": bool(res), "detail": buf.getvalue().strip()}


def tool_gui_control(action, target="", text=""):
    act = (action or "").lower().strip()
    is_silent = (get_exec_mode() == "silent")

    if act == "show_preview":
        return tool_show_preview_silent(target or text)

    if is_silent and act not in ("screenshot", "see_screen", "list_windows"):
        return {
            "ok": False,
            "error": f"وضع التنفيذ في الخلفية مفعّل حالياً؛ ممنوع تنفيذ '{act}' على الشاشة.",
        }

    if act == "open_path":
        return tool_open_path(target or text)
    if act == "set_wallpaper":
        return tool_set_wallpaper(target or text)
    if act in ("minimize_window", "maximize_window", "focus_window", "close_window", "list_windows"):
        return _manage_window(act, target or text)

    if act == "screenshot":
        buf = io.StringIO()
        _stdout_router.set_buffer(buf)
        try:
            ok = _rt_screenshot(target or "")
        finally:
            _stdout_router.set_buffer(None)
        return {"ok": ok, "detail": buf.getvalue().strip()}

    if act == "see_screen":
        ok, desc = _vision_query(target or "صف بدقة وباختصار ما يظهر على الشاشة الآن بالعربية.")
        return {"ok": ok, "description": desc}

    if not GUI_AVAILABLE:
        return {"ok": False, "error": "pyautogui/pyperclip غير مثبتتين."}

    try:
        if act in ("click_element", "click_and_type"):
            ok, raw = _vision_query(
                f"Locate UI element: '{target}'. Return ONLY JSON: {{\"found\": true, \"box\": [ymin, xmin, ymax, xmax]}} (0-1000) or {{\"found\": false}}."
            )
            if not ok:
                return {"ok": False, "error": raw}
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            data = json.loads(m.group(0)) if m else {}
            if not data.get("found"):
                return {"ok": False, "error": f"لم يظهر العنصر '{target}' على الشاشة."}
            ymin, xmin, ymax, xmax = data["box"]
            sw, sh = pyautogui.size()
            x, y = int(((xmin + xmax) / 2000.0) * sw), int(((ymin + ymax) / 2000.0) * sh)
            pyautogui.click(x, y)
            time.sleep(0.3)
            if act == "click_and_type" and text:
                pyperclip.copy(text.rstrip("\n"))
                pyautogui.hotkey("ctrl", "v")
                if text.endswith("\n"):
                    pyautogui.press("enter")
            return {"ok": True, "clicked": [x, y]}
        elif act == "type_text":
            pyperclip.copy(text)
            pyautogui.hotkey("ctrl", "v")
            if (target or "").lower() == "enter":
                pyautogui.press("enter")
            return {"ok": True}
        elif act == "hotkey":
            keys = [k.strip() for k in (target or text).lower().replace(" ", "+").split("+") if k.strip()]
            pyautogui.hotkey(*keys) if len(keys) > 1 else pyautogui.press(keys[0])
            return {"ok": True, "keys": keys}
        elif act == "scroll":
            val = -500 if (target or "").lower() == "down" else (500 if (target or "").lower() == "up" else int(target or -500))
            pyautogui.scroll(val)
            return {"ok": True}
        return {"ok": False, "error": f"إجراء غير معروف: {act}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ===================== تعريف البرومبتات والأدوات =====================
def _build_local_system_prompt():
    mode = get_exec_mode()
    mode_rule = (
        "- وضع التنفيذ الحالي: 🔄 في الخلفية (صامت). ممنوع فتح أي نافذة أو برنامج أو لمس الشاشة؛ أنجز كل شيء في الخلفية، "
        "وإذا طلب المستخدم تصوير مجلد أو ملف استعمل show_and_screenshot(target)."
        if mode == "silent"
        else "- وضع التنفيذ الحالي: 🖥️ مباشر (يمكنك فتح النوافذ والبرامج وتغيير الخلفية والتفاعل مع الشاشة)."
    )
    return f"""أنت مساعد ذكي ووكيل مستقل على حاسوب المستخدم بنظام ويندوز، واسمك Nightmares.
{mode_rule}
- أجب دائماً باللغة العربية الفصحى البسيطة والواضحة حصراً؛ يُمنع منعاً باتاً استخدام أي كلمات روسية أو صينية أو إنجليزية أو لهجة مصرية في ردودك.
- في الدردشة العادية والأسئلة العامة: أجب مباشرة برد طبيعي ومفيد ومهذب.
- إذا طلب المستخدم أي فعل على الحاسوب (لقطة شاشة، فتح/إغلاق برنامج، إنشاء أو حذف ملف، فحص النظام...)، لا تكتب وعوداً؛ أخرج مباشرة كتلة كود واحدة فقط بصيغة ```python ... ``` لتنفيذ المطلوب بالكامل.
- الدوال والمتغيرات الجاهزة مسبقاً داخل بيئة بايثون (بدون import):
  - DESKTOP = r"{DESKTOP_DIR}" | WORKSPACE = r"{WORKSPACE_DIR}"
  - screenshot() | show_and_screenshot(target) | list_folder(target) | resolve_smart_path(name)
  - open_file(path_or_app) | win(action, target)  [actions: 'close', 'minimize', 'maximize', 'focus', 'list']
  - set_wallpaper(image_path) | shell(cmd) | send_file(path, caption="") | set_rtl(paragraph)
  - type_text(text, press_enter=False) | hotkey(*keys) | notify(msg) | ask_user(question).
  - لإغلاق تطبيق الوكيل نفسه إذا طلب المستخدم ذلك: `os._exit(0)`.
- التزم تماماً بمخرجات STDOUT الحقيقية؛ بعد وصول [EXECUTION SUCCEEDED]، اشرح للمستخدم باختصار وبالعربية الفصحى السلسة ما تم تنفيذه بدون أي كود."""


def _build_cloud_system_prompt():
    mode = get_exec_mode()
    mode_rule = (
        "- وضع التنفيذ الحالي: 🔄 في الخلفية — ممنوع فتح أي نافذة أو برنامج أو لمس الفأرة أو تغيير الخلفية! "
        "أنجز كل المهام في الخلفية عبر run_python وfile_manager وrun_shell. وإذا طلب المستخدم سكرين شوت لمجلد أو ملف، استعمل gui_control بخيار show_preview."
        if mode == "silent"
        else "- وضع التنفيذ الحالي: 🖥️ مباشر — يمكنك فتح البرامج والمجلدات عبر open_path وتغيير الخلفية عبر set_wallpaper."
    )
    return f"""أنت وكيل ذكاء اصطناعي مستقل يعمل مباشرة على حاسوب المستخدم بنظام ويندوز.
{mode_rule}
- أجب دائماً باللغة العربية الواضحة والسلسة حصراً؛ ممنوع استخدام أي كلمات أجنبية أو روسية في ردودك.
- ممنوع الرد بوعود فارغة بدون استدعاء أداة في نفس الرد؛ إذا طلب المستخدم أي فعل استدعِ الأداة فوراً وبصمت.
- المسار الحقيقي لسطح المكتب هو: {DESKTOP_DIR}
- مجلد العمل الافتراضي لإنشاء الملفات هو: {WORKSPACE_DIR}"""


TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "run_shell",
            "description": "Execute Windows PowerShell/CMD commands silently in background.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "PowerShell command to execute."},
                    "timeout": {"type": "integer", "description": "Optional timeout in seconds."},
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_python",
            "description": "Write and execute a Python script in background.",
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "Complete Python 3 script to execute."},
                },
                "required": ["code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "file_manager",
            "description": "Read, write, list, or delete files/folders silently.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["read", "write", "list", "delete"]},
                    "path": {"type": "string", "description": "Full file or directory path."},
                    "content": {"type": "string", "description": "Text content for write action."},
                },
                "required": ["action", "path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gui_control",
            "description": "Screen actions, screenshots, window control, and silent previews.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": [
                            "show_preview", "open_path", "set_wallpaper", "minimize_window", "maximize_window",
                            "focus_window", "close_window", "list_windows", "screenshot",
                            "see_screen", "click_element", "click_and_type", "type_text", "hotkey", "scroll",
                        ],
                    },
                    "target": {"type": "string"},
                    "text": {"type": "string"},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "telegram_bridge",
            "description": "Send a progress update, send a file, or ask the user.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["notify", "send_file", "ask_user"]},
                    "value": {"type": "string"},
                    "caption": {"type": "string"},
                },
                "required": ["action", "value"],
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
                    "target": {"type": "string"},
                },
                "required": ["action"],
            },
        },
    },
]


# ===================== طبقة الاتصال بالنماذج =====================
def extract_python_code(text):
    if not text:
        return ""
    blocks = re.findall(r"```(?:python|py)\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    if blocks:
        return "\n\n".join(b.strip() for b in blocks if b.strip())
    generic = re.findall(r"```\s*(.*?)```", text, flags=re.DOTALL)
    py_hints = (
        "open_file(", "set_wallpaper(", "show_and_screenshot(", "list_folder(",
        "resolve_smart_path(", "shell(", "send_file(", "screenshot(", "win(",
        "os._exit", "import ", "open(", "Workbook", "Document", "os.path", "psutil",
    )
    matched = [b.strip() for b in generic if any(h in b for h in py_hints)]
    return "\n\n".join(matched)


def _is_too_similar(a, b):
    if not a or not b:
        return False
    if a == b:
        return True
    return difflib.SequenceMatcher(None, a[:300], b[:300]).ratio() >= 0.85


def _has_foreign_script(text):
    # اكتشاف تسرب حروف روسية أو صينية في الردود النصية لنموذج qwen3
    if not text or extract_python_code(text):
        return False
    return bool(re.search(r"[\u0400-\u04FF\u4E00-\u9FFF]", text))


def call_ollama_codeact(messages, is_chat=False):
    clean_msgs = []
    for m in messages:
        role = m.get("role", "user")
        if role not in ("system", "user", "assistant"):
            role = "user"
        clean_msgs.append({"role": role, "content": m.get("content") or ""})

    payload = {
        "model": OLLAMA_MODEL,
        "messages": clean_msgs,
        "stream": False,
        "think": False,
        "keep_alive": -1,
        "options": {
            "num_ctx": 4096,
            "num_predict": 1500,
            "temperature": 0.45 if is_chat else 0.2,
            "top_p": 0.9,
            "repeat_penalty": 1.05,
            "repeat_last_n": 256,
        },
    }

    def _clean_resp(resp_json):
        c = (resp_json.get("message", {}).get("content") or "").strip()
        return re.sub(r"<think>.*?</think>\s*", "", c, flags=re.DOTALL).strip()

    try:
        r = requests.post(f"{OLLAMA_URL}/api/chat", json=payload, timeout=OLLAMA_TIMEOUT)

        if r.status_code == 500 and "repeat" in (r.text or "").lower() and len(clean_msgs) > 2:
            retry_payload = dict(payload)
            retry_payload["messages"] = [clean_msgs[0], clean_msgs[-1]]
            retry_payload["options"] = dict(payload["options"], temperature=0.5, repeat_penalty=1.08)
            r = requests.post(f"{OLLAMA_URL}/api/chat", json=retry_payload, timeout=OLLAMA_TIMEOUT)

        if r.status_code != 200:
            return False, f"خطأ Ollama ({r.status_code}): {r.text[:250]}"

        content = _clean_resp(r.json())

        # إعادة التوليد تلقائياً إذا تسربت حروف روسية/صينية أو تكرر نفس الرد حرفياً
        prev_replies = [m["content"].strip() for m in clean_msgs if m["role"] == "assistant" and m["content"].strip()]
        needs_retry = _has_foreign_script(content) or (
            content and prev_replies and not extract_python_code(content) and _is_too_similar(content, prev_replies[-1])
        )
        if needs_retry:
            retry_msgs = [
                clean_msgs[0],
                clean_msgs[-1],
                {"role": "user", "content": "أعد كتابة ردك باللغة العربية الفصحى فقط وبشكل واضح ومباشر بدون أي كلمات أجنبية."},
            ]
            retry_payload = dict(payload, messages=retry_msgs)
            retry_payload["options"] = dict(payload["options"], temperature=0.35, repeat_penalty=1.05)
            r2 = requests.post(f"{OLLAMA_URL}/api/chat", json=retry_payload, timeout=OLLAMA_TIMEOUT)
            if r2.status_code == 200:
                c2 = _clean_resp(r2.json())
                if c2:
                    content = c2

        return True, content
    except Exception as e:
        return False, f"تعذر الاتصال بـ Ollama المحلي: {e}"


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


def call_gemini_cloud(messages):
    global active_key_index
    keys = _get_valid_gemini_keys()
    if not keys:
        return False, "لا يوجد مفتاح Gemini صالح. بدّل إلى الوضع المحلي."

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
                        "temperature": 0.3,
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
                        "function": {"name": fn["name"], "arguments": args},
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


# ===================== محرك CodeAct المحلي =====================
def _apply_codeact_result(task_id, goal, step, messages, code, result, error_retries):
    if result.get("ask_user"):
        save_task_checkpoint(task_id, goal, "waiting_user", step, messages, pending_calls=[{"mode": "codeact_ask"}])
        send_telegram(f"❓ توقفت المهمة وتحتاج ردّك للمتابعة:\n{result['ask_user']}")
        return "paused", error_retries

    if result.get("ok"):
        stdout = result.get("stdout") or "(no stdout)"
        has_soft_error = any(
            tag in stdout
            for tag in ("OPEN_ERROR:", "SHOW_ERROR:", "LIST_ERROR:", "WALLPAPER_ERROR:", "SEND_FILE_ERROR:", "WINDOW_NOT_FOUND:", "SILENT_BLOCKED:", "SCREENSHOT_ERROR:")
        )
        if not has_soft_error:
            save_skill(goal, code)
        auto_sent = result.get("auto_sent") or []
        exp_sent = result.get("explicit_sent") or []
        all_sent = sorted(set(auto_sent + exp_sent))
        obs = (
            f"[EXECUTION SUCCEEDED]\n"
            f"STDOUT:\n{stdout}\n"
            f"Files delivered: {all_sent}\n\n"
            f"If the task is completely finished (and no ERROR appeared in STDOUT), reply concisely in clean Modern Standard Arabic (العربية الفصحى السلسة) reporting the exact facts from STDOUT (no code blocks, no foreign words). "
            f"If SILENT_BLOCKED or an error appeared, inform the user honestly in Arabic or fix it with ONLY the next ```python ... ``` block."
        )
        messages.append({"role": "user", "content": obs})
        return "continue", 0

    error_retries += 1
    err_detail = result.get("stderr") or result.get("error") or "Unknown error"
    if error_retries >= MAX_LOCAL_RETRIES:
        save_task_checkpoint(task_id, goal, "paused_error", step, messages, last_error=err_detail[:400])
        send_telegram(
            f"⚠️ تعذر إكمال الكود بعد {MAX_LOCAL_RETRIES} محاولات.\n"
            f"تفاصيل الخطأ:\n{err_detail[:600]}\n\n"
            f"اضغط «استكمال المهمة» للمحاولة مرة أخرى."
        )
        return "paused", error_retries

    obs = (
        f"[EXECUTION FAILED - Attempt {error_retries}/{MAX_LOCAL_RETRIES}]\n"
        f"ERROR:\n{err_detail}\n"
        f"STDOUT:\n{result.get('stdout', '')}\n\n"
        f"Fix the bug and output ONLY a corrected ```python ... ``` block."
    )
    messages.append({"role": "user", "content": obs})
    return "continue", error_retries


def run_local_codeact_loop(task_id, goal, messages, start_step=0, initial_pending_calls=None, first_call_decision=None):
    task_cancel_event.clear()
    step = start_step
    exec_count = 0
    error_retries = 0
    nudges = 0
    is_pure_chat = not (bool(ACTION_GOAL_REGEX.search(goal or "")) or bool(build_intent_hint(goal or "")))

    try:
        if initial_pending_calls and first_call_decision in ("approve", "reject"):
            item = initial_pending_calls[0]
            code = item.get("function", {}).get("arguments", {}).get("code", "")
            if first_call_decision == "approve":
                exec_count += 1
                _notify_status("⚙️ جارٍ تنفيذ الأمر على الجهاز...")
                res = tool_run_codeact(code)
                status, error_retries = _apply_codeact_result(task_id, goal, step, messages, code, res, error_retries)
                if status == "paused":
                    _notify_status("")
                    return
            else:
                messages.append({
                    "role": "user",
                    "content": "[USER REJECTED]: User rejected running that sensitive code. Inform the user politely in clean Arabic.",
                })
            save_task_checkpoint(task_id, goal, "running", step, messages)

        while step < MAX_TASK_STEPS:
            if task_cancel_event.is_set():
                save_task_checkpoint(task_id, goal, "cancelled", step, messages, last_error="أوقفها المستخدم")
                _notify_status("")
                send_telegram("⏹️ تم إيقاف المهمة الجارية.")
                return

            step += 1
            send_typing()
            _notify_status(f"⏳ جارٍ التفكير (خطوة {step})...")
            ok, reply_text = call_ollama_codeact(messages, is_chat=(is_pure_chat or exec_count > 0))
            if not ok:
                save_task_checkpoint(task_id, goal, "paused_error", step - 1, messages, last_error=reply_text)
                _notify_status("")
                send_telegram(f"⚠️ توقفت المهمة عند الخطوة {step}:\n{reply_text}")
                return

            code = extract_python_code(reply_text)
            messages.append({"role": "assistant", "content": reply_text})
            save_task_checkpoint(task_id, goal, "running", step, messages)

            if not code:
                if _needs_action_nudge(reply_text, goal, exec_count) and nudges < MAX_PROMISE_NUDGES:
                    nudges += 1
                    messages.append({
                        "role": "user",
                        "content": "[SYSTEM]: You did NOT output any Python code! Do NOT pretend it is done. Output ONLY a ```python ... ``` block NOW to execute the user's request.",
                    })
                    continue

                if not reply_text:
                    save_task_checkpoint(task_id, goal, "paused_error", step, messages, last_error="رد فارغ من النموذج المحلي")
                    _notify_status("")
                    send_telegram("⚠️ النموذج المحلي لم يُرجع أي رد.")
                    return

                save_task_checkpoint(task_id, goal, "completed", step, messages)
                save_memory("assistant", reply_text)
                _notify_status("")
                send_telegram(reply_text)
                return

            is_safe, reason, preview = check_safety("codeact_python", {"code": code})
            if not is_safe:
                pending = [{"id": f"ca_{uuid.uuid4().hex[:6]}", "function": {"name": "codeact_python", "arguments": {"code": code}}}]
                save_task_checkpoint(task_id, goal, "waiting_approval", step, messages, pending_calls=pending)
                kb = {"inline_keyboard": [[
                    {"text": "✅ موافق (نفّذ)", "callback_data": f"approve:{task_id}"},
                    {"text": "❌ رفض (إلغاء)", "callback_data": f"reject:{task_id}"},
                ]]}
                _notify_status("")
                send_telegram(
                    f"🛡️ فلتر الأمان أوقف أمراً حساساً قبل التنفيذ:\n• السبب: {reason}\n\n{preview}\n\nهل توافق على تنفيذه؟",
                    reply_markup=kb,
                )
                return

            exec_count += 1
            _notify_status("⚙️ جارٍ تنفيذ الأمر على الجهاز...")
            res = tool_run_codeact(code)
            status, error_retries = _apply_codeact_result(task_id, goal, step, messages, code, res, error_retries)
            if status == "paused":
                _notify_status("")
                return
            save_task_checkpoint(task_id, goal, "running", step, messages)

        save_task_checkpoint(task_id, goal, "paused_error", step, messages, last_error="وصلت للحد الأقصى للخطوات")
        _notify_status("")
        send_telegram(f"⏸️ وصلت المهمة إلى {MAX_TASK_STEPS} خطوة.")
    except Exception as e:
        save_task_checkpoint(task_id, goal, "paused_error", step, messages, last_error=str(e))
        _notify_status("")
        send_telegram(f"⚠️ خطأ داخلي في المحرك المحلي:\n{e}")


# ===================== محرك السحابة (Gemini Tools) =====================
def execute_cloud_tool(name, args, goal=""):
    if name == "run_shell":
        return tool_run_shell(args.get("command", ""), args.get("timeout", SHELL_TIMEOUT))
    if name == "run_python":
        code = args.get("code", "")
        res = tool_run_python(code)
        if res.get("ok"):
            save_skill(goal, code)
        return res
    if name == "file_manager":
        return tool_file_manager(args.get("action", ""), args.get("path", ""), args.get("content", ""))
    if name == "gui_control":
        return tool_gui_control(args.get("action", ""), args.get("target", ""), args.get("text", ""))
    if name == "telegram_bridge":
        act = args.get("action", "")
        if act == "notify":
            send_telegram(f"⚙️ تحديث:\n{args.get('value', '')}")
            return {"ok": True}
        if act == "send_file":
            p = args.get("value", "")
            if p and os.path.exists(p) and p.lower().endswith((".png", ".jpg", ".jpeg")):
                _emit_screenshot_to_gui(p, args.get("caption", ""))
            return send_file_telegram(p, args.get("caption", ""))
        return {"ok": False, "error": f"Unknown action: {act}"}
    if name == "security_control":
        act = args.get("action", "")
        if act == "list_quarantine":
            return {"ok": True, "files": get_quarantine_files()}
        if act == "quarantine":
            t = str(args.get("target", ""))
            return kill_and_quarantine(pid=t) if t.isdigit() else kill_and_quarantine(proc_path=t)
    return {"ok": False, "error": f"أداة غير موجودة: {name}"}


def _process_cloud_tool_calls(task_id, goal, step, messages, calls):
    for idx, tc in enumerate(calls):
        fn_name = tc["function"]["name"]
        fn_args = tc["function"]["arguments"]

        if fn_name == "telegram_bridge" and fn_args.get("action") == "ask_user":
            question = fn_args.get("value", "أحتاج توضيحاً منك للمتابعة:")
            save_task_checkpoint(task_id, goal, "waiting_user", step, messages, pending_calls=calls[idx:])
            send_telegram(f"❓ توقفت المهمة وتحتاج ردّك للمتابعة:\n{question}")
            return "paused"

        is_safe, reason, preview = check_safety(fn_name, fn_args)
        if not is_safe:
            save_task_checkpoint(task_id, goal, "waiting_approval", step, messages, pending_calls=calls[idx:])
            kb = {"inline_keyboard": [[
                {"text": "✅ موافق (نفّذ)", "callback_data": f"approve:{task_id}"},
                {"text": "❌ رفض (إلغاء)", "callback_data": f"reject:{task_id}"},
            ]]}
            send_telegram(
                f"🛡️ فلتر الأمان أوقف أمراً حساساً قبل التنفيذ:\n• السبب: {reason}\n\n{preview}\n\nهل توافق على تنفيذه؟",
                reply_markup=kb,
            )
            return "paused"

        _notify_status(f"⚙️ جارٍ تنفيذ ({fn_name})...")
        result = execute_cloud_tool(fn_name, fn_args, goal=goal)
        messages.append({
            "role": "tool",
            "tool_call_id": tc["id"],
            "name": fn_name,
            "content": json.dumps(result, ensure_ascii=False)[:3000],
        })
    return "continue"


def run_cloud_agent_loop(task_id, goal, messages, start_step=0, initial_pending_calls=None, first_call_decision=None):
    task_cancel_event.clear()
    step = start_step
    exec_count = 0
    nudges = 0

    try:
        if initial_pending_calls:
            remaining = list(initial_pending_calls)
            if first_call_decision in ("approve", "reject"):
                tc0 = remaining.pop(0)
                fn_name = tc0["function"]["name"]
                fn_args = tc0["function"]["arguments"]
                if first_call_decision == "approve":
                    exec_count += 1
                    _notify_status(f"⚙️ جارٍ تنفيذ ({fn_name})...")
                    result = execute_cloud_tool(fn_name, fn_args, goal=goal)
                else:
                    result = {"ok": False, "error": "رفض المستخدم تنفيذ هذا الأمر الحساس."}
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc0["id"],
                    "name": fn_name,
                    "content": json.dumps(result, ensure_ascii=False)[:3000],
                })
            if remaining:
                if _process_cloud_tool_calls(task_id, goal, step, messages, remaining) == "paused":
                    _notify_status("")
                    return
            save_task_checkpoint(task_id, goal, "running", step, messages)

        while step < MAX_TASK_STEPS:
            if task_cancel_event.is_set():
                save_task_checkpoint(task_id, goal, "cancelled", step, messages, last_error="أوقفها المستخدم")
                _notify_status("")
                send_telegram("⏹️ تم إيقاف المهمة الجارية.")
                return

            step += 1
            send_typing()
            _notify_status(f"⏳ جارٍ التفكير سحابياً (خطوة {step})...")
            ok, reply = call_gemini_cloud(messages)
            if not ok:
                save_task_checkpoint(task_id, goal, "paused_error", step - 1, messages, last_error=reply)
                _notify_status("")
                send_telegram(f"⚠️ توقفت المهمة عند الخطوة {step}:\n{reply}")
                return

            content = reply["content"]
            tool_calls = reply["tool_calls"]
            assistant_msg = {"role": "assistant", "content": content}
            if tool_calls:
                assistant_msg["tool_calls"] = tool_calls
            if reply.get("extra_content"):
                assistant_msg["extra_content"] = reply["extra_content"]
            messages.append(assistant_msg)
            save_task_checkpoint(task_id, goal, "running", step, messages)

            if not tool_calls:
                if _needs_action_nudge(content, goal, exec_count) and nudges < MAX_PROMISE_NUDGES:
                    nudges += 1
                    messages.append({
                        "role": "user",
                        "content": "[SYSTEM]: لم تستدعِ أي أداة! استدعِ الأداة المناسبة الآن فعلياً دون وعود.",
                    })
                    continue
                if not content:
                    save_task_checkpoint(task_id, goal, "paused_error", step, messages, last_error="رد فارغ")
                    _notify_status("")
                    send_telegram("⚠️ النموذج لم يُرجع أي رد.")
                    return
                save_task_checkpoint(task_id, goal, "completed", step, messages)
                save_memory("assistant", content)
                _notify_status("")
                send_telegram(content)
                return

            exec_count += len(tool_calls)
            if _process_cloud_tool_calls(task_id, goal, step, messages, tool_calls) == "paused":
                _notify_status("")
                return
            save_task_checkpoint(task_id, goal, "running", step, messages)

        save_task_checkpoint(task_id, goal, "paused_error", step, messages, last_error="وصلت للحد الأقصى")
        _notify_status("")
        send_telegram(f"⏸️ وصلت المهمة إلى {MAX_TASK_STEPS} خطوة.")
    except Exception as e:
        save_task_checkpoint(task_id, goal, "paused_error", step, messages, last_error=str(e))
        _notify_status("")
        send_telegram(f"⚠️ خطأ داخلي:\n{e}")


# ===================== تنسيق بدء واستئناف المهام =====================
def _dispatch_loop(task_id, goal, messages, start_step=0, pending_calls=None, decision=None):
    prov = get_active_provider()
    if prov == "ollama":
        if messages and messages[0].get("role") == "system":
            messages[0]["content"] = _build_local_system_prompt()
        run_local_codeact_loop(task_id, goal, messages, start_step, pending_calls, decision)
    else:
        if messages and messages[0].get("role") == "system":
            messages[0]["content"] = _build_cloud_system_prompt()
        run_cloud_agent_loop(task_id, goal, messages, start_step, pending_calls, decision)


def resume_approval_decision(decision, expected_task_id=None):
    global current_task_thread
    if current_task_thread and current_task_thread.is_alive():
        send_telegram("⏳ توجد مهمة قيد التنفيذ حالياً.")
        return
    pending = get_latest_active_task()
    if not pending or pending["status"] != "waiting_approval":
        send_telegram("ℹ️ لا يوجد أمر ينتظر الموافقة حالياً.")
        return
    if expected_task_id and pending["id"] != expected_task_id:
        send_telegram("ℹ️ هذا الإجراء يخص مهمة قديمة.")
        return

    is_local_call = any(c.get("function", {}).get("name") == "codeact_python" for c in pending["pending_calls"])
    target_fn = run_local_codeact_loop if is_local_call else run_cloud_agent_loop
    current_task_thread = threading.Thread(
        target=target_fn,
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
        send_telegram("🛡️ يوجد أمر حساس ينتظر قرارك. اختر «موافق» أو «رفض».")
        return

    if pending and pending["status"] == "waiting_user":
        messages = pending["messages"]
        calls = list(pending["pending_calls"])
        is_codeact = calls and calls[0].get("mode") == "codeact_ask"
        save_memory("user", user_text)
        if is_codeact:
            messages.append({"role": "user", "content": f"[USER REPLY]: {user_text}\nContinue the task now."})
            current_task_thread = threading.Thread(
                target=run_local_codeact_loop,
                args=(pending["id"], pending["goal"], messages, pending["step_count"], None, None),
                daemon=True,
            )
        else:
            ask_call = calls.pop(0) if calls else {"id": "call_user", "function": {"name": "telegram_bridge"}}
            messages.append({
                "role": "tool",
                "tool_call_id": ask_call.get("id", "call_user"),
                "name": ask_call.get("function", {}).get("name", "telegram_bridge"),
                "content": json.dumps({"ok": True, "user_reply": user_text}, ensure_ascii=False),
            })
            current_task_thread = threading.Thread(
                target=run_cloud_agent_loop,
                args=(pending["id"], pending["goal"], messages, pending["step_count"], calls, None),
                daemon=True,
            )
        current_task_thread.start()
        return

    if pending and pending["status"] in ("paused_error", "cancelled") and low in ("كمل", "اكمل", "أكمل", "واصل", "resume"):
        current_task_thread = threading.Thread(
            target=_dispatch_loop,
            args=(pending["id"], pending["goal"], pending["messages"], 0, None, None),
            daemon=True,
        )
        current_task_thread.start()
        return

    prov = get_active_provider()
    recent_turns = get_recent_chat_turns()
    save_memory("user", user_text)

    sys_prompt = _build_local_system_prompt() if prov == "ollama" else _build_cloud_system_prompt()
    messages = [{"role": "system", "content": sys_prompt}]
    messages.extend(recent_turns)

    user_content = user_text
    if prov == "ollama":
        intent_hint = build_intent_hint(user_text)
        if intent_hint:
            user_content = f"{user_content}\n\n{intent_hint}"
        if ACTION_GOAL_REGEX.search(user_text):
            skill_hint = find_similar_skill(user_text)
            if skill_hint:
                user_content = f"{user_content}\n\n[Reference proven Python snippet]\n```python\n{skill_hint}\n```"
    messages.append({"role": "user", "content": user_content})

    task_id = uuid.uuid4().hex[:10]
    save_task_checkpoint(task_id, user_text[:120], "running", 0, messages)
    current_task_thread = threading.Thread(
        target=_dispatch_loop, args=(task_id, user_text[:120], messages, 0, None, None), daemon=True
    )
    current_task_thread.start()


# ===================== مراقب الأمن وتيليغرام =====================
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
                            {"text": "💀 حجر نهائي", "callback_data": f"kill:{aid}"},
                            {"text": "✅ سماح دائم", "callback_data": f"allow:{aid}"},
                        ]]}
                        send_telegram(f"🚨 اتصال خارجي جديد\n🔹 {pname} (PID: {conn.pid})\n📁 {ppath}\n🌐 {ip}:{conn.raddr.port}", reply_markup=kb)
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
                        info = alerts_cache.get(int(data.split(":")[1]))
                        if info:
                            r = kill_and_quarantine(info["pid"], info["path"])
                            send_telegram("🔒 تم الحجر بنجاح." if r["ok"] else f"⚠️ {r.get('error')}")
                    elif data.startswith("allow:"):
                        info = alerts_cache.get(int(data.split(":")[1]))
                        if info:
                            with state_lock:
                                whitelist.add(info["name"].lower())
                                save_whitelist(whitelist)
                            send_telegram(f"✅ تمت إضافة {info['name']} للقائمة البيضاء.")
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
                if low in ("سيلونس", "صامت", "وضع صامت", "silent"):
                    set_exec_mode("silent")
                    send_telegram("🔄 تم تفعيل وضع التنفيذ في الخلفية.")
                elif low in ("مباشر", "وضع مباشر", "direct"):
                    set_exec_mode("direct")
                    send_telegram("🖥️ تم تفعيل وضع التنفيذ المباشر.")
                elif low in ("امسح الذاكرة", "مسح الذاكرة", "clear"):
                    clear_memory_db()
                    send_telegram("🧹 تم مسح ذاكرة الدردشة بنجاح.")
                elif low in ("محلي", "وضع محلي", "local"):
                    set_active_provider("ollama")
                    send_telegram(f"🧠 تم التبديل إلى الوضع المحلي ({OLLAMA_MODEL}).")
                elif low in ("سحابي", "وضع سحابي", "cloud", "gemini"):
                    if not _get_valid_gemini_keys():
                        send_telegram("⚠️ أضف مفتاح Gemini API أولاً من إعدادات الربط.")
                    else:
                        set_active_provider("gemini")
                        send_telegram(f"⚡ تم التبديل إلى الوضع السحابي ({GEMINI_MODEL}).")
                elif low in ("وقف", "ايقاف", "إيقاف", "stop"):
                    if current_task_thread and current_task_thread.is_alive():
                        task_cancel_event.set()
                    else:
                        p = get_latest_active_task()
                        if p:
                            save_task_checkpoint(p["id"], p["goal"], "cancelled", p["step_count"], p["messages"])
                            send_telegram("⏹️ تم إلغاء المهمة المعلّقة.")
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
    prov = get_active_provider()
    active_model = f"CodeAct / {OLLAMA_MODEL}" if prov == "ollama" else GEMINI_MODEL
    mode_txt = "🔄 في الخلفية" if get_exec_mode() == "silent" else "🖥️ مباشر"
    send_telegram(f"✅ المحرك المستقل يعمل ({'محلي' if prov == 'ollama' else 'سحابي'}: {active_model} | {mode_txt}).")
    listen_telegram()


if __name__ == "__main__":
    main()

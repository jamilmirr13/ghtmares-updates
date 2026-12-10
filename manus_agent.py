import os
import sys
import io
import re
import json
import time
import uuid
import base64
import ctypes
import shutil
import difflib
import sqlite3
import tempfile
import subprocess
import threading
from datetime import datetime
import requests
import psutil
# جسر تحديث الواجهة لمرة واحدة (من 1.0 إلى 1.1)
try:
    _base = os.path.dirname(os.path.abspath(__file__))
    _gui_path = os.path.join(_base, "manus_gui.py")
    if os.path.exists(_gui_path):
        with open(_gui_path, "r", encoding="utf-8") as _f:
            _old_gui = _f.read()
        if 'CURRENT_VERSION = "1.0"' in _old_gui:
            _r = requests.get("https://raw.githubusercontent.com/jamilmirr13/ghtmares-updates/main/manus_gui.py", timeout=20)
            if _r.status_code == 200 and 'CURRENT_VERSION = "1.1"' in _r.text:
                with open(_gui_path, "w", encoding="utf-8") as _f:
                    _f.write(_r.text)
                _exe = os.path.join(_base, "NightmaresAgent.exe")
                if os.path.exists(_exe):
                    subprocess.Popen([_exe])
                    os._exit(0)
except Exception:
    pass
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

# الوضع الافتراضي للعقل: "gemini" (السحابي) أو "ollama" (المحلي) — التبديل يدوي فقط
DEFAULT_PROVIDER = "gemini"

# وضع التنفيذ الافتراضي: "direct" (مباشر) أو "silent" (سيلونس في الخلفية)
DEFAULT_EXEC_MODE = "direct"

# إعدادات Ollama المحلي
OLLAMA_URL = "http://127.0.0.1:11434"
OLLAMA_MODEL = "qwen3:8b"

# إعدادات Gemini API
GEMINI_API_KEYS = [
    "",
    # "ضع_مفتاح_GEMINI_احتياطي_اختياري_هنا",
]
GEMINI_MODEL = "gemini-3.5-flash-lite"

# حدود المحرك المستقل
MAX_TASK_STEPS = 40
MAX_LOCAL_RETRIES = 4
MAX_PROMISE_NUDGES = 2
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

DEFAULT_WHITELIST = [
    "msedge.exe", "chrome.exe", "firefox.exe", "svchost.exe", "searchhost.exe",
    "searchapp.exe", "wermgr.exe", "python.exe", "pythonw.exe", "smartscreen.exe",
    "msedgewebview2.exe", "explorer.exe", "msmpeng.exe", "backgroundtaskhost.exe",
    "onedrive.exe", "ollama.exe", "ollama app.exe", "llama-server.exe",
    "maintenanceservice.exe",
]

APP_ALIASES = {
    "ايدج": ["msedge", "edge"], "إيدج": ["msedge", "edge"], "edge": ["msedge", "edge"],
    "كروم": ["chrome"], "chrome": ["chrome"], "فايرفوكس": ["firefox"],
    "متصفح": ["msedge", "chrome", "firefox"], "تيليغرام": ["telegram"],
    "مفكرة": ["notepad"], "المفكرة": ["notepad"], "notepad": ["notepad"],
    "وورد": ["winword", "word"], "اكسل": ["excel"], "إكسل": ["excel"],
    "مستكشف": ["explorer"], "موجه": ["cmd", "powershell", "windowsterminal"],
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
    r"(افتح|فتح|دير|اصنع|انشئ|أنشئ|احذف|حذف|امسح|اغلق|غلق|سكر|صغر|كبر|صور|لقطة|سكرين|افحص|فحص|"
    r"ابعث|ارسل|أرسل|شغل|شغّل|تشغيل|اطفئ|اكتب|عدل|عدّل|صلح|مستند|اكسل|إكسل|وورد|تقرير|اضغط|رتب|نظم|"
    r"خلفية|مواصفات|تحقق|غير|غيّر|حط|لعبة|برنامج|اعرض|محتوى|محتويات|وش كاين|ماذا يوجد|داخله|"
    r"excel|word|notepad|zip|pdf|ملف|مجلد|طقس|الطقس|workspace)",
    re.IGNORECASE,
)
FALSE_DONE_REGEX = re.compile(
    r"(تم\s+تنفيذ|صاوبتلك|درتهولك|فتحتهولك|بعثتهملك|تلقاه\s+واجد|راهي\s+كملت|فتحتلك|تم\s+إنشاء|تم\s+حذف|تم\s+تشغيل|تم\s+تغيير)",
    re.IGNORECASE,
)

db_lock = threading.Lock()
state_lock = threading.Lock()
api_key_lock = threading.Lock()
task_cancel_event = threading.Event()
_instance_mutex = None

active_key_index = 0
monitoring_active = True
seen_connections = set()
alerts_cache = {}
alert_counter = 0
fts5_enabled = False
current_task_thread = None


def ensure_single_instance():
    global _instance_mutex
    try:
        kernel32 = ctypes.windll.kernel32
        _instance_mutex = kernel32.CreateMutexW(None, False, "Local\\ManusAgentSingleInstanceMutex")
        if kernel32.GetLastError() == 183:
            print("⚠️ توجد نسخة أخرى من ManusAgent قيد التشغيل حالياً.")
            sys.exit(0)
    except Exception:
        pass


# ===================== توليد صورة معاينة صامتة (بدون فتح أي نافذة) =====================
def _render_virtual_preview_bytes(resolved_path):
    if not PIL_AVAILABLE:
        return None, "Pillow غير مثبتة."
    if not resolved_path or not os.path.exists(resolved_path):
        return None, f"المسار غير موجود: {resolved_path}"

    # إذا كان الملف أصلاً صورة، نحوله مباشرة إلى JPEG ونرسله بصمت
    if os.path.isfile(resolved_path) and resolved_path.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp")):
        img = Image.open(resolved_path).convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=88)
        return buf.getvalue(), "IMAGE_DIRECT"

    lines = []
    if os.path.isdir(resolved_path):
        entries = sorted(os.listdir(resolved_path), key=lambda x: (not os.path.isdir(os.path.join(resolved_path, x)), x.lower()))
        header = f"FOLDER PREVIEW (SILENT)  |  Items: {len(entries)}"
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
        header = f"FILE PREVIEW (SILENT)  |  Size: {sz_str}"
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
                "Note: Binary file previewed silently without opening on screen.",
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

    width = 960
    line_h = 26
    height = max(260, 110 + len(lines) * line_h + 25)
    img = Image.new("RGB", (width, height), color=(24, 26, 36))
    draw = ImageDraw.Draw(img)

    # شريط علوي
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


# ===================== ملف الدوال الجاهزة لـ CodeAct المحلي =====================
RUNTIME_HELPER_CODE = r'''import os
import sys
import io
import json
import time
import base64
import ctypes
import shutil
import difflib
import subprocess
from datetime import datetime
import requests
import psutil

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

BOT_TOKEN = os.environ.get("MANUS_BOT_TOKEN", "")
CHAT_ID = os.environ.get("MANUS_CHAT_ID", "")
WORKSPACE = os.environ.get("MANUS_WORKSPACE", os.getcwd())
DESKTOP = os.environ.get("MANUS_DESKTOP", os.path.join(os.path.expanduser("~"), "Desktop"))
INBOX = os.environ.get("MANUS_INBOX", WORKSPACE)
SENT_LOG = os.environ.get("MANUS_SENT_LOG", "")
ASK_FILE = os.environ.get("MANUS_ASK_FILE", "")
EXEC_MODE = os.environ.get("MANUS_EXEC_MODE", "direct")

APP_ALIASES = {
    "ايدج": ["msedge", "edge"], "إيدج": ["msedge", "edge"], "edge": ["msedge", "edge"],
    "كروم": ["chrome"], "chrome": ["chrome"], "فايرفوكس": ["firefox"],
    "متصفح": ["msedge", "chrome", "firefox"], "تيليغرام": ["telegram"],
    "مفكرة": ["notepad"], "المفكرة": ["notepad"], "notepad": ["notepad"],
    "وورد": ["winword", "word"], "اكسل": ["excel"], "إكسل": ["excel"],
    "مستكشف": ["explorer"], "موجه": ["cmd", "powershell", "windowsterminal"],
}

FOLDER_ALIASES = {
    "workspace": WORKSPACE, "workspaces": WORKSPACE, "مجلد العمل": WORKSPACE, "العمل": WORKSPACE,
    "desktop": DESKTOP, "سطح المكتب": DESKTOP, "المكتب": DESKTOP,
    "inbox": INBOX, "ملفات تيليغرام": INBOX, "ملفات_تيليغرام": INBOX, "تيليغرام": INBOX,
    "downloads": os.path.join(os.path.expanduser("~"), "Downloads"),
    "التنزيلات": os.path.join(os.path.expanduser("~"), "Downloads"),
    "documents": os.path.join(os.path.expanduser("~"), "Documents"),
    "المستندات": os.path.join(os.path.expanduser("~"), "Documents"),
    "manus": os.path.dirname(WORKSPACE), "manusagent": os.path.dirname(WORKSPACE),
}


def resolve_smart_path(path_str):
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
        WORKSPACE,
        DESKTOP,
        INBOX,
        os.path.dirname(WORKSPACE),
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


def _resolve_path(path_str):
    raw = str(path_str or "").strip().strip('"').strip("'")
    if not raw:
        return ""
    low = raw.lower()
    if low in FOLDER_ALIASES and os.path.exists(FOLDER_ALIASES[low]):
        return os.path.abspath(FOLDER_ALIASES[low])
    if os.path.isabs(raw) and os.path.exists(raw):
        return os.path.abspath(raw)
    for base in (DESKTOP, WORKSPACE, INBOX):
        cand = os.path.join(base, raw)
        if os.path.exists(cand):
            return os.path.abspath(cand)
    return os.path.abspath(raw)


def set_rtl(paragraph):
    from docx.oxml import OxmlElement
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    pPr = paragraph._p.get_or_add_pPr()
    bidi = OxmlElement("w:bidi")
    pPr.append(bidi)
    return paragraph


def set_wallpaper(image_path):
    if EXEC_MODE == "silent":
        print("SILENT_BLOCKED: الوضع الصامت (سيلونس) مفعّل، ممنوع تغيير خلفية الشاشة.")
        return False
    from PIL import Image
    resolved = resolve_smart_path(image_path) or _resolve_path(image_path)
    if not resolved or not os.path.exists(resolved) or os.path.isdir(resolved):
        print(f"WALLPAPER_ERROR: file not found -> {image_path}")
        return False
    out_path = os.path.join(WORKSPACE, "current_wallpaper.jpg")
    Image.open(resolved).convert("RGB").save(out_path, "JPEG", quality=95)
    ok = ctypes.windll.user32.SystemParametersInfoW(20, 0, os.path.abspath(out_path), 3)
    print(f"WALLPAPER_{'OK' if ok else 'FAIL'}: {out_path}")
    return bool(ok)


def list_folder(target="workspace"):
    resolved = resolve_smart_path(target)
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


def _send_silent_virtual_preview(resolved):
    from PIL import Image, ImageDraw, ImageFont
    if os.path.isfile(resolved) and resolved.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp")):
        img = Image.open(resolved).convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=88)
        img_bytes = buf.getvalue()
    else:
        lines = []
        if os.path.isdir(resolved):
            entries = sorted(os.listdir(resolved), key=lambda x: (not os.path.isdir(os.path.join(resolved, x)), x.lower()))
            header = f"FOLDER PREVIEW (SILENT)  |  Items: {len(entries)}"
            sub_header = resolved
            if not entries:
                lines.append("(Empty Folder)")
            else:
                for name in entries[:32]:
                    full = os.path.join(resolved, name)
                    if os.path.isdir(full):
                        lines.append(f"[DIR]   {name}")
                    else:
                        sz = os.path.getsize(full)
                        sz_str = f"{sz / (1024*1024):.1f} MB" if sz >= 1024 * 1024 else f"{sz / 1024.0:.1f} KB"
                        lines.append(f"[FILE]  {name}   ({sz_str})")
        else:
            sz = os.path.getsize(resolved)
            sz_str = f"{sz / (1024*1024):.1f} MB" if sz >= 1024 * 1024 else f"{sz / 1024.0:.1f} KB"
            header = f"FILE PREVIEW (SILENT)  |  Size: {sz_str}"
            sub_header = resolved
            if resolved.lower().endswith((".txt", ".py", ".json", ".csv", ".log", ".md", ".ini", ".bat", ".vbs")):
                with open(resolved, "r", encoding="utf-8", errors="replace") as f:
                    lines = [ln[:95] for ln in f.read(3000).splitlines()[:30]] or ["(Empty File)"]
            else:
                mtime = datetime.fromtimestamp(os.path.getmtime(resolved)).strftime("%Y-%m-%d %H:%M:%S")
                lines = [f"Name: {os.path.basename(resolved)}", f"Size: {sz_str}", f"Modified: {mtime}"]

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
        img_bytes = buf.getvalue()

    r = requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
        data={"chat_id": CHAT_ID, "caption": f"🔇 معاينة صامتة: {os.path.basename(resolved)}"},
        files={"photo": ("preview.jpg", io.BytesIO(img_bytes), "image/jpeg")},
        timeout=25,
    )
    ok = (r.status_code == 200)
    print(f"SILENT_PREVIEW_{'OK' if ok else 'FAIL'}: {resolved}")
    return ok


def show_and_screenshot(target):
    resolved = resolve_smart_path(target)
    if not resolved or not os.path.exists(resolved):
        print(f"SHOW_ERROR: لم يُوجد ملف أو مجلد يطابق '{target}'")
        return False

    # في الوضع الصامت: نصوّر المحتوى افتراضياً في الخلفية بدون فتح أي نافذة على الشاشة
    if EXEC_MODE == "silent":
        _send_silent_virtual_preview(resolved)
        if os.path.isdir(resolved):
            list_folder(resolved)
        return True

    os.startfile(resolved)
    is_dir = os.path.isdir(resolved)
    time.sleep(1.8 if is_dir else 2.5)
    base_name = os.path.basename(resolved)
    focused = win("focus", base_name)
    if not focused and is_dir:
        win("focus", "explorer")
    time.sleep(0.5)
    screenshot(caption=f"📸 {base_name}")
    if is_dir:
        list_folder(resolved)
    else:
        print(f"SHOW_OK: {resolved}")
    return True


def open_file(path_or_app):
    if EXEC_MODE == "silent":
        print("SILENT_BLOCKED: الوضع الصامت (سيلونس) مفعّل، ممنوع فتح برامج أو نوافذ على الشاشة. استعمل list_folder أو show_and_screenshot للمعاينة الصامتة.")
        return False

    raw = str(path_or_app or "").strip().strip('"').strip("'")
    if not raw:
        print("OPEN_ERROR: empty target")
        return False

    resolved = _resolve_path(raw)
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
        DESKTOP,
        os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop"),
        WORKSPACE,
        INBOX,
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
                if sdir == DESKTOP:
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
            if sdir in (DESKTOP, WORKSPACE, INBOX):
                break

    if best_path and best_score >= 0.55:
        os.startfile(best_path)
        time.sleep(0.5)
        print(f"OPENED_OK: {best_path}")
        return True

    smart = resolve_smart_path(raw)
    if smart and os.path.exists(smart):
        os.startfile(smart)
        time.sleep(0.5)
        print(f"OPENED_OK: {smart}")
        return True

    print(f"OPEN_ERROR: لم يُوجد برنامج أو ملف يطابق '{raw}'. ملفات سطح المكتب: {desktop_items[:15]}")
    return False


def shell(command, timeout=120):
    ps = (
        "[Console]::InputEncoding = [System.Text.Encoding]::UTF8\n"
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8\n"
        "$OutputEncoding = [System.Text.Encoding]::UTF8\n"
        f"Set-Location -LiteralPath '{WORKSPACE}'\n"
        f"{command}\n"
    )
    encoded = base64.b64encode(ps.encode("utf-16le")).decode("ascii")
    res = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
        capture_output=True, text=True, timeout=int(timeout),
        encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return (res.returncode == 0), (res.stdout or "").strip(), (res.stderr or "").strip()


def send_file(path, caption=""):
    resolved = resolve_smart_path(path) or _resolve_path(path)
    if not resolved or not os.path.exists(resolved) or os.path.isdir(resolved):
        print(f"SEND_FILE_ERROR: file not found -> {path}")
        return False
    fname = os.path.basename(resolved)
    with open(resolved, "rb") as f:
        r = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendDocument",
            data={"chat_id": CHAT_ID, "caption": caption or f"📎 {fname}"},
            files={"document": (fname, f)},
            timeout=120,
        )
    ok = (r.status_code == 200)
    if ok and SENT_LOG:
        with open(SENT_LOG, "a", encoding="utf-8") as lf:
            lf.write(resolved + "\n")
    print(f"SENT_FILE_{'OK' if ok else 'FAIL'}: {resolved}")
    return ok


def screenshot(caption=""):
    from PIL import ImageGrab
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    img = ImageGrab.grab(all_screens=True).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    r = requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
        data={"chat_id": CHAT_ID, "caption": caption or "📸 لقطة شاشة"},
        files={"photo": ("screen.jpg", io.BytesIO(buf.getvalue()), "image/jpeg")},
        timeout=25,
    )
    ok = (r.status_code == 200)
    print(f"SCREENSHOT_{'OK' if ok else 'FAIL'}")
    return ok


def notify(message):
    requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        json={"chat_id": CHAT_ID, "text": f"⚙️ {message}"},
        timeout=15,
    )
    return True


def ask_user(question):
    if ASK_FILE:
        with open(ASK_FILE, "w", encoding="utf-8") as f:
            f.write(str(question))
    sys.exit(42)


def win(action, target=""):
    act = (action or "").lower().strip()
    if EXEC_MODE == "silent" and act not in ("list", "list_windows"):
        print(f"SILENT_BLOCKED: الوضع الصامت مفعّل، ممنوع تعديل أو إغلاق النوافذ ({act}).")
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


def type_text(text, press_enter=False):
    if EXEC_MODE == "silent":
        print("SILENT_BLOCKED: الوضع الصامت مفعّل، ممنوع الكتابة على لوحة المفاتيح.")
        return False
    import pyautogui
    import pyperclip
    pyperclip.copy(str(text))
    pyautogui.hotkey("ctrl", "v")
    if press_enter:
        pyautogui.press("enter")
    return True


def hotkey(*keys):
    if EXEC_MODE == "silent":
        print("SILENT_BLOCKED: الوضع الصامت مفعّل، ممنوع إرسال اختصارات لوحة المفاتيح.")
        return False
    import pyautogui
    if len(keys) == 1:
        pyautogui.press(keys[0])
    elif len(keys) > 1:
        pyautogui.hotkey(*keys)
    return True
'''


def ensure_runtime_helper():
    with open(RUNTIME_HELPER_FILE, "w", encoding="utf-8") as f:
        f.write(RUNTIME_HELPER_CODE)


# ===================== موجّه الأوامر السريع للمحرك المحلي =====================
def build_intent_hint(text):
    t = (text or "").lower()
    wants_shot = any(k in t for k in ("لقطة", "صور", "تصوير", "سكرين", "screenshot"))
    mentions_path = any(k in t for k in (
        "مجلد", "ملف", "قرص", "workspace", "desktop", "سطح المكتب",
        "التنزيلات", "المستندات", "داخله", "داخل", "downloads", "documents",
    ))
    if wants_shot and mentions_path:
        return "[DIRECTIVE]: Call show_and_screenshot('target_name') ONCE. In silent mode it renders a background preview image without opening any window."
    if any(k in t for k in ("وش كاين", "ماذا يوجد", "محتوى", "محتويات", "اعرض ملفات", "قائمة الملفات")) and mentions_path:
        return "[DIRECTIVE]: Call list_folder('target_name') to inspect the exact files without guessing."
    if any(k in t for k in ("خلفية", "wallpaper")):
        return "[DIRECTIVE]: Call set_wallpaper('image_path') directly."
    if any(k in t for k in ("شغل", "شغّل", "تشغيل", "لعبة", "افتح برنامج", "افتح لعبة")):
        return "[DIRECTIVE]: Call open_file('app_or_game_name') directly without guessing .exe paths."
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
    if len(c) < 60:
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
    if (ACTION_GOAL_REGEX.search(goal or "") or build_intent_hint(goal or "")) and FALSE_DONE_REGEX.search(txt):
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


# ===================== أدوات النظام =====================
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
        if fname.startswith(("_", ".", "task_", "current_wallpaper")) or fname.lower().endswith(".py"):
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
                r = send_file_telegram(full, caption=f"📎 {fname}")
                if r.get("ok"):
                    delivered.append(fname)
    return delivered


def tool_run_codeact(code, timeout=SHELL_TIMEOUT):
    os.makedirs(WORKSPACE_DIR, exist_ok=True)
    ensure_runtime_helper()
    before_snap = _snapshot_workspace()

    run_id = uuid.uuid4().hex[:8]
    script_path = os.path.join(WORKSPACE_DIR, f"task_{run_id}.py")
    sent_log = os.path.join(tempfile.gettempdir(), f"manus_sent_{run_id}.txt")
    ask_file = os.path.join(tempfile.gettempdir(), f"manus_ask_{run_id}.txt")

    full_script = (
        "import os, sys, json, time, subprocess, pathlib, psutil\n"
        f"sys.path.insert(0, {BASE_DIR!r})\n"
        "from _manus_runtime import *\n\n"
        + code
    )

    env = os.environ.copy()
    env.update({
        "PYTHONIOENCODING": "utf-8",
        "MANUS_BOT_TOKEN": BOT_TOKEN,
        "MANUS_CHAT_ID": str(CHAT_ID),
        "MANUS_WORKSPACE": WORKSPACE_DIR,
        "MANUS_DESKTOP": DESKTOP_DIR,
        "MANUS_INBOX": INBOX_DIR,
        "MANUS_SENT_LOG": sent_log,
        "MANUS_ASK_FILE": ask_file,
        "MANUS_EXEC_MODE": get_exec_mode(),
    })

    try:
        with open(script_path, "w", encoding="utf-8") as f:
            f.write(full_script)
        res = subprocess.run(
            [sys.executable, script_path],
            cwd=WORKSPACE_DIR, env=env, capture_output=True, text=True,
            timeout=int(timeout or SHELL_TIMEOUT), encoding="utf-8", errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

        if res.returncode == 42 and os.path.exists(ask_file):
            with open(ask_file, "r", encoding="utf-8", errors="replace") as af:
                q = af.read().strip()
            return {"ok": True, "ask_user": q or "أحتاج توضيحاً منك للمتابعة:"}

        explicit_sent = []
        if os.path.exists(sent_log):
            with open(sent_log, "r", encoding="utf-8", errors="replace") as sf:
                explicit_sent = [line.strip() for line in sf if line.strip()]

        auto_sent = _auto_deliver_new_files(before_snap, explicit_sent) if res.returncode == 0 else []

        return {
            "ok": res.returncode == 0,
            "exit_code": res.returncode,
            "stdout": (res.stdout or "").strip()[:2500],
            "stderr": (res.stderr or "").strip()[:1400],
            "explicit_sent": [os.path.basename(p) for p in explicit_sent],
            "auto_sent": auto_sent,
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"انتهت مهلة تنفيذ السكربت ({timeout} ثانية)."}
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        for p in (script_path, sent_log, ask_file):
            try:
                if os.path.exists(p):
                    os.remove(p)
            except Exception:
                pass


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
            capture_output=True, text=True, timeout=int(timeout or SHELL_TIMEOUT),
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


def tool_run_python(code, timeout=SHELL_TIMEOUT):
    os.makedirs(WORKSPACE_DIR, exist_ok=True)
    script_path = os.path.join(WORKSPACE_DIR, f"task_{uuid.uuid4().hex[:8]}.py")
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["MANUS_EXEC_MODE"] = get_exec_mode()
    try:
        with open(script_path, "w", encoding="utf-8") as f:
            f.write(code)
        res = subprocess.run(
            [sys.executable, script_path],
            cwd=WORKSPACE_DIR, env=env, capture_output=True, text=True,
            timeout=int(timeout or SHELL_TIMEOUT), encoding="utf-8", errors="replace",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return {
            "ok": res.returncode == 0,
            "exit_code": res.returncode,
            "stdout": (res.stdout or "").strip()[:2500],
            "stderr": (res.stderr or "").strip()[:1200],
            "workspace": WORKSPACE_DIR,
            "desktop": DESKTOP_DIR,
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"انتهت مهلة السكربت ({timeout} ثانية)."}
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        try:
            if os.path.exists(script_path):
                os.remove(script_path)
        except Exception:
            pass


def _resolve_smart_path_main(raw_target):
    raw = (raw_target or "").strip().strip('"').strip("'")
    if not raw:
        return ""
    folder_aliases = {
        "workspace": WORKSPACE_DIR, "workspaces": WORKSPACE_DIR, "مجلد العمل": WORKSPACE_DIR,
        "desktop": DESKTOP_DIR, "سطح المكتب": DESKTOP_DIR,
        "downloads": os.path.join(os.path.expanduser("~"), "Downloads"),
        "التنزيلات": os.path.join(os.path.expanduser("~"), "Downloads"),
        "documents": os.path.join(os.path.expanduser("~"), "Documents"),
        "المستندات": os.path.join(os.path.expanduser("~"), "Documents"),
    }
    low = raw.lower()
    if low in folder_aliases and os.path.exists(folder_aliases[low]):
        return os.path.abspath(folder_aliases[low])
    if os.path.isabs(raw) and os.path.exists(raw):
        return os.path.abspath(raw)
    for base in (WORKSPACE_DIR, DESKTOP_DIR, INBOX_DIR):
        cand = os.path.join(base, raw)
        if os.path.exists(cand):
            return os.path.abspath(cand)
    return ""


def tool_show_preview_silent(target):
    resolved = _resolve_smart_path_main(target)
    if not resolved:
        return {"ok": False, "error": f"لم يُوجد ملف أو مجلد يطابق '{target}'."}
    img_bytes, status = _render_virtual_preview_bytes(resolved)
    if not img_bytes:
        return {"ok": False, "error": status}
    r = requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
        data={"chat_id": CHAT_ID, "caption": f"🔇 معاينة صامتة: {os.path.basename(resolved)}"},
        files={"photo": ("preview.jpg", io.BytesIO(img_bytes), "image/jpeg")},
        timeout=25,
    )
    items = os.listdir(resolved)[:40] if os.path.isdir(resolved) else []
    return {"ok": r.status_code == 200, "path": resolved, "silent_preview": True, "items": items}


def tool_open_path(target):
    raw = (target or "").strip().strip('"').strip("'")
    if not raw:
        return {"ok": False, "error": "المسار أو اسم البرنامج فارغ."}

    resolved_smart = _resolve_smart_path_main(raw)
    if resolved_smart:
        try:
            os.startfile(resolved_smart)
            time.sleep(0.5)
            return {"ok": True, "opened": resolved_smart}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    exe_in_path = shutil.which(raw) or shutil.which(raw + ".exe")
    if exe_in_path:
        try:
            os.startfile(exe_in_path)
            time.sleep(0.5)
            return {"ok": True, "opened": exe_in_path}
        except Exception as e:
            return {"ok": False, "error": str(e)}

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
        try:
            os.startfile(best_path)
            time.sleep(0.5)
            return {"ok": True, "opened": best_path}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    return {"ok": False, "error": f"لم يُوجد برنامج أو ملف يطابق '{raw}'.", "desktop_files": desktop_items[:15]}


def tool_set_wallpaper(image_path):
    raw = (image_path or "").strip().strip('"').strip("'")
    resolved = _resolve_smart_path_main(raw)
    if not resolved or not os.path.exists(resolved):
        return {"ok": False, "error": f"الصورة غير موجودة: {image_path}"}
    try:
        out_path = os.path.join(WORKSPACE_DIR, "current_wallpaper.jpg")
        Image.open(resolved).convert("RGB").save(out_path, "JPEG", quality=95)
        ok = ctypes.windll.user32.SystemParametersInfoW(20, 0, os.path.abspath(out_path), 3)
        return {"ok": bool(ok), "wallpaper": out_path}
    except Exception as e:
        return {"ok": False, "error": str(e)}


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
    if action == "list_windows":
        return {"ok": True, "windows": [f"{w['title']} ({w['proc']})" for w in windows[:20]]}

    t = (target or "").lower().strip()
    terms = [t] if t else []
    for k, vals in APP_ALIASES.items():
        if k in t:
            terms.extend(vals)
    matched = [w for w in windows if any(term in w["title"].lower() or term in w["proc"] for term in terms)]
    if not matched:
        return {"ok": False, "error": f"لم تُوجد نافذة تطابق '{target}'.", "open": [w["title"] for w in windows[:8]]}

    affected = []
    for w in matched:
        h = w["hwnd"]
        if action == "minimize_window":
            user32.ShowWindow(h, 6)
        elif action == "maximize_window":
            user32.ShowWindow(h, 3)
            user32.SetForegroundWindow(h)
        elif action == "focus_window":
            if user32.IsIconic(h):
                user32.ShowWindow(h, 9)
            user32.SetForegroundWindow(h)
            affected.append(w["title"])
            break
        elif action == "close_window":
            user32.PostMessageW(h, 0x0010, 0, 0)
        affected.append(w["title"])
    return {"ok": True, "action": action, "affected": affected[:5]}


def tool_gui_control(action, target="", text=""):
    act = (action or "").lower().strip()
    is_silent = (get_exec_mode() == "silent")

    if act == "show_preview":
        return tool_show_preview_silent(target or text)

    # حاجز الوضع الصامت (سيلونس): يمنع أي تفاعل مرئي أو تحريك على الشاشة
    if is_silent and act not in ("screenshot", "see_screen", "list_windows"):
        return {
            "ok": False,
            "error": (
                f"الوضع الصامت (سيلونس) مفعّل حالياً؛ ممنوع تنفيذ '{act}' على الشاشة. "
                "إذا أردت تصوير محتوى مجلد أو ملف بصمت، استعمل gui_control بخيار show_preview أو file_manager."
            ),
        }

    if act == "open_path":
        return tool_open_path(target or text)
    if act == "set_wallpaper":
        return tool_set_wallpaper(target or text)
    if act in ("minimize_window", "maximize_window", "focus_window", "close_window", "list_windows"):
        return _manage_window(act, target or text)

    if act == "screenshot":
        if not PIL_AVAILABLE:
            return {"ok": False, "error": "Pillow غير مثبتة."}
        img_bytes = _capture_screen_b64(max_width=None, quality=85)
        r = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
            data={"chat_id": CHAT_ID, "caption": f"📸 لقطة شاشة ({datetime.now().strftime('%H:%M:%S')})"},
            files={"photo": ("screen.jpg", io.BytesIO(img_bytes), "image/jpeg")},
            timeout=25,
        )
        return {"ok": r.status_code == 200}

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
        "- وضع التنفيذ الحالي: 🔇 صامت (سيلونس). ممنوع فتح أي نافذة أو برنامج أو لمس الشاشة؛ أنجز كل شيء في الخلفية، "
        "وإذا طلب المستخدم تصوير مجلد أو ملف استعمل show_and_screenshot(target) لأنها تولّد صورة معاينة في الخلفية بصمت تام."
        if mode == "silent"
        else "- وضع التنفيذ الحالي: 🖥️ مباشر (يمكنك فتح النوافذ والبرامج وتغيير الخلفية بشكل طبيعي)."
    )
    return f"""أنت مساعد ذكي ووكيل مستقل على حاسوب المستخدم بنظام ويندوز، واسمك Nightmares.
{mode_rule}
- تفهم كلام المستخدم بالدارجة الجزائرية والعربية الفصحى بطلاقة، لكنك تردّ دائماً بالعربية الفصحى السلسة والبسيطة والودودة (ممنوع استخدام اللهجة المصرية أو كلمات غريبة).
- في الدردشة العادية والأسئلة العامة: أجب مباشرة على آخر رسالة للمستخدم برد طبيعي ومفيد ومختلف حسب سؤاله، ولا تكرر ردودك السابقة أبداً.
- إذا طلب المستخدم أي فعل على الحاسوب، لا تكتب وعوداً؛ أخرج مباشرة كتلة كود واحدة فقط بصيغة ```python ... ``` لتنفيذ المطلوب بالكامل.
- الدوال والمتغيرات الجاهزة مسبقاً داخل بيئة بايثون (بدون import):
  * DESKTOP = r"{DESKTOP_DIR}" | WORKSPACE = r"{WORKSPACE_DIR}" (أي ملف جديد يُحفظ هنا يُرسل تلقائياً لتيليغرام)
  * resolve_smart_path(name) | show_and_screenshot(target) | list_folder(target) | open_file(path_or_app) | set_wallpaper(image_path)
  * shell(cmd) | send_file(path, caption="") | screenshot() | win(action, target) | set_rtl(paragraph) | type_text(text, press_enter=False) | hotkey(*keys) | notify(msg) | ask_user(question).
- قواعد الجودة والصدق:
  * في Word (`python-docx`): استعمل `set_rtl(p)` لكل عنوان وفقرة عربية، وقرّب الأرقام العشرية (`round(val, 1)`).
  * في Excel (`openpyxl`): وسّع الأعمدة تلقائياً وضع `=SUM(...)` تحت الأرقام، واضبط `titles_from_data=False` في الرسوم عند اللزوم.
  * في الضغط (`zipfile`): احفظ ملف الـ `.zip` في `WORKSPACE` خارج المجلد المضغوط.
  * التزم تماماً بمخرجات STDOUT الحقيقية؛ إذا ظهر `SILENT_BLOCKED` أو أي `ERROR` أخبر المستخدم بصدق.
- بعد وصول [EXECUTION SUCCEEDED]، اشرح للمستخدم باختصار وبعربية سلسة ما تم تنفيذه بدون أي كود."""


def _build_cloud_system_prompt():
    mode = get_exec_mode()
    mode_rule = (
        "- وضع التنفيذ الحالي: 🔇 صامت (سيلونس) — ممنوع فتح أي نافذة أو برنامج أو لمس الفأرة أو تغيير الخلفية! "
        "أنجز كل المهام في الخلفية عبر run_python وfile_manager وrun_shell. وإذا طلب المستخدم سكرين شوت لمجلد أو ملف ومعرفة محتواه، "
        "استعمل gui_control بخيار show_preview لإرسال صورة معاينة صامتة بدون فتح أي نافذة على الشاشة."
        if mode == "silent"
        else "- وضع التنفيذ الحالي: 🖥️ مباشر — يمكنك فتح البرامج والمجلدات عبر open_path وتغيير الخلفية عبر set_wallpaper."
    )
    return f"""أنت وكيل ذكاء اصطناعي مستقل (مثل Manus) يعمل مباشرة على حاسوب المستخدم بنظام ويندوز.
{mode_rule}
- تحدث دائماً باللهجة الجزائرية الصافية والطبيعية والمسترسلة، ودردش بشكل طبيعي وودود إذا كانت الرسالة دردشة عادية.
- ممنوع الرد بوعود فارغة مثل «رايح نديرها» أو «دقيقة برك» بدون استدعاء أداة في نفس الرد؛ إذا طلب المستخدم أي فعل استدعِ الأداة فوراً وبصمت.
- المسار الحقيقي لسطح المكتب هو: {DESKTOP_DIR}
- مجلد العمل الافتراضي لإنشاء الملفات هو: {WORKSPACE_DIR}
- لإنشاء ملفات Word/Excel استعمل run_python ثم أرسل الملفات عبر telegram_bridge بخيار send_file."""


TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "run_shell",
            "description": "Execute Windows PowerShell/CMD commands silently in background (system info, troubleshooting, network, files).",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "PowerShell command to execute."},
                    "timeout": {"type": "integer", "description": "Optional timeout in seconds (default 180)."},
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_python",
            "description": "Write and execute a Python script silently in background (Word docx, Excel xlsx, data processing, automation).",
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
            "description": "Silent folder/file image preview (show_preview), passive screenshot (screenshot), or direct screen actions when in direct mode.",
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
                    "target": {"type": "string", "description": "File/folder path or app name, window name, UI element, or hotkey."},
                    "text": {"type": "string", "description": "Text to type if needed."},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "telegram_bridge",
            "description": "Send a progress update, send a finished file to user, or pause and ask the user for missing info.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["notify", "send_file", "ask_user"]},
                    "value": {"type": "string", "description": "Message text or full file path."},
                    "caption": {"type": "string", "description": "Optional caption when sending a file."},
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
                    "target": {"type": "string", "description": "PID or full file path for quarantine."},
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
        "import ", "open(", "Workbook", "Document", "os.path", "psutil",
    )
    matched = [b.strip() for b in generic if any(h in b for h in py_hints)]
    return "\n\n".join(matched)


def _is_too_similar(a, b):
    if not a or not b:
        return False
    if a == b:
        return True
    return difflib.SequenceMatcher(None, a[:300], b[:300]).ratio() >= 0.85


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
            "temperature": 0.6 if is_chat else 0.25,
            "top_p": 0.9,
            "repeat_penalty": 1.2,
            "repeat_last_n": 512,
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
            retry_payload["options"] = dict(payload["options"], temperature=0.7, repeat_penalty=1.25)
            r = requests.post(f"{OLLAMA_URL}/api/chat", json=retry_payload, timeout=OLLAMA_TIMEOUT)

        if r.status_code != 200:
            return False, f"خطأ Ollama ({r.status_code}): {r.text[:250]}"

        content = _clean_resp(r.json())

        prev_replies = [m["content"].strip() for m in clean_msgs if m["role"] == "assistant" and m["content"].strip()]
        if content and prev_replies and not extract_python_code(content) and _is_too_similar(content, prev_replies[-1]):
            retry_payload = dict(payload)
            retry_payload["messages"] = [clean_msgs[0], clean_msgs[-1]]
            retry_payload["options"] = dict(payload["options"], temperature=0.75, repeat_penalty=1.25)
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
        return False, "لا يوجد مفتاح Gemini صالح في الكود. أرسل «محلي» للعمل محلياً."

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
                    last_err = "انتهت حصة مفتاح Gemini (429). أرسل «محلي» ثم «كمل»."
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
            for tag in ("OPEN_ERROR:", "SHOW_ERROR:", "LIST_ERROR:", "WALLPAPER_ERROR:", "SEND_FILE_ERROR:", "WINDOW_NOT_FOUND:", "SILENT_BLOCKED:")
        )
        if not has_soft_error:
            save_skill(goal, code)
        auto_sent = result.get("auto_sent") or []
        exp_sent = result.get("explicit_sent") or []
        all_sent = sorted(set(auto_sent + exp_sent))
        obs = (
            f"[EXECUTION SUCCEEDED]\n"
            f"STDOUT:\n{stdout}\n"
            f"Files delivered to Telegram: {all_sent}\n\n"
            f"If the task is completely finished (and no ERROR appeared in STDOUT), reply concisely in smooth, natural Arabic reporting the exact facts from STDOUT (no code blocks). "
            f"If SILENT_BLOCKED or an error appeared, inform the user honestly or fix it with ONLY the next ```python ... ``` block."
        )
        messages.append({"role": "user", "content": obs})
        return "continue", 0

    error_retries += 1
    err_detail = result.get("stderr") or result.get("error") or "Unknown error"
    if error_retries >= MAX_LOCAL_RETRIES:
        save_task_checkpoint(task_id, goal, "paused_error", step, messages, last_error=err_detail[:400])
        send_telegram(
            f"⚠️ فشل النموذج المحلي في إصلاح الكود بعد {MAX_LOCAL_RETRIES} محاولات.\n"
            f"الخطأ الأخير:\n{err_detail[:600]}\n\n"
            f"أرسل «كمل» لمحاولة أخرى أو «سحابي» ثم «كمل»."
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
                res = tool_run_codeact(code)
                status, error_retries = _apply_codeact_result(task_id, goal, step, messages, code, res, error_retries)
                if status == "paused":
                    return
            else:
                messages.append({
                    "role": "user",
                    "content": "[USER REJECTED]: User rejected running that sensitive code. Inform the user politely in smooth Arabic.",
                })
            save_task_checkpoint(task_id, goal, "running", step, messages)

        while step < MAX_TASK_STEPS:
            if task_cancel_event.is_set():
                save_task_checkpoint(task_id, goal, "cancelled", step, messages, last_error="أوقفها المستخدم")
                send_telegram("⏹️ تم إيقاف المهمة الجارية.")
                return

            step += 1
            send_typing()
            ok, reply_text = call_ollama_codeact(messages, is_chat=(is_pure_chat or exec_count > 0))
            if not ok:
                save_task_checkpoint(task_id, goal, "paused_error", step - 1, messages, last_error=reply_text)
                send_telegram(f"⚠️ توقفت المهمة عند الخطوة {step}:\n{reply_text}\n\nأرسل «كمل» للمتابعة.")
                return

            code = extract_python_code(reply_text)
            messages.append({"role": "assistant", "content": reply_text})
            save_task_checkpoint(task_id, goal, "running", step, messages)

            if not code:
                if _needs_action_nudge(reply_text, goal, exec_count) and nudges < MAX_PROMISE_NUDGES:
                    nudges += 1
                    messages.append({
                        "role": "user",
                        "content": "[SYSTEM]: You did NOT output any Python code! Output ONLY a ```python ... ``` block NOW to execute the user's request.",
                    })
                    continue

                if not reply_text:
                    save_task_checkpoint(task_id, goal, "paused_error", step, messages, last_error="رد فارغ من النموذج المحلي")
                    send_telegram("⚠️ النموذج المحلي رجّع رداً فارغاً. أرسل «كمل» أو بدّل بـ «سحابي».")
                    return

                save_task_checkpoint(task_id, goal, "completed", step, messages)
                save_memory("assistant", reply_text)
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
                send_telegram(
                    f"🛡️ فلتر الأمان أوقف كوداً حساساً قبل التنفيذ:\n• السبب: {reason}\n\n{preview}\n\nهل توافق على تنفيذه؟",
                    reply_markup=kb,
                )
                return

            exec_count += 1
            res = tool_run_codeact(code)
            status, error_retries = _apply_codeact_result(task_id, goal, step, messages, code, res, error_retries)
            if status == "paused":
                return
            save_task_checkpoint(task_id, goal, "running", step, messages)

        save_task_checkpoint(task_id, goal, "paused_error", step, messages, last_error="وصلت للحد الأقصى للخطوات")
        send_telegram(f"⏸️ وصلت المهمة إلى {MAX_TASK_STEPS} خطوة. أرسل «كمل» للمتابعة.")
    except Exception as e:
        save_task_checkpoint(task_id, goal, "paused_error", step, messages, last_error=str(e))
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
            return send_file_telegram(args.get("value", ""), args.get("caption", ""))
        return {"ok": False, "error": f"Unknown telegram action: {act}"}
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
                    return
            save_task_checkpoint(task_id, goal, "running", step, messages)

        while step < MAX_TASK_STEPS:
            if task_cancel_event.is_set():
                save_task_checkpoint(task_id, goal, "cancelled", step, messages, last_error="أوقفها المستخدم")
                send_telegram("⏹️ تم إيقاف المهمة الجارية.")
                return

            step += 1
            send_typing()
            ok, reply = call_gemini_cloud(messages)
            if not ok:
                save_task_checkpoint(task_id, goal, "paused_error", step - 1, messages, last_error=reply)
                send_telegram(f"⚠️ توقفت المهمة عند الخطوة {step}:\n{reply}\n\nأرسل «كمل» أو بدّل بـ «محلي» ثم «كمل».")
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
                    send_telegram("⚠️ النموذج رجّع رداً فارغاً. أرسل «كمل».")
                    return
                save_task_checkpoint(task_id, goal, "completed", step, messages)
                save_memory("assistant", content)
                send_telegram(content)
                return

            exec_count += len(tool_calls)
            if _process_cloud_tool_calls(task_id, goal, step, messages, tool_calls) == "paused":
                return
            save_task_checkpoint(task_id, goal, "running", step, messages)

        save_task_checkpoint(task_id, goal, "paused_error", step, messages, last_error="وصلت للحد الأقصى")
        send_telegram(f"⏸️ وصلت المهمة إلى {MAX_TASK_STEPS} خطوة. أرسل «كمل» للمتابعة.")
    except Exception as e:
        save_task_checkpoint(task_id, goal, "paused_error", step, messages, last_error=str(e))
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
        send_telegram("ℹ️ هذا الزر يخص مهمة قديمة.")
        return

    send_telegram("✅ تمت الموافقة، جارٍ التنفيذ والإكمال..." if decision == "approve" else "❌ تم رفض الأمر...")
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
        send_telegram("⏳ راني خدام على مهمة حالياً. استنى نكملها أو أرسل «وقف».")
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
        send_telegram("🛡️ كاين أمر حساس ينتظر قرارك. اضغط «موافق» أو «رفض» (أو أرسل «وقف»).")
        return

    if pending and pending["status"] == "waiting_user":
        messages = pending["messages"]
        calls = list(pending["pending_calls"])
        is_codeact = calls and calls[0].get("mode") == "codeact_ask"
        save_memory("user", user_text)
        send_telegram("▶️ وصلني ردّك، راني نكمل من وين حبست...")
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

    if pending and pending["status"] == "paused_error" and low in ("كمل", "اكمل", "أكمل", "واصل", "resume"):
        send_telegram(f"▶️ راني نواصل المهمة بوضع ({get_active_provider()})...")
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
                user_content = f"{user_content}\n\n[Reference proven Python snippet from past similar task]\n```python\n{skill_hint}\n```"
    messages.append({"role": "user", "content": user_content})

    task_id = uuid.uuid4().hex[:10]
    save_task_checkpoint(task_id, user_text[:120], "running", 0, messages)
    current_task_thread = threading.Thread(
        target=_dispatch_loop, args=(task_id, user_text[:120], messages, 0, None, None), daemon=True
    )
    current_task_thread.start()


# ===================== لوحة help التفاعلية ومراقب الأمن =====================
def send_clean_help():
    msg_count, task_count, skill_count, db_kb = get_db_stats()
    q_count = len(get_quarantine_files())
    w_count = len(whitelist)
    pending = get_latest_active_task()
    task_status = f"{pending['status']} ({pending['goal'][:40]})" if pending else "لا توجد مهمة معلّقة"
    prov = get_active_provider()
    active_model = f"CodeAct / {OLLAMA_MODEL}" if prov == "ollama" else GEMINI_MODEL
    exec_mode = get_exec_mode()
    exec_label = "🔇 سيلونس (خلفية صامتة)" if exec_mode == "silent" else "🖥️ مباشر (تفاعل مع الشاشة)"

    kb = {
        "inline_keyboard": [
            [
                {"text": "🖥️ وضع مباشر", "callback_data": "cmd:direct"},
                {"text": "🔇 وضع سيلونس", "callback_data": "cmd:silent"},
            ],
            [
                {"text": f"✅ القائمة البيضاء ({w_count})", "callback_data": "menu:whitelist"},
                {"text": f"🔒 الحجر ({q_count})", "callback_data": "menu:quarantine"},
            ],
            [
                {"text": f"💬 الرسائل ({msg_count})", "callback_data": "menu:messages"},
                {"text": f"📋 المهام ({task_count})", "callback_data": "menu:tasks"},
                {"text": f"🧠 المهارات ({skill_count})", "callback_data": "menu:skills"},
            ],
            [
                {"text": "🧠 محلي", "callback_data": "cmd:local"},
                {"text": "⚡ سحابي", "callback_data": "cmd:cloud"},
                {"text": "⏹️ وقف", "callback_data": "cmd:stop"},
            ],
            [
                {"text": "▶️ كمل", "callback_data": "cmd:resume"},
                {"text": "🧹 امسح الذاكرة", "callback_data": "cmd:clear"},
                {"text": "🔄 تحديث", "callback_data": "menu:refresh"},
            ],
        ]
    }

    send_telegram(
        f"🛡️ حالة المحرك المستقل\n"
        f"• العقل النشط: {'محلي' if prov == 'ollama' else 'سحابي'} ({active_model})\n"
        f"• وضع التنفيذ: {exec_label}\n"
        f"• القائمة البيضاء: {w_count} برنامج\n"
        f"• القائمة السوداء (الحجر): {q_count} ملف\n"
        f"• الذاكرة الدائمة: {db_kb:.1f} KB ({msg_count} رسالة | {task_count} مهمة | {skill_count} مهارة)\n"
        f"• حالة المهمة: {task_status}\n\n"
        f"👇 اضغط على أي زر للاستعراض أو التبديل:",
        reply_markup=kb,
    )


def handle_menu_callback(data):
    if data == "menu:refresh":
        send_clean_help()
        return

    if data == "cmd:direct":
        set_exec_mode("direct")
        send_telegram("🖥️ تم تفعيل الوضع المباشر (يمكن للوكيل فتح البرامج والنوافذ على الشاشة).")
        return

    if data == "cmd:silent":
        set_exec_mode("silent")
        send_telegram("🔇 تم تفعيل الوضع الصامت (سيلونس): كل المهام ومعاينات المجلدات ستتم في الخلفية بدون أي حركة على الشاشة.")
        return

    if data == "menu:whitelist":
        items = sorted(whitelist)
        body = "\n".join(f"• {x}" for x in items) if items else "القائمة فارغة."
        send_telegram(f"✅ القائمة البيضاء ({len(items)} برنامج):\n\n{body}")
        return

    if data == "menu:quarantine":
        files = get_quarantine_files()
        body = "\n".join(f"• {f}" for f in files) if files else "لا توجد ملفات محجورة حالياً."
        send_telegram(f"🔒 القائمة السوداء / الحجر ({len(files)} ملف):\n\n{body}")
        return

    if data == "menu:messages":
        with db_lock:
            conn = sqlite3.connect(STATE_DB)
            rows = conn.execute("SELECT timestamp, role, content FROM memory ORDER BY id DESC LIMIT 15").fetchall()
            conn.close()
        if not rows:
            send_telegram("💬 لا توجد رسائل محفوظة في الذاكرة حالياً.")
            return
        lines = []
        for ts, role, content in reversed(rows):
            icon = "👤" if role == "user" else "🤖"
            short = content.replace("\n", " ")[:120]
            lines.append(f"{icon} [{ts[5:16]}] {short}")
        send_telegram("💬 آخر 15 رسالة في الذاكرة:\n\n" + "\n".join(lines))
        return

    if data == "menu:tasks":
        with db_lock:
            conn = sqlite3.connect(STATE_DB)
            rows = conn.execute("SELECT status, goal, step_count, updated_at FROM tasks ORDER BY updated_at DESC LIMIT 15").fetchall()
            conn.close()
        if not rows:
            send_telegram("📋 لا توجد مهام مسجلة حالياً.")
            return
        lines = [f"• [{st}] ({steps} خطوة) {g[:60]} — {ts[5:16]}" for st, g, steps, ts in rows]
        send_telegram("📋 آخر 15 مهمة:\n\n" + "\n".join(lines))
        return

    if data == "menu:skills":
        with db_lock:
            conn = sqlite3.connect(STATE_DB)
            rows = conn.execute("SELECT id, goal, created_at FROM skills ORDER BY id DESC LIMIT 15").fetchall()
            conn.close()
        if not rows:
            send_telegram("🧠 لا توجد مهارات محفوظة بعد.")
            return
        lines = [f"• #{sid}: {g[:70]} ({ts[5:16]})" for sid, g, ts in rows]
        send_telegram("🧠 آخر 15 مهارة محفوظة:\n\n" + "\n".join(lines))
        return

    if data == "cmd:local":
        set_active_provider("ollama")
        send_telegram(f"🧠 تم التبديل إلى الوضع المحلي (CodeAct / {OLLAMA_MODEL}).")
    elif data == "cmd:cloud":
        if not _get_valid_gemini_keys():
            send_telegram("⚠️ ضع مفتاح GEMINI_API_KEYS أولاً في أعلى ملف manus_agent.py.")
        else:
            set_active_provider("gemini")
            send_telegram(f"⚡ تم التبديل إلى الوضع السحابي ({GEMINI_MODEL} — مفاتيح متاحة: {len(_get_valid_gemini_keys())}).")
    elif data == "cmd:stop":
        if current_task_thread and current_task_thread.is_alive():
            task_cancel_event.set()
        else:
            p = get_latest_active_task()
            if p:
                save_task_checkpoint(p["id"], p["goal"], "cancelled", p["step_count"], p["messages"])
                send_telegram("⏹️ تم إلغاء المهمة المعلّقة.")
            else:
                send_telegram("ℹ️ لا توجد مهمة قيد التشغيل حالياً.")
    elif data == "cmd:resume":
        start_or_resume_task("كمل")
    elif data == "cmd:clear":
        clear_memory_db()
        send_telegram("🧹 تم مسح ذاكرة الدردشة بنجاح. يمكنك البدء من جديد الآن.")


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
                    elif data.startswith(("menu:", "cmd:")):
                        handle_menu_callback(data)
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
                        send_telegram(f"📥 تحفظ الملف في: {saved}")
                        cap = (msg.get("caption") or "").strip()
                        if cap:
                            start_or_resume_task(f"أرسل المستخدم ملفاً محفوظاً في {saved}. المطلوب: {cap}")
                    continue

                text = (msg.get("text") or "").strip()
                if not text:
                    continue

                low = text.lstrip("/").lower()
                if low in ("help", "مساعدة"):
                    send_clean_help()
                elif low in ("سيلونس", "صامت", "وضع صامت", "silent"):
                    set_exec_mode("silent")
                    send_telegram("🔇 تم تفعيل الوضع الصامت (سيلونس): كل المهام ومعاينات المجلدات ستتم في الخلفية بدون أي حركة على الشاشة.")
                elif low in ("مباشر", "وضع مباشر", "direct"):
                    set_exec_mode("direct")
                    send_telegram("🖥️ تم تفعيل الوضع المباشر (يمكن للوكيل فتح البرامج والنوافذ على الشاشة).")
                elif low in ("امسح الذاكرة", "مسح الذاكرة", "clear"):
                    clear_memory_db()
                    send_telegram("🧹 تم مسح ذاكرة الدردشة بنجاح. يمكنك البدء من جديد الآن.")
                elif low in ("محلي", "وضع محلي", "local"):
                    set_active_provider("ollama")
                    send_telegram(f"🧠 تم التبديل إلى الوضع المحلي (CodeAct / {OLLAMA_MODEL}).")
                elif low in ("سحابي", "وضع سحابي", "cloud", "gemini"):
                    if not _get_valid_gemini_keys():
                        send_telegram("⚠️ ضع مفتاح GEMINI_API_KEYS أولاً في أعلى ملف manus_agent.py.")
                    else:
                        set_active_provider("gemini")
                        send_telegram(f"⚡ تم التبديل إلى الوضع السحابي ({GEMINI_MODEL} — مفاتيح متاحة: {len(_get_valid_gemini_keys())}).")
                elif low in ("وقف", "ايقاف", "إيقاف", "stop"):
                    if current_task_thread and current_task_thread.is_alive():
                        task_cancel_event.set()
                    else:
                        p = get_latest_active_task()
                        if p:
                            save_task_checkpoint(p["id"], p["goal"], "cancelled", p["step_count"], p["messages"])
                            send_telegram("⏹️ تم إلغاء المهمة المعلّقة.")
                        else:
                            send_telegram("ℹ️ لا توجد مهمة قيد التشغيل حالياً.")
                else:
                    start_or_resume_task(text)
        except Exception:
            time.sleep(4)


def main():
    ensure_single_instance()
    os.makedirs(WORKSPACE_DIR, exist_ok=True)
    os.makedirs(INBOX_DIR, exist_ok=True)
    os.makedirs(QUARANTINE_DIR, exist_ok=True)
    ensure_runtime_helper()
    init_db()
    mark_all_running_paused()

    threading.Thread(target=monitor_network, daemon=True).start()
    prov = get_active_provider()
    active_model = f"CodeAct / {OLLAMA_MODEL}" if prov == "ollama" else GEMINI_MODEL
    mode_txt = "🔇 سيلونس" if get_exec_mode() == "silent" else "🖥️ مباشر"
    send_telegram(f"✅ المحرك المستقل شغال ({'محلي' if prov == 'ollama' else 'سحابي'}: {active_model} | {mode_txt}).")
    listen_telegram()


if __name__ == "__main__":
    main()

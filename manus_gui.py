import os
import sys
import time
import threading
import subprocess
import tkinter as tk
import requests
import customtkinter as ctk
from tkinter import messagebox

try:
    from PIL import Image, ImageTk
    PIL_OK = True
except Exception:
    PIL_OK = False

# تحديد مجلد التطبيق الحقيقي
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

# إعدادات التحديثات والإشعارات عن بُعد
CURRENT_VERSION = "1.5"
UPDATE_JSON_URL = "https://raw.githubusercontent.com/jamilmirr13/ghtmares-updates/main/update.json"
DEFAULT_AGENT_URL = "https://raw.githubusercontent.com/jamilmirr13/ghtmares-updates/main/manus_agent.py"
DEFAULT_GUI_URL = "https://raw.githubusercontent.com/jamilmirr13/ghtmares-updates/main/manus_gui.py"

import manus_agent as agent

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")


def has_arabic(text: str) -> bool:
    return any("\u0600" <= ch <= "\u06FF" or "\u0750" <= ch <= "\u077F" or "\u08A0" <= ch <= "\u08FF" for ch in str(text))


class NightmaresApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(f"Nightmares Agent v{CURRENT_VERSION} — الوكيل الذكي المستقل")
        self.geometry("1160x720")
        self.minsize(960, 620)
        self.configure(fg_color="#F1F5F9")

        self.telegram_thread = None
        self.telegram_running = False
        self.pending_approval_task_id = None
        self.latest_update = None
        self.is_task_paused = False
        self._chat_images = []
        self._shown_screenshots = set()

        # تهيئة مجلدات وقاعدة بيانات المحرك
        os.makedirs(agent.WORKSPACE_DIR, exist_ok=True)
        os.makedirs(agent.INBOX_DIR, exist_ok=True)
        os.makedirs(agent.QUARANTINE_DIR, exist_ok=True)
        agent.ensure_runtime_helper()
        agent.init_db()
        agent.mark_all_running_paused()
        self._load_saved_credentials()

        # التحول التلقائي للوضع المحلي إذا لم يتوفر مفتاح Gemini عند التشغيل
        if agent.get_active_provider() == "gemini" and not agent._get_valid_gemini_keys():
            agent.set_active_provider("ollama")

        # ربط مخرجات المحرك (النصوص والصور والحالة) بواجهة التطبيق
        self._orig_send_telegram = agent.send_telegram
        agent.send_telegram = self._bridged_send_telegram
        agent.on_screenshot_ready = lambda path, cap="": self.after(0, lambda p=path, c=cap: self.append_screenshot(p, c))
        agent.on_status_change = lambda msg="": self.after(0, lambda m=msg: self._set_working_status(m))

        for photo_fn in ("send_photo", "send_telegram_photo"):
            if hasattr(agent, photo_fn):
                orig_fn = getattr(agent, photo_fn)
                setattr(agent, photo_fn, self._make_bridged_photo_fn(orig_fn))

        threading.Thread(target=agent.monitor_network, daemon=True).start()

        self._build_ui()
        self._refresh_status_labels()
        self._check_ollama_async()
        self._check_for_updates_async()

        self.append_chat(
            "النظام",
            f"أهلاً بك في Nightmares Agent (الإصدار {CURRENT_VERSION})\n"
            "• يمكنك الدردشة وتنفيذ المهام محلياً مباشرة من هنا.\n"
            "• لربط البوت بتيليغرام أو إضافة مفتاح Gemini السحابي، اضغط على زر «ربط تيليغرام / API».",
        )

    # ===================== تحميل بيانات الربط =====================
    def _load_saved_credentials(self):
        saved_chat = agent.get_setting("custom_chat_id", "")
        saved_token = agent.get_setting("custom_bot_token", "")
        saved_gemini = agent.get_setting("custom_gemini_key", "")
        if saved_chat:
            agent.CHAT_ID = saved_chat
        if saved_token:
            agent.BOT_TOKEN = saved_token
        if saved_gemini:
            agent.GEMINI_API_KEYS = [saved_gemini]

    def _is_telegram_ready(self) -> bool:
        return bool(
            self.telegram_running
            and agent.BOT_TOKEN
            and "ضع_توكن" not in agent.BOT_TOKEN
            and agent.CHAT_ID
            and "ضع_رقم" not in str(agent.CHAT_ID)
        )

    # ===================== جسر الرسائل ولقطات الشاشة =====================
    def _make_bridged_photo_fn(self, orig_fn):
        def _bridged_photo(photo_path, caption="", *args, **kwargs):
            if photo_path and os.path.exists(photo_path):
                self._shown_screenshots.add(os.path.abspath(photo_path))
                self.after(0, lambda p=photo_path, c=caption: self.append_screenshot(p, c))
            if self._is_telegram_ready():
                try:
                    return orig_fn(photo_path, caption, *args, **kwargs)
                except Exception:
                    return False
            return True
        return _bridged_photo

    def _find_recent_screenshot(self):
        now = time.time()
        candidates = []
        for folder in (agent.WORKSPACE_DIR, BASE_DIR, os.getcwd()):
            if not os.path.isdir(folder):
                continue
            try:
                for fname in os.listdir(folder):
                    if fname.lower().endswith((".png", ".jpg", ".jpeg")):
                        fpath = os.path.abspath(os.path.join(folder, fname))
                        if fpath not in self._shown_screenshots and (now - os.path.getmtime(fpath)) <= 15:
                            candidates.append((os.path.getmtime(fpath), fpath))
            except Exception:
                pass
        if candidates:
            candidates.sort(reverse=True)
            return candidates[0][1]
        return None

    def _bridged_send_telegram(self, text, reply_markup=None):
        clean_text = str(text)
        if "إرسال لقطة الشاشة إلى تيلجرام" in clean_text or "إرسال لقطة الشاشة إلى تيليغرام" in clean_text:
            recent_img = self._find_recent_screenshot()
            if recent_img:
                self._shown_screenshots.add(recent_img)
                self.after(0, lambda p=recent_img: self.append_screenshot(p, "لقطة شاشة الجهاز"))
            if not self._is_telegram_ready():
                clean_text = "تم التقاط لقطة الشاشة وعرضها في المحادثة."

        self.after(0, lambda t=clean_text, rm=reply_markup: self._handle_agent_message(t, rm))
        if self._is_telegram_ready():
            try:
                return self._orig_send_telegram(text, reply_markup=reply_markup)
            except Exception:
                return False
        return True

    def _handle_agent_message(self, text, reply_markup):
        self._set_working_status("")
        self.append_chat("Nightmares", text)
        self._refresh_status_labels()
        if reply_markup and "inline_keyboard" in reply_markup:
            for row in reply_markup["inline_keyboard"]:
                for btn in row:
                    cb = btn.get("callback_data", "")
                    if cb.startswith("approve:"):
                        self.pending_approval_task_id = cb.split(":", 1)[1]
                        self._show_approval_bar(True)
                        return

    # ===================== بناء الواجهة العصرية الفاتحة =====================
    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0)
        self.grid_rowconfigure(0, weight=1)

        # ---- القسم الأيسر: منطقة المحادثة ----
        chat_frame = ctk.CTkFrame(
            self, fg_color="#FFFFFF", corner_radius=16, border_width=1, border_color="#E2E8F0"
        )
        chat_frame.grid(row=0, column=0, sticky="nsew", padx=(14, 7), pady=14)
        chat_frame.grid_rowconfigure(1, weight=1)
        chat_frame.grid_columnconfigure(0, weight=1)

        # الشريط العلوي الراقي (بطاقة النموذج + بطاقة وضعية التنفيذ)
        top_bar = ctk.CTkFrame(
            chat_frame, fg_color="#F8FAFC", height=54, corner_radius=12, border_width=1, border_color="#E2E8F0"
        )
        top_bar.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 8))

        # بطاقة النموذج النشط (أقصى اليمين)
        self.model_pill = ctk.CTkFrame(
            top_bar, fg_color="#EFF6FF", corner_radius=8, border_width=1, border_color="#BFDBFE"
        )
        self.model_pill.pack(side="right", padx=(6, 12), pady=10)
        self.model_lbl = ctk.CTkLabel(
            self.model_pill,
            text="🧠 محلي  •  qwen3:8b",
            text_color="#1D4ED8",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        )
        self.model_lbl.pack(padx=12, pady=4)

        # بطاقة وضعية التنفيذ (مباشر / في الخلفية)
        self.mode_pill = ctk.CTkFrame(
            top_bar, fg_color="#ECFDF5", corner_radius=8, border_width=1, border_color="#A7F3D0"
        )
        self.mode_pill.pack(side="right", padx=4, pady=10)
        self.mode_lbl = ctk.CTkLabel(
            self.mode_pill,
            text="🖥️ مباشر",
            text_color="#047857",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        )
        self.mode_lbl.pack(padx=12, pady=4)

        # مؤشر العمل الحي أثناء التفكير والتنفيذ
        self.work_lbl = ctk.CTkLabel(
            top_bar,
            text="",
            text_color="#2563EB",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        )
        self.work_lbl.pack(side="right", padx=10, pady=10)

        # زر الإشعارات (أقصى اليسار)
        self.notif_btn = ctk.CTkButton(
            top_bar,
            text="🔔 الإشعارات",
            width=115,
            height=32,
            corner_radius=8,
            fg_color="#FFFFFF",
            hover_color="#E2E8F0",
            text_color="#1E293B",
            border_width=1,
            border_color="#CBD5E1",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self.open_notifications_dialog,
        )
        self.notif_btn.pack(side="left", padx=(12, 6), pady=10)

        # مؤشر جاهزية المحرك المحلي
        self.ollama_lbl = ctk.CTkLabel(
            top_bar,
            text="● جارٍ الفحص...",
            text_color="#64748B",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        )
        self.ollama_lbl.pack(side="left", padx=8, pady=10)

        # صندوق المحادثة (ثابت تماماً بدون أي انزياح أفقي عند التحديد والنسخ)
        self.chat_box = ctk.CTkTextbox(
            chat_frame,
            wrap="word",
            fg_color="#FFFFFF",
            text_color="#1E293B",
            border_width=1,
            border_color="#E2E8F0",
            corner_radius=12,
            font=ctk.CTkFont(family="Segoe UI", size=14),
            state="disabled",
        )
        self.chat_box.grid(row=1, column=0, sticky="nsew", padx=12, pady=4)

        tb = self.chat_box._textbox
        tb.configure(
            wrap="word",
            selectbackground="#BFDBFE",
            selectforeground="#0F172A",
            padx=14,
            pady=10,
            spacing1=2,
            spacing3=4,
        )
        tb.tag_configure("sender_user", foreground="#2563EB", justify="right", font=("Segoe UI", 12, "bold"), spacing1=10, spacing3=2)
        tb.tag_configure("sender_agent", foreground="#059669", justify="right", font=("Segoe UI", 12, "bold"), spacing1=10, spacing3=2)
        tb.tag_configure("sender_sys", foreground="#475569", justify="right", font=("Segoe UI", 12, "bold"), spacing1=10, spacing3=2)
        tb.tag_configure("body_rtl", foreground="#1E293B", justify="right", font=("Segoe UI", 13), lmargin1=16, lmargin2=16, rmargin=8)
        tb.tag_configure("body_ltr", foreground="#334155", justify="left", font=("Consolas", 12), lmargin1=16, lmargin2=16, rmargin=16)
        tb.tag_configure("img_line", justify="right")
        tb.tag_configure("sep_space", font=("Segoe UI", 6), spacing1=6, spacing3=6)

        # قفل التمرير الأفقي نهائياً حتى لا تتحرك الكتابة يميناً وشمالاً أثناء التظليل بالفأرة
        def _lock_xview(*_args):
            self.after_idle(lambda: tb.tk.call(tb._w, "xview", "moveto", "0.0"))

        tb.bind("<B1-Motion>", _lock_xview, add="+")
        tb.bind("<ButtonRelease-1>", _lock_xview, add="+")
        tb.bind("<Shift-MouseWheel>", lambda e: "break")
        tb.bind("<Configure>", _lock_xview, add="+")

        # تفعيل النسخ بـ Ctrl+C وقائمة الزر الأيمن للفأرة
        tb.bind("<Control-c>", self._copy_selected_text)
        tb.bind("<Control-C>", self._copy_selected_text)
        tb.bind("<Control-Insert>", self._copy_selected_text)
        tb.bind("<Button-3>", self._show_chat_menu)

        self.chat_menu = tk.Menu(self, tearoff=0, font=("Segoe UI", 10))
        self.chat_menu.add_command(label="📋 نسخ النص المحدد", command=self._copy_selected_text)
        self.chat_menu.add_command(label="📄 نسخ كل المحادثة", command=self._copy_all_chat)

        # شريط موافقة فلتر الأمان
        self.approval_bar = ctk.CTkFrame(
            chat_frame, fg_color="#FFFBEB", corner_radius=10, border_width=1, border_color="#F59E0B"
        )
        ctk.CTkLabel(
            self.approval_bar,
            text="🛡️ فلتر الأمان ينتظر قرارك لتنفيذ الأمر الحساس:",
            text_color="#92400E",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
        ).pack(side="right", padx=12, pady=8)
        ctk.CTkButton(
            self.approval_bar,
            text="✅ موافق (نفّذ)",
            fg_color="#10B981",
            hover_color="#059669",
            text_color="#FFFFFF",
            width=125,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=lambda: self._decide_approval("approve"),
        ).pack(side="left", padx=6, pady=6)
        ctk.CTkButton(
            self.approval_bar,
            text="❌ رفض (إلغاء)",
            fg_color="#EF4444",
            hover_color="#DC2626",
            text_color="#FFFFFF",
            width=125,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=lambda: self._decide_approval("reject"),
        ).pack(side="left", padx=6, pady=6)

        # شريط الإدخال السفلي
        input_frame = ctk.CTkFrame(chat_frame, fg_color="transparent")
        input_frame.grid(row=3, column=0, sticky="ew", padx=12, pady=(6, 12))
        input_frame.grid_columnconfigure(1, weight=1)

        self.send_btn = ctk.CTkButton(
            input_frame,
            text="إرسال ◀",
            width=110,
            height=44,
            corner_radius=12,
            fg_color="#2563EB",
            hover_color="#1D4ED8",
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            command=self.on_send,
        )
        self.send_btn.grid(row=0, column=0, padx=(0, 8))

        self.entry = ctk.CTkEntry(
            input_frame,
            placeholder_text="اكتب أمرك أو رسالتك هنا...",
            height=44,
            corner_radius=12,
            fg_color="#F8FAFC",
            text_color="#0F172A",
            placeholder_text_color="#94A3B8",
            border_width=1,
            border_color="#CBD5E1",
            justify="right",
            font=ctk.CTkFont(family="Segoe UI", size=14),
        )
        self.entry.grid(row=0, column=1, sticky="ew")
        self.entry.bind("<Return>", lambda e: self.on_send())

        # ---- القسم الأيمن: لوحة التحكم والإعدادات ----
        sidebar = ctk.CTkFrame(
            self,
            width=295,
            fg_color="#FFFFFF",
            corner_radius=16,
            border_width=1,
            border_color="#E2E8F0",
        )
        sidebar.grid(row=0, column=1, sticky="nsew", padx=(7, 14), pady=14)
        sidebar.grid_propagate(False)

        header_box = ctk.CTkFrame(sidebar, fg_color="#F8FAFC", corner_radius=10, border_width=1, border_color="#E2E8F0")
        header_box.pack(fill="x", padx=12, pady=(12, 10))
        ctk.CTkLabel(
            header_box,
            text="لوحة التحكم والإعدادات",
            text_color="#0F172A",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
        ).pack(pady=8)

        ctk.CTkButton(
            sidebar,
            text="🔗 ربط تيليغرام / API",
            fg_color="#2563EB",
            hover_color="#1D4ED8",
            text_color="#FFFFFF",
            height=40,
            corner_radius=10,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=self.open_link_dialog,
        ).pack(fill="x", padx=12, pady=(2, 6))

        self.tg_toggle_btn = ctk.CTkButton(
            sidebar,
            text="▶️ تشغيل بوت تيليغرام",
            fg_color="#10B981",
            hover_color="#059669",
            text_color="#FFFFFF",
            height=38,
            corner_radius=10,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=self.toggle_telegram_bot,
        )
        self.tg_toggle_btn.pack(fill="x", padx=12, pady=(0, 14))

        # اختيار العقل النشط
        ctk.CTkLabel(
            sidebar,
            text="العقل النشط:",
            text_color="#64748B",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(anchor="e", padx=14)
        prov_row = ctk.CTkFrame(sidebar, fg_color="transparent")
        prov_row.pack(fill="x", padx=10, pady=(4, 10))
        self.btn_prov_ollama = ctk.CTkButton(
            prov_row,
            text="🧠 محلي",
            width=130,
            height=36,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=lambda: self._switch_provider("ollama"),
        )
        self.btn_prov_ollama.pack(side="right", padx=2)
        self.btn_prov_gemini = ctk.CTkButton(
            prov_row,
            text="⚡ سحابي",
            width=130,
            height=36,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=lambda: self._switch_provider("gemini"),
        )
        self.btn_prov_gemini.pack(side="left", padx=2)

        # اختيار وضع التنفيذ
        ctk.CTkLabel(
            sidebar,
            text="وضع التنفيذ:",
            text_color="#64748B",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(anchor="e", padx=14)
        mode_row = ctk.CTkFrame(sidebar, fg_color="transparent")
        mode_row.pack(fill="x", padx=10, pady=(4, 12))
        self.btn_mode_direct = ctk.CTkButton(
            mode_row,
            text="🖥️ مباشر",
            width=130,
            height=36,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=lambda: self._switch_exec_mode("direct"),
        )
        self.btn_mode_direct.pack(side="right", padx=2)
        self.btn_mode_silent = ctk.CTkButton(
            mode_row,
            text="🔄 في الخلفية",
            width=130,
            height=36,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=lambda: self._switch_exec_mode("silent"),
        )
        self.btn_mode_silent.pack(side="left", padx=2)

        # الأمان والحماية
        ctk.CTkLabel(
            sidebar,
            text="الأمان والحماية:",
            text_color="#64748B",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(anchor="e", padx=14, pady=(2, 4))

        sec_btn_style = dict(
            fg_color="#F8FAFC",
            hover_color="#E2E8F0",
            text_color="#1E293B",
            border_width=1,
            border_color="#E2E8F0",
            height=36,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        )

        self.btn_whitelist = ctk.CTkButton(sidebar, text="✅ القائمة البيضاء", command=self.show_whitelist, **sec_btn_style)
        self.btn_whitelist.pack(fill="x", padx=12, pady=3)
        self.btn_quarantine = ctk.CTkButton(sidebar, text="🔒 الحجر", command=self.show_quarantine, **sec_btn_style)
        self.btn_quarantine.pack(fill="x", padx=12, pady=3)

        # زر إيقاف / استكمال المهمة المتغير اللون
        self.task_toggle_btn = ctk.CTkButton(
            sidebar,
            text="⏹️ إيقاف المهمة",
            fg_color="#DC2626",
            hover_color="#B91C1C",
            text_color="#FFFFFF",
            height=42,
            corner_radius=10,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=self.toggle_task_state,
        )
        self.task_toggle_btn.pack(side="bottom", fill="x", padx=12, pady=14)

    # ===================== النسخ والحالة الحية =====================
    def _copy_selected_text(self, event=None):
        tb = self.chat_box._textbox
        try:
            selected = tb.get("sel.first", "sel.last")
            if selected:
                self.clipboard_clear()
                self.clipboard_append(selected)
        except tk.TclError:
            pass
        return "break"

    def _copy_all_chat(self):
        tb = self.chat_box._textbox
        content = tb.get("1.0", "end").strip()
        if content:
            self.clipboard_clear()
            self.clipboard_append(content)

    def _show_chat_menu(self, event):
        try:
            self.chat_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.chat_menu.grab_release()

    def _set_working_status(self, msg: str):
        self.work_lbl.configure(text=msg)

    # ===================== نظام الإشعارات والتحديث عن بُعد =====================
    def _check_for_updates_async(self):
        def _worker():
            try:
                r = requests.get(UPDATE_JSON_URL, timeout=6)
                if r.status_code == 200:
                    data = r.json()
                    self.latest_update = data
                    if data.get("version") and data.get("version") != CURRENT_VERSION:
                        self.after(
                            0,
                            lambda: self.notif_btn.configure(
                                text="🔔 تحديث جديد (1)",
                                fg_color="#DC2626",
                                hover_color="#B91C1C",
                                text_color="#FFFFFF",
                                border_color="#DC2626",
                            ),
                        )
            except Exception:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def open_notifications_dialog(self):
        win = ctk.CTkToplevel(self)
        win.title("الإشعارات والتحديثات")
        win.geometry("480x320")
        win.configure(fg_color="#F8FAFC")
        win.grab_set()

        data = self.latest_update
        if not data or data.get("version") == CURRENT_VERSION:
            ctk.CTkLabel(
                win,
                text=f"أنت تستخدم أحدث إصدار حالياً (v{CURRENT_VERSION}).",
                text_color="#475569",
                font=ctk.CTkFont(family="Segoe UI", size=14),
            ).pack(pady=85)
            ctk.CTkButton(
                win,
                text="🔄 فحص التحديثات الآن",
                fg_color="#2563EB",
                hover_color="#1D4ED8",
                command=lambda: [self._check_for_updates_async(), win.destroy()],
            ).pack()
            return

        title = data.get("title", "تحديث النظام")
        ver = data.get("version", CURRENT_VERSION)
        ctk.CTkLabel(
            win,
            text=f"{title} (الإصدار {ver})",
            text_color="#0F172A",
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
        ).pack(pady=(18, 8))

        msg_box = ctk.CTkTextbox(
            win,
            height=130,
            width=430,
            wrap="word",
            fg_color="#FFFFFF",
            text_color="#1E293B",
            border_width=1,
            border_color="#CBD5E1",
            font=ctk.CTkFont(family="Segoe UI", size=13),
        )
        msg_box.insert("1.0", data.get("message", ""))
        msg_box.configure(state="disabled")
        msg_box.pack(padx=20, pady=6)

        def apply_update():
            agent_url = data.get("agent_url") or DEFAULT_AGENT_URL
            gui_url = data.get("gui_url") or DEFAULT_GUI_URL
            try:
                r_agent = requests.get(agent_url, timeout=25)
                if r_agent.status_code == 200 and len(r_agent.text) > 500:
                    with open(os.path.join(BASE_DIR, "manus_agent.py"), "w", encoding="utf-8") as f:
                        f.write(r_agent.text)

                r_gui = requests.get(gui_url, timeout=25)
                if r_gui.status_code == 200 and len(r_gui.text) > 500:
                    with open(os.path.join(BASE_DIR, "manus_gui.py"), "w", encoding="utf-8") as f:
                        f.write(r_gui.text)

                messagebox.showinfo("تم التحديث بنجاح", "تم تثبيت التحديث الجديد! سيتم إعادة تشغيل التطبيق الآن.")
                win.destroy()
                if getattr(sys, "frozen", False):
                    subprocess.Popen([sys.executable])
                else:
                    subprocess.Popen([sys.executable] + sys.argv)
                self.destroy()
            except Exception as e:
                messagebox.showerror("خطأ في التحديث", f"تعذر تحميل التحديث:\n{e}")

        ctk.CTkButton(
            win,
            text="⬇️ تحميل وتثبيت التحديث الآن",
            fg_color="#10B981",
            hover_color="#059669",
            text_color="#FFFFFF",
            height=40,
            corner_radius=10,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=apply_update,
        ).pack(pady=14)

    # ===================== وظائف الدردشة وعرض الصور =====================
    def append_chat(self, sender, message):
        self.chat_box.configure(state="normal")
        tb = self.chat_box._textbox

        if sender == "أنت":
            tag = "sender_user"
            header = f"👤 {sender}"
        elif sender == "Nightmares":
            tag = "sender_agent"
            header = f"🤖 {sender}"
        else:
            tag = "sender_sys"
            header = f"ℹ️ {sender}"

        tb.insert("end", header + "\n", tag)

        for line in str(message).split("\n"):
            if has_arabic(line):
                tb.insert("end", line + "\n", "body_rtl")
            else:
                tb.insert("end", line + "\n", "body_ltr")

        tb.insert("end", "\n", "sep_space")
        tb.tk.call(tb._w, "xview", "moveto", "0.0")
        self.chat_box.see("end")
        self.chat_box.configure(state="disabled")

    def append_screenshot(self, photo_path, caption=""):
        if not photo_path or not os.path.exists(photo_path):
            return
        self.chat_box.configure(state="normal")
        tb = self.chat_box._textbox

        tb.insert("end", "📸 لقطة شاشة الجهاز\n", "sender_agent")
        if caption and "تيلجرام" not in caption and "تيليغرام" not in caption:
            tb.insert("end", caption + "\n", "body_rtl")

        if PIL_OK:
            try:
                pil_img = Image.open(photo_path)
                max_w = 440
                ratio = max_w / float(pil_img.width)
                new_h = max(120, int(float(pil_img.height) * ratio))
                pil_img = pil_img.resize((max_w, new_h), Image.Resampling.LANCZOS)
                tk_img = ImageTk.PhotoImage(pil_img)
                self._chat_images.append(tk_img)
                tb.image_create("end", image=tk_img, padx=12, pady=6)
                tb.insert("end", "\n", "img_line")
            except Exception:
                pass

        open_btn = ctk.CTkButton(
            tb,
            text="🔍 فتح الصورة بالحجم الكامل",
            width=190,
            height=30,
            corner_radius=8,
            fg_color="#EFF6FF",
            hover_color="#DBEAFE",
            text_color="#1D4ED8",
            border_width=1,
            border_color="#BFDBFE",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=lambda p=photo_path: os.startfile(p),
        )
        tb.window_create("end", window=open_btn, padx=12, pady=4)
        tb.insert("end", "\n\n", "sep_space")
        tb.tk.call(tb._w, "xview", "moveto", "0.0")
        self.chat_box.see("end")
        self.chat_box.configure(state="disabled")

    def _set_task_btn_running(self):
        self.is_task_paused = False
        self.task_toggle_btn.configure(
            text="⏹️ إيقاف المهمة",
            fg_color="#DC2626",
            hover_color="#B91C1C",
        )

    def _set_task_btn_paused(self):
        self.is_task_paused = True
        self.task_toggle_btn.configure(
            text="▶️ استكمال المهمة",
            fg_color="#10B981",
            hover_color="#059669",
        )

    def on_send(self):
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, "end")
        self._set_task_btn_running()
        self._set_working_status("⏳ جارٍ التفكير والتنفيذ...")
        self.append_chat("أنت", text)
        threading.Thread(target=agent.start_or_resume_task, args=(text,), daemon=True).start()

    def _show_approval_bar(self, show):
        if show:
            self.approval_bar.grid(row=2, column=0, sticky="ew", padx=12, pady=6)
        else:
            self.approval_bar.grid_forget()

    def _decide_approval(self, decision):
        tid = self.pending_approval_task_id
        self.pending_approval_task_id = None
        self._show_approval_bar(False)
        self._set_working_status("⏳ جارٍ التنفيذ...")
        threading.Thread(target=agent.resume_approval_decision, args=(decision, tid), daemon=True).start()

    # ===================== تحديث الحالات والأزرار بصمت =====================
    def _refresh_status_labels(self):
        prov = agent.get_active_provider()
        mode = agent.get_exec_mode()

        # تحديث بطاقة النموذج النشط في الشريط العلوي
        if prov == "ollama":
            self.model_pill.configure(fg_color="#EFF6FF", border_color="#BFDBFE")
            self.model_lbl.configure(text=f"🧠 محلي  •  {agent.OLLAMA_MODEL}", text_color="#1D4ED8")
        else:
            self.model_pill.configure(fg_color="#F5F3FF", border_color="#DDD6FE")
            self.model_lbl.configure(text=f"⚡ سحابي  •  {agent.GEMINI_MODEL}", text_color="#6D28D9")

        # تحديث بطاقة وضعية التنفيذ في الشريط العلوي
        if mode == "silent":
            self.mode_pill.configure(fg_color="#FFFBEB", border_color="#FDE68A")
            self.mode_lbl.configure(text="🔄 في الخلفية", text_color="#B45309")
        else:
            self.mode_pill.configure(fg_color="#ECFDF5", border_color="#A7F3D0")
            self.mode_lbl.configure(text="🖥️ مباشر", text_color="#047857")

        active_style = dict(fg_color="#2563EB", hover_color="#1D4ED8", text_color="#FFFFFF", border_width=0)
        inactive_style = dict(fg_color="#F1F5F9", hover_color="#E2E8F0", text_color="#334155", border_width=1, border_color="#CBD5E1")

        self.btn_prov_ollama.configure(**(active_style if prov == "ollama" else inactive_style))
        self.btn_prov_gemini.configure(**(active_style if prov == "gemini" else inactive_style))
        self.btn_mode_direct.configure(**(active_style if mode == "direct" else inactive_style))
        self.btn_mode_silent.configure(**(active_style if mode == "silent" else inactive_style))

        self.btn_whitelist.configure(text=f"✅ القائمة البيضاء ({len(agent.whitelist)})")
        self.btn_quarantine.configure(text=f"🔒 الحجر ({len(agent.get_quarantine_files())})")

    def _check_ollama_async(self):
        def _worker():
            try:
                r = requests.get(f"{agent.OLLAMA_URL}/api/tags", timeout=3)
                if r.status_code == 200:
                    txt = "● المحرك جاهز"
                    color = "#059669"
                else:
                    txt = "● المحرك غير متصل"
                    color = "#D97706"
            except Exception:
                txt = "● المحرك متوقف"
                color = "#DC2626"
            self.after(0, lambda: self.ollama_lbl.configure(text=txt, text_color=color))

        threading.Thread(target=_worker, daemon=True).start()

    def _switch_provider(self, prov):
        if prov == "gemini" and not agent._get_valid_gemini_keys():
            messagebox.showwarning("تنبيه", "أضف مفتاح Gemini API أولاً من زر «ربط تيليغرام / API».")
            return
        agent.set_active_provider(prov)
        self._refresh_status_labels()

    def _switch_exec_mode(self, mode):
        agent.set_exec_mode(mode)
        self._refresh_status_labels()

    def show_whitelist(self):
        items = sorted(agent.whitelist)
        self.append_chat("القائمة البيضاء", "\n".join(f"• {x}" for x in items) if items else "القائمة فارغة.")

    def show_quarantine(self):
        files = agent.get_quarantine_files()
        self.append_chat("الحجر", "\n".join(f"• {f}" for f in files) if files else "لا توجد ملفات محجورة حالياً.")

    def toggle_task_state(self):
        if not self.is_task_paused:
            if agent.current_task_thread and agent.current_task_thread.is_alive():
                agent.task_cancel_event.set()
            self._set_task_btn_paused()
            self._set_working_status("")
        else:
            agent.task_cancel_event.clear()
            self._set_task_btn_running()
            self._set_working_status("⏳ جارٍ استكمال المهمة...")
            threading.Thread(target=agent.start_or_resume_task, args=("كمل",), daemon=True).start()

    # ===================== نافذة ربط تيليغرام و API =====================
    def open_link_dialog(self):
        win = ctk.CTkToplevel(self)
        win.title("ربط تيليغرام وإعدادات API")
        win.geometry("470x370")
        win.configure(fg_color="#F8FAFC")
        win.grab_set()

        lbl_style = dict(text_color="#0F172A", font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"))
        entry_style = dict(
            width=420,
            height=36,
            fg_color="#FFFFFF",
            text_color="#0F172A",
            border_width=1,
            border_color="#CBD5E1",
            corner_radius=8,
        )

        ctk.CTkLabel(win, text="رقم المعرّف (Telegram Chat ID):", **lbl_style).pack(anchor="e", padx=25, pady=(20, 4))
        chat_entry = ctk.CTkEntry(win, **entry_style)
        chat_entry.insert(0, str(agent.CHAT_ID) if "ضع_رقم" not in str(agent.CHAT_ID) else "")
        chat_entry.pack(padx=25)

        ctk.CTkLabel(win, text="توكن البوت (Telegram Bot Token):", **lbl_style).pack(anchor="e", padx=25, pady=(14, 4))
        token_entry = ctk.CTkEntry(win, show="*", **entry_style)
        token_entry.insert(0, agent.BOT_TOKEN if "ضع_توكن" not in agent.BOT_TOKEN else "")
        token_entry.pack(padx=25)

        ctk.CTkLabel(win, text="مفتاح Gemini API (للوضع السحابي):", **lbl_style).pack(anchor="e", padx=25, pady=(14, 4))
        gemini_entry = ctk.CTkEntry(win, show="*", **entry_style)
        valid_keys = agent._get_valid_gemini_keys()
        if valid_keys:
            gemini_entry.insert(0, valid_keys[0])
        gemini_entry.pack(padx=25)

        def save_and_close():
            cid = chat_entry.get().strip()
            tok = token_entry.get().strip()
            gkey = gemini_entry.get().strip()
            if cid:
                agent.CHAT_ID = cid
                agent.set_setting("custom_chat_id", cid)
            if tok:
                agent.BOT_TOKEN = tok
                agent.set_setting("custom_bot_token", tok)
            if gkey:
                agent.GEMINI_API_KEYS = [gkey]
                agent.set_setting("custom_gemini_key", gkey)
            self._refresh_status_labels()
            win.destroy()

        ctk.CTkButton(
            win,
            text="💾 حفظ الإعدادات",
            fg_color="#2563EB",
            hover_color="#1D4ED8",
            text_color="#FFFFFF",
            height=40,
            width=180,
            corner_radius=10,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=save_and_close,
        ).pack(pady=24)

    def toggle_telegram_bot(self):
        if self.telegram_running:
            messagebox.showinfo("تيليغرام", "بوت تيليغرام يعمل بالفعل في الخلفية.")
            return
        if not agent.BOT_TOKEN or "ضع_توكن" in agent.BOT_TOKEN or not agent.CHAT_ID or "ضع_رقم" in str(agent.CHAT_ID):
            messagebox.showwarning("تنبيه", "أدخل رقم Chat ID وتوكن البوت أولاً من زر «ربط تيليغرام / API».")
            return
        self.telegram_running = True
        self.tg_toggle_btn.configure(text="✅ بوت تيليغرام متصل", fg_color="#059669")
        self.telegram_thread = threading.Thread(target=agent.listen_telegram, daemon=True)
        self.telegram_thread.start()
        self._refresh_status_labels()


if __name__ == "__main__":
    app = NightmaresApp()
    app.mainloop()

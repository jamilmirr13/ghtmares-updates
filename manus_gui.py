import os
import sys
import threading
import subprocess
import tkinter as tk
from datetime import datetime
import requests
import customtkinter as ctk
from tkinter import messagebox

try:
    from PIL import Image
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

# إعدادات التحديثات السحابية عن بُعد
CURRENT_VERSION = "2.0"
UPDATE_JSON_URL = "https://raw.githubusercontent.com/jamilmirr13/ghtmares-updates/main/update.json"
DEFAULT_AGENT_URL = "https://raw.githubusercontent.com/jamilmirr13/ghtmares-updates/main/manus_agent.py"
DEFAULT_GUI_URL = "https://raw.githubusercontent.com/jamilmirr13/ghtmares-updates/main/manus_gui.py"

import manus_agent as agent

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")


def has_arabic(text: str) -> bool:
    return any("\u0600" <= ch <= "\u06FF" or "\u0750" <= ch <= "\u077F" or "\u08A0" <= ch <= "\u08FF" for ch in str(text))


def format_rtl_display(text: str) -> str:
    """تنسيق عرض عربي مستقر داخل البطاقات الثابتة بدون تكسّر أو قفز للنقاط وعلامات الترقيم."""
    out_lines = []
    for line in str(text).split("\n"):
        if line.strip() and has_arabic(line):
            out_lines.append(f"\u200F{line}\u200F")
        else:
            out_lines.append(line)
    return "\n".join(out_lines)


class NightmaresApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title(f"Nightmares Agent v{CURRENT_VERSION} — الوكيل الذكي المستقل")
        self.geometry("1180x730")
        self.minsize(960, 620)
        self.configure(fg_color="#F1F5F9")

        self.telegram_thread = None
        self.telegram_running = False
        self.pending_approval_task_id = None
        self.latest_update = None
        self.is_task_paused = False
        self._msg_labels = []
        self._chat_ctk_images = []

        # تهيئة مجلدات وقاعدة بيانات المحرك
        os.makedirs(agent.WORKSPACE_DIR, exist_ok=True)
        os.makedirs(agent.INBOX_DIR, exist_ok=True)
        os.makedirs(agent.QUARANTINE_DIR, exist_ok=True)
        agent.init_db()
        agent.mark_all_running_paused()
        self._load_saved_credentials()

        if agent.get_active_provider() == "gemini" and not agent._get_valid_gemini_keys():
            agent.set_active_provider("ollama")

        # ربط مخرجات المحرك بواجهة التطبيق
        self._orig_send_telegram = agent.send_telegram
        agent.send_telegram = self._bridged_send_telegram
        agent.on_screenshot_ready = lambda path, cap="": self.after(0, lambda p=path, c=cap: self.append_screenshot(p, c))
        agent.on_status_change = lambda msg="": self.after(0, lambda m=msg: self._set_working_status(m))

        threading.Thread(target=agent.monitor_network, daemon=True).start()

        self._build_ui()
        self._refresh_status_labels()
        self._check_ollama_async()
        self._check_for_updates_async()

        self.append_chat(
            "النظام",
            f"أهلاً بك في Nightmares Agent (الإصدار {CURRENT_VERSION}).\n"
            "• جاهز لتنفيذ جميع الأوامر على جهازك مباشرة (إنشاء الملفات، تشغيل وإغلاق البرامج، لقطات الشاشة، وأوامر النظام).\n"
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

    # ===================== جسر الرسائل =====================
    def _bridged_send_telegram(self, text, reply_markup=None):
        self.after(0, lambda t=str(text), rm=reply_markup: self._handle_agent_message(t, rm))
        if self._is_telegram_ready():
            try:
                return self._orig_send_telegram(text, reply_markup=reply_markup)
            except Exception:
                return False
        return True

    def _handle_agent_message(self, text, reply_markup):
        self._set_working_status("")
        net_alert_id = None
        if reply_markup and "inline_keyboard" in reply_markup:
            for row in reply_markup["inline_keyboard"]:
                for btn in row:
                    cb = btn.get("callback_data", "")
                    if cb.startswith("approve:"):
                        self.pending_approval_task_id = cb.split(":", 1)[1]
                        self._show_approval_bar(True)
                    elif cb.startswith("kill:"):
                        net_alert_id = cb.split(":", 1)[1]

        self.append_chat("Nightmares", text, net_alert_id=net_alert_id)
        self._refresh_status_labels()

    # ===================== بناء الواجهة العصرية =====================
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

        # الشريط العلوي النظيف (اسم النموذج + وضعية التنفيذ فقط)
        top_bar = ctk.CTkFrame(
            chat_frame, fg_color="#F8FAFC", height=54, corner_radius=12, border_width=1, border_color="#E2E8F0"
        )
        top_bar.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 8))

        self.model_pill = ctk.CTkFrame(
            top_bar, fg_color="#EFF6FF", corner_radius=8, border_width=1, border_color="#BFDBFE"
        )
        self.model_pill.pack(side="right", padx=(6, 12), pady=10)
        self.model_lbl = ctk.CTkLabel(
            self.model_pill,
            text=format_rtl_display("🧠 محلي • qwen3:8b"),
            text_color="#1D4ED8",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        )
        self.model_lbl.pack(padx=12, pady=4)

        self.mode_pill = ctk.CTkFrame(
            top_bar, fg_color="#ECFDF5", corner_radius=8, border_width=1, border_color="#A7F3D0"
        )
        self.mode_pill.pack(side="right", padx=4, pady=10)
        self.mode_lbl = ctk.CTkLabel(
            self.mode_pill,
            text=format_rtl_display("🖥️ مباشر"),
            text_color="#047857",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        )
        self.mode_lbl.pack(padx=12, pady=4)

        self.work_lbl = ctk.CTkLabel(
            top_bar,
            text="",
            text_color="#2563EB",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        )
        self.work_lbl.pack(side="right", padx=10, pady=10)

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

        self.ollama_lbl = ctk.CTkLabel(
            top_bar,
            text="● جارٍ الفحص...",
            text_color="#64748B",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        )
        self.ollama_lbl.pack(side="left", padx=8, pady=10)

        # سجل المحادثة بنظام البطاقات الثابتة (لا يتحرك النص ولا يتكسر أبداً)
        self.chat_scroll = ctk.CTkScrollableFrame(
            chat_frame,
            fg_color="#F8FAFC",
            corner_radius=12,
            border_width=1,
            border_color="#E2E8F0",
        )
        self.chat_scroll.grid(row=1, column=0, sticky="nsew", padx=12, pady=4)
        self.chat_scroll.grid_columnconfigure(0, weight=1)
        self.chat_scroll.bind("<Configure>", self._on_chat_resize)

        # شريط موافقة فلتر الأمان
        self.approval_bar = ctk.CTkFrame(
            chat_frame, fg_color="#FFFBEB", corner_radius=10, border_width=1, border_color="#F59E0B"
        )
        ctk.CTkLabel(
            self.approval_bar,
            text=format_rtl_display("🛡️ فلتر الأمان ينتظر قرارك لتنفيذ الأمر الحساس:"),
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
        input_frame.grid(row=3, column=0, sticky="ew", padx=12, pady=(8, 12))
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
        self._bind_arabic_shortcuts(self.entry)

        # قائمة الزر الأيمن لخانة الكتابة
        self.entry_menu = tk.Menu(self, tearoff=0, font=("Segoe UI", 10))
        self.entry_menu.add_command(label="📋 لصق", command=lambda: self._entry_paste(self.entry))
        self.entry_menu.add_command(label="📄 نسخ", command=lambda: self._entry_copy(self.entry))
        self.entry_menu.add_command(label="🧹 مسح", command=lambda: self.entry.delete(0, "end"))
        self.entry._entry.bind("<Button-3>", lambda e: self.entry_menu.tk_popup(e.x_root, e.y_root))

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

        ctk.CTkLabel(
            sidebar,
            text=format_rtl_display("العقل النشط:"),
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

        ctk.CTkLabel(
            sidebar,
            text=format_rtl_display("وضع التنفيذ:"),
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

        ctk.CTkLabel(
            sidebar,
            text=format_rtl_display("الأمان والحماية:"),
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

    # ===================== دعم النسخ واللصق حتى مع لوحة المفاتيح العربية =====================
    def _bind_arabic_shortcuts(self, ctk_entry):
        inner = ctk_entry._entry

        def _on_ctrl(event):
            if event.keycode == 86:  # Ctrl+V
                self._entry_paste(ctk_entry)
                return "break"
            if event.keycode == 67:  # Ctrl+C
                self._entry_copy(ctk_entry)
                return "break"
            if event.keycode == 65:  # Ctrl+A
                inner.select_range(0, "end")
                return "break"
            return None

        inner.bind("<Control-KeyPress>", _on_ctrl)

    def _entry_paste(self, ctk_entry):
        try:
            clip = self.clipboard_get()
            ctk_entry.insert("insert", clip)
        except Exception:
            pass

    def _entry_copy(self, ctk_entry):
        try:
            inner = ctk_entry._entry
            if inner.selection_present():
                self.clipboard_clear()
                self.clipboard_append(inner.selection_get())
        except Exception:
            pass

    def _copy_text_with_feedback(self, raw_text, btn):
        self.clipboard_clear()
        self.clipboard_append(raw_text)
        btn.configure(text="✓ تم النسخ", text_color="#059669")
        self.after(1400, lambda: btn.configure(text="📋 نسخ", text_color="#64748B") if btn.winfo_exists() else None)

    def _on_chat_resize(self, event=None):
        width = max(360, self.chat_scroll.winfo_width() - 95)
        for lbl in self._msg_labels:
            if lbl.winfo_exists():
                lbl.configure(wraplength=width)

    def _scroll_to_bottom(self):
        self.update_idletasks()
        try:
            self.chat_scroll._parent_canvas.yview_moveto(1.0)
        except Exception:
            pass

    def _set_working_status(self, msg: str):
        self.work_lbl.configure(text=format_rtl_display(msg) if msg else "")

    # ===================== بطاقات المحادثة الثابتة =====================
    def append_chat(self, sender, message, net_alert_id=None):
        raw_text = str(message).strip()
        if not raw_text:
            return

        if sender == "أنت":
            card_bg, card_border = "#EFF6FF", "#BFDBFE"
            hdr_color, hdr_text = "#1D4ED8", "👤 أنت"
            pad_x = (70, 8)
        elif sender == "Nightmares":
            card_bg, card_border = "#FFFFFF", "#E2E8F0"
            hdr_color, hdr_text = "#059669", "🤖 Nightmares"
            pad_x = (8, 8)
        else:
            card_bg, card_border = "#F1F5F9", "#CBD5E1"
            hdr_color, hdr_text = "#475569", f"ℹ️ {sender}"
            pad_x = (8, 8)

        card = ctk.CTkFrame(
            self.chat_scroll, fg_color=card_bg, corner_radius=12, border_width=1, border_color=card_border
        )
        card.pack(fill="x", padx=pad_x, pady=5)

        # شريط رأس البطاقة (المرسل + الوقت + زر النسخ المباشر)
        header = ctk.CTkFrame(card, fg_color="transparent")
        header.pack(fill="x", padx=12, pady=(8, 2))

        ctk.CTkLabel(
            header,
            text=hdr_text,
            text_color=hdr_color,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(side="right")

        ctk.CTkLabel(
            header,
            text=datetime.now().strftime("%H:%M"),
            text_color="#94A3B8",
            font=ctk.CTkFont(family="Segoe UI", size=11),
        ).pack(side="right", padx=8)

        copy_btn = ctk.CTkButton(
            header,
            text="📋 نسخ",
            width=66,
            height=24,
            corner_radius=6,
            fg_color="transparent",
            hover_color="#E2E8F0",
            text_color="#64748B",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        )
        copy_btn.configure(command=lambda t=raw_text, b=copy_btn: self._copy_text_with_feedback(t, b))
        copy_btn.pack(side="left")

        # نص الرسالة الثابت تماماً
        is_ar = has_arabic(raw_text)
        wrap_w = max(380, self.chat_scroll.winfo_width() - 95)
        body_lbl = ctk.CTkLabel(
            card,
            text=format_rtl_display(raw_text) if is_ar else raw_text,
            text_color="#0F172A",
            justify="right" if is_ar else "left",
            anchor="e" if is_ar else "w",
            wraplength=wrap_w,
            font=ctk.CTkFont(family="Segoe UI" if is_ar else "Consolas", size=13),
        )
        body_lbl.pack(fill="x", padx=14, pady=(2, 10))
        self._msg_labels.append(body_lbl)

        # أزرار سريعة لتنبيهات الشبكة (حجر نهائي / سماح دائم)
        if net_alert_id is not None:
            btn_row = ctk.CTkFrame(card, fg_color="transparent")
            btn_row.pack(fill="x", padx=12, pady=(0, 10))

            def _handle_net(act, aid, row_frame):
                res_msg = agent.resolve_network_alert(act, aid)
                row_frame.destroy()
                self._refresh_status_labels()
                self.append_chat("الأمان", res_msg)

            ctk.CTkButton(
                btn_row,
                text="✅ سماح دائم",
                width=115,
                height=30,
                corner_radius=8,
                fg_color="#10B981",
                hover_color="#059669",
                text_color="#FFFFFF",
                font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
                command=lambda a=net_alert_id, rf=btn_row: _handle_net("allow", a, rf),
            ).pack(side="right", padx=(0, 6))

            ctk.CTkButton(
                btn_row,
                text="🔒 حجر نهائي",
                width=115,
                height=30,
                corner_radius=8,
                fg_color="#DC2626",
                hover_color="#B91C1C",
                text_color="#FFFFFF",
                font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
                command=lambda a=net_alert_id, rf=btn_row: _handle_net("kill", a, rf),
            ).pack(side="right")

        self.after(20, self._scroll_to_bottom)

    def append_screenshot(self, photo_path, caption=""):
        if not photo_path or not os.path.exists(photo_path):
            return

        card = ctk.CTkFrame(
            self.chat_scroll, fg_color="#FFFFFF", corner_radius=12, border_width=1, border_color="#E2E8F0"
        )
        card.pack(fill="x", padx=8, pady=5)

        header = ctk.CTkFrame(card, fg_color="transparent")
        header.pack(fill="x", padx=12, pady=(8, 4))
        ctk.CTkLabel(
            header,
            text=format_rtl_display(f"📸 {caption or 'لقطة شاشة الجهاز'}"),
            text_color="#059669",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(side="right")

        if PIL_OK:
            try:
                pil_img = Image.open(photo_path)
                max_w = 480
                ratio = max_w / float(pil_img.width)
                new_h = max(130, int(float(pil_img.height) * ratio))
                ctk_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(max_w, new_h))
                self._chat_ctk_images.append(ctk_img)
                ctk.CTkLabel(card, image=ctk_img, text="").pack(anchor="e", padx=14, pady=4)
            except Exception:
                pass

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(fill="x", padx=14, pady=(4, 10))
        ctk.CTkButton(
            actions,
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
        ).pack(side="right")

        self.after(20, self._scroll_to_bottom)

    # ===================== نظام الإشعارات والتحديث السحابي =====================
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
                text=format_rtl_display(f"أنت تستخدم أحدث إصدار حالياً (v{CURRENT_VERSION})."),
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
            text=format_rtl_display(f"{title} (الإصدار {ver})"),
            text_color="#0F172A",
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
        ).pack(pady=(18, 8))

        msg_frame = ctk.CTkFrame(win, fg_color="#FFFFFF", corner_radius=10, border_width=1, border_color="#CBD5E1")
        msg_frame.pack(fill="x", padx=24, pady=8)
        ctk.CTkLabel(
            msg_frame,
            text=format_rtl_display(data.get("message", "")),
            text_color="#1E293B",
            justify="right",
            anchor="e",
            wraplength=400,
            font=ctk.CTkFont(family="Segoe UI", size=13),
        ).pack(fill="x", padx=14, pady=14)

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
        ).pack(pady=16)

    # ===================== إرسال الأوامر والتحكم =====================
    def _set_task_btn_running(self):
        self.is_task_paused = False
        self.task_toggle_btn.configure(text="⏹️ إيقاف المهمة", fg_color="#DC2626", hover_color="#B91C1C")

    def _set_task_btn_paused(self):
        self.is_task_paused = True
        self.task_toggle_btn.configure(text="▶️ استكمال المهمة", fg_color="#10B981", hover_color="#059669")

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
        self._set_working_status("⚙️ جارٍ التنفيذ...")
        threading.Thread(target=agent.resume_approval_decision, args=(decision, tid), daemon=True).start()

    # ===================== تحديث الشريط العلوي والأزرار بصمت =====================
    def _refresh_status_labels(self):
        prov = agent.get_active_provider()
        mode = agent.get_exec_mode()

        if prov == "ollama":
            self.model_pill.configure(fg_color="#EFF6FF", border_color="#BFDBFE")
            self.model_lbl.configure(text=format_rtl_display(f"🧠 محلي • {agent.OLLAMA_MODEL}"), text_color="#1D4ED8")
        else:
            self.model_pill.configure(fg_color="#F5F3FF", border_color="#DDD6FE")
            self.model_lbl.configure(text=format_rtl_display(f"⚡ سحابي • {agent.GEMINI_MODEL}"), text_color="#6D28D9")

        if mode == "silent":
            self.mode_pill.configure(fg_color="#FFFBEB", border_color="#FDE68A")
            self.mode_lbl.configure(text=format_rtl_display("🔄 في الخلفية"), text_color="#B45309")
        else:
            self.mode_pill.configure(fg_color="#ECFDF5", border_color="#A7F3D0")
            self.mode_lbl.configure(text=format_rtl_display("🖥️ مباشر"), text_color="#047857")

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
                    txt, color = "● المحرك جاهز", "#059669"
                else:
                    txt, color = "● المحرك غير متصل", "#D97706"
            except Exception:
                txt, color = "● المحرك متوقف", "#DC2626"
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

        ctk.CTkLabel(win, text=format_rtl_display("رقم المعرّف (Telegram Chat ID):"), **lbl_style).pack(anchor="e", padx=25, pady=(20, 4))
        chat_entry = ctk.CTkEntry(win, **entry_style)
        chat_entry.insert(0, str(agent.CHAT_ID) if "ضع_رقم" not in str(agent.CHAT_ID) else "")
        chat_entry.pack(padx=25)
        self._bind_arabic_shortcuts(chat_entry)

        ctk.CTkLabel(win, text=format_rtl_display("توكن البوت (Telegram Bot Token):"), **lbl_style).pack(anchor="e", padx=25, pady=(14, 4))
        token_entry = ctk.CTkEntry(win, show="*", **entry_style)
        token_entry.insert(0, agent.BOT_TOKEN if "ضع_توكن" not in agent.BOT_TOKEN else "")
        token_entry.pack(padx=25)
        self._bind_arabic_shortcuts(token_entry)

        ctk.CTkLabel(win, text=format_rtl_display("مفتاح Gemini API (للوضع السحابي):"), **lbl_style).pack(anchor="e", padx=25, pady=(14, 4))
        gemini_entry = ctk.CTkEntry(win, show="*", **entry_style)
        valid_keys = agent._get_valid_gemini_keys()
        if valid_keys:
            gemini_entry.insert(0, valid_keys[0])
        gemini_entry.pack(padx=25)
        self._bind_arabic_shortcuts(gemini_entry)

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

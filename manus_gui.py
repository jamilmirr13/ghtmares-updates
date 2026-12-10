import os
import re
import sys
import sqlite3
import threading
import subprocess
import requests
import customtkinter as ctk
from tkinter import messagebox

# تحديد مجلد التطبيق الحقيقي (يعمل بدقة سواء كـ .py أو بعد التحويل إلى .exe)
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

# إعدادات التحديثات والإشعارات عن بُعد
CURRENT_VERSION = "1.1"
UPDATE_JSON_URL = "https://raw.githubusercontent.com/jamilmirr13/ghtmares-updates/main/update.json"
DEFAULT_AGENT_URL = "https://raw.githubusercontent.com/jamilmirr13/ghtmares-updates/main/manus_agent.py"
DEFAULT_GUI_URL = "https://raw.githubusercontent.com/jamilmirr13/ghtmares-updates/main/manus_gui.py"

import manus_agent as agent

# تفعيل المظهر الفاتح العصري
ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")


def has_arabic(text: str) -> bool:
    return any("\u0600" <= ch <= "\u06FF" or "\u0750" <= ch <= "\u077F" or "\u08A0" <= ch <= "\u08FF" for ch in str(text))


def rtl(text: str) -> str:
    """ضبط اتجاه النصوص العربية والمختلطة لمنع انقلاب الكلمات وعلامات الترقيم في Tkinter."""
    if not text:
        return text
    lines = str(text).split("\n")
    fixed_lines = []
    for line in lines:
        if not line.strip():
            fixed_lines.append(line)
            continue
        if has_arabic(line):
            # حماية الكلمات الإنجليزية والأرقام والمسارات داخل الجملة العربية
            line_fixed = re.sub(
                r"([A-Za-z0-9_./:@+-]+(?:\s+[A-Za-z0-9_./:@+-]+)*)",
                "\u202A\\1\u202C",
                line,
            )
            fixed_lines.append(f"\u202B\u200F{line_fixed}\u200F\u202C")
        else:
            fixed_lines.append(line)
    return "\n".join(fixed_lines)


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

        # ربط مخرجات المحرك بواجهة التطبيق + تيليغرام
        self._orig_send_telegram = agent.send_telegram
        agent.send_telegram = self._bridged_send_telegram

        # تشغيل مراقب الشبكة في الخلفية
        threading.Thread(target=agent.monitor_network, daemon=True).start()

        self._build_ui()
        self._refresh_status_labels()
        self._check_ollama_async()
        self._check_for_updates_async()

        self.append_chat(
            "النظام",
            f"أهلاً بك في Nightmares Agent (الإصدار {CURRENT_VERSION})\n"
            "• يمكنك الدردشة وتنفيذ المهام محلياً مباشرة من هنا.\n"
            "• لربط البوت بتيليغرام أو إضافة مفتاح Gemini السحابي، اضغط على زر «ربط تيليغرام / API» في القائمة الجانبية.",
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

    # ===================== جسر الرسائل =====================
    def _bridged_send_telegram(self, text, reply_markup=None):
        self.after(0, lambda t=text, rm=reply_markup: self._handle_agent_message(t, rm))
        if (
            self.telegram_running
            and agent.BOT_TOKEN
            and "ضع_توكن" not in agent.BOT_TOKEN
            and agent.CHAT_ID
            and "ضع_رقم" not in str(agent.CHAT_ID)
        ):
            try:
                return self._orig_send_telegram(text, reply_markup=reply_markup)
            except Exception:
                return False
        return True

    def _handle_agent_message(self, text, reply_markup):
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

        # الشريط العلوي
        top_bar = ctk.CTkFrame(
            chat_frame, fg_color="#F8FAFC", height=52, corner_radius=12, border_width=1, border_color="#E2E8F0"
        )
        top_bar.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 8))

        self.status_lbl = ctk.CTkLabel(
            top_bar,
            text=rtl("جارٍ الفحص..."),
            text_color="#0F172A",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
        )
        self.status_lbl.pack(side="right", padx=14, pady=10)

        self.notif_btn = ctk.CTkButton(
            top_bar,
            text=rtl("🔔 الإشعارات"),
            width=120,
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
        self.notif_btn.pack(side="left", padx=(12, 6), pady=9)

        self.ollama_lbl = ctk.CTkLabel(
            top_bar,
            text=rtl("Ollama: جارٍ الفحص..."),
            text_color="#475569",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        )
        self.ollama_lbl.pack(side="left", padx=10, pady=10)

        # صندوق المحادثة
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

        # إعداد تنسيقات المحاذاة والألوان داخل صندوق الدردشة
        tb = self.chat_box._textbox
        tb.tag_configure("sender_user", foreground="#2563EB", justify="right", font=("Segoe UI", 12, "bold"))
        tb.tag_configure("sender_agent", foreground="#059669", justify="right", font=("Segoe UI", 12, "bold"))
        tb.tag_configure("sender_sys", foreground="#475569", justify="right", font=("Segoe UI", 12, "bold"))
        tb.tag_configure("body_rtl", foreground="#1E293B", justify="right", font=("Segoe UI", 13))
        tb.tag_configure("body_ltr", foreground="#334155", justify="left", font=("Consolas", 12))
        tb.tag_configure("divider", foreground="#CBD5E1", justify="center", font=("Segoe UI", 10))

        # شريط موافقة فلتر الأمان
        self.approval_bar = ctk.CTkFrame(
            chat_frame, fg_color="#FFFBEB", corner_radius=10, border_width=1, border_color="#F59E0B"
        )
        ctk.CTkLabel(
            self.approval_bar,
            text=rtl("🛡️ فلتر الأمان ينتظر قرارك لتنفيذ الأمر الحساس:"),
            text_color="#92400E",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
        ).pack(side="right", padx=12, pady=8)
        ctk.CTkButton(
            self.approval_bar,
            text=rtl("✅ موافق (نفّذ)"),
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
            text=rtl("❌ رفض (إلغاء)"),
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
            text=rtl("إرسال ◀"),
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

        # ---- القسم الأيمن: لوحة التحكم الجانبية ----
        sidebar = ctk.CTkScrollableFrame(
            self,
            width=295,
            fg_color="#FFFFFF",
            corner_radius=16,
            border_width=1,
            border_color="#E2E8F0",
            label_text=rtl("لوحة التحكم والإعدادات"),
            label_fg_color="#F8FAFC",
            label_text_color="#0F172A",
            label_font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
        )
        sidebar.grid(row=0, column=1, sticky="nsew", padx=(7, 14), pady=14)

        ctk.CTkButton(
            sidebar,
            text=rtl("🔗 ربط تيليغرام / API"),
            fg_color="#2563EB",
            hover_color="#1D4ED8",
            text_color="#FFFFFF",
            height=40,
            corner_radius=10,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=self.open_link_dialog,
        ).pack(fill="x", padx=6, pady=(6, 5))

        self.tg_toggle_btn = ctk.CTkButton(
            sidebar,
            text=rtl("▶️ تشغيل بوت تيليغرام"),
            fg_color="#10B981",
            hover_color="#059669",
            text_color="#FFFFFF",
            height=36,
            corner_radius=10,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=self.toggle_telegram_bot,
        )
        self.tg_toggle_btn.pack(fill="x", padx=6, pady=(2, 12))

        # اختيار العقل النشط
        ctk.CTkLabel(
            sidebar,
            text=rtl("العقل النشط:"),
            text_color="#64748B",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(anchor="e", padx=8)
        prov_row = ctk.CTkFrame(sidebar, fg_color="transparent")
        prov_row.pack(fill="x", padx=4, pady=4)
        self.btn_prov_ollama = ctk.CTkButton(
            prov_row,
            text=rtl("🧠 محلي"),
            width=128,
            height=34,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=lambda: self._switch_provider("ollama"),
        )
        self.btn_prov_ollama.pack(side="right", padx=3)
        self.btn_prov_gemini = ctk.CTkButton(
            prov_row,
            text=rtl("⚡ سحابي"),
            width=128,
            height=34,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=lambda: self._switch_provider("gemini"),
        )
        self.btn_prov_gemini.pack(side="left", padx=3)

        # اختيار وضع التنفيذ
        ctk.CTkLabel(
            sidebar,
            text=rtl("وضع التنفيذ:"),
            text_color="#64748B",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(anchor="e", padx=8, pady=(8, 0))
        mode_row = ctk.CTkFrame(sidebar, fg_color="transparent")
        mode_row.pack(fill="x", padx=4, pady=4)
        self.btn_mode_direct = ctk.CTkButton(
            mode_row,
            text=rtl("🖥️ مباشر"),
            width=128,
            height=34,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=lambda: self._switch_exec_mode("direct"),
        )
        self.btn_mode_direct.pack(side="right", padx=3)
        self.btn_mode_silent = ctk.CTkButton(
            mode_row,
            text=rtl("🔇 سيلونس"),
            width=128,
            height=34,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=lambda: self._switch_exec_mode("silent"),
        )
        self.btn_mode_silent.pack(side="left", padx=3)

        # استعراض الذاكرة والأمان
        ctk.CTkLabel(
            sidebar,
            text=rtl("استعراض الذاكرة والأمان:"),
            text_color="#64748B",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(anchor="e", padx=8, pady=(12, 4))

        menu_btn_style = dict(
            fg_color="#F8FAFC",
            hover_color="#E2E8F0",
            text_color="#1E293B",
            border_width=1,
            border_color="#E2E8F0",
            height=34,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        )

        self.btn_whitelist = ctk.CTkButton(sidebar, text=rtl("✅ القائمة البيضاء"), command=self.show_whitelist, **menu_btn_style)
        self.btn_whitelist.pack(fill="x", padx=6, pady=3)
        self.btn_quarantine = ctk.CTkButton(sidebar, text=rtl("🔒 الحجر"), command=self.show_quarantine, **menu_btn_style)
        self.btn_quarantine.pack(fill="x", padx=6, pady=3)
        self.btn_messages = ctk.CTkButton(sidebar, text=rtl("💬 الرسائل"), command=self.show_messages, **menu_btn_style)
        self.btn_messages.pack(fill="x", padx=6, pady=3)
        self.btn_tasks = ctk.CTkButton(sidebar, text=rtl("📋 المهام"), command=self.show_tasks, **menu_btn_style)
        self.btn_tasks.pack(fill="x", padx=6, pady=3)
        self.btn_skills = ctk.CTkButton(sidebar, text=rtl("🧠 المهارات"), command=self.show_skills, **menu_btn_style)
        self.btn_skills.pack(fill="x", padx=6, pady=3)

        # أوامر التحكم
        ctk.CTkLabel(
            sidebar,
            text=rtl("أوامر التحكم:"),
            text_color="#64748B",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(anchor="e", padx=8, pady=(12, 4))

        ctk.CTkButton(
            sidebar,
            text=rtl("⏹️ إيقاف المهمة الجارية"),
            fg_color="#FEF2F2",
            hover_color="#FEE2E2",
            text_color="#DC2626",
            border_width=1,
            border_color="#FECACA",
            height=34,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self.stop_task,
        ).pack(fill="x", padx=6, pady=3)

        ctk.CTkButton(
            sidebar,
            text=rtl("🧹 مسح ذاكرة الدردشة"),
            command=self.clear_memory,
            **menu_btn_style,
        ).pack(fill="x", padx=6, pady=3)

        ctk.CTkButton(
            sidebar,
            text=rtl("🔄 تحديث الإحصائيات"),
            command=self._refresh_status_labels,
            **menu_btn_style,
        ).pack(fill="x", padx=6, pady=3)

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
                                text=rtl("🔔 تحديث جديد (1)"),
                                fg_color="#DC2626",
                                hover_color="#B91C1C",
                                text_color="#FFFFFF",
                                border_color="#DC2626",
                            ),
                        )
                    elif data.get("message"):
                        self.after(
                            0,
                            lambda: self.notif_btn.configure(
                                text=rtl("🔔 إشعار (1)"),
                                fg_color="#F59E0B",
                                hover_color="#D97706",
                                text_color="#FFFFFF",
                                border_color="#F59E0B",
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
        if not data:
            ctk.CTkLabel(
                win,
                text=rtl("لا توجد إشعارات أو تحديثات جديدة حالياً."),
                text_color="#475569",
                font=ctk.CTkFont(family="Segoe UI", size=14),
            ).pack(pady=85)
            ctk.CTkButton(
                win,
                text=rtl("🔄 فحص التحديثات الآن"),
                fg_color="#2563EB",
                hover_color="#1D4ED8",
                command=lambda: [self._check_for_updates_async(), win.destroy()],
            ).pack()
            return

        title = data.get("title", "تحديث النظام")
        ver = data.get("version", CURRENT_VERSION)
        ctk.CTkLabel(
            win,
            text=rtl(f"{title} (الإصدار {ver})"),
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
        msg_box.insert("1.0", rtl(data.get("message", "")))
        msg_box.configure(state="disabled")
        msg_box.pack(padx=20, pady=6)

        def apply_update():
            agent_url = data.get("agent_url") or DEFAULT_AGENT_URL
            gui_url = data.get("gui_url") or DEFAULT_GUI_URL
            try:
                # 1. تحديث محرك الذكاء (manus_agent.py)
                r_agent = requests.get(agent_url, timeout=25)
                if r_agent.status_code == 200 and len(r_agent.text) > 500:
                    with open(os.path.join(BASE_DIR, "manus_agent.py"), "w", encoding="utf-8") as f:
                        f.write(r_agent.text)

                # 2. تحديث الواجهة الرسومية (manus_gui.py) إن توفرت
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

        if data.get("version") != CURRENT_VERSION:
            ctk.CTkButton(
                win,
                text=rtl("⬇️ تحميل وتثبيت التحديث الآن"),
                fg_color="#10B981",
                hover_color="#059669",
                text_color="#FFFFFF",
                height=40,
                corner_radius=10,
                font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
                command=apply_update,
            ).pack(pady=14)

    # ===================== وظائف الدردشة والأمان =====================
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

        tb.insert("end", "\n")
        tb.insert("end", rtl(header) + "\n", tag)

        for line in str(message).split("\n"):
            if has_arabic(line):
                tb.insert("end", rtl(line) + "\n", "body_rtl")
            else:
                tb.insert("end", line + "\n", "body_ltr")

        tb.insert("end", "─" * 65 + "\n", "divider")
        self.chat_box.see("end")
        self.chat_box.configure(state="disabled")

    def on_send(self):
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, "end")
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
        threading.Thread(target=agent.resume_approval_decision, args=(decision, tid), daemon=True).start()

    # ===================== تحديث الحالات والأزرار =====================
    def _refresh_status_labels(self):
        prov = agent.get_active_provider()
        mode = agent.get_exec_mode()
        prov_txt = f"🧠 محلي ({agent.OLLAMA_MODEL})" if prov == "ollama" else f"⚡ سحابي ({agent.GEMINI_MODEL})"
        mode_txt = "🔇 صامت" if mode == "silent" else "🖥️ مباشر"
        tg_txt = "متصل" if self.telegram_running else "متوقف"
        self.status_lbl.configure(text=rtl(f"{prov_txt}  •  {mode_txt}  •  تيليغرام: {tg_txt}"))

        # تمييز الزر النشط باللون الأزرق وغير النشط بالرمادي الفاتح
        active_style = dict(fg_color="#2563EB", hover_color="#1D4ED8", text_color="#FFFFFF", border_width=0)
        inactive_style = dict(fg_color="#F1F5F9", hover_color="#E2E8F0", text_color="#334155", border_width=1, border_color="#CBD5E1")

        self.btn_prov_ollama.configure(**(active_style if prov == "ollama" else inactive_style))
        self.btn_prov_gemini.configure(**(active_style if prov == "gemini" else inactive_style))
        self.btn_mode_direct.configure(**(active_style if mode == "direct" else inactive_style))
        self.btn_mode_silent.configure(**(active_style if mode == "silent" else inactive_style))

        msg_c, task_c, skill_c, _ = agent.get_db_stats()
        self.btn_whitelist.configure(text=rtl(f"✅ القائمة البيضاء ({len(agent.whitelist)})"))
        self.btn_quarantine.configure(text=rtl(f"🔒 الحجر ({len(agent.get_quarantine_files())})"))
        self.btn_messages.configure(text=rtl(f"💬 الرسائل ({msg_c})"))
        self.btn_tasks.configure(text=rtl(f"📋 المهام ({task_c})"))
        self.btn_skills.configure(text=rtl(f"🧠 المهارات ({skill_c})"))

    def _check_ollama_async(self):
        def _worker():
            try:
                r = requests.get(f"{agent.OLLAMA_URL}/api/tags", timeout=3)
                if r.status_code == 200:
                    models = [m.get("name", "") for m in r.json().get("models", [])]
                    txt = f"Ollama: شغّال ({len(models)})"
                    color = "#059669"
                else:
                    txt = "Ollama: غير متصل"
                    color = "#D97706"
            except Exception:
                txt = "Ollama: متوقف"
                color = "#DC2626"
            self.after(0, lambda: self.ollama_lbl.configure(text=rtl(txt), text_color=color))

        threading.Thread(target=_worker, daemon=True).start()

    def _switch_provider(self, prov):
        if prov == "gemini" and not agent._get_valid_gemini_keys():
            messagebox.showwarning("تنبيه", "أضف مفتاح Gemini API أولاً من زر «ربط تيليغرام / API».")
            return
        agent.set_active_provider(prov)
        self._refresh_status_labels()
        self.append_chat("النظام", f"تم التبديل إلى الوضع {'المحلي (Ollama)' if prov == 'ollama' else 'السحابي (Gemini)'}.")

    def _switch_exec_mode(self, mode):
        agent.set_exec_mode(mode)
        self._refresh_status_labels()
        self.append_chat("النظام", "تم تفعيل الوضع الصامت (سيلونس)." if mode == "silent" else "تم تفعيل الوضع المباشر.")

    def show_whitelist(self):
        items = sorted(agent.whitelist)
        self.append_chat("القائمة البيضاء", "\n".join(f"• {x}" for x in items) if items else "القائمة فارغة.")

    def show_quarantine(self):
        files = agent.get_quarantine_files()
        self.append_chat("الحجر", "\n".join(f"• {f}" for f in files) if files else "لا توجد ملفات محجورة حالياً.")

    def show_messages(self):
        with agent.db_lock:
            conn = sqlite3.connect(agent.STATE_DB)
            rows = conn.execute("SELECT timestamp, role, content FROM memory ORDER BY id DESC LIMIT 15").fetchall()
            conn.close()
        if not rows:
            self.append_chat("الرسائل", "لا توجد رسائل محفوظة.")
            return
        lines = [f"{'👤' if r == 'user' else '🤖'} [{ts[5:16]}] {c.replace(chr(10), ' ')[:110]}" for ts, r, c in reversed(rows)]
        self.append_chat("آخر 15 رسالة", "\n".join(lines))

    def show_tasks(self):
        with agent.db_lock:
            conn = sqlite3.connect(agent.STATE_DB)
            rows = conn.execute("SELECT status, goal, step_count, updated_at FROM tasks ORDER BY updated_at DESC LIMIT 15").fetchall()
            conn.close()
        if not rows:
            self.append_chat("المهام", "لا توجد مهام مسجلة.")
            return
        lines = [f"• [{st}] ({steps} خطوة) {g[:60]} — {ts[5:16]}" for st, g, steps, ts in rows]
        self.append_chat("آخر 15 مهمة", "\n".join(lines))

    def show_skills(self):
        with agent.db_lock:
            conn = sqlite3.connect(agent.STATE_DB)
            rows = conn.execute("SELECT id, goal, created_at FROM skills ORDER BY id DESC LIMIT 15").fetchall()
            conn.close()
        if not rows:
            self.append_chat("المهارات", "لا توجد مهارات محفوظة بعد.")
            return
        lines = [f"• #{sid}: {g[:70]} ({ts[5:16]})" for sid, g, ts in rows]
        self.append_chat("آخر 15 مهارة", "\n".join(lines))

    def stop_task(self):
        if agent.current_task_thread and agent.current_task_thread.is_alive():
            agent.task_cancel_event.set()
            self.append_chat("النظام", "تم إرسال إشارة إيقاف المهمة الجارية.")
        else:
            p = agent.get_latest_active_task()
            if p:
                agent.save_task_checkpoint(p["id"], p["goal"], "cancelled", p["step_count"], p["messages"])
                self.append_chat("النظام", "تم إلغاء المهمة المعلّقة.")
            else:
                self.append_chat("النظام", "لا توجد مهمة قيد التشغيل حالياً.")

    def clear_memory(self):
        agent.clear_memory_db()
        self._refresh_status_labels()
        self.append_chat("النظام", "تم مسح ذاكرة الدردشة بنجاح.")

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

        ctk.CTkLabel(win, text=rtl("رقم المعرّف (Telegram Chat ID):"), **lbl_style).pack(anchor="e", padx=25, pady=(20, 4))
        chat_entry = ctk.CTkEntry(win, **entry_style)
        chat_entry.insert(0, str(agent.CHAT_ID) if "ضع_رقم" not in str(agent.CHAT_ID) else "")
        chat_entry.pack(padx=25)

        ctk.CTkLabel(win, text=rtl("توكن البوت (Telegram Bot Token):"), **lbl_style).pack(anchor="e", padx=25, pady=(14, 4))
        token_entry = ctk.CTkEntry(win, show="*", **entry_style)
        token_entry.insert(0, agent.BOT_TOKEN if "ضع_توكن" not in agent.BOT_TOKEN else "")
        token_entry.pack(padx=25)

        ctk.CTkLabel(win, text=rtl("مفتاح Gemini API (للوضع السحابي):"), **lbl_style).pack(anchor="e", padx=25, pady=(14, 4))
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
            self.append_chat("النظام", "تم حفظ إعدادات الربط بنجاح.")
            win.destroy()

        ctk.CTkButton(
            win,
            text=rtl("💾 حفظ الإعدادات"),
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
        self.tg_toggle_btn.configure(text=rtl("✅ بوت تيليغرام متصل"), fg_color="#059669")
        self.telegram_thread = threading.Thread(target=agent.listen_telegram, daemon=True)
        self.telegram_thread.start()
        self._refresh_status_labels()
        self.append_chat("النظام", f"تم تشغيل ربط تيليغرام على المعرّف: {agent.CHAT_ID}")


if __name__ == "__main__":
    app = NightmaresApp()
    app.mainloop()

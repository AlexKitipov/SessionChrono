#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import sys
import time
import threading
import shutil
from datetime import datetime
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
import pyperclip

# --------- ЗВУКОВА СИСТЕМА ---------
try:
    import winsound
    HAS_WINSOUND = True
except ImportError:
    HAS_WINSOUND = False

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SOUNDS_DIR = os.path.join(BASE_DIR, "sounds")

SOUND_FILES = {
    "start":  "start.wav",
    "copy":   "copy.wav",
    "error":  "error.wav",
    "pause":  "pause.wav",
    "resume": "resume.wav",
    "save":   "save.wav",
    "open":   "open.wav",
}

BEEP_PATTERNS = {
    "start":  (900, 120),
    "copy":   (1200, 120),
    "error":  (400, 250),
    "pause":  (700, 120),
    "resume": (900, 180),
    "save":   (800, 120),
    "open":   (1000, 100),
}


class SoundManager:
    def __init__(self, root: tk.Tk):
        self.root = root

    def play(self, event: str):
        if event not in BEEP_PATTERNS:
            return

        if HAS_WINSOUND:
            wav_name = SOUND_FILES.get(event)
            if wav_name:
                wav_path = os.path.join(SOUNDS_DIR, wav_name)
                if os.path.exists(wav_path):
                    try:
                        winsound.PlaySound(
                            wav_path,
                            winsound.SND_FILENAME | winsound.SND_ASYNC
                        )
                        return
                    except Exception:
                        pass

            freq, dur = BEEP_PATTERNS[event]
            try:
                winsound.Beep(freq, dur)
                return
            except Exception:
                pass

        try:
            self.root.bell()
        except Exception:
            pass


# --------- ПЪТИЩА И НАСТРОЙКИ ---------
LOG_ROOT = os.path.join(BASE_DIR, "ChronoNotes")
os.makedirs(LOG_ROOT, exist_ok=True)

logging_active = True
last_clip_text = ""
current_file_path = None


# --------- КЛАСИФИКАЦИЯ НА ТЕКСТ ---------
def classify_text(text: str) -> str:
    t = text.strip().lower()

    if any(x in t for x in ("http://", "https://", "www.")):
        return "URL"
    if any(x in t for x in ("exception", "traceback", "error", "stack trace")):
        return "LOG"
    if any(x in t for x in ("def ", "class ", "{", "};", "console.log", "function ")):
        return "CODE"
    if any(x in t for x in ("todo", "трябва", "fix ", "task", "да направя")):
        return "TODO"
    if any(x in t for x in ("copilot", "chatgpt", "assistant", "ai", "модел")):
        return "CHAT"
    return "NOTE"


def make_short_title(text: str, max_len: int = 30) -> str:
    line = text.strip().splitlines()[0] if text.strip() else "empty"
    line = line.replace("\t", " ").strip()
    if len(line) > max_len:
        line = line[:max_len].rsplit(" ", 1)[0] or line[:max_len]
    bad = '<>:"/\\|?*'
    for ch in bad:
        line = line.replace(ch, "_")
    return line or "note"


def build_filename(text: str):
    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    time_str = now.strftime("%H-%M-%S")

    category = classify_text(text)
    short = make_short_title(text)

    folder = os.path.join(LOG_ROOT, date_str, category)
    os.makedirs(folder, exist_ok=True)

    filename = f"{category}_{short}_{date_str}_{time_str}.txt"
    full_path = os.path.join(folder, filename)
    return full_path, folder, short, category


# --------- TOOLTIP ЗА LISTBOX ---------
class ListboxTooltip:
    def __init__(self, widget):
        self.widget = widget
        self.tipwindow = None
        self.text = ""

        widget.bind("<Motion>", self.on_motion)
        widget.bind("<Leave>", self.on_leave)

    def on_motion(self, event):
        index = self.widget.nearest(event.y)
        if index < 0:
            self.hidetip()
            return
        data = self.widget.get(index)
        if not data:
            self.hidetip()
            return
        self.showtip(data, event.x_root + 10, event.y_root + 10)

    def on_leave(self, _event):
        self.hidetip()

    def showtip(self, text, x, y):
        if self.tipwindow:
            self.hidetip()
        self.tipwindow = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        label = tk.Label(
            tw,
            text=text,
            justify=tk.LEFT,
            background="#333333",
            foreground="white",
            relief=tk.SOLID,
            borderwidth=1,
            font=("Segoe UI", 9),
            padx=4,
            pady=2,
        )
        label.pack()

    def hidetip(self):
        tw = self.tipwindow
        if tw:
            tw.destroy()
        self.tipwindow = None


# --------- ГЛАВЕН КЛАС – APP ---------
class ChronoNotepadApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("SessionChrono Notepad Smart Full Edition")
        self.geometry("1100x700")
        self.configure(bg="#2d2d2d")

        self.sound = SoundManager(self)
        self.status_var = tk.StringVar()
        self.last_record_path = None
        self.history = []  # списък от dict: {"title":..., "path":...}

        self._build_style()
        self._build_menu()
        self._build_layout()

        self.status_var.set("🔄 Стартиране на мониторинг...")
        self.sound.play("start")
        self.after(500, self.start_clipboard_thread)

    # ---- UI ----
    def _build_style(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", background="#2d2d2d", foreground="#ffffff", font=("Segoe UI", 10))
        style.configure("TButton", background="#3e3e3e", foreground="#ffffff")
        style.map("TButton", background=[("active", "#505050")])
        style.configure("TLabel", background="#2d2d2d", foreground="#ffffff")

    def _build_menu(self):
        menubar = tk.Menu(self, bg="#2d2d2d", fg="#ffffff")

        file_menu = tk.Menu(menubar, tearoff=0, bg="#2d2d2d", fg="#ffffff")
        file_menu.add_command(label="Нов", command=self.new_file)
        file_menu.add_command(label="Отвори...", command=self.open_file)
        file_menu.add_command(label="Запази", command=self.save_file)
        file_menu.add_command(label="Запази като...", command=self.save_file_as)
        file_menu.add_separator()
        file_menu.add_command(label="Изход", command=self.quit)
        menubar.add_cascade(label="Файл", menu=file_menu)

        tools_menu = tk.Menu(menubar, tearoff=0, bg="#2d2d2d", fg="#ffffff")
        tools_menu.add_command(label="Пауза / Възобнови логване", command=self.toggle_logging)
        tools_menu.add_command(label="Отвори папка с логове", command=self.open_logs_folder)
        tools_menu.add_command(label="Отвори последния запис", command=self.open_last_record)
        tools_menu.add_command(label="Създай ZIP архив на деня", command=self.create_today_zip)
        tools_menu.add_command(label="История на копиранията", command=self.focus_history)
        tools_menu.add_command(label="Търси в логовете", command=self.search_in_logs)
        menubar.add_cascade(label="Инструменти", menu=tools_menu)

        help_menu = tk.Menu(menubar, tearoff=0, bg="#2d2d2d", fg="#ffffff")
        help_menu.add_command(label="За програмата", command=self.show_about)
        menubar.add_cascade(label="Помощ", menu=help_menu)

        self.config(menu=menubar)

    def _build_layout(self):
        main_frame = ttk.Frame(self)
        main_frame.pack(fill="both", expand=True, padx=10, pady=10)

        main_frame.columnconfigure(0, weight=3)
        main_frame.columnconfigure(1, weight=2)
        main_frame.rowconfigure(0, weight=1)

        # Ляво – Notepad
        left_frame = ttk.Frame(main_frame)
        left_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 5))

        self.editor = tk.Text(
            left_frame,
            wrap="word",
            font=("Consolas", 11),
            bg="#1e1e1e",
            fg="#d4d4d4",
            insertbackground="white",
        )
        editor_scroll = ttk.Scrollbar(left_frame, command=self.editor.yview)
        self.editor.configure(yscrollcommand=editor_scroll.set)
        self.editor.pack(side="left", fill="both", expand=True)
        editor_scroll.pack(side="right", fill="y")

        # Дясно – Последно копирано + История
        right_frame = ttk.Frame(main_frame)
        right_frame.grid(row=0, column=1, sticky="nsew", padx=(5, 0))
        right_frame.rowconfigure(0, weight=1)
        right_frame.rowconfigure(1, weight=0)
        right_frame.rowconfigure(2, weight=2)
        right_frame.columnconfigure(0, weight=1)

        ttk.Label(right_frame, text="Последно копирано:", font=("Segoe UI", 11, "bold")).grid(
            row=0, column=0, sticky="w", pady=(0, 5)
        )

        self.last_clip_box = tk.Text(
            right_frame,
            wrap="word",
            font=("Consolas", 10),
            bg="#1e1e1e",
            fg="#d4d4d4",
            insertbackground="white",
            height=10,
        )
        clip_scroll = ttk.Scrollbar(right_frame, command=self.last_clip_box.yview)
        self.last_clip_box.configure(yscrollcommand=clip_scroll.set)
        self.last_clip_box.grid(row=0, column=0, sticky="nsew")
        clip_scroll.grid(row=0, column=1, sticky="ns")

        # Етикет за историята – по-голям и с по-малко празно място
        history_label = ttk.Label(
            right_frame,
            text="История на копиранията",
            font=("Segoe UI", 11, "bold"),
            anchor="center",
        )
        history_label.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 4))

        hist_frame = ttk.Frame(right_frame)
        hist_frame.grid(row=2, column=0, columnspan=2, sticky="nsew")
        right_frame.rowconfigure(2, weight=1)

        self.history_list = tk.Listbox(
            hist_frame,
            bg="#1e1e1e",
            fg="#d4d4d4",
            activestyle="none",
            selectbackground="#264f78",
            selectforeground="#ffffff",
            font=("Consolas", 9),
        )
        hist_scroll = ttk.Scrollbar(hist_frame, command=self.history_list.yview)
        self.history_list.configure(yscrollcommand=hist_scroll.set)
        self.history_list.pack(side="left", fill="both", expand=True)
        hist_scroll.pack(side="right", fill="y")

        self.history_list.bind("<<ListboxSelect>>", self.on_history_select)
        ListboxTooltip(self.history_list)

        # Статус бар
        status_frame = tk.Frame(self, bg="#007acc")
        status_frame.pack(side="bottom", fill="x")
        status_label = tk.Label(
            status_frame,
            textvariable=self.status_var,
            bg="#007acc",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
            padx=5,
            pady=3,
        )
        status_label.pack(fill="x")

    # ---- FILE ОПЕРАЦИИ ----
    def new_file(self):
        global current_file_path
        if self._confirm_discard_changes():
            self.editor.delete("1.0", tk.END)
            current_file_path = None
            self.status_var.set("🆕 Нов файл")

    def open_file(self):
        global current_file_path
        path = filedialog.askopenfilename(
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
            self.editor.delete("1.0", tk.END)
            self.editor.insert(tk.END, content)
            current_file_path = path
            self.status_var.set(f"📂 Отворен: {os.path.basename(path)}")
            self.sound.play("open")
        except Exception as e:
            self.status_var.set(f"⚠️ Грешка при отваряне: {e}")
            self.sound.play("error")

    def save_file(self):
        global current_file_path
        if current_file_path is None:
            return self.save_file_as()
        try:
            text = self.editor.get("1.0", tk.END)
            with open(current_file_path, "w", encoding="utf-8") as f:
                f.write(text)
            self.status_var.set(f"💾 Записан: {os.path.basename(current_file_path)}")
            self.sound.play("save")
        except Exception as e:
            self.status_var.set(f"⚠️ Грешка при запис: {e}")
            self.sound.play("error")

    def save_file_as(self):
        global current_file_path
        path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            text = self.editor.get("1.0", tk.END)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            current_file_path = path
            self.status_var.set(f"💾 Записан като: {os.path.basename(path)}")
            self.sound.play("save")
        except Exception as e:
            self.status_var.set(f"⚠️ Грешка при запис: {e}")
            self.sound.play("error")

    def _confirm_discard_changes(self):
        # за прототип – без сложна проверка
        return True

    # ---- ИНСТРУМЕНТИ ----
    def toggle_logging(self):
        global logging_active
        logging_active = not logging_active
        if logging_active:
            self.status_var.set("▶️ Логването е активно")
            self.sound.play("resume")
        else:
            self.status_var.set("⏸️ Логването е спряно")
            self.sound.play("pause")

    def open_logs_folder(self):
        try:
            if sys.platform.startswith("win"):
                os.startfile(LOG_ROOT)
            elif sys.platform == "darwin":
                os.system(f'open "{LOG_ROOT}"')
            else:
                os.system(f'xdg-open "{LOG_ROOT}"')
        except Exception:
            messagebox.showinfo("Папка", f"Път до логовете:\n{LOG_ROOT}")

    def open_last_record(self):
        if not self.last_record_path or not os.path.exists(self.last_record_path):
            messagebox.showinfo("Няма запис", "Все още няма последен запис.")
            return
        try:
            with open(self.last_record_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.editor.delete("1.0", tk.END)
            self.editor.insert(tk.END, content)
            self.status_var.set(f"📂 Отворен последен запис: {os.path.basename(self.last_record_path)}")
            self.sound.play("open")
        except Exception as e:
            self.status_var.set(f"⚠️ Грешка при отваряне: {e}")
            self.sound.play("error")

    def create_today_zip(self):
        today = datetime.now().strftime("%Y-%m-%d")
        day_folder = os.path.join(LOG_ROOT, today)
        if not os.path.isdir(day_folder):
            messagebox.showinfo("Няма данни", f"Няма логове за днес ({today}).")
            return
        zip_name = os.path.join(LOG_ROOT, f"{today}_session")
        try:
            shutil.make_archive(zip_name, "zip", day_folder)
            self.status_var.set(f"📦 Създаден ZIP: {os.path.basename(zip_name)}.zip")
            self.sound.play("save")
        except Exception as e:
            self.status_var.set(f"⚠️ Грешка при ZIP: {e}")
            self.sound.play("error")

    def focus_history(self):
        self.history_list.focus_set()

    def search_in_logs(self):
        query = simpledialog.askstring("Търсене", "Въведете текст за търсене:")
        if not query:
            return

        matches = []
        for root, _dirs, files in os.walk(LOG_ROOT):
            for name in files:
                if not name.lower().endswith(".txt"):
                    continue
                path = os.path.join(root, name)
                try:
                    with open(path, "r", encoding="utf-8", errors="ignore") as f:
                        content = f.read()
                    if query.lower() in content.lower():
                        matches.append(path)
                except Exception:
                    continue

        if not matches:
            messagebox.showinfo("Резултат", "Няма намерени съвпадения.")
            return

        win = tk.Toplevel(self)
        win.title("Резултати от търсене")
        win.geometry("600x400")
        win.configure(bg="#2d2d2d")

        lb = tk.Listbox(
            win,
            bg="#1e1e1e",
            fg="#d4d4d4",
            activestyle="none",
            selectbackground="#264f78",
            selectforeground="#ffffff",
            font=("Consolas", 9),
        )
        sb = ttk.Scrollbar(win, command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        lb.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        for p in matches:
            lb.insert(tk.END, p)

        def on_select(_event):
            sel = lb.curselection()
            if not sel:
                return
            path = lb.get(sel[0])
            try:
                with open(path, "r", encoding="utf-8") as f:
                    content = f.read()
                self.editor.delete("1.0", tk.END)
                self.editor.insert(tk.END, content)
                self.status_var.set(f"📂 Отворен от търсене: {os.path.basename(path)}")
                self.sound.play("open")
            except Exception as e:
                self.status_var.set(f"⚠️ Грешка при отваряне: {e}")
                self.sound.play("error")

        lb.bind("<<ListboxSelect>>", on_select)

    def show_about(self):
        messagebox.showinfo(
            "За програмата",
            "SessionChrono Notepad Smart Full Edition\n\n"
            "Автоматичен лог на копирания текст + смарт заглавия + Notepad редактор\n"
            "История на копиранията, ZIP архивиране, търсене и звукови сигнали.",
        )

    # ---- CLIPBOARD МОНИТОРИНГ ----
    def start_clipboard_thread(self):
        t = threading.Thread(target=self.clipboard_loop, daemon=True)
        t.start()

    def clipboard_loop(self):
        global last_clip_text
        while True:
            if logging_active:
                try:
                    text = pyperclip.paste()
                    if text and text != last_clip_text:
                        last_clip_text = text
                        self.handle_new_clip(text)
                except Exception:
                    pass
            time.sleep(1.0)

    def handle_new_clip(self, text: str):
        path, folder, short, category = build_filename(text)
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        except Exception as e:
            self.status_var.set(f"⚠️ Грешка при запис: {e}")
            self.sound.play("error")
            return

        self.last_record_path = path
        self.sound.play("copy")

        # обновяване на историята
        self.add_to_history(short, path, category)

        def update_ui():
            self.last_clip_box.config(state="normal")
            self.last_clip_box.delete("1.0", tk.END)
            self.last_clip_box.insert(tk.END, text)
            self.last_clip_box.config(state="normal")
            self.status_var.set(f"✅ Нов запис: {os.path.basename(path)}")

        self.after(0, update_ui)

    # ---- ИСТОРИЯ НА КОПИРАНИЯТА ----
    def add_to_history(self, title: str, path: str, category: str):
        entry = {
            "title": f"[{category}] {title}",
            "path": path,
        }
        self.history.insert(0, entry)
        if len(self.history) > 20:
            self.history = self.history[:20]

        self.history_list.delete(0, tk.END)
        for item in self.history:
            self.history_list.insert(tk.END, item["title"])

    def on_history_select(self, _event):
        sel = self.history_list.curselection()
        if not sel:
            return
        idx = sel[0]
        if idx < 0 or idx >= len(self.history):
            return
        path = self.history[idx]["path"]
        if not os.path.exists(path):
            messagebox.showinfo("Липсва файл", "Този файл вече не съществува.")
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
            self.editor.delete("1.0", tk.END)
            self.editor.insert(tk.END, content)
            self.status_var.set(f"📂 Отворен от история: {os.path.basename(path)}")
            self.sound.play("open")
        except Exception as e:
            self.status_var.set(f"⚠️ Грешка при отваряне: {e}")
            self.sound.play("error")


# --------- MAIN ---------
if __name__ == "__main__":
    app = ChronoNotepadApp()
    app.mainloop()

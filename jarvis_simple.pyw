# -*- coding: utf-8 -*-
"""Простое окно Джарвиса. Запускается автоматически, если HUD-интерфейс не смог стартовать.
Умеет всё то же самое: включить/выключить, журнал, ввод команды текстом, значок в трее."""

import sys
import time
import ctypes
import queue
import threading
import tkinter as tk

import jarvis

EXPECTED_VERSION = "5.0"
if getattr(jarvis, "__version__", None) != EXPECTED_VERSION:
    try:
        ctypes.windll.user32.MessageBoxW(0, "Файлы Джарвиса из разных обновлений. Замените ВСЮ папку Jarvis целиком.",
                                         "Джарвис", 0x10)
    except Exception:
        pass
    sys.exit(1)

_mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "JarvisSimpleSingleInstance")
if ctypes.windll.kernel32.GetLastError() == 183:
    sys.exit(0)

try:
    import comtypes
except ImportError:
    comtypes = None
try:
    import pystray
    from PIL import Image, ImageDraw
except Exception:
    pystray = None

enabled = threading.Event()
stop = threading.Event()
ui_q = queue.Queue()


def log(text):
    ui_q.put(("log", text))


_orig_say = jarvis.say


def say_logged(text, *args, **kwargs):
    log("Джарвис: " + text)
    _orig_say(text, *args, **kwargs)


jarvis.say = say_logged


def worker():
    if comtypes:
        try:
            comtypes.CoInitialize()
        except Exception:
            pass
    jarvis.index_in_background(log)
    try:
        jarvis.restore_reminders(log)
    except Exception:
        pass
    jarvis.prewarm()
    if getattr(jarvis, "GREET_ON_START", False):
        jarvis.greet()
    jarvis.run_voice_loop(enabled.is_set, stop, log, on_exit=lambda: ui_q.put(("set", False)))


def run_manual(text):
    if comtypes:
        try:
            comtypes.CoInitialize()
        except Exception:
            pass
    text = text.lower()
    for w in jarvis.WAKE_WORDS:
        text = text.replace(w, "")
    jarvis.handle(text.strip(" ,."))


root = tk.Tk()
root.title("Джарвис")
root.geometry("460x560")
root.configure(bg="#0b1620")
status = tk.Label(root, text="", font=("Segoe UI", 13, "bold"), bg="#0b1620", fg="#35d4ff")
status.pack(pady=(18, 6))
btn = tk.Button(root, text="", font=("Segoe UI", 16, "bold"), relief="flat", fg="white", height=2, cursor="hand2")
btn.pack(fill="x", padx=28, pady=8)
box = tk.Text(root, bg="#02121c", fg="#8fe3ff", bd=0, font=("Consolas", 10), wrap="word", state="disabled", height=16)
box.pack(fill="both", expand=True, padx=16, pady=8)
entry = tk.Entry(root, bg="#02121c", fg="#8fe3ff", insertbackground="#8fe3ff", relief="flat", font=("Consolas", 11))
entry.pack(fill="x", padx=16, pady=(0, 6), ipady=6)
tk.Button(root, text="Список команд", bg="#12465f", fg="white", relief="flat",
          command=lambda: show_help()).pack(pady=(0, 12))


def add_log(text):
    box.configure(state="normal")
    box.insert("end", text + "\n")
    box.see("end")
    box.configure(state="disabled")


def show_help():
    win = tk.Toplevel(root)
    win.title("Команды Джарвиса")
    win.geometry("680x560")
    t = tk.Text(win, bg="#02121c", fg="#8fe3ff", font=("Consolas", 10), wrap="word")
    t.insert("1.0", jarvis.HELP_TEXT.strip("\n"))
    t.configure(state="disabled")
    t.pack(fill="both", expand=True)


def refresh():
    on = enabled.is_set()
    status.configure(text="● Слушаю — скажите «Джарвис»" if on else "● Выключен", fg="#35d4ff" if on else "#7f8c8d")
    btn.configure(text="ВЫКЛЮЧИТЬ" if on else "ВКЛЮЧИТЬ", bg="#c0392b" if on else "#2ecc71")


def toggle():
    if enabled.is_set():
        enabled.clear()
    else:
        enabled.set()
    refresh()
    jarvis.beep(1100 if enabled.is_set() else 500, 100)


def send(event=None):
    text = entry.get().strip()
    if text:
        entry.delete(0, "end")
        add_log("Вы: " + text)
        threading.Thread(target=run_manual, args=(text,), daemon=True).start()


btn.configure(command=toggle)
entry.bind("<Return>", send)
tray = None


def hide():
    root.withdraw()


def quit_app():
    enabled.clear()
    stop.set()
    try:
        if tray:
            tray.stop()
    except Exception:
        pass
    root.destroy()


root.protocol("WM_DELETE_WINDOW", hide if pystray else quit_app)


def poll():
    try:
        while True:
            kind, *rest = ui_q.get_nowait()
            if kind == "log":
                add_log(rest[0])
            elif kind == "set":
                enabled.set() if rest[0] else enabled.clear()
                refresh()
            elif kind == "show":
                root.deiconify()
                root.lift()
            elif kind == "toggle":
                toggle()
            elif kind == "quit":
                quit_app()
                return
    except queue.Empty:
        pass
    root.after(100, poll)


if pystray:
    try:
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        ImageDraw.Draw(img).ellipse((2, 2, 62, 62), fill=(53, 212, 255, 255))
        tray = pystray.Icon("jarvis_simple", img, "Джарвис", pystray.Menu(
            pystray.MenuItem("Открыть", lambda: ui_q.put(("show",)), default=True),
            pystray.MenuItem("Вкл/выкл", lambda: ui_q.put(("toggle",))),
            pystray.MenuItem("Выход", lambda: ui_q.put(("quit",)))))
        threading.Thread(target=tray.run, daemon=True).start()
    except Exception:
        tray = None

enabled.set()
refresh()
add_log("Простое окно Джарвиса. Скажите «Джарвис» и команду.")
threading.Thread(target=worker, daemon=True).start()
root.after(100, poll)
root.mainloop()

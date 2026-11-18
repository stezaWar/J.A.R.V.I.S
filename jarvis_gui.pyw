# -*- coding: utf-8 -*-
"""
ДЖАРВИС — HUD-интерфейс в стиле «Железного человека» + значок в трее.

  • Клик по ЦЕНТРУ кругов — включить / выключить Джарвиса
  • Вращающиеся кольца, часы, нагрузка ЦП/ОЗУ, батарея, громкость, журнал команд
  • Значок в трее (рядом с часами): клик — открыть окно, правый клик — меню
  • Крестик окна сворачивает в трей, «Выход» — в меню значка

Положите в ОДНУ папку: jarvis.py, jarvis_gui.pyw, jarvis_icon.png
Библиотеки:  pip install pystray pillow psutil
Запуск: двойной клик по jarvis_gui.pyw
"""

import sys
import time
import math
import random
import ctypes
import queue
import threading
import datetime
import tkinter as tk
import tkinter.font as tkfont
from collections import deque
import winreg
from pathlib import Path

import speech_recognition as sr
import pystray
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageTk

import jarvis

EXPECTED_VERSION = "5.0"
if getattr(jarvis, "__version__", None) != EXPECTED_VERSION:
    try:
        ctypes.windll.user32.MessageBoxW(
            0, "Файлы Джарвиса из разных обновлений: jarvis.py и jarvis_gui.pyw должны быть одной версии "
               f"({EXPECTED_VERSION}).\n\nЗамените ВСЮ папку Jarvis целиком новой версией.", "Джарвис", 0x10)
    except Exception:
        pass
    sys.exit(1)

try:
    import comtypes
except ImportError:
    comtypes = None
try:
    import psutil
except ImportError:
    psutil = None

# ---------- только один запущенный экземпляр ----------
_mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "JarvisGuiSingleInstance")
if ctypes.windll.kernel32.GetLastError() == 183:  # уже запущен
    sys.exit(0)

# ---------- общее состояние ----------
enabled = threading.Event()
stop = threading.Event()
ui_q = queue.Queue()

# Палитры: включён — голубой неон, выключен — серый
PALETTES = {
    True: dict(main=(53, 212, 255), mid=(30, 130, 170), dim=(18, 70, 95),
               white=(225, 245, 255), amber=(255, 196, 60)),
    False: dict(main=(120, 132, 140), mid=(76, 84, 90), dim=(42, 48, 52),
                white=(175, 182, 186), amber=(200, 80, 70)),
}


# ======================================================================
#                        ЗНАЧОК В ТРЕЕ (из картинки)
# ======================================================================
ICON_FILE = Path(__file__).resolve().with_name("jarvis_icon.png")
_icon_cache = {}


def _fallback_icon(on):
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, 62, 62), fill=(46, 204, 113, 255) if on else (127, 140, 141, 255))
    try:
        font = ImageFont.truetype("arialbd.ttf", 40)
        d.text((32, 32), "J", fill="white", font=font, anchor="mm")
    except Exception:
        d.text((26, 22), "J", fill="white")
    return img


def make_icon(on):
    """Картинка jarvis_icon.png в круге. Выключен — серая, плюс цветная точка статуса."""
    if on in _icon_cache:
        return _icon_cache[on]
    try:
        size = 128
        src = Image.open(ICON_FILE).convert("RGB")
        side = min(src.size)
        left, top = (src.width - side) // 2, (src.height - side) // 2
        src = src.crop((left, top, left + side, top + side)).resize((size, size), Image.LANCZOS)
        if not on:
            src = ImageEnhance.Color(src).enhance(0.0)
            src = ImageEnhance.Brightness(src).enhance(0.55)
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
        img = src.convert("RGBA")
        img.putalpha(mask)
        d = ImageDraw.Draw(img)
        d.ellipse((size - 50, size - 50, size - 4, size - 4), fill=(15, 15, 20, 255))
        d.ellipse((size - 44, size - 44, size - 10, size - 10),
                  fill=(46, 204, 113, 255) if on else (231, 76, 60, 255))
    except Exception:
        img = _fallback_icon(on)
    _icon_cache[on] = img
    return img


# ======================================================================
#                        РИСОВАНИЕ HUD (PIL, со сглаживанием)
# ======================================================================
# ==== HUD RENDER BEGIN
SS = 2                      # суперсэмплинг для сглаживания
HUD_N = 600                 # размер HUD в пикселях
CEN = HUD_N * SS / 2


def _font(size):
    for name in ("bahnschrift.ttf", "consola.ttf", "segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def pol(r, deg):
    """Полярные координаты: 0° — вверх, по часовой стрелке."""
    a = math.radians(deg - 90)
    return (CEN + r * SS * math.cos(a), CEN + r * SS * math.sin(a))


def circle(d, r, w, color):
    d.ellipse([CEN - r * SS, CEN - r * SS, CEN + r * SS, CEN + r * SS],
              outline=color, width=max(1, int(w * SS)))


def arc(d, r, a0, a1, w, color):
    """r — внешний радиус, толщина идёт внутрь."""
    d.arc([CEN - r * SS, CEN - r * SS, CEN + r * SS, CEN + r * SS],
          a0 - 90, a1 - 90, fill=color, width=max(1, int(w * SS)))


def seg(d, r0, r1, deg, w, color):
    d.line([pol(r0, deg), pol(r1, deg)], fill=color, width=max(1, int(w * SS)))


def quad(d, r0, r1, a0, a1, skew, color):
    d.polygon([pol(r0, a0), pol(r0, a1), pol(r1, a1 + skew), pol(r1, a0 + skew)], fill=color)


def text_polar(layer, text, r, deg, font, fill):
    l, t, rr, b = font.getbbox(text)
    tmp = Image.new("RGBA", (rr - l + 6, b - t + 6), (0, 0, 0, 0))
    ImageDraw.Draw(tmp).text((3 - l, 3 - t), text, font=font, fill=fill)
    tmp = tmp.rotate(-deg, expand=True, resample=Image.BICUBIC)
    x, y = pol(r, deg)
    layer.alpha_composite(tmp, (max(0, int(x - tmp.width / 2)), max(0, int(y - tmp.height / 2))))


def new_layer(base):
    return Image.new("RGBA", (HUD_N * SS, HUD_N * SS), tuple(base) + (0,))


def finish(layer, blur):
    """Свечение (glow) + уменьшение до нормального размера."""
    g = layer.filter(ImageFilter.GaussianBlur(blur * SS))
    g.putalpha(g.getchannel("A").point(lambda v: min(255, v * 2)))
    out = Image.alpha_composite(g, layer)
    return out.resize((HUD_N, HUD_N), Image.LANCZOS)


def crop_c(img, half):
    o = HUD_N // 2 - half
    return img.crop((o, o, o + 2 * half, o + 2 * half)), o


def build_layers(p):
    main, mid, dim, white, amber = p["main"], p["mid"], p["dim"], p["white"], p["amber"]

    def c(rgb, a=255):
        return tuple(rgb) + (a,)

    out = {}

    # ---------- неподвижный слой ----------
    s = new_layer(main)
    d = ImageDraw.Draw(s)
    r = 138
    d.ellipse([CEN - r * SS, CEN - r * SS, CEN + r * SS, CEN + r * SS], fill=(0, 8, 14, 235))
    circle(d, 294, 1, c(dim))
    for deg in (0, 90, 180, 270):
        seg(d, 294, 306, deg, 2, c(main))
    circle(d, 190, 1, c(mid))
    circle(d, 186, 1, c(dim))
    circle(d, 138, 2, c(main))
    circle(d, 104, 1, c(dim))
    for deg in (0, 90, 180, 270):
        seg(d, 104, 138, deg, 1, c(dim))
    rng = random.Random(11)
    placed, tries = 0, 0
    while placed < 11 and tries < 500:   # «радар»: квадраты и треугольники
        tries += 1
        rr_, aa_ = rng.uniform(74, 112), rng.uniform(0, 360)
        x, y = pol(rr_, aa_)
        if abs(y - CEN) < 74 * SS:
            continue
        q = 6 * SS
        if placed % 2 == 0:
            d.rectangle([x - q, y - q, x + q, y + q], outline=c(main), width=SS)
        else:
            pts = [(x, y - q - SS), (x - q - SS, y + q), (x + q + SS, y + q)]
            d.line(pts + [pts[0]], fill=c(main), width=SS)
        d.ellipse([x - 1.6 * SS, y - 1.6 * SS, x + 1.6 * SS, y + 1.6 * SS], fill=c(white))
        placed += 1
    st = finish(s, 4)
    st = Image.alpha_composite(Image.new("RGBA", (HUD_N, HUD_N), (0, 0, 0, 255)), st).convert("RGB")
    out["static"] = st

    # ---------- A: широкое кольцо с косыми белыми штрихами ----------
    a = new_layer(main)
    d = ImageDraw.Draw(a)
    arc(d, 221, 0, 359.9, 22, c(mid, 70))
    circle(d, 225, 2, c(main))
    circle(d, 197, 2, c(main))
    for deg in range(0, 360, 6):
        quad(d, 200, 220, deg, deg + 2.4, 3.2, c(white, 240))
    a_img, a_off = crop_c(finish(a, 6), 250)
    # узор повторяется каждые 6°, поэтому хватает 12 заранее повёрнутых кадров (экономит CPU)
    out["A"] = ([a_img.rotate(-k * 0.5, resample=Image.BILINEAR) for k in range(12)], a_off)

    # ---------- B: шкала с градусами ----------
    b = new_layer(main)
    d = ImageDraw.Draw(b)
    f = _font(10 * SS)
    circle(d, 258, 1, c(mid))
    for deg in range(0, 360, 2):
        ln = 16 if deg % 30 == 0 else (10 if deg % 10 == 0 else 5)
        seg(d, 258, 258 - ln, deg, 1, c(main if deg % 10 == 0 else mid))
    for deg in range(0, 360, 30):
        text_polar(b, f"{deg:03d}", 273, deg, f, c(white, 230))
    for a0, a1 in ((12, 92), (112, 140), (168, 252), (272, 346)):
        arc(d, 291, a0, a1, 3, c(mid))
    for deg in (20, 148, 205, 310):
        x, y = pol(291, deg)
        d.ellipse([x - 3 * SS, y - 3 * SS, x + 3 * SS, y + 3 * SS], fill=c(amber))
    out["B"] = crop_c(finish(b, 5), 300)

    # ---------- C: яркие дуги ----------
    cl = new_layer(main)
    d = ImageDraw.Draw(cl)
    for a0, a1 in ((5, 75), (95, 165), (185, 255), (275, 345)):
        arc(d, 168, a0, a1, 6, c(main))
        arc(d, 158, a0 + 8, a1 - 8, 2, c(white, 220))
    circle(d, 160, 1, c(dim))
    for deg in (0, 90, 180, 270):
        x, y = pol(177, deg)
        d.rectangle([x - 2.5 * SS, y - 2.5 * SS, x + 2.5 * SS, y + 2.5 * SS], fill=c(amber))
    out["C"] = crop_c(finish(cl, 5), 200)

    # ---------- D: внутреннее кольцо с засечками ----------
    dl = new_layer(main)
    d = ImageDraw.Draw(dl)
    circle(d, 126, 1, c(mid))
    for deg in range(0, 360, 6):
        ln = 9 if deg % 30 == 0 else 4
        seg(d, 126, 126 - ln, deg, 1, c(main if deg % 30 == 0 else mid))
    arc(d, 132, 0, 40, 3, c(main))
    arc(d, 132, 180, 220, 3, c(main))
    out["D"] = crop_c(finish(dl, 4), 160)
    return out
# ==== HUD RENDER END


# ======================================================================
#                              АВТОЗАПУСК
# ======================================================================
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart_is_on():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, "Jarvis")
            return True
    except OSError:
        return False


def set_autostart(on):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                pyw = Path(sys.executable).with_name("pythonw.exe")
                exe = pyw if pyw.exists() else Path(sys.executable)
                script = Path(__file__).resolve().with_name("launch.pyw")
                if not script.exists():
                    script = Path(__file__).resolve()
                winreg.SetValueEx(k, "Jarvis", 0, winreg.REG_SZ, f'"{exe}" "{script}" --hidden')
            else:
                try:
                    winreg.DeleteValue(k, "Jarvis")
                except FileNotFoundError:
                    pass
    except OSError as e:
        ui_q.put(("log", f"Не удалось изменить автозапуск: {e}"))


# ======================================================================
#                        ЖУРНАЛ И ПОТОК ПРОСЛУШИВАНИЯ
# ======================================================================
_orig_say = jarvis.say


def say_logged(text, *args, **kwargs):
    ui_q.put(("log", "Джарвис: " + text))
    _orig_say(text, *args, **kwargs)


jarvis.say = say_logged  # все ответы Джарвиса попадают в журнал


def _tts_problem(short, detail):
    ui_q.put(("log", "Голос: " + short))
    ui_q.put(("notify", "Нейроголос не работает: " + short + ". Запустите CHECK.bat"))


jarvis.tts_error_hook = _tts_problem


def log(text):
    ui_q.put(("log", text))


def _com_init():
    if comtypes:
        try:
            comtypes.CoInitialize()
        except Exception:
            pass


ERROR_LOG = Path(__file__).resolve().with_name("jarvis_error.log")


def write_error_log(text):
    try:
        with open(ERROR_LOG, "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.datetime.now():%d.%m.%Y %H:%M:%S}]\n{text}\n")
    except Exception:
        pass


def worker():
    try:
        _worker()
    except Exception:
        import traceback
        err = traceback.format_exc()
        write_error_log(err)
        log("Ошибка в потоке прослушивания, подробности в jarvis_error.log")


def _worker():
    _com_init()
    jarvis.index_in_background(log)                    # программы и игры ищутся в фоне — слушаем сразу
    jarvis.prewarm()                                   # заранее озвучиваем частые фразы
    try:
        n = jarvis.load_custom_commands()
        if n:
            log(f"Своих команд: {n}" if n > 0 else "Ошибка в jarvis_commands.json")
    except Exception:
        pass
    try:
        jarvis.restore_reminders(log)                  # напоминания, поставленные до перезапуска
    except Exception:
        pass
    if getattr(jarvis, "GREET_ON_START", False) and enabled.is_set():
        jarvis.greet()                                 # озвучка не блокирует прослушивание
    # непрерывное прослушивание; команды выполняются в отдельном потоке
    jarvis.run_voice_loop(enabled.is_set, stop, log, on_exit=lambda: ui_q.put(("set", False)))


def run_manual(text):
    _com_init()
    text = text.lower()
    for w in jarvis.WAKE_WORDS:
        text = text.replace(w, "")
    jarvis.handle(text.strip(" ,."))


# ======================================================================
#                                ИНТЕРФЕЙС
# ======================================================================
W, H = 1100, 690
CX, CY = 550, 315
FONT = "Bahnschrift"


def hexc(rgb):
    return "#%02x%02x%02x" % tuple(int(v) for v in rgb)


def mix(a, b, t):
    return hexc([a[i] + (b[i] - a[i]) * t for i in range(3)])


root = tk.Tk()
root.withdraw()                       # пока строим картинки — окно скрыто
root.report_callback_exception = lambda *exc: write_error_log("".join(__import__("traceback").format_exception(*exc)))
root.title("J.A.R.V.I.S.")
root.geometry(f"{W}x{H}")
root.resizable(False, False)
root.configure(bg="black")
try:
    root.iconphoto(True, ImageTk.PhotoImage(make_icon(True)))
except Exception:
    pass

canvas = tk.Canvas(root, width=W, height=H, bg="black", highlightthickness=0)
canvas.pack()

# Готовим слои для обеих палитр (около 1–3 секунд при старте)
LAYERS = {True: build_layers(PALETTES[True]), False: build_layers(PALETTES[False])}
hud_photo = ImageTk.PhotoImage(LAYERS[True]["static"])
canvas.create_image(CX - HUD_N // 2, CY - HUD_N // 2, image=hud_photo, anchor="nw")

# ---------- «окрашиваемые» элементы ----------
tints = []


def reg(item, role):
    tints.append((item, role))
    return item


def label(x, y, text, size=9, role="dim", anchor="w", bold=False, family=FONT, color=None):
    font = (family, size, "bold") if bold else (family, size)
    it = canvas.create_text(x, y, text=text, anchor=anchor, font=font,
                            fill=color or hexc(PALETTES[True][role]))
    if color is None:
        reg(it, role)
    return it


def line(coords, role, width=1):
    return reg(canvas.create_line(*coords, fill=hexc(PALETTES[True][role]), width=width), role)


# ---------- рамки по углам ----------
for (bx, by, dx, dy) in ((14, 14, 1, 1), (W - 14, 14, -1, 1), (14, H - 14, 1, -1), (W - 14, H - 14, -1, -1)):
    line((bx, by + dy * 26, bx, by, bx + dx * 26, by), "mid", 2)

# ---------- левая колонка ----------
LX, RX = 30, 905
label(LX, 38, "SYSTEM  //  J.A.R.V.I.S", 9, "dim")
line((LX, 52, 200, 52), "dim")
f_time = tkfont.Font(family=FONT, size=44)
time_txt = canvas.create_text(LX, 100, text="00:00", anchor="w", fill=hexc(PALETTES[True]["white"]), font=f_time)
sec_txt = label(LX + f_time.measure("00:00") + 6, 112, "00", 16, "mid")
date_txt = label(LX, 142, "", 12, "mid")

label(LX, 190, "ПРОЦЕССОР", 9, "dim")
cpu_val = canvas.create_text(LX, 222, text="--%", anchor="w", font=(FONT, 30),
                             fill=hexc(PALETTES[True]["white"]))
label(LX, 432, "ПАМЯТЬ", 9, "dim")
ram_val = canvas.create_text(LX, 464, text="--%", anchor="w", font=(FONT, 30),
                             fill=hexc(PALETTES[True]["white"]))

label(LX, 508, "ЖУРНАЛ", 9, "dim")
line((LX, 520, 200, 520), "dim")
log_items = [canvas.create_text(LX, 538 + i * 17, text="", anchor="w", font=("Consolas", 9),
                                fill="#ffffff") for i in range(6)]

# ---------- правая колонка ----------
label(RX, 38, "STATUS  PANEL", 9, "dim")
line((RX, 52, RX + 170, 52), "dim")
label(RX, 90, "МИКРОФОН", 9, "dim")
mic_txt = label(RX, 116, "ВКЛ", 18, "main", bold=True)

label(RX, 190, "БАТАРЕЯ", 9, "dim")
bat_val = canvas.create_text(RX, 222, text="--", anchor="w", font=(FONT, 30),
                             fill=hexc(PALETTES[True]["white"]))
label(RX, 432, "ГРОМКОСТЬ", 9, "dim")
vol_val = canvas.create_text(RX, 464, text="--", anchor="w", font=(FONT, 30),
                             fill=hexc(PALETTES[True]["white"]))

# ---------- дуговые индикаторы по бокам ----------
GR = 318
BOX = (CX - GR, CY - GR, CX + GR, CY + GR)
# имя: (начало фона, начало заливки, знак заливки)
GAUGE_DEF = {"cpu": (135, 175, -1), "ram": (185, 185, +1), "bat": (5, 5, +1), "vol": (-45, -5, -1)}
gauges = {}
for name, (bg0, fg0, sign) in GAUGE_DEF.items():
    bg = reg(canvas.create_arc(*BOX, start=bg0, extent=40, style=tk.ARC, width=7,
                               outline=hexc(PALETTES[True]["dim"])), "dim")
    fg = reg(canvas.create_arc(*BOX, start=fg0, extent=0.01 * sign, style=tk.ARC, width=7,
                               outline=hexc(PALETTES[True]["main"])), "main")
    for i in range(11):                                  # шкала
        ang = math.radians(bg0 + 40 * i / 10)
        r0, r1 = GR + 9, GR + (17 if i % 5 == 0 else 13)
        line((CX + r0 * math.cos(ang), CY - r0 * math.sin(ang),
              CX + r1 * math.cos(ang), CY - r1 * math.sin(ang)), "mid")
    gauges[name] = dict(fg=fg, start=fg0, sign=sign)

# ---------- центр ----------
pulse = canvas.create_oval(CX - 146, CY - 146, CX + 146, CY + 146, outline=hexc(PALETTES[True]["dim"]), width=2)
canvas.create_text(CX, CY - 24, text="J.A.R.V.I.S", font=(FONT, 22, "bold"),
                   fill=hexc(PALETTES[True]["white"]))
status_txt = label(CX, CY + 8, "АКТИВЕН", 12, "main", anchor="center", bold=True)
label(CX, CY + 32, "нажмите — вкл / выкл", 8, "mid", anchor="center")
heard_txt = label(CX, CY + 56, "", 9, "white", anchor="center", family="Consolas")

# ---------- кнопки справа внизу ----------
def hud_button(x, y, text, cmd):
    it = canvas.create_text(x, y, text=text, anchor="w", font=("Consolas", 10),
                            fill=hexc(PALETTES[True]["main"]))
    reg(it, "main")
    canvas.tag_bind(it, "<Button-1>", lambda e: cmd())
    canvas.tag_bind(it, "<Enter>", lambda e: (canvas.itemconfigure(it, fill=hexc(PALETTES[enabled.is_set()]["white"])),
                                              canvas.configure(cursor="hand2")))
    canvas.tag_bind(it, "<Leave>", lambda e: (canvas.itemconfigure(it, fill=hexc(PALETTES[enabled.is_set()]["main"])),
                                              canvas.configure(cursor="")))
    return it


def toggle_autostart():
    set_autostart(not autostart_is_on())
    refresh_auto_text()


def refresh_auto_text():
    canvas.itemconfigure(auto_btn, text="[ АВТОЗАПУСК: ВКЛ  ]" if autostart_is_on() else "[ АВТОЗАПУСК: ВЫКЛ ]")


def show_help():
    win = tk.Toplevel(root)
    win.title("Команды Джарвиса")
    win.configure(bg="black")
    win.geometry("660x540")
    t = tk.Text(win, bg="#02121c", fg="#8fe3ff", bd=0, font=("Consolas", 10), wrap="word", padx=12, pady=10)
    t.insert("1.0", jarvis.HELP_TEXT.strip("\n"))
    t.configure(state="disabled")
    t.pack(fill="both", expand=True, padx=10, pady=10)


auto_btn = hud_button(RX, 545, "", toggle_autostart)
hud_button(RX, 575, "[ КОМАНДЫ           ]", show_help)
hud_button(RX, 605, "[ СВЕРНУТЬ В ТРЕЙ   ]", lambda: hide_window())
refresh_auto_text()

# ---------- ручной ввод команды ----------
label(CX - 196, 655, "КОМАНДА  ▸", 9, "mid", anchor="e")
entry = tk.Entry(root, bg="#02121c", fg="#8fe3ff", insertbackground="#8fe3ff", relief="flat",
                 font=("Consolas", 11), highlightthickness=1,
                 highlightbackground=hexc(PALETTES[True]["dim"]), highlightcolor=hexc(PALETTES[True]["main"]))
canvas.create_window(CX, 655, window=entry, width=360, height=26)


def send_manual(event=None):
    text = entry.get().strip()
    if not text:
        return
    entry.delete(0, "end")
    add_log("Вы: " + text)
    threading.Thread(target=run_manual, args=(text,), daemon=True).start()


entry.bind("<Return>", send_manual)

# ---------- журнал ----------
LOG = deque(maxlen=60)


def trunc(s, n):
    return s if len(s) <= n else s[: n - 1] + "…"


def add_log(text):
    LOG.append(text)
    lines = list(LOG)[-6:]
    p = PALETTES[enabled.is_set()]
    for i, item in enumerate(log_items):
        idx = i - (6 - len(lines))
        if idx < 0:
            canvas.itemconfigure(item, text="")
            continue
        age = (len(lines) - 1 - idx) / 5.0      # 0 — самая новая
        base = p["white"] if lines[idx].startswith("Джарвис") else p["main"]
        canvas.itemconfigure(item, text=trunc(lines[idx], 29), fill=mix(base, p["dim"], min(1, age) * 0.85))


# ---------- перекраска по состоянию ----------
def recolor(on):
    p = PALETTES[on]
    for item, role in tints:
        col = hexc(p[role])
        kind = canvas.type(item)
        if kind in ("text", "line"):
            canvas.itemconfigure(item, fill=col)
        elif kind == "arc":
            canvas.itemconfigure(item, outline=col)
    entry.configure(highlightbackground=hexc(p["dim"]), highlightcolor=hexc(p["main"]))
    for item in (cpu_val, ram_val, bat_val, vol_val, time_txt):
        canvas.itemconfigure(item, fill=hexc(p["white"]))


def set_gauge(name, value, text_item, text, danger=False):
    g = gauges[name]
    on = enabled.is_set()
    p = PALETTES[on]
    frac = 0 if value is None else max(0.0, min(1.0, value / 100.0))
    canvas.itemconfigure(g["fg"], extent=g["sign"] * max(0.01, 40 * frac),
                         outline=hexc(p["amber"] if danger else p["main"]))
    canvas.itemconfigure(text_item, text=text)


def refresh_stats():
    now = datetime.datetime.now()
    days = ["ПН", "ВТ", "СР", "ЧТ", "ПТ", "СБ", "ВС"]
    canvas.itemconfigure(time_txt, text=now.strftime("%H:%M"))
    canvas.itemconfigure(sec_txt, text=now.strftime("%S"))
    canvas.itemconfigure(date_txt, text=f"{days[now.weekday()]}  ·  {now:%d.%m.%Y}")

    cpu = ram = None
    bat = None
    if psutil:
        try:
            cpu = psutil.cpu_percent(interval=None)
            ram = psutil.virtual_memory().percent
            bat = psutil.sensors_battery()
        except Exception:
            pass
    set_gauge("cpu", cpu, cpu_val, "--%" if cpu is None else f"{round(cpu)}%", danger=bool(cpu and cpu > 85))
    set_gauge("ram", ram, ram_val, "--%" if ram is None else f"{round(ram)}%", danger=bool(ram and ram > 85))
    if bat is not None:
        txt = f"{round(bat.percent)}%" + (" ⚡" if bat.power_plugged else "")
        set_gauge("bat", bat.percent, bat_val, txt, danger=(bat.percent < 20 and not bat.power_plugged))
    else:
        set_gauge("bat", 100, bat_val, "AC")
    try:
        vol = jarvis.get_volume()
    except Exception:
        vol = None
    set_gauge("vol", vol, vol_val, "--" if vol is None else f"{vol}%")


def stats_tick():
    if root.state() == "normal":
        try:
            refresh_stats()
        except Exception:
            pass
    root.after(1000, stats_tick)


# ---------- анимация колец ----------
angles = {"A": 0.0, "B": 0.0, "C": 0.0, "D": 0.0}
SPEEDS = {"A": 12.0, "B": -4.0, "C": 28.0, "D": -18.0}   # градусов/сек, + по часовой
FRAME_MS = 45          # пауза между кадрами (больше — меньше нагрузка на процессор)
MIN_STEP = 0.45        # кольцо перерисовывается, только если повернулось хотя бы на столько градусов
_last_t = time.perf_counter()
_last_on = None
_rendered = {}         # слой -> (угол, повёрнутая картинка)
activity_until = 0.0


def animate():
    global _last_t, _last_on
    now = time.perf_counter()
    dt = min(now - _last_t, 0.25)
    _last_t = now
    if root.state() == "normal":
        on = enabled.is_set()
        mult = (2.6 if time.time() < activity_until else 1.0) if on else 0.08
        L = LAYERS[on]
        changed = on != _last_on
        if changed:
            _rendered.clear()
            _last_on = on
        for key in angles:
            angles[key] = (angles[key] + SPEEDS[key] * mult * dt) % 360
        for key in ("B", "A", "C", "D"):
            img, off = L[key]
            ang = angles[key]
            prev = _rendered.get(key)
            if key == "A":                       # готовые кадры, период узора 6°
                idx = int((ang % 6.0) / 0.5)
                if prev is None or prev[0] != idx:
                    _rendered[key] = (idx, img[idx])
                    changed = True
            elif prev is None or abs((ang - prev[0] + 180) % 360 - 180) >= MIN_STEP:
                _rendered[key] = (ang, img.rotate(-ang, resample=Image.BILINEAR))
                changed = True
        if changed:
            frame = L["static"].copy()
            for key in ("B", "A", "C", "D"):
                rot = _rendered[key][1]
                o = L[key][1]
                frame.paste(rot, (o, o), rot)
            hud_photo.paste(frame)
        p = PALETTES[on]
        t = (math.sin(now * 2.2) + 1) / 2
        canvas.itemconfigure(pulse, outline=mix(p["dim"], p["main"], t if on else 0.0))
    root.after(FRAME_MS, animate)


# ---------- включить / выключить ----------
def refresh_ui():
    on = enabled.is_set()
    recolor(on)
    canvas.itemconfigure(status_txt, text="АКТИВЕН" if on else "ВЫКЛЮЧЕН")
    canvas.itemconfigure(mic_txt, text="ВКЛ" if on else "ВЫКЛ")
    try:
        tray.icon = make_icon(on)
        tray.title = "Джарвис: включён" if on else "Джарвис: выключен"
        tray.update_menu()
    except Exception:
        pass
    refresh_stats()


def set_enabled(state):
    if state:
        enabled.set()
    else:
        enabled.clear()
    refresh_ui()
    jarvis.beep(1100 if state else 500, 120)


def toggle():
    set_enabled(not enabled.is_set())


def _inside(e):
    return math.hypot(e.x - CX, e.y - CY) < 140


canvas.bind("<Button-1>", lambda e: toggle() if _inside(e) else None)
canvas.bind("<Motion>", lambda e: canvas.configure(cursor="hand2" if _inside(e) else ""))

# ---------- окно / трей ----------
_hint_shown = False


def hide_window():
    global _hint_shown
    root.withdraw()
    if not _hint_shown:
        _hint_shown = True
        try:
            tray.notify("Джарвис работает в трее. Клик по значку — открыть окно.", "Джарвис")
        except Exception:
            pass


def show_window():
    root.deiconify()
    root.lift()
    root.focus_force()
    refresh_stats()


def quit_app():
    enabled.clear()
    stop.set()
    try:
        tray.stop()
    except Exception:
        pass
    root.destroy()


root.protocol("WM_DELETE_WINDOW", hide_window)


def poll():
    global activity_until
    try:
        while True:
            item = ui_q.get_nowait()
            kind = item[0]
            if kind == "log":
                msg = item[1]
                add_log(msg)
                if msg.startswith(("Услышал:", "Команда:", "Джарвис:", "Вы:")):
                    activity_until = time.time() + 3.0
                    canvas.itemconfigure(heard_txt, text=trunc(msg.split(": ", 1)[1], 30))
            elif kind == "notify":
                try:
                    tray.notify(item[1], "Джарвис")
                except Exception:
                    pass
            elif kind == "show":
                show_window()
            elif kind == "toggle":
                toggle()
            elif kind == "set":
                set_enabled(item[1])
            elif kind == "quit":
                quit_app()
                return
    except queue.Empty:
        pass
    root.after(100, poll)


tray_menu = pystray.Menu(
    pystray.MenuItem("Открыть", lambda: ui_q.put(("show",)), default=True),
    pystray.MenuItem(lambda item: "Выключить" if enabled.is_set() else "Включить",
                     lambda: ui_q.put(("toggle",))),
    pystray.MenuItem("Выход", lambda: ui_q.put(("quit",))),
)
tray = pystray.Icon("jarvis", make_icon(True), "Джарвис: включён", tray_menu)


# ======================================================================
#                                  СТАРТ
# ======================================================================
def main():
    enabled.set()
    if psutil:
        psutil.cpu_percent(interval=None)       # «прогрев» счётчика
    refresh_ui()
    add_log("Джарвис запущен")
    add_log("Скажите «Джарвис» + команду")
    threading.Thread(target=tray.run, daemon=True).start()
    threading.Thread(target=worker, daemon=True).start()
    if "--hidden" not in sys.argv:
        root.deiconify()
    root.after(100, poll)
    root.after(50, animate)
    root.after(1000, stats_tick)
    root.mainloop()


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""Диагностика Джарвиса: проверяет библиотеки, микрофон, интернет, голос, программы и игры.
Запускается через CHECK.bat. Ничего не меняет в настройках."""
import os
import sys
import time
import socket
import traceback
import importlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.chdir(HERE)
problems = []


def step(n, title):
    print(f"\n[{n}] {title}")


def ok(msg):
    print("   OK   ", msg)


def bad(msg, hint=None):
    print("   ОШИБКА", msg)
    if hint:
        print("          →", hint)
    problems.append(msg)


print("=" * 60)
print(" ДИАГНОСТИКА ДЖАРВИСА")
print("=" * 60)
print("Python", sys.version.split()[0])

step(1, "Файлы программы")
for name in ("jarvis.py", "jarvis_gui.pyw", "jarvis_phrases.py", "jarvis_games.py", "launch.pyw",
             "jarvis_simple.pyw", "jarvis_icon.png", "jarvis_icon.ico"):
    ok(name) if (HERE / name).exists() else bad(f"нет файла {name}", "Скопируйте папку Jarvis целиком из архива.")
try:
    text = (HERE / "jarvis.py").read_text(encoding="utf-8")
    gui = (HERE / "jarvis_gui.pyw").read_text(encoding="utf-8")
    import re
    v1 = re.search(r'__version__ = "([^"]+)"', text)
    v2 = re.search(r'EXPECTED_VERSION = "([^"]+)"', gui)
    if v1 and v2 and v1.group(1) == v2.group(1):
        ok(f"версии jarvis.py и jarvis_gui.pyw совпадают: {v1.group(1)}")
    else:
        bad("версии jarvis.py и jarvis_gui.pyw НЕ совпадают",
            "Замените ВСЮ папку Jarvis новой версией целиком — это частая причина «не работает».")
except Exception as e:
    bad(f"не удалось сверить версии: {e}")

step(2, "Библиотеки")
for mod, pipname in (("speech_recognition", "SpeechRecognition"), ("pyttsx3", "pyttsx3"), ("pycaw", "pycaw"),
                     ("comtypes", "comtypes"), ("psutil", "psutil"), ("pyautogui", "pyautogui"),
                     ("pyperclip", "pyperclip"), ("edge_tts", "edge-tts"), ("pystray", "pystray"),
                     ("PIL", "pillow"), ("pyaudio", "pyaudio"), ("tzdata", "tzdata"),
                     ("screen_brightness_control", "screen-brightness-control")):
    try:
        m = importlib.import_module(mod)
        ver = getattr(m, "__version__", "")
        try:
            from importlib.metadata import version
            ver = version(pipname)
        except Exception:
            pass
        ok(f"{pipname} {ver}")
    except Exception as e:
        bad(f"{pipname}: {type(e).__name__}", f"pip install {pipname}  (или запустите INSTALL.bat)")

step(3, "Микрофон")
try:
    import pyaudio
    pa = pyaudio.PyAudio()
    info = pa.get_default_input_device_info()
    ok(f"микрофон по умолчанию: {info.get('name')}")
    stream = pa.open(format=pyaudio.paInt16, channels=1, rate=16000, input=True, frames_per_buffer=1024)
    stream.read(1024, exception_on_overflow=False)
    stream.close()
    pa.terminate()
    ok("запись с микрофона работает")
except Exception as e:
    bad(f"микрофон: {e}", "Параметры → Конфиденциальность → Микрофон: разрешите доступ программам; выберите микрофон в Звук → Ввод.")

step(4, "Интернет")
for host, label in (("www.google.com", "распознавание речи (Google)"), ("speech.platform.bing.com", "голос (Microsoft)")):
    try:
        t0 = time.time()
        socket.create_connection((host, 443), 6).close()
        ok(f"{label}: доступен ({int((time.time() - t0) * 1000)} мс)")
    except Exception as e:
        bad(f"{label}: {e}", "Проверьте интернет, VPN, брандмауэр и антивирус.")

jarvis = None
step(5, "Загрузка Джарвиса")
try:
    jarvis = importlib.import_module("jarvis")
    ok(f"jarvis.py загружен, версия {jarvis.__version__}")
except Exception:
    bad("jarvis.py не загрузился")
    traceback.print_exc()

if jarvis:
    step(6, "Голос Джарвиса (нейроголос)")
    try:
        t0 = time.time()
        path = jarvis._edge_file("Проверка голоса. Все системы в норме.", jarvis.VOICE)
        ok(f"озвучка получена за {time.time() - t0:.1f} с")
        print("          сейчас вы должны услышать голос...")
        jarvis.play_mp3(path)
        ok("воспроизведение выполнено (если вы слышали голос — всё хорошо)")
    except Exception as e:
        low = str(e).lower()
        hint = "pip install -U edge-tts и проверьте интернет."
        if "403" in low or "invalid response" in low:
            hint = "Сервер отклонил запрос: обновите библиотеку (pip install -U edge-tts) и проверьте дату и время на ПК."
        elif "ssl" in low or "certificate" in low:
            hint = "Антивирус/прокси подменяет сертификаты: отключите проверку защищённых соединений для Python."
        elif "timeout" in low or "connect" in low:
            hint = "Нет связи с сервером голоса: проверьте интернет/VPN/брандмауэр."
        bad(f"нейроголос: {type(e).__name__}: {e}", hint)

    step(7, "Программы, игры, свои команды и напоминания")
    try:
        t0 = time.time()
        n = jarvis.build_app_index()
        ok(f"найдено программ: {n} за {time.time() - t0:.1f} с")
    except Exception as e:
        bad(f"поиск программ: {e}")
    try:
        g = jarvis.GAMES.scan() if jarvis.GAMES else 0
        ok(f"найдено игр Steam/Epic: {g}")
    except Exception as e:
        bad(f"поиск игр: {e}")
    try:
        c = jarvis.load_custom_commands()
        ok(f"своих команд: {c}") if c >= 0 else bad("ошибка в jarvis_commands.json", "Проверьте запятые и кавычки в файле.")
        w = jarvis.PH.load_user_synonyms(jarvis.SYNONYMS_FILE)
        ok(f"своих слов (jarvis_synonyms.json): {w}") if w >= 0 else bad("ошибка в jarvis_synonyms.json", "Проверьте запятые и кавычки в файле.")
    except Exception as e:
        bad(f"свои команды: {e}")

print("\n" + "=" * 60)
if problems:
    print(f" Найдено проблем: {len(problems)}. Исправьте их по подсказкам «→» выше и запустите CHECK.bat снова.")
    print(" Если не получается — пришлите этот текст и файл jarvis_error.log.")
else:
    print(" ВСЁ В ПОРЯДКЕ. Запускайте ярлык «Джарвис».")
print("=" * 60)

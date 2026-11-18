# -*- coding: utf-8 -*-
"""
ДЖАРВИС 3.0 — голосовой помощник для ПК (Windows).

  • Нейроголос (Microsoft Edge TTS) в манере Джарвиса: спокойный мужской тембр, обращение «сэр»
  • Понимает свободные формулировки: «музыкальная пауза», «музыка пауза», «поставь на паузу»,
    исправляет опечатки («музика» -> «музыка»)
  • Сценарии, таймеры и будильники по времени, новости, курсы валют, переводчик,
    конвертер единиц, управление мышью, поиск файлов и многое другое

Установка:
  pip install SpeechRecognition pyttsx3 pycaw comtypes pyaudio psutil pyautogui pyperclip
  pip install screen-brightness-control edge-tts

Консольный запуск:  python jarvis.py      (удобнее — jarvis_gui.pyw)
Скажите «Джарвис, что ты умеешь» — список команд.
"""

import re
import os
import sys
import glob
import json
import math
import platform
import queue
import concurrent.futures
import secrets
import string
import time
import socket
import random
import ctypes
import asyncio
import difflib
import hashlib
import datetime
import tempfile
import threading
import subprocess
import webbrowser
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
import winsound

__version__ = "5.0"
from pathlib import Path
from ctypes import cast, POINTER

import speech_recognition as sr
import pyttsx3
from comtypes import CLSCTX_ALL
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

try:
    from pycaw.pycaw import IAudioMeterInformation
except Exception:
    IAudioMeterInformation = None
try:
    import edge_tts
    _EDGE_IMPORT_ERROR = None
except Exception as _e:
    edge_tts = None
    _EDGE_IMPORT_ERROR = f"{type(_e).__name__}: {_e}"
try:
    import psutil
except ImportError:
    psutil = None
try:
    import pyautogui
    pyautogui.FAILSAFE = False
except Exception:
    pyautogui = None
try:
    import pyperclip
except ImportError:
    pyperclip = None
try:
    import screen_brightness_control as sbc
except ImportError:
    sbc = None
try:
    import jarvis_games as GAMES
except Exception:
    GAMES = None
import jarvis_phrases as PH

# ============================== НАСТРОЙКИ ==============================
USER_TITLE = "сэр"                 # как обращаться: «сэр», «мэм», имя...
WAKE_WORDS = PH.WAKE_WORDS
LANG = "ru-RU"
DEFAULT_CITY = "Almaty"            # город для «погода»
COUNTRY = "KZ"                     # страна для новостей (KZ, RU, UA, BY ...)
HOME_CURRENCY = "KZT"              # валюта для «курс доллара»
GREET_ON_START = True              # здороваться при запуске
SHUTDOWN_DELAY = 30                # секунд до выключения/перезагрузки
MIC_SENSITIVITY = 0.8              # меньше = чувствительнее (0.5–1.2). Если плохо слышит слово «Джарвис» — уменьшите
WAKE_FEEDBACK = "beep"             # что делать на слово «Джарвис»: beep (мгновенный сигнал) | voice (фраза) | both
END_SPEECH_PAUSE = 0.5             # пауза (сек), после которой фраза считается законченной. Меньше = быстрее реакция

# --- голос ---
USE_EDGE_TTS = True                # нейроголос (нужен интернет и пакет edge-tts)
VOICE = "ru-RU-DmitryNeural"       # мужской русский. Ещё вариант: ru-RU-SvetlanaNeural (женский)
VOICE_PITCH = "-6Hz"               # ниже тон = солиднее
VOICE_RATE = "+3%"                 # скорость речи
VOICE_VOLUME = "+0%"

NOTES_FILE = Path.home() / "jarvis_notes.txt"
T = USER_TITLE

# Свои программы: фраза -> путь к .exe
MY_APPS = {
    # "игра": r"C:\Games\MyGame\game.exe",
}

# Сценарии: (фразы-триггеры, шаги). Редактируйте под себя!
# Шаги: ("say", текст) ("app", "имя в меню Пуск") ("site", url) ("sys", команда)
#       ("volume", 0-100) ("brightness", 0-100) ("mute",) ("unmute",) ("lock",) ("sleep",)
#       ("media", "play_pause") ("wait", сек) ("morning",)
SCENES = [
    (("рабочий режим", "режим работы"),
     [("say", "Включаю рабочий режим, {t}."), ("volume", 25), ("app", "chrome"), ("app", "visual studio code")]),
    (("игровой режим", "режим игры"),
     [("say", "Игровой режим активирован. Удачи, {t}."), ("power", "high"), ("volume", 70), ("app", "steam"), ("app", "discord")]),
    (("конец игры", "закончил играть", "выйти из игрового режима"),
     [("say", "Возвращаю обычный режим, {t}."), ("power", "balanced")]),
    (("режим фокуса", "режим концентрации", "режим работы без отвлечений"),
     [("say", "Режим фокуса. Двадцать пять минут без отвлечений, {t}."), ("mute",),
      ("timer", 25 * 60, "Время фокуса вышло, {t}. Сделайте перерыв.")]),
    (("режим презентации", "режим доклада"),
     [("say", "Режим презентации включён, {t}."), ("brightness", 100), ("power", "high"), ("mute",)]),
    (("режим кино", "режим фильма"),
     [("say", "Режим кино. Приятного просмотра, {t}."), ("brightness", 35), ("volume", 60),
      ("site", "https://www.youtube.com")]),
    (("я ухожу", "я ушел", "я пошел"),
     [("say", "До скорой встречи, {t}. Блокирую систему."), ("mute",), ("lock",)]),
    (("спокойной ночи", "я спать", "я ложусь спать"),
     [("say", "Спокойной ночи, {t}. Перевожу систему в спящий режим."), ("volume", 0), ("sleep",)]),
    (("я дома", "я вернулся", "я пришел"),
     [("say", "С возвращением, {t}. Все системы в норме."), ("unmute",)]),
    (("доброе утро", "утренний брифинг", "утренняя сводка", "брифинг"),
     [("morning",)]),
]

# Сайты: слово -> адрес. Любой другой сайт тоже откроется: «открой сайт пикабу» / «зайди на хабр»
SITES = {
    "ютуб": "https://www.youtube.com", "youtube": "https://www.youtube.com",
    "гугл": "https://www.google.com", "google": "https://www.google.com",
    "почт": "https://mail.google.com", "gmail": "https://mail.google.com",
    "яндекс почт": "https://mail.yandex.ru", "яндекс диск": "https://disk.yandex.ru",
    "яндекс карт": "https://yandex.ru/maps", "яндекс музык": "https://music.yandex.ru",
    "яндекс маркет": "https://market.yandex.ru", "яндекс": "https://ya.ru",
    "вк": "https://vk.com", "вконтакте": "https://vk.com", "одноклассники": "https://ok.ru",
    "телеграм": "https://web.telegram.org", "ватсап": "https://web.whatsapp.com",
    "инстаграм": "https://www.instagram.com", "тикток": "https://www.tiktok.com",
    "твиттер": "https://x.com", "фейсбук": "https://www.facebook.com", "линкедин": "https://www.linkedin.com",
    "реддит": "https://www.reddit.com", "пинтерест": "https://www.pinterest.com",
    "твич": "https://www.twitch.tv", "нетфликс": "https://www.netflix.com",
    "кинопоиск": "https://www.kinopoisk.ru", "окко": "https://okko.tv",
    "википеди": "https://ru.wikipedia.org", "гитхаб": "https://github.com", "github": "https://github.com",
    "стэковерфлоу": "https://stackoverflow.com", "хабр": "https://habr.com",
    "чат gpt": "https://chatgpt.com", "чатгпт": "https://chatgpt.com", "клод": "https://claude.ai",
    "переводчик": "https://translate.google.com", "гугл диск": "https://drive.google.com",
    "гугл документ": "https://docs.google.com", "гугл таблиц": "https://sheets.google.com",
    "гугл презентаци": "https://slides.google.com", "гугл календар": "https://calendar.google.com",
    "гугл фото": "https://photos.google.com", "календарь": "https://calendar.google.com",
    "карты": "https://www.google.com/maps", "диск": "https://drive.google.com",
    "озон": "https://www.ozon.ru", "вайлдберриз": "https://www.wildberries.ru",
    "алиэкспресс": "https://aliexpress.ru", "авито": "https://www.avito.ru",
    "каспи": "https://kaspi.kz", "олх": "https://www.olx.kz", "2гис": "https://2gis.kz",
    "амазон": "https://www.amazon.com", "госуслуги": "https://www.gosuslugi.ru", "егов": "https://egov.kz",
    "сбербанк": "https://online.sberbank.ru", "тинькофф": "https://www.tbank.ru",
    "букинг": "https://www.booking.com", "авиасейлс": "https://www.aviasales.ru",
    "спотифай": "https://open.spotify.com", "ютуб музык": "https://music.youtube.com",
    "стим": "https://store.steampowered.com", "эпик геймс": "https://store.epicgames.com",
    "дискорд": "https://discord.com/app", "фигма": "https://www.figma.com", "нотион": "https://www.notion.so",
    "канва": "https://www.canva.com", "инстаграм": "https://www.instagram.com",
}

# Русское название -> часть имени программы в меню «Пуск» (на английском). Остальное найдётся само
# по названию и транслитерации: «открой дискорд», «запусти фотошоп»...
APP_ALIASES = {
    "гугл хром": "chrome", "хром": "chrome", "хроме": "chrome", "яндекс браузер": "yandex",
    "эдж": "edge", "фаерфокс": "firefox", "файрфокс": "firefox", "мозилла": "firefox", "опер": "opera",
    "брейв": "brave", "дискорд": "discord", "телеграм": "telegram", "ватсап": "whatsapp", "вайбер": "viber",
    "скайп": "skype", "зум": "zoom", "тимс": "teams", "слак": "slack", "оутлук": "outlook",
    "стим": "steam", "эпик геймс": "epic games", "эпик": "epic games", "баттлнет": "battle.net",
    "рокстар": "rockstar", "ориджин": "origin", "юплей": "ubisoft", "майнкрафт": "minecraft",
    "роблокс": "roblox", "лига легенд": "league of legends", "дота": "dota", "кс": "counter-strike",
    "спотифай": "spotify", "ворд": "word", "эксель": "excel", "пауэрпоинт": "powerpoint",
    "повер поинт": "powerpoint", "ванноут": "onenote", "аксесс": "access", "вс код": "visual studio code",
    "визуал студио": "visual studio", "пайчарм": "pycharm", "интеллиджей": "intellij", "андроид студио": "android studio",
    "юнити": "unity", "блендер": "blender", "фотошоп": "photoshop", "иллюстратор": "illustrator",
    "премьер": "premiere", "афтер эффектс": "after effects", "лайтрум": "lightroom", "давинчи": "davinci",
    "обс": "obs studio", "аудасити": "audacity", "влс": "vlc", "влс плеер": "vlc", "винрар": "winrar",
    "семь зип": "7-zip", "нотепад": "notepad++", "анидеск": "anydesk", "тимвьювер": "teamviewer",
    "виртуал бокс": "virtualbox", "докер": "docker", "постман": "postman", "обсидиан": "obsidian",
    "ноушен": "notion", "фигма": "figma", "камера": "камера", "фотографии": "фотографии",
    "микшер": "volume", "часы": "часы", "заметки": "sticky",
}

# Встроенные программы и окна настроек Windows (конкретные — раньше общих «настройки/параметры»)
SYSTEM_APPS = {
    "блютуз": "ms-settings:bluetooth", "bluetooth": "ms-settings:bluetooth",
    "вайфай": "ms-settings:network-wifi", "wifi": "ms-settings:network-wifi", "wi-fi": "ms-settings:network-wifi",
    "режим полета": "ms-settings:network-airplanemode", "впн": "ms-settings:network-vpn", "vpn": "ms-settings:network-vpn",
    "прокси": "ms-settings:network-proxy", "точка доступа": "ms-settings:network-mobilehotspot",
    "обновлени": "ms-settings:windowsupdate", "настройки звука": "ms-settings:sound",
    "настройки экрана": "ms-settings:display", "настройки дисплея": "ms-settings:display", "экран": "ms-settings:display",
    "ночной свет": "ms-settings:nightlight", "обои": "ms-settings:personalization-background",
    "персонализаци": "ms-settings:personalization", "настройки цвета": "ms-settings:colors",
    "уведомлени": "ms-settings:notifications", "настройки питания": "ms-settings:powersleep",
    "экономия заряда": "ms-settings:batterysaver", "хранилище": "ms-settings:storagesense",
    "автозагрузк": "ms-settings:startupapps", "установленные приложения": "ms-settings:appsfeatures",
    "учетные записи": "ms-settings:yourinfo", "время и язык": "ms-settings:dateandtime",
    "настройки языка": "ms-settings:regionlanguage", "конфиденциальност": "ms-settings:privacy",
    "настройки микрофона": "ms-settings:privacy-microphone", "настройки камеры": "ms-settings:privacy-webcam",
    "настройки мыши": "ms-settings:mousetouchpad", "настройки клавиатуры": "ms-settings:easeofaccess-keyboard",
    "принтеры": "ms-settings:printers", "о системе": "ms-settings:about", "информация о системе": "msinfo32",
    "диспетчер задач": "taskmgr", "диспетчер устройств": "devmgmt.msc", "управление дисками": "diskmgmt.msc",
    "службы": "services.msc", "редактор реестра": "regedit", "монитор ресурсов": "resmon",
    "просмотр событий": "eventvwr.msc", "планировщик заданий": "taskschd.msc", "конфигурация системы": "msconfig",
    "свойства системы": "sysdm.cpl", "сетевые подключения": "ncpa.cpl", "брандмауэр": "firewall.cpl",
    "удаление программ": "appwiz.cpl", "панель управления": "control", "очистка диска": "cleanmgr",
    "командная строка": "cmd", "командн": "cmd", "powershell": "powershell", "пауэршелл": "powershell",
    "терминал": "wt", "блокнот": "notepad", "калькулятор": "calc", "пейнт": "mspaint", "paint": "mspaint",
    "ножницы": "snippingtool", "проводник": "explorer", "вордпад": "wordpad",
    "экранная клавиатура": "osk", "лупа": "magnify",
    "параметры": "ms-settings:", "настройки": "ms-settings:",
}

# Для «закрой ...»: слово -> имя процесса
PROCESSES = {
    "хром": "chrome.exe", "дискорд": "discord.exe", "телеграм": "Telegram.exe",
    "спотифай": "Spotify.exe", "стим": "steam.exe", "блокнот": "notepad.exe",
    "калькулятор": "CalculatorApp.exe", "ворд": "WINWORD.EXE", "эксель": "EXCEL.EXE",
    "пауэрпоинт": "POWERPNT.EXE", "яндекс": "browser.exe", "эдж": "msedge.exe",
    "фаерфокс": "firefox.exe", "файрфокс": "firefox.exe", "опер": "opera.exe",
    "зум": "Zoom.exe", "ватсап": "WhatsApp.exe", "код": "Code.exe", "пейнт": "mspaint.exe",
}

FOLDERS = {
    "рабочий стол": "Desktop", "загрузки": "Downloads", "загрузок": "Downloads",
    "документы": "Documents", "документов": "Documents", "картинки": "Pictures",
    "изображения": "Pictures", "фото": "Pictures", "музыка": "Music", "видео": "Videos",
}

JOKES = [
    "Почему программисты путают Хэллоуин и Рождество? Потому что Oct 31 равно Dec 25.",
    "Звонит программист в поддержку: у меня компьютер не включается. А вы его включали? Конечно, я же программист, я его запускал!",
    "Заходит тестировщик в бар. Заказывает пиво, два пива, ноль пива, минус один пиво, ящерицу.",
    "Как называют программиста, который не комментирует код? Автор загадок.",
    "Ничего не работает — это баг. Всё работает, но никто не понимает почему — это фича.",
]
FACTS = [
    "Первый компьютерный баг был настоящим: в 1947 году мотылёк застрял в реле компьютера Mark два.",
    "Первый в мире веб-сайт до сих пор доступен. Его создал Тим Бернерс-Ли в 1991 году.",
    "Каждую секунду в мире отправляется больше сорока тысяч поисковых запросов.",
    "Слово «робот» придумал чешский писатель Карел Чапек в 1920 году.",
]
QUOTES = [
    "Иногда нужно сначала научиться бегать, а потом уже ходить.",
    "Лучший способ предсказать будущее — создать его.",
    "Не бывает неудач, бывают только данные для следующей попытки.",
]
DAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
DAYS_ACC = ["понедельник", "вторник", "среду", "четверг", "пятницу", "субботу", "воскресенье"]
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа",
          "сентября", "октября", "ноября", "декабря"]

_DEFAULT_VOICE = (VOICE, VOICE_RATE, VOICE_PITCH)
SETTINGS_FILE = Path(__file__).resolve().with_name("jarvis_settings.json")
SYNONYMS_FILE = Path(__file__).resolve().with_name("jarvis_synonyms.json")
PH.load_user_synonyms(SYNONYMS_FILE)


def _apply_title(title):
    """Меняет обращение и обновляет готовые фразы."""
    global USER_TITLE, T, ACKS, WAKE_REPLIES
    USER_TITLE = T = title
    ACKS = [f"Выполняю, {T}.", "Будет сделано.", f"Как пожелаете, {T}.", f"Конечно, {T}.", "Уже занимаюсь."]
    WAKE_REPLIES = [f"Слушаю, {T}.", "К вашим услугам.", f"Да, {T}?", "Я весь внимание."]


def save_settings():
    """Сохраняет голос и обращение, не трогая остальные ключи файла."""
    try:
        data = {}
        if SETTINGS_FILE.exists():
            try:
                data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        data.update(voice=VOICE, rate=VOICE_RATE, pitch=VOICE_PITCH, title=USER_TITLE)
        SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print("(не удалось сохранить настройки:", e, ")")


_apply_title(USER_TITLE)
_st = {}
try:                                  # настройки, которые менялись голосом («называй меня...», «говори быстрее»)
    if SETTINGS_FILE.exists():
        _st = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        VOICE = _st.get("voice", VOICE)
        VOICE_RATE = _st.get("rate", VOICE_RATE)
        VOICE_PITCH = _st.get("pitch", VOICE_PITCH)
        if _st.get("title"):
            _apply_title(_st["title"])
except Exception as _e:
    print("(настройки не прочитаны:", _e, ")")


# ============================== ГОЛОС ==============================
_say_lock = threading.Lock()
LAST_SAID = ""
TTS_DIAG_LOG = Path(__file__).resolve().with_name("jarvis_error.log")
tts_error_hook = None            # интерфейс подставляет сюда функцию показа ошибки: (кратко, подробно)
_tts_reported = set()
_edge_block_until = 0.0          # после сбоя сети не мучаем сервер голоса 2 минуты, говорим локальным голосом


def _tts_report(short, detail):
    """Сообщает о проблеме с голосом: консоль, jarvis_error.log и интерфейс (один раз на причину)."""
    print("(голос:", short, "|", detail, ")")
    if short in _tts_reported:
        return
    _tts_reported.add(short)
    try:
        with open(TTS_DIAG_LOG, "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.datetime.now():%d.%m.%Y %H:%M:%S}] ГОЛОС: {short}\n{detail}\n")
    except Exception:
        pass
    if tts_error_hook:
        try:
            tts_error_hook(short, detail)
        except Exception:
            pass


def _pick_tts_dir():
    """Папка для озвучки с путём без русских букв (MCI плохо открывает файлы в папках с кириллицей)."""
    cands = []
    if os.name == "nt":
        cands.append(Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "jarvis_tts")
    cands.append(Path(tempfile.gettempdir()) / "jarvis_tts")
    for d in cands:
        try:
            d.mkdir(parents=True, exist_ok=True)
            probe = d / ".probe"
            probe.write_text("1")
            probe.unlink()
            return d
        except Exception:
            continue
    return cands[-1]


TTS_DIR = _pick_tts_dir()


def _mci(cmd):
    buf = ctypes.create_unicode_buffer(255)
    err = ctypes.windll.winmm.mciSendStringW(cmd, buf, 254, 0)
    if err:
        raise RuntimeError(f"MCI error {err}")
    return buf.value


def _ascii_path(path):
    s = str(path)
    if s.isascii():
        return s
    buf = ctypes.create_unicode_buffer(520)
    if ctypes.windll.kernel32.GetShortPathNameW(s, buf, 520):
        return buf.value
    return s


def _play_mci(path):
    alias = "jarvis_snd"
    try:
        _mci(f"close {alias}")
    except Exception:
        pass
    _mci(f'open "{_ascii_path(path)}" type mpegvideo alias {alias}')
    try:
        _mci(f"play {alias} wait")
    finally:
        try:
            _mci(f"close {alias}")
        except Exception:
            pass


def _play_powershell(path):
    """Запасной проигрыватель через Windows Media (если MCI не справился)."""
    p = str(path).replace("'", "''")
    ps = ("Add-Type -AssemblyName presentationCore; $p = New-Object System.Windows.Media.MediaPlayer; "
          f"$p.Open([uri]'{p}'); $t = 0; "
          "while (-not $p.NaturalDuration.HasTimeSpan -and $t -lt 50) { Start-Sleep -Milliseconds 100; $t++ }; "
          "$p.Play(); "
          "if ($p.NaturalDuration.HasTimeSpan) { Start-Sleep -Milliseconds ([int]$p.NaturalDuration.TimeSpan.TotalMilliseconds + 400) }; "
          "$p.Close()")
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                       capture_output=True, timeout=90, creationflags=0x08000000)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "ignore")[:200])


def play_mp3(path):
    try:
        _play_mci(path)
        return
    except Exception as e1:
        try:
            _play_powershell(path)
            return
        except Exception as e2:
            raise RuntimeError(f"MCI: {e1}; PowerShell: {e2}")


async def _edge_save(text, voice, path):
    await edge_tts.Communicate(text, voice, rate=VOICE_RATE, pitch=VOICE_PITCH,
                               volume=VOICE_VOLUME).save(str(path))


def _use_system_certs():
    """Антивирус/прокси подменяют сертификаты — берём хранилище Windows вместо встроенного."""
    try:
        import ssl
        import edge_tts.communicate as _c
        _c.ssl_ctx = ssl.create_default_context()
        return True
    except Exception:
        return False


def _edge_file(text, voice):
    """Путь к mp3 с озвучкой (создаётся при первом обращении, потом берётся из кэша)."""
    key = hashlib.md5(f"{voice}|{VOICE_PITCH}|{VOICE_RATE}|{text}".encode("utf-8")).hexdigest()
    path = TTS_DIR / f"{key}.mp3"
    if path.exists() and path.stat().st_size >= 500:
        return path
    TTS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{key}.{threading.get_ident()}.tmp")
    try:
        try:
            asyncio.run(asyncio.wait_for(_edge_save(text, voice, tmp), timeout=20))
        except Exception as e1:
            low = str(e1).lower()
            if ("ssl" in low or "certificate" in low) and _use_system_certs():
                asyncio.run(asyncio.wait_for(_edge_save(text, voice, tmp), timeout=20))
            else:
                raise
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            pass
    return path


def speak_local(text):
    try:
        engine = pyttsx3.init()
        voices = engine.getProperty("voices")

        def low(v):
            return (v.id + " " + v.name).lower()

        pick = (next((v for v in voices if "pavel" in low(v)), None)
                or next((v for v in voices if "ru-ru" in low(v) or "russian" in low(v) or "irina" in low(v)), None))
        if pick:
            engine.setProperty("voice", pick.id)
        engine.setProperty("rate", 180)
        engine.say(text)
        engine.runAndWait()
        engine.stop()
    except Exception as e:
        print("(голос недоступен:", e, ")")


# ---------- очередь озвучки: действие выполняется сразу, говорим параллельно ----------
SPEAKING = threading.Event()
_last_speak_end = [0.0]
_pool = concurrent.futures.ThreadPoolExecutor(max_workers=3, thread_name_prefix="tts")
_prewarm_pool = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix="tts-warm")
_speech_q = queue.Queue()
_pending = [0]
_pending_lock = threading.Lock()
_speaker_thread = [None]


def _com_init_local():
    try:
        import comtypes
        comtypes.CoInitialize()
    except Exception:
        pass


def _edge_usable():
    if not USE_EDGE_TTS:
        return False
    if edge_tts is None:
        _tts_report("нет пакета edge-tts",
                    f"Пакет edge-tts не загружается ({_EDGE_IMPORT_ERROR}). "
                    "Выполните: pip install -U edge-tts  (или запустите CHECK.bat)")
        return False
    return time.time() >= _edge_block_until


def _speak_item(text, voice, fut):
    global _edge_block_until
    path = None
    if fut is not None:
        try:
            path = fut.result(timeout=30)
        except BaseException as e:
            _edge_block_until = time.time() + 120
            _tts_report("нет связи с сервером голоса",
                        f"{type(e).__name__}: {e}. Проверьте интернет/VPN и обновите библиотеку: "
                        "pip install -U edge-tts  (или запустите CHECK.bat)")
    SPEAKING.set()                      # микрофон глушим только на время настоящего звучания
    try:
        if path is not None:
            try:
                play_mp3(path)
                return
            except Exception as e:
                _tts_report("ошибка проигрывания", f"Звук получен, но не воспроизведён: {e}")
        speak_local(text)
    finally:
        _last_speak_end[0] = time.time()
        SPEAKING.clear()


def _speaker():
    _com_init_local()
    while True:
        text, voice, fut, done = _speech_q.get()
        try:
            _speak_item(text, voice, fut)
        except Exception as e:
            print("(ошибка озвучки:", e, ")")
        finally:
            done.set()
            with _pending_lock:
                _pending[0] = max(0, _pending[0] - 1)


def say(text, voice=None, wait=False):
    """Джарвис говорит. Не блокирует: следующая фраза генерируется, пока звучит предыдущая.
    voice — другой голос (например, для перевода); wait=True — дождаться конца фразы."""
    global LAST_SAID
    print(f"Джарвис: {text}")
    if voice is None:
        LAST_SAID = text
    v = voice or VOICE
    fut = _pool.submit(_edge_file, text, v) if _edge_usable() else None
    done = threading.Event()
    with _pending_lock:
        _pending[0] += 1
        if _speaker_thread[0] is None or not _speaker_thread[0].is_alive():
            _speaker_thread[0] = threading.Thread(target=_speaker, daemon=True, name="jarvis-speaker")
            _speaker_thread[0].start()
    _speech_q.put((text, v, fut, done))
    if wait:
        done.wait(60)


def stop_speaking():
    """Прервать речь: очистить очередь и остановить воспроизведение."""
    try:
        while True:
            _, _, _, done = _speech_q.get_nowait()
            done.set()
            with _pending_lock:
                _pending[0] = max(0, _pending[0] - 1)
    except queue.Empty:
        pass
    try:
        _mci("stop jarvis_snd")
    except Exception:
        pass


VARIANTS = {
    "pause": ["Пауза, {t}.", "Поставил на паузу.", "Музыка на паузе.", "Готово, пауза."],
    "play": ["Продолжаю.", "Включаю.", "Музыка снова играет.", "Как скажете, {t}."],
    "next": ["Следующий трек.", "Переключаю.", "Следующая композиция.", "Дальше."],
    "prev": ["Предыдущий трек.", "Возвращаю предыдущий.", "Назад к предыдущей."],
    "mute": ["Звук выключен, {t}.", "Выключил звук.", "Тишина, {t}."],
    "unmute": ["Звук включён.", "Включил звук.", "Звук вернулся."],
    "shot": ["Скриншот сохранён в папке «Картинки».", "Снимок экрана готов, {t}.", "Сделал скриншот."],
    "done": ["Готово.", "Сделано.", "Выполнено, {t}.", "Всё готово."],
}


def say_v(key):
    """Говорит один из вариантов ответа (случайный)."""
    say(random.choice(VARIANTS[key]).replace("{t}", T))


def prewarm_phrases():
    names = ["хром", "дискорд", "телеграм", "стим", "спотифай", "ютуб", "браузер", "калькулятор", "блокнот",
             "проводник", "почту", "гугл", "вк"]
    ph = list(WAKE_REPLIES) + list(ACKS) + [
        f"{greeting()}, {T}. Все системы в норме.", f"Пауза, {T}.", "Следующий трек.", "Предыдущий трек.",
        "Продолжаю.", f"Звук выключен, {T}.", "Звук включён.", "Сворачиваю всё.", "Сворачиваю окно.", "Готово.",
        "Скриншот сохранён в папке «Картинки».", f"Не понял, {T}.", "Секундомер запущен.", "Запомнил.",
        "Записал.", "Блокирую.", f"Отключаюсь, {T}. Хорошего дня.", f"Всегда рад помочь, {T}.",
        f"Все системы работают в штатном режиме, {T}.", "Сейчас ничего не играет.", "Музыка уже играет.",
        "Открываю браузер.", "Клик.", "Двойной клик.", "Переключаю.", "Закрываю окно.", "Новая вкладка.",
    ]
    ph += [v.replace("{t}", T) for variants in VARIANTS.values() for v in variants]
    ph += [f"Громкость {n}" for n in range(0, 101, 5)] + [f"Яркость {n}" for n in range(0, 101, 10)]
    ph += [f"Открываю {n}." for n in names]
    return ph


def prewarm():
    """Заранее озвучивает частые фразы, чтобы отвечать мгновенно."""
    if not (USE_EDGE_TTS and edge_tts):
        return

    def one(ph):
        if time.time() < _edge_block_until:
            return
        try:
            _edge_file(ph, VOICE)
        except Exception:
            pass

    def run():
        try:
            files = sorted(TTS_DIR.glob("*.mp3"), key=lambda p: p.stat().st_mtime)
            for f in files[:-600]:
                f.unlink()
        except Exception:
            pass
        list(_prewarm_pool.map(one, prewarm_phrases()))

    threading.Thread(target=run, daemon=True, name="tts-prewarm").start()


def beep(freq=900, ms=120):
    try:
        winsound.Beep(freq, ms)
    except Exception:
        pass


def greeting():
    h = datetime.datetime.now().hour
    return "Доброе утро" if 5 <= h < 12 else "Добрый день" if 12 <= h < 18 else "Добрый вечер" if h < 23 else "Доброй ночи"


def greet():
    say(f"{greeting()}, {T}. Все системы в норме.")


def wake_reply():
    """Мгновенная реакция на слово «Джарвис»: сигнал и/или короткая фраза."""
    if WAKE_FEEDBACK in ("beep", "both"):
        beep(1250, 70)
    if WAKE_FEEDBACK in ("voice", "both"):
        say(random.choice(WAKE_REPLIES))


def ack():
    say(random.choice(ACKS))


# ============================== ВСПОМОГАТЕЛЬНОЕ ==============================
def has(cmd, *stems):
    """Слово начинается с одной из основ (можно целыми фразами)."""
    return any(re.search(r"\b" + re.escape(s), cmd) for s in stems)


def wd(cmd, *words):
    """Слово целиком."""
    return any(re.search(r"\b" + re.escape(w) + r"\b", cmd) for w in words)


def plural(n, forms):
    n = abs(int(n))
    if 11 <= n % 100 <= 14:
        return forms[2]
    return forms[0] if n % 10 == 1 else forms[1] if 2 <= n % 10 <= 4 else forms[2]


def fmt_duration(sec):
    sec = int(sec)
    d, rest = divmod(sec, 86400)
    h, rest = divmod(rest, 3600)
    m, s_ = divmod(rest, 60)
    parts = []
    if d:
        parts.append(f"{d} {plural(d, ('день', 'дня', 'дней'))}")
    if h:
        parts.append(f"{h} {plural(h, ('час', 'часа', 'часов'))}")
    if m and not d:
        parts.append(f"{m} {plural(m, ('минуту', 'минуты', 'минут'))}")
    if s_ and not h and not d:
        parts.append(f"{s_} {plural(s_, ('секунду', 'секунды', 'секунд'))}")
    return " ".join(parts) or "0 секунд"


def fmt_num(x):
    if abs(x) >= 100:
        return f"{x:,.0f}".replace(",", " ")
    return f"{x:.2f}".rstrip("0").rstrip(".").replace(".", ",")


NUM = {
    "ноль": 0, "один": 1, "одна": 1, "одну": 1, "два": 2, "две": 2, "три": 3,
    "четыре": 4, "пять": 5, "шесть": 6, "семь": 7, "восемь": 8, "девять": 9,
    "десять": 10, "одиннадцать": 11, "двенадцать": 12, "тринадцать": 13,
    "четырнадцать": 14, "пятнадцать": 15, "шестнадцать": 16, "семнадцать": 17,
    "восемнадцать": 18, "девятнадцать": 19, "двадцать": 20, "тридцать": 30,
    "сорок": 40, "пятьдесят": 50, "шестьдесят": 60, "семьдесят": 70,
    "восемьдесят": 80, "девяносто": 90, "сто": 100,
}


def words_to_digits(text):
    out, group = [], None
    for tok in text.split():
        if tok in NUM:
            group = (group or 0) + NUM[tok]
        else:
            if group is not None:
                out.append(str(group))
                group = None
            out.append(tok)
    if group is not None:
        out.append(str(group))
    return " ".join(out)


def parse_number(text):
    nums = re.findall(r"\d+", words_to_digits(text))
    return int(nums[-1]) if nums else None


def open_target(target):
    try:
        if target.lower().startswith("shell:"):
            subprocess.Popen(["explorer.exe", target])
            return
        os.startfile(target)
    except Exception:
        subprocess.Popen(f'start "" "{target}"', shell=True)


def http_get(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 Jarvis"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


# ============================== ПОНИМАНИЕ ФРАЗ (опечатки, синонимы) ==============================
# Слова, к которым «подтягиваются» опечатки: «музика» -> «музыка», «громкасть» -> «громкость»
VOCAB = """джарвис громкость громче тише звук яркость музыка музыку музыкальная песня песню трек пауза паузу
продолжи следующий следующую предыдущий открой запусти закрой браузер интернет ютуб гугл телеграм дискорд
спотифай калькулятор блокнот проводник скриншот таймер напомни будильник секундомер заметка заметки заметку
погода погоду новости курс доллар евро рубль тенге переведи английский немецкий французский компьютер
выключи перезагрузи заблокируй батарея процессор память интернет буфер файл загрузки документы рабочий режим
кино игровой утро брифинг шутка монетка кубик повтори секунд минут часов сверни разверни окно вкладка
страница обнови скопируй вставь найди включи отмена максимум минимум прибавь убавь замолчи сколько время
дата который число покажи прокрути вверх вниз влево вправо мышь курсор двойной правый клик
пароль придумай сгенерируй запомни список покупок проводник терминал блютуз настройки параметры
производительности экономии темную светлую перезапусти приблизь отдали раскладку закладку инкогнито
выделенное быстрее медленнее называй обращайся биткоин эфириум браузере вкладку программу приложение
сайт диск папку""".split()
VOCAB_SET = set(VOCAB)
_KNOWN = [None]


def known_words():
    """Все слова, которые встречаются в командах самой программы: их «исправлять» нельзя
    (иначе «переверни» превратится в «переведи»)."""
    if _KNOWN[0] is None:
        words = set(VOCAB_SET)
        try:
            import ast
            tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
            skip = set()                      # описания (docstring) — не команды, их слова не считаем
            for node in ast.walk(tree):
                body = getattr(node, "body", None)
                if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and body and \
                        isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant):
                    skip.add(id(body[0].value))
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
                    words.update(w for w in re.findall(r"[а-яё]{4,}", node.value.lower().replace("ё", "е")))
        except Exception:
            pass
        _KNOWN[0] = words
    return _KNOWN[0]

FREE_TEXT_START = ("напиши", "набери", "напечатай", "введи", "скажи", "запиши", "найди", "поищи", "загугли",
                   "переведи", "как будет", "что такое", "кто такой", "кто такая", "расскажи", "включи на ютубе",
                   "называй", "обращайся", "запомни", "добавь", "открой сайт", "зайди на", "когда я говорю",
                   "создай", "забудь слово", "научись", "знай")


def basic_norm(text):
    t = text.lower().replace("ё", "е")
    t = re.sub(r"[«»\"'!?;]", " ", t)
    t = t.replace(",", " , ")
    return re.sub(r"\s+", " ", t).strip(" .,")


def fuzzy_fix(t):
    """Исправляет опечатки в командах (кроме текста для набора/поиска/перевода)."""
    if t.startswith(FREE_TEXT_START):
        return t
    out = []
    for w in t.split():
        if len(w) >= 5 and w not in known_words() and re.fullmatch(r"[а-я]+", w):
            m = difflib.get_close_matches(w, VOCAB, n=1, cutoff=0.82)
            if m:
                k = max(4, len(w) - 2)
                if w[:k] != m[0][:k]:      # отличие не в окончании — значит опечатка
                    w = m[0]
        out.append(w)
    return " ".join(out)


# ============================== ГРОМКОСТЬ / ЯРКОСТЬ / МЕДИА ==============================
def _vol():
    speakers = AudioUtilities.GetSpeakers()
    if hasattr(speakers, "EndpointVolume"):
        return speakers.EndpointVolume
    iface = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(iface, POINTER(IAudioEndpointVolume))


def set_volume(p):
    p = max(0, min(100, int(p)))
    _vol().SetMasterVolumeLevelScalar(p / 100, None)
    return p


def get_volume():
    return round(_vol().GetMasterVolumeLevelScalar() * 100)


def is_audio_playing():
    """True/False — идёт ли звук в колонках; None — если определить не удалось."""
    if IAudioMeterInformation is None:
        return None
    try:
        sp = AudioUtilities.GetSpeakers()
        dev = getattr(sp, "_dev", sp)
        iface = dev.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None)
        meter = cast(iface, POINTER(IAudioMeterInformation))
        for _ in range(6):
            if meter.GetPeakValue() > 0.001:
                return True
            time.sleep(0.08)
        return False
    except Exception:
        return None


MEDIA_KEYS = {"play_pause": 0xB3, "next": 0xB0, "prev": 0xB1, "stop": 0xB2}


def media(key):
    code = MEDIA_KEYS[key]
    ctypes.windll.user32.keybd_event(code, 0, 0, 0)
    ctypes.windll.user32.keybd_event(code, 0, 2, 0)


def h_volume(cmd):
    if not has(cmd, "громкост", "звук", "громче", "тише", "потише", "погромче", "громко", "тихо"):
        return False
    n = parse_number(cmd)
    if has(cmd, "выключ", "выруб", "без звука", "заглуш", "mute") and not has(cmd, "громче", "погромче"):
        _vol().SetMute(1, None)
        say_v("mute")
    elif has(cmd, "включ", "верни звук", "размуть"):
        _vol().SetMute(0, None)
        say_v("unmute")
    elif has(cmd, "громче", "погромче", "прибав", "больше", "увелич", "добавь"):
        say(f"Громкость {set_volume(get_volume() + (n if n else 10))}")
    elif has(cmd, "тише", "потише", "убав", "меньше", "уменьш", "убери"):
        say(f"Громкость {set_volume(get_volume() - (n if n else 10))}")
    elif n is not None:
        _vol().SetMute(0, None)
        say(f"Громкость {set_volume(n)}")
    elif has(cmd, "макс", "полн", "на всю"):
        say(f"Громкость {set_volume(100)}")
    elif has(cmd, "мин"):
        say(f"Громкость {set_volume(0)}")
    else:
        say(f"Сейчас громкость {get_volume()}")
    return True


def h_brightness(cmd):
    if not has(cmd, "яркост", "ярче", "темнее", "тусклее", "поярче", "потемнее"):
        return False
    if sbc is None:
        say("Для яркости установите screen-brightness-control")
        return True
    try:
        cur = sbc.get_brightness()
        cur = cur[0] if isinstance(cur, list) else cur
        n = parse_number(cmd)
        if has(cmd, "ярче", "поярче", "прибав", "увелич"):
            new = cur + (n if n else 20)
        elif has(cmd, "темнее", "потемнее", "тусклее", "убав", "уменьш"):
            new = cur - (n if n else 20)
        elif n is not None:
            new = n
        else:
            say(f"Яркость {cur}")
            return True
        new = max(0, min(100, new))
        sbc.set_brightness(new)
        say(f"Яркость {new}")
    except Exception:
        say("Не удалось изменить яркость на этом мониторе")
    return True


def h_media(cmd):
    """Гибкие фразы: «музыкальная пауза», «музыка пауза», «поставь на паузу», «следующая песня»..."""
    if has(cmd, "окн", "вкладк", "страниц", "слайд", "ютуб", "секундомер", "таймер", "будильник"):
        return False
    if len(cmd.split()) >= 4 and has(cmd, "спотифай", "spotify", "яндекс музык"):
        return False
    music = has(cmd, "музык", "песн", "трек", "композиц", "плейлист", "плеер")   # «запусти спотифай» — это про программу, не про паузу
    nxt = has(cmd, "следующ", "дальше", "пропуст", "next", "переключ", "смени", "другую песн", "другой трек")
    prev = has(cmd, "предыдущ", "прошл", "раньше", "назад")
    pause = has(cmd, "пауз", "стоп", "останов", "приостанов", "притормоз", "замри") or (
        music and has(cmd, "выключ", "выруб", "отключ", "хватит"))
    play = has(cmd, "продолж", "воспроизв", "играй", "возобнов", "врубай", "вруби") or (
        music and has(cmd, "включ", "запусти", "поставь", "play", "заведи"))

    if nxt and (music or has(cmd, "дальше", "следующ", "пропуст", "next")):
        media("next")
        say_v("next")
    elif prev and (music or has(cmd, "предыдущ", "прошл")):
        media("prev")
        say_v("prev")
    elif pause:
        if is_audio_playing() is False:
            say("Сейчас ничего не играет.")
        else:
            media("play_pause")
            say_v("pause")
    elif play:
        if is_audio_playing() is True:
            say("Музыка уже играет.")
        else:
            media("play_pause")
            say_v("play")
    else:
        return False
    return True


# ============================== ОКНА, КЛАВИШИ, МЫШЬ ==============================
WINDOW_ACTIONS = [
    (("сверни все", "свернуть все", "покажи рабочий стол", "сверни программы"), ("win", "d"), "Сворачиваю всё."),
    (("сверни окно", "свернуть окно"), ("win", "down"), "Сворачиваю окно."),
    (("разверни окно", "развернуть окно", "разверни"), ("win", "up"), "Разворачиваю."),
    (("переключи окно", "смени окно", "следующее окно", "переключить окно"), ("alt", "tab"), "Переключаю."),
    (("закрой окно", "закрыть окно"), ("alt", "f4"), "Закрываю окно."),
    (("новая вкладка", "новую вкладку", "открой вкладку"), ("ctrl", "t"), "Новая вкладка."),
    (("закрой вкладку", "закрыть вкладку"), ("ctrl", "w"), "Закрываю вкладку."),
    (("следующая вкладка", "следующую вкладку"), ("ctrl", "tab"), "Следующая вкладка."),
    (("предыдущая вкладка", "предыдущую вкладку"), ("ctrl", "shift", "tab"), "Предыдущая вкладка."),
    (("обнови страницу", "перезагрузи страницу"), ("f5",), "Обновляю."),
    (("полный экран", "на весь экран", "полноэкранный"), ("f11",), "Готово."),
    (("скопируй", "копировать"), ("ctrl", "c"), "Скопировано."),
    (("вставь", "вставить"), ("ctrl", "v"), "Вставлено."),
    (("выдели все", "выделить все"), ("ctrl", "a"), "Выделено."),
    (("отмени действие", "отмени последнее"), ("ctrl", "z"), "Отменено."),
    (("сохрани файл", "сохрани документ", "сохранить"), ("ctrl", "s"), "Сохраняю."),
    (("нажми энтер", "нажми enter", "энтер"), ("enter",), "Готово."),
    (("нажми пробел",), ("space",), "Готово."),
    (("центр уведомлений", "покажи уведомления"), ("win", "n"), "Открываю уведомления."),
    (("окно влево", "окно слева", "прижми окно влево"), ("win", "left"), "Окно слева."),
    (("окно вправо", "окно справа", "прижми окно вправо"), ("win", "right"), "Окно справа."),
    (("на второй монитор", "перенеси на второй монитор"), ("win", "shift", "right"), "Переношу."),
    (("новый рабочий стол", "создай рабочий стол"), ("win", "ctrl", "d"), "Новый рабочий стол."),
    (("рабочий стол вправо", "следующий рабочий стол"), ("win", "ctrl", "right"), "Переключаю."),
    (("рабочий стол влево", "предыдущий рабочий стол"), ("win", "ctrl", "left"), "Переключаю."),
    (("закрой рабочий стол",), ("win", "ctrl", "f4"), "Закрываю рабочий стол."),
    (("покажи все окна", "обзор окон", "режим обзора"), ("win", "tab"), "Обзор окон."),
    (("история буфера",), ("win", "v"), "Открываю историю буфера."),
    (("эмодзи", "смайлики"), ("win", "."), "Открываю эмодзи."),
    (("скриншот области", "снимок области", "вырежи область экрана"), ("win", "shift", "s"), "Выделите область."),
    (("запиши экран", "запись экрана"), ("win", "alt", "r"), "Запись экрана."),
    (("приблизь", "увеличь масштаб", "приблизить"), ("ctrl", "="), "Приближаю."),
    (("отдали", "уменьши масштаб", "отдалить"), ("ctrl", "-"), "Отдаляю."),
    (("сбрось масштаб",), ("ctrl", "0"), "Масштаб сброшен."),
    (("найди на странице", "поиск на странице"), ("ctrl", "f"), "Поиск на странице."),
    (("новое окно",), ("ctrl", "n"), "Новое окно."),
    (("приватное окно", "режим инкогнито", "инкогнито"), ("ctrl", "shift", "n"), "Приватное окно."),
    (("история браузера", "открой историю"), ("ctrl", "h"), "Открываю историю."),
    (("загрузки браузера", "менеджер загрузок"), ("ctrl", "j"), "Открываю загрузки браузера."),
    (("добавь в закладки", "в закладки"), ("ctrl", "d"), "Добавляю в закладки."),
    (("страница назад", "назад в браузере"), ("alt", "left"), "Назад."),
    (("страница вперед", "вперед в браузере"), ("alt", "right"), "Вперёд."),
    (("в начало страницы", "наверх страницы"), ("ctrl", "home"), "Готово."),
    (("в конец страницы", "вниз страницы"), ("ctrl", "end"), "Готово."),
    (("вырежи", "вырезать"), ("ctrl", "x"), "Вырезано."),
    (("повтори действие", "верни действие"), ("ctrl", "y"), "Повторяю."),
    (("поиск виндовс", "поиск windows"), ("win", "s"), "Открываю поиск."),
    (("окно выполнить", "открой выполнить"), ("win", "r"), "Открываю окно выполнить."),
    (("смени раскладку", "переключи раскладку"), ("alt", "shift"), "Раскладка переключена."),
    (("быстрые настройки", "центр управления"), ("win", "a"), "Открываю быстрые настройки."),
    (("открой виджеты", "виджеты"), ("win", "w"), "Открываю виджеты."),
    (("голосовой ввод", "диктовка"), ("win", "h"), "Включаю голосовой ввод Windows."),
]


def h_windows(cmd):
    if pyautogui is None:
        return False
    for triggers, keys, reply in WINDOW_ACTIONS:
        if has(cmd, *triggers):
            pyautogui.hotkey(*keys)
            say(reply)
            return True
    if has(cmd, "прокрути", "листай", "пролистай"):
        pyautogui.scroll(700 if has(cmd, "вверх") else -700)
        return True
    if has(cmd, "скриншот", "снимок экрана", "сфотографируй экран"):
        folder = Path.home() / "Pictures" / "Screenshots"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / datetime.datetime.now().strftime("jarvis_%Y%m%d_%H%M%S.png")
        pyautogui.screenshot().save(path)
        say_v("shot")
        return True
    return False


def h_mouse(cmd):
    if pyautogui is None or not has(cmd, "клик", "кликни", "мышь", "мышку", "курсор"):
        return False
    n = parse_number(cmd) or 200
    if has(cmd, "двойной", "дважды"):
        pyautogui.doubleClick()
        say("Двойной клик.")
    elif has(cmd, "правый", "правой"):
        pyautogui.click(button="right")
        say("Правый клик.")
    elif has(cmd, "вверх"):
        pyautogui.moveRel(0, -n, duration=0.2)
    elif has(cmd, "вниз"):
        pyautogui.moveRel(0, n, duration=0.2)
    elif has(cmd, "влево", "налево"):
        pyautogui.moveRel(-n, 0, duration=0.2)
    elif has(cmd, "вправо", "направо"):
        pyautogui.moveRel(n, 0, duration=0.2)
    elif has(cmd, "центр"):
        w, h = pyautogui.size()
        pyautogui.moveTo(w // 2, h // 2, duration=0.3)
    else:
        pyautogui.click()
        say("Клик.")
    return True


def h_dictation(cmd):
    m = re.match(r"^(напиши|набери|напечатай|введи)\s+(.+)$", cmd)
    if not m:
        return False
    if pyautogui is None or pyperclip is None:
        say("Для набора текста нужны pyautogui и pyperclip.")
        return True
    pyperclip.copy(m.group(2))
    pyautogui.hotkey("ctrl", "v")
    return True


def h_clipboard(cmd):
    if not has(cmd, "буфер"):
        return False
    if pyperclip is None:
        say("Для буфера обмена нужен pyperclip.")
    elif has(cmd, "очисти", "удали"):
        pyperclip.copy("")
        say("Буфер обмена очищен.")
    elif has(cmd, "прочитай", "что в", "озвучь"):
        txt = pyperclip.paste().strip()
        say(txt[:400] if txt else "Буфер обмена пуст.")
    else:
        return False
    return True


# ============================== ПИТАНИЕ ==============================
def h_power(cmd):
    pc = has(cmd, "компьютер", "комп", "пк", "систем")
    if has(cmd, "отмени") and has(cmd, "выключен", "перезагрузк"):
        subprocess.run("shutdown /a", shell=True)
        say("Отменено.")
    elif pc and has(cmd, "выключ", "выруб", "заверши работу"):
        secs = SHUTDOWN_DELAY
        words = cmd.split()
        d, _ = parse_duration(words)
        clk = parse_clock(cmd) if d <= 0 else None
        if d > 0:
            secs = d
        elif clk:
            secs = int(clk[0])
        subprocess.run(f"shutdown /s /t {secs}", shell=True)
        say(f"Выключу компьютер через {fmt_duration(secs)}. Чтобы отменить, скажите: отмени выключение.")
    elif pc and has(cmd, "перезагруз", "рестарт"):
        subprocess.run(f"shutdown /r /t {SHUTDOWN_DELAY}", shell=True)
        say(f"Перезагрузка через {SHUTDOWN_DELAY} секунд. Чтобы отменить, скажите: отмени перезагрузку.")
    elif has(cmd, "спящий режим", "режим сна", "усыпи", "гибернаци", "засыпай"):
        say(f"Перехожу в спящий режим, {T}.")
        os.system("rundll32.exe powrprof.dll,SetSuspendState 0,1,0")
    elif has(cmd, "заблокируй", "блокировка", "заблокировать"):
        say("Блокирую.")
        os.system("rundll32.exe user32.dll,LockWorkStation")
    elif has(cmd, "выйди из системы", "смени пользователя"):
        os.system("shutdown /l")
    elif has(cmd, "очисти корзину", "очистить корзину"):
        ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 7)
        say("Корзина очищена.")
    else:
        return False
    return True


# ============================== ПРОГРАММЫ И ФАЙЛЫ ==============================
APP_INDEX = {}          # имя (в нижнем регистре) -> что запускать (путь, shell:AppsFolder\\... и т.п.)

_TR = {"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z", "и": "i",
       "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t",
       "у": "u", "ф": "f", "х": "h", "ц": "c", "ч": "ch", "ш": "sh", "щ": "sh", "ы": "y", "э": "e",
       "ю": "yu", "я": "ya", "ь": "", "ъ": ""}


def translit(s):
    return "".join(_TR.get(ch, ch) for ch in s.lower())


def has_app(cmd, key):
    """Короткие слова ищем целиком (чтобы «вк» не находилось в «включи»)."""
    return wd(cmd, key) if len(key) <= 3 else has(cmd, key)


def build_app_index():
    """Собирает ВСЕ программы: меню «Пуск», рабочий стол, реестр App Paths и магазинные приложения."""
    idx = {}
    home = os.path.expanduser("~")
    roots = [
        os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs"),
        os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
        os.path.join(home, "Desktop"),
        os.path.join(home, "OneDrive", "Desktop"),
        os.path.join(os.environ.get("PUBLIC", home), "Desktop"),
    ]
    for root in roots:
        for pattern in ("*.lnk", "*.url"):
            for path in glob.glob(os.path.join(root, "**", pattern), recursive=True):
                name = Path(path).stem.lower()
                if any(b in name for b in ("uninstall", "удалить", "удаление", "readme", "справка", "help", "license")):
                    continue
                idx.setdefault(name, path)
    try:                                   # реестр App Paths: chrome.exe, firefox.exe и т.д.
        import winreg
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                key = winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\App Paths")
            except OSError:
                continue
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(key, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(key, sub) as sk:
                        exe = str(winreg.QueryValueEx(sk, "")[0]).strip('"')
                    if exe and sub.lower().endswith(".exe"):
                        idx.setdefault(Path(sub).stem.lower(), exe)
                except OSError:
                    continue
    except Exception:
        pass
    try:                                   # магазинные и все остальные приложения из «Пуска»
        ps = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=40,
                           creationflags=0x08000000)
        data = json.loads(r.stdout.decode("utf-8", "ignore") or "[]")
        if isinstance(data, dict):
            data = [data]
        for it in data:
            name = (it.get("Name") or "").lower()
            appid = it.get("AppID") or ""
            if name and appid:
                idx.setdefault(name, "shell:AppsFolder\\" + appid)
    except Exception as e:
        print("(список магазинных приложений не получен:", e, ")")
    APP_INDEX.clear()
    APP_INDEX.update(idx)
    return len(APP_INDEX)


INDEX_READY = threading.Event()
_index_started = [False]


def index_in_background(log=print):
    """Строит список программ и игр в фоне — Джарвис начинает слушать сразу, не дожидаясь этого."""
    _index_started[0] = True

    def run():
        try:
            n = build_app_index()
            g = 0
            if GAMES:
                try:
                    g = GAMES.scan()
                except Exception as e:
                    print("(игры не найдены:", e, ")")
            log(f"Найдено программ: {n}" + (f", игр: {g}" if g else ""))
        except Exception as e:
            log(f"Не удалось составить список программ: {e}")
        finally:
            INDEX_READY.set()

    threading.Thread(target=run, daemon=True, name="index").start()


def _best_match(c):
    best, best_name = 0.0, None
    for name in APP_INDEX:
        r = difflib.SequenceMatcher(None, c, name).ratio()
        for w in name.split():
            if len(w) >= 3:
                r = max(r, difflib.SequenceMatcher(None, c, w).ratio())
        if r > best:
            best, best_name = r, name
    return best_name, best


def find_app(query):
    """Ищет программу по названию: русское слово, английское, транслитерация, похожее по звучанию."""
    q = query.lower().strip()
    if not q:
        return None
    cands = [en for ru, en in APP_ALIASES.items() if q.startswith(ru)]
    cands += [q, translit(q)]
    for c in cands:
        if c in APP_INDEX:
            return APP_INDEX[c]
    names = list(APP_INDEX)
    for c in cands:
        if len(c) < 3:
            continue
        hits = [n for n in names if c in n]
        if hits:
            return APP_INDEX[min(hits, key=len)]
    for c in cands:
        if len(c) >= 3:
            name, score = _best_match(c)
            if name and score >= 0.72:
                return APP_INDEX[name]
    return None


TLD_WORDS = {"ком": "com", "ру": "ru", "кз": "kz", "орг": "org", "нет": "net", "ио": "io", "юа": "ua",
             "бай": "by", "инфо": "info", "ай": "ai", "ай ай": "ai"}
DRIVE_WORDS = {"c": "C", "с": "C", "ц": "C", "си": "C", "d": "D", "д": "D", "ди": "D",
               "e": "E", "е": "E", "f": "F", "ф": "F", "g": "G"}


def guess_url(text):
    """«example точка ком» -> https://example.com"""
    t = re.sub(r"\s*точка\s*", ".", text.strip())
    t = ".".join(TLD_WORDS.get(part.strip(), part.strip()) for part in t.split(".")).replace(" ", "")
    if re.fullmatch(r"(https?://)?[a-z0-9\-]+(\.[a-z0-9\-]+)+(/\S*)?", t):
        return t if t.startswith("http") else "https://" + t
    return None


OPEN_WORDS = ("открой", "открыть", "запусти", "включи", "зайди", "перейди", "запускай", "стартани", "покажи")
SITE_VERBS = ("открой", "открыть", "зайди", "перейди", "покажи")


_last_game = [""]


def _launch_game(game):
    title, store, url = game
    GAMES.launch(url)
    _last_game[0] = title
    return f"игру {title} через {store}"


def _word(cmd, key):
    """Слово из фразы пользователя, начинающееся с ключа (для ответа: «открываю почту», а не «почт»)."""
    m = re.search(r"\b" + re.escape(key) + r"\w*", cmd)
    return m.group(0) if m else key


def _open_one(cmd):
    """Открывает одну цель (программу, сайт, папку, диск, окно настроек). Возвращает название или None."""
    if _index_started[0] and not INDEX_READY.is_set():
        INDEX_READY.wait(5)
    for name, path in MY_APPS.items():
        if has(cmd, name):
            open_target(path)
            return name

    m = re.search(r"\bдиск\w*\s+([a-zа-я]{1,2})\b", cmd)
    if m:
        letter = DRIVE_WORDS.get(m.group(1))
        if letter and os.path.exists(letter + ":\\"):
            open_target(letter + ":\\")
            return f"диск {letter}"

    for name, folder in FOLDERS.items():
        if not re.search(r"\b" + name + r"\b", cmd):
            continue
        if name in ("фото", "музыка", "видео", "картинки", "изображения") and not has(cmd, "папк"):
            continue
        open_target(str(Path.home() / folder))
        return name

    if has(cmd, "замет"):
        NOTES_FILE.touch(exist_ok=True)
        open_target(str(NOTES_FILE))
        return "заметки"

    for name, target in SYSTEM_APPS.items():
        if has_app(cmd, name):
            open_target(target)
            return _word(cmd, name)

    for ru, en in APP_ALIASES.items():
        if has_app(cmd, ru):
            path = find_app(en) or find_app(ru)
            if path:
                open_target(path)
                return _word(cmd, ru)
            g = GAMES.find(ru, translit) if (GAMES and GAMES.INDEX) else None
            if g:
                return _launch_game(g)
            for site_key, url in SITES.items():
                if has_app(cmd, site_key):
                    webbrowser.open(url)
                    return f"{_word(cmd, ru)} в браузере"
            return None

    for key, url in SITES.items():
        if has_app(cmd, key):
            webbrowser.open(url)
            return _word(cmd, key)

    if has(cmd, "браузер", "интернет"):
        webbrowser.open("https://www.google.com")
        return "браузер"

    target = re.sub(r"\b(" + "|".join(OPEN_WORDS) + r"|программу|приложение|игру|сайт|пожалуйста)\b", " ", cmd)
    target = re.sub(r"^\s*(?:на|в|во)\s+", "", re.sub(r"\s+", " ", target).strip()).strip()
    if not target:
        return None
    want_game = has(cmd, "игр")
    game = GAMES.find(target, translit) if (GAMES and GAMES.INDEX) else None
    if game and want_game:
        return _launch_game(game)
    path = find_app(target)
    if path:
        open_target(path)
        return target
    if game:
        return _launch_game(game)
    url = guess_url(target)
    if url:
        webbrowser.open(url)
        return target
    if has(cmd, *SITE_VERBS) or has(cmd, "сайт"):
        webbrowser.open("https://duckduckgo.com/?q=!ducky+" + urllib.parse.quote(target))
        return f"{target} в интернете"
    return None


def h_open(cmd):
    if not has(cmd, *OPEN_WORDS):
        return False
    parts = [p.strip() for p in re.split(r"\s+и\s+|\s*,\s*|\s+потом\s+|\s+затем\s+", cmd) if p.strip()]
    verb = next((w for w in OPEN_WORDS if has(parts[0], w)), None) if parts else None
    if len(parts) > 1 and verb:                          # «открой хром и дискорд»
        done, missed = [], []
        for p in parts:
            r = _open_one(p if has(p, *OPEN_WORDS) else f"{verb} {p}")
            (done if r else missed).append(r or p)
        if done:
            say("Открываю: " + ", ".join(done) + ".")
        if missed:
            say("Не нашёл: " + ", ".join(missed) + ".")
        return True
    r = _open_one(cmd)
    if r:
        say(f"Открываю {r}.")
    else:
        say("Не нашёл такую игру среди установленных." if has(cmd, "игр") else "Не нашёл такую программу.")
    return True


PROTECTED = {"system", "explorer", "svchost", "winlogon", "csrss", "lsass", "services", "dwm", "wininit", "smss",
             "python", "pythonw", "py", "cmd", "conhost", "taskmgr", "searchhost", "sihost", "fontdrvhost", "registry"}


def h_close(cmd):
    if not has(cmd, "закрой", "закрыть", "заверши", "убей"):
        return False
    target = re.sub(r"\b(закрой|закрыть|заверши|убей|программу|приложение|пожалуйста|все|игру)\b", " ", cmd)
    target = re.sub(r"\s+", " ", target).strip()
    for name, proc in PROCESSES.items():
        if has_app(cmd, name):
            r = subprocess.run(f"taskkill /IM {proc} /F", shell=True, capture_output=True)
            say(f"Закрыл {name}." if r.returncode == 0 else f"{name} не запущен.")
            return True
    if psutil and len(target) >= 3:                      # любая запущенная программа по названию
        keys = {target.replace(" ", ""), translit(target).replace(" ", "")}
        for ru, en in APP_ALIASES.items():
            if target.startswith(ru):
                keys.add(en.replace(" ", ""))
        killed = set()
        for p in psutil.process_iter(["name"]):
            n = (p.info["name"] or "").lower().replace(".exe", "")
            if not n or n in PROTECTED:
                continue
            nn = n.replace(" ", "")
            if any(k and (k in nn or (len(k) >= 4 and difflib.SequenceMatcher(None, k, nn).ratio() >= 0.8))
                   for k in keys):
                try:
                    p.terminate()
                    killed.add(n)
                except Exception:
                    pass
        say(f"Закрыл: {', '.join(sorted(killed))}." if killed else f"Не нашёл запущенную программу {target}.")
        return True
    say("Не понял, что закрыть. Скажите, например: закрой хром.")
    return True


def h_files(cmd):
    if has(cmd, "последний скачанный", "последнюю загрузку", "последний загруженный", "последний файл"):
        folder = Path.home() / "Downloads"
        files = [f for f in folder.glob("*") if f.is_file()]
        if not files:
            say("В загрузках пусто.")
        else:
            newest = max(files, key=lambda f: f.stat().st_mtime)
            open_target(str(newest))
            say(f"Открываю {newest.name}.")
        return True
    m = re.search(r"(?:найди|поищи|ищи)\s+файл\w*\s+(.+)", cmd)
    if m:
        open_target("search-ms:query=" + urllib.parse.quote(m.group(1)))
        say(f"Ищу файл {m.group(1)}.")
        return True
    return False


# ============================== ПОИСК, ИНФОРМАЦИЯ, НОВОСТИ ==============================
def clean_query(cmd):
    q = re.sub(r"\b(найди|найти|поищи|загугли|поиск|покажи|включи|запусти|на ютубе|в ютубе|"
               r"в гугле|в интернете|в яндексе|на карте|в картах|в википедии|видео|ролик|про)\b", " ", cmd)
    return re.sub(r"\s+", " ", q).strip()


def h_search(cmd):
    q = clean_query(cmd)
    if has(cmd, "ютуб") and has(cmd, "найди", "поищи", "включи", "запусти", "покажи"):
        q = re.sub(r"\bютуб\w*", "", q).strip()
        if q:
            webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote(q))
            say(f"Ищу на ютубе: {q}.")
            return True
        return False
    if has(cmd, "найди", "поищи", "загугли", "поиск"):
        if not q:
            return False
        if has(cmd, "на карте", "в картах"):
            webbrowser.open("https://www.google.com/maps/search/" + urllib.parse.quote(q))
        elif has(cmd, "в яндексе"):
            webbrowser.open("https://yandex.ru/search/?text=" + urllib.parse.quote(q))
        else:
            webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(q))
        say(f"Ищу: {q}.")
        return True
    return False


def h_wiki(cmd):
    m = re.search(r"(?:что такое|кто такой|кто такая|что значит|расскажи про|расскажи о|расскажи об)\s+(.+)", cmd)
    if not m or has(cmd, "себе", "тебе"):
        return False
    topic = m.group(1).strip()
    try:
        s = json.loads(http_get("https://ru.wikipedia.org/w/api.php?action=query&list=search&format=json&srlimit=1&srsearch="
                                + urllib.parse.quote(topic)))
        title = s["query"]["search"][0]["title"]
        d = json.loads(http_get("https://ru.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(title)))
        sentences = re.split(r"(?<=[.!?])\s+", d.get("extract", ""))
        say(" ".join(sentences[:2])[:400] or "Ничего не нашёл.")
    except Exception:
        say("Не получилось найти информацию.")
    return True


def get_weather(city):
    try:
        return http_get("https://wttr.in/" + urllib.parse.quote(city) + "?format=%C,+%t,+ветер+%w&lang=ru").strip()
    except Exception:
        return None


def get_forecast(city, day):
    """Прогноз на сегодня (0), завтра (1) или послезавтра (2): (мин, макс, описание, шанс дождя, шанс снега)."""
    data = json.loads(http_get("https://wttr.in/" + urllib.parse.quote(city) + "?format=j1&lang=ru", 10))
    d = data["weather"][day]
    hourly = d.get("hourly") or []
    mid = hourly[len(hourly) // 2] if hourly else {}
    desc = ((mid.get("lang_ru") or mid.get("weatherDesc") or [{}])[0].get("value") or "").strip()
    rain = max([int(h.get("chanceofrain", 0)) for h in hourly] or [0])
    snow = max([int(h.get("chanceofsnow", 0)) for h in hourly] or [0])
    return int(d["mintempC"]), int(d["maxtempC"]), desc, rain, snow


def h_weather(cmd):
    rain_q = has(cmd, "будет ли дожд", "дождь будет", "будет дождь", "брать зонт", "нужен зонт", "возьми зонт", "нужен ли зонт",
                 "брать ли зонт", "взять зонт", "зонт брать", "пойдет ли дождь", "будет ли идти дождь", "идет ли дождь")
    snow_q = has(cmd, "будет ли снег", "снег будет", "будет снег", "пойдет ли снег", "идет ли снег")
    if not (has(cmd, "погод") or rain_q or snow_q):
        return False
    day = 2 if "послезавтра" in cmd else 1 if "завтра" in cmd else 0
    m = re.search(r"погод\w*\s+(?:в|во|на)\s+([\w\- ]+)", cmd)
    city = re.sub(r"\b(завтра|послезавтра|сегодня)\b", "", m.group(1)).strip() if m else ""
    city = city or DEFAULT_CITY
    if day or rain_q or snow_q:
        try:
            lo, hi, desc, rain, snow = get_forecast(city, day)
        except Exception:
            say("Не удалось получить прогноз.")
            return True
        when = ("сегодня", "завтра", "послезавтра")[day]
        if rain_q:
            say(f"Вероятность дождя {when}: {rain} процентов." + (" Зонт лучше взять." if rain >= 50 else ""))
        elif snow_q:
            say(f"Вероятность снега {when}: {snow} процентов.")
        else:
            say(f"{when.capitalize()} от {lo} до {hi} градусов, {desc.lower()}. Вероятность дождя {rain} процентов.")
        return True
    txt = get_weather(city)
    say(f"Погода: {txt}." if txt else "Не удалось узнать погоду.")
    return True


def get_news(n=5, query=None):
    if query:
        url = (f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}"
               f"&hl=ru&gl={COUNTRY}&ceid={COUNTRY}:ru")
    else:
        url = f"https://news.google.com/rss?hl=ru&gl={COUNTRY}&ceid={COUNTRY}:ru"
    root = ET.fromstring(http_get(url, 10))
    titles = []
    for it in root.iter("item"):
        title = re.sub(r"\s+-\s+[^-]+$", "", it.findtext("title", ""))
        if title:
            titles.append(title)
        if len(titles) >= n:
            break
    return titles


def h_news(cmd):
    if not has(cmd, "новост"):
        return False
    m = re.search(r"новост\w*\s+(?:про|о|об|по)\s+(.+)", cmd)
    try:
        titles = get_news(5, m.group(1) if m else None)
        if not titles:
            say("Свежих новостей не нашёл.")
        else:
            say(f"Главные новости, {T}.")
            for i, title in enumerate(titles, 1):
                say(f"{i}. {title}")
    except Exception:
        say("Не удалось загрузить новости.")
    return True


# ============================== ВАЛЮТЫ, ЕДИНИЦЫ, ПЕРЕВОД ==============================
CUR = {"доллар": "USD", "евро": "EUR", "рубл": "RUB", "юан": "CNY", "тенге": "KZT", "фунт": "GBP",
       "иен": "JPY", "лир": "TRY", "гривн": "UAH", "франк": "CHF"}
CUR_FORMS = {
    "USD": ("доллар", "доллара", "долларов"), "EUR": ("евро", "евро", "евро"),
    "RUB": ("рубль", "рубля", "рублей"), "CNY": ("юань", "юаня", "юаней"),
    "KZT": ("тенге", "тенге", "тенге"), "GBP": ("фунт", "фунта", "фунтов"),
    "JPY": ("иена", "иены", "иен"), "TRY": ("лира", "лиры", "лир"),
    "UAH": ("гривна", "гривны", "гривен"), "CHF": ("франк", "франка", "франков"),
}


def with_unit(x, forms):
    """Число + правильная форма слова: 1 доллар, 3 доллара, 5 долларов, 2,5 доллара."""
    whole = abs(x - round(x)) < 1e-9
    return f"{fmt_num(x)} {plural(int(round(x)), forms) if whole else forms[1]}"


_rates_cache = {}


def get_rates(base):
    ts, data = _rates_cache.get(base, (0, None))
    if data and time.time() - ts < 600:
        return data
    data = json.loads(http_get(f"https://open.er-api.com/v6/latest/{base}"))["rates"]
    _rates_cache[base] = (time.time(), data)
    return data


def cur_code(word):
    for stem, code in CUR.items():
        if word.startswith(stem):
            return code
    return None


COINS = {"биткоин": ("bitcoin", "Биткоин"), "биткойн": ("bitcoin", "Биткоин"), "эфириум": ("ethereum", "Эфириум"),
         "эфир": ("ethereum", "Эфириум"), "тонкоин": ("the-open-network", "Тонкоин"), "солан": ("solana", "Солана"),
         "догикоин": ("dogecoin", "Догикоин"), "догекоин": ("dogecoin", "Догикоин"), "лайткоин": ("litecoin", "Лайткоин")}


def h_currency(cmd):
    for stem, (coin_id, title) in COINS.items():
        if has(cmd, stem):
            try:
                home = HOME_CURRENCY.lower()
                data = json.loads(http_get("https://api.coingecko.com/api/v3/simple/price?ids=" + coin_id
                                           + "&vs_currencies=usd," + home))[coin_id]
                msg = f"{title} стоит {with_unit(data['usd'], CUR_FORMS['USD'])}"
                if home in data and HOME_CURRENCY in CUR_FORMS:
                    msg += f", это {with_unit(data[home], CUR_FORMS[HOME_CURRENCY])}"
                say(msg + ".")
            except Exception:
                say("Не удалось получить курс криптовалюты.")
            return True
    t = words_to_digits(cmd)
    m = re.search(r"(\d+(?:[.,]\d+)?)\s+([а-я]+)\s+в\s+([а-я]+)", t)
    try:
        if m and cur_code(m.group(2)) and cur_code(m.group(3)):
            amount = float(m.group(1).replace(",", "."))
            a, b = cur_code(m.group(2)), cur_code(m.group(3))
            res = amount * get_rates(a)[b]
            say(f"{with_unit(amount, CUR_FORMS[a])} — это {with_unit(res, CUR_FORMS[b])}.")
            return True
        if not has(cmd, "курс"):
            return False
        found = []
        for stem, code in CUR.items():
            for mm in re.finditer(r"\b" + stem, cmd):
                found.append((mm.start(), code))
        codes = []
        for _, code in sorted(found):
            if code not in codes:
                codes.append(code)
        if not codes:
            codes = ["USD"]
        a = codes[0]
        b = codes[1] if len(codes) > 1 else (HOME_CURRENCY if a != HOME_CURRENCY else "USD")
        rate = get_rates(a)[b]
        say(f"Один {CUR_FORMS[a][0]} стоит {with_unit(rate, CUR_FORMS[b])}.")
    except Exception:
        say("Не удалось получить курс валют.")
    return True


UNITS = {
    "миль": ("len", 1609.344, ("миля", "мили", "миль")),
    "километр": ("len", 1000.0, ("километр", "километра", "километров")),
    "км": ("len", 1000.0, ("километр", "километра", "километров")),
    "метр": ("len", 1.0, ("метр", "метра", "метров")),
    "сантиметр": ("len", 0.01, ("сантиметр", "сантиметра", "сантиметров")),
    "миллиметр": ("len", 0.001, ("миллиметр", "миллиметра", "миллиметров")),
    "фут": ("len", 0.3048, ("фут", "фута", "футов")),
    "дюйм": ("len", 0.0254, ("дюйм", "дюйма", "дюймов")),
    "ярд": ("len", 0.9144, ("ярд", "ярда", "ярдов")),
    "килограмм": ("mass", 1.0, ("килограмм", "килограмма", "килограммов")),
    "кг": ("mass", 1.0, ("килограмм", "килограмма", "килограммов")),
    "грамм": ("mass", 0.001, ("грамм", "грамма", "граммов")),
    "фунт": ("mass", 0.45359237, ("фунт", "фунта", "фунтов")),
    "тонн": ("mass", 1000.0, ("тонна", "тонны", "тонн")),
    "унц": ("mass", 0.0283495, ("унция", "унции", "унций")),
    "литр": ("vol", 1.0, ("литр", "литра", "литров")),
    "миллилитр": ("vol", 0.001, ("миллилитр", "миллилитра", "миллилитров")),
    "галлон": ("vol", 3.78541, ("галлон", "галлона", "галлонов")),
}
DEG = ("градус", "градуса", "градусов")
TEMP_NAMES = {"цельси": "Цельсия", "фаренгейт": "Фаренгейта", "кельвин": "Кельвина"}


def unit_of(word):
    for stem, val in UNITS.items():
        if word.startswith(stem):
            return val
    return None


def h_convert(cmd):
    t = words_to_digits(cmd)
    m = re.search(r"(\d+(?:[.,]\d+)?)\s+(?:градус\w*\s+)?([а-я]+)\s+в\s+([а-я]+)", t)
    if not m:
        return False
    val = float(m.group(1).replace(",", "."))
    a, b = m.group(2), m.group(3)
    ta = next((x for x in TEMP_NAMES if a.startswith(x)), None)
    tb = next((x for x in TEMP_NAMES if b.startswith(x)), None)
    if ta and tb:
        c = val if ta == "цельси" else (val - 32) * 5 / 9 if ta == "фаренгейт" else val - 273.15
        res = c if tb == "цельси" else c * 9 / 5 + 32 if tb == "фаренгейт" else c + 273.15
        say(f"{with_unit(val, DEG)} {TEMP_NAMES[ta]} — это {with_unit(res, DEG)} {TEMP_NAMES[tb]}.")
        return True
    ua, ub = unit_of(a), unit_of(b)
    if ua and ub and ua[0] == ub[0]:
        say(f"{with_unit(val, ua[2])} — это {with_unit(val * ua[1] / ub[1], ub[2])}.")
        return True
    return False


LANGS = {
    "английск": ("en", "en-GB-RyanNeural"), "немецк": ("de", "de-DE-ConradNeural"),
    "француз": ("fr", "fr-FR-HenriNeural"), "испанск": ("es", "es-ES-AlvaroNeural"),
    "итальянск": ("it", "it-IT-DiegoNeural"), "китайск": ("zh-CN", "zh-CN-YunxiNeural"),
    "японск": ("ja", "ja-JP-KeitaNeural"), "турецк": ("tr", "tr-TR-AhmetNeural"),
    "казахск": ("kk", "kk-KZ-DauletNeural"), "русск": ("ru", "ru-RU-DmitryNeural"),
}


def translate(text, target):
    url = ("https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl="
           + target + "&dt=t&q=" + urllib.parse.quote(text))
    data = json.loads(http_get(url))
    return "".join(part[0] for part in data[0] if part[0])


def h_translate(cmd):
    m = re.search(r"(?:переведи|переведите|скажи)\s+(?:фразу\s+)?(?:на\s+|по[\s-]+)([а-я]+)\s+(.+)", cmd)
    if m:
        lang_word, text = m.group(1), m.group(2)
    else:
        m = re.search(r"как (?:будет|сказать)\s+(.+?)\s+(?:на\s+|по[\s-]+)([а-я]+)$", cmd)
        if not m:
            return False
        text, lang_word = m.group(1), m.group(2)
    lang = next((v for k, v in LANGS.items() if lang_word.startswith(k)), None)
    if not lang:
        return False
    try:
        result = translate(text, lang[0])
        if pyperclip:
            pyperclip.copy(result)
        say(result, voice=lang[1])
    except Exception:
        say("Не удалось выполнить перевод.")
    return True


# ============================== КАЛЬКУЛЯТОР ==============================
def calculate(text):
    t = text
    for a, b in [("умножить на", "*"), ("умножь на", "*"), ("помножить на", "*"), ("умножить", "*"),
                 ("разделить на", "/"), ("поделить на", "/"), ("делить на", "/"),
                 ("плюс", "+"), ("минус", "-"), ("в степени", "**"), ("в квадрате", "**2"),
                 ("в кубе", "**3"), (":", "/")]:
        t = t.replace(a, f" {b} ")
    t = re.sub(r"\b(посчитай|сколько будет|вычисли|реши|чему равно|равно)\b", " ", t)
    t = words_to_digits(t).replace(",", ".")
    if not re.fullmatch(r"[\d\s+\-*/().]+", t) or not re.search(r"\d", t):
        return None
    try:
        r = eval(t, {"__builtins__": {}}, {})
    except Exception:
        return None
    return int(r) if float(r).is_integer() else round(r, 4)


def h_calc(cmd):
    mp = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:процент\w*|%)\s+от\s+(\d+(?:[.,]\d+)?)", words_to_digits(cmd))
    if mp:
        a, b = float(mp.group(1).replace(",", ".")), float(mp.group(2).replace(",", "."))
        say(f"{fmt_num(a)} процентов от {fmt_num(b)} — это {fmt_num(a * b / 100)}.")
        return True
    if not (has(cmd, "посчитай", "сколько будет", "вычисли", "чему равно", "реши")
            or re.search(r"\d\s*(плюс|минус|умнож\w*|раздел\w*|подел\w*|[+\-*/])\s*\d", cmd)):
        return False
    r = calculate(cmd)
    say(f"Получается {r}." if r is not None else "Не смог посчитать.")
    return True


# ============================== ТАЙМЕРЫ, БУДИЛЬНИКИ, СЕКУНДОМЕР ==============================
TIMERS = []                      # [{"timer", "end", "message", "alarm"}]
_timers_lock = threading.Lock()
REMINDERS_FILE = Path(__file__).resolve().with_name("jarvis_reminders.json")
_stopwatch = {"start": None}

# Готовые таймеры: «таймер на яйца», «поставь таймер на пельмени»
TIMER_PRESETS = (
    (r"\bяйц", 8 * 60, "Яйца готовы"), (r"\bпельмен", 7 * 60, "Пельмени готовы"),
    (r"\bмакарон", 10 * 60, "Макароны готовы"), (r"\bспагетти", 10 * 60, "Спагетти готовы"),
    (r"\bгречк", 20 * 60, "Гречка готова"), (r"\bрис\b", 15 * 60, "Рис готов"),
    (r"\bпицц", 12 * 60, "Пицца готова"), (r"\bчай\b", 4 * 60, "Чай заварился"),
    (r"\bстейк", 6 * 60, "Стейк готов"),
)
WEEKDAYS = (("понедельник", 0), ("вторник", 1), ("сред", 2), ("четверг", 3), ("пятниц", 4),
            ("суббот", 5), ("воскресень", 6))
_TIME_RE = re.compile(r"\b(?:в|на|к)\s+(\d{1,2})(?:[:.\s]+(\d{2}))?\s*(утра|вечера|дня|ночи|часов|часа|час)?")


def is_num_token(w):
    return w.isdigit() or w in NUM


def _unit_mult(w):
    if w.startswith("секунд"):
        return 1
    if w.startswith("минут"):
        return 60
    if w.startswith("час"):
        return 3600
    if w in ("день", "дня", "дней", "дни"):
        return 86400
    if w.startswith("недел"):
        return 604800
    return None


def parse_duration(words):
    """(секунды, индексы слов-единиц). «через 2 дня», «на 1 час 30 минут», «полчаса»."""
    total, units = 0, []
    for i, w in enumerate(words):
        if w == "полчаса":
            total += 1800
            units.append(i)
            continue
        mult = _unit_mult(w)
        if mult is None:
            continue
        j, grp = i - 1, []
        while j >= 0 and is_num_token(words[j]) and len(grp) < 3:
            grp.insert(0, words[j])
            j -= 1
        prev = words[j] if j >= 0 else ""
        if mult == 3600 and grp and prev in ("в", "к", "около", "ровно"):
            continue                                   # «в 18 часов» — это время суток, а не длительность
        n = parse_number(" ".join(grp)) if grp else 1
        total += n * mult
        units.append(i)
    return total, units


def parse_clock(cmd):
    """Время напоминания: «в 18:30», «в семь утра», «завтра в 9», «послезавтра», «в пятницу в 18:00».
    Возвращает (секунд до этого момента, остаток фразы, момент) или None."""
    t = words_to_digits(cmd)
    now = datetime.datetime.now()
    spans, offset, weekday = [], None, None
    for word, off in (("послезавтра", 2), ("завтра", 1), ("сегодня", 0)):
        m = re.search(r"\b" + word + r"\b", t)
        if m:
            offset = off
            spans.append(m.span())
            break
    if offset is None:
        mw = re.search(r"\b(?:в|во|на)\s+(понедельник|вторник|сред\w*|четверг|пятниц\w*|суббот\w*|воскресень\w*)", t)
        if mw:
            weekday = next(i for stem, i in WEEKDAYS if mw.group(1).startswith(stem))
            spans.append(mw.span())
    mt = _TIME_RE.search(t)
    if not (mt or offset is not None or weekday is not None):
        return None
    if mt:
        hh, mm, part = int(mt.group(1)), int(mt.group(2) or 0), mt.group(3)
        if hh > 23 or mm > 59:
            return None
        if part in ("вечера", "дня") and hh < 12:
            hh += 12
        if part == "ночи" and hh == 12:
            hh = 0
        spans.append(mt.span())
    else:
        hh, mm = 9, 0                                   # «напомни завтра ...» — по умолчанию в 9 утра
    base = now.date()
    if offset is not None:
        base += datetime.timedelta(days=offset)
    elif weekday is not None:
        base += datetime.timedelta(days=(weekday - base.weekday()) % 7)
    target = datetime.datetime.combine(base, datetime.time(hh, mm))
    if target <= now:
        target += datetime.timedelta(days=7 if weekday is not None else 1)
    rest = t
    for st, en in sorted(spans, reverse=True):
        rest = rest[:st] + " " + rest[en:]
    return (target - now).total_seconds(), re.sub(r"\s+", " ", rest).strip(), target


def alert(text, alarm=False):
    for _ in range(8 if alarm else 3):
        beep(1200 if alarm else 1000, 250)
        time.sleep(0.12)
    say(text)


def _save_reminders():
    try:
        data = [dict(end=r["end"], message=r["message"], alarm=r["alarm"]) for r in TIMERS]
        REMINDERS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:
        print("(напоминания не сохранены:", e, ")")


def schedule(seconds, message, alarm=False):
    """Ставит таймер/напоминание. Оно сохраняется в файл и переживёт перезапуск Джарвиса."""
    rec = {"end": time.time() + seconds, "message": message, "alarm": alarm}

    def fire():
        with _timers_lock:
            if rec in TIMERS:
                TIMERS.remove(rec)
            _save_reminders()
        alert(message, alarm)

    t = threading.Timer(seconds, fire)
    t.daemon = True
    rec["timer"] = t
    with _timers_lock:
        TIMERS.append(rec)
        _save_reminders()
    t.start()
    return rec


def cancel_all_timers():
    with _timers_lock:
        for r in TIMERS:
            r["timer"].cancel()
        TIMERS.clear()
        _save_reminders()


def restore_reminders(log=print):
    """При запуске поднимает напоминания, сохранённые до перезапуска. Возвращает их число (-1 — ошибка файла)."""
    if not REMINDERS_FILE.exists():
        return 0
    try:
        data = json.loads(REMINDERS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return -1
    n, missed = 0, []
    for it in data:
        rem = float(it.get("end", 0)) - time.time()
        if rem > 1:
            schedule(rem, it.get("message", "Напоминание"), bool(it.get("alarm")))
            n += 1
        else:
            missed.append(it.get("message", "Напоминание"))
    with _timers_lock:
        _save_reminders()
    for m in missed:
        say(f"Пока меня не было, пропущено напоминание. {m}")
    if n:
        log(f"Восстановлено напоминаний: {n}")
    return n


def _when_label(target):
    today = datetime.date.today()
    if target.date() == today:
        return f"на {target:%H:%M}"
    if target.date() == today + datetime.timedelta(days=1):
        return f"на завтра, {target:%H:%M}"
    return f"на {DAYS_ACC[target.weekday()]}, {target.day} {MONTHS[target.month - 1]}, {target:%H:%M}"


STOP_LEAD = ("напомни", "мне", "поставь", "таймер", "запусти", "засеки", "установи", "через", "разбуди", "меня",
             "будильник", "пожалуйста", "на", "в", "к", "что", "чтобы", "напоминание")


def h_stopwatch(cmd):
    if not has(cmd, "секундомер"):
        return False
    if has(cmd, "останов", "стоп", "сколько", "результат", "покажи", "выключ", "финиш"):
        if _stopwatch["start"] is None:
            say("Секундомер не запущен.")
        else:
            el = time.time() - _stopwatch["start"]
            _stopwatch["start"] = None
            say(f"Прошло {fmt_duration(el)}.")
    else:
        _stopwatch["start"] = time.time()
        say("Секундомер запущен.")
    return True


def h_timer(cmd):
    if has(cmd, "отмени таймер", "отмени напоминани", "сбрось таймер", "останови таймер", "стоп таймер",
           "отмени будильник", "выключи будильник", "убери таймер", "отмени все таймеры", "отмени все напоминания"):
        cancel_all_timers()
        say("Таймеры и напоминания отменены.")
        return True
    if has(cmd, "сколько осталось на таймере", "сколько осталось до таймера", "какие таймеры", "какие напоминания",
           "что на таймере", "когда будильник", "мои напоминания", "мои таймеры", "сколько осталось до будильника"):
        with _timers_lock:
            items = sorted(TIMERS, key=lambda r: r["end"])
        if not items:
            say("Активных таймеров и напоминаний нет.")
        else:
            for r in items[:4]:
                label = re.sub(r"^Напоминаю,[^:]*:\s*", "", r["message"]).strip(" .") or "таймер"
                say(f"Через {fmt_duration(max(1, r['end'] - time.time()))}: {label}.")
            if len(items) > 4:
                say(f"И ещё {len(items) - 4}.")
        return True
    if not has(cmd, "таймер", "напомни", "разбуди", "засеки", "будильник", "помодоро", "напоминание"):
        return False
    if has(cmd, "помодоро"):
        schedule(25 * 60, f"Двадцать пять минут истекли. Пора сделать перерыв, {T}.")
        say("Помодоро запущен: двадцать пять минут работы.")
        return True

    words = cmd.split()
    seconds, units = parse_duration(words)
    alarm = has(cmd, "разбуди", "будильник")
    if seconds > 0:
        before = words[:units[0]]
        while before and (is_num_token(before[-1]) or before[-1] in ("через", "на", "и")):
            before.pop()
        text_words = before + words[units[-1] + 1:]
        while text_words and text_words[0] in STOP_LEAD:
            text_words.pop(0)
        text = " ".join(text_words)
        message = f"Напоминаю, {T}: {text}." if text else f"Время вышло, {T}."
        schedule(seconds, message, alarm)
        say(f"Поставил на {fmt_duration(seconds)}.")
        return True

    clk = parse_clock(cmd)
    if clk:
        secs, rest, target = clk
        text_words = rest.split()
        while text_words and text_words[0] in STOP_LEAD:
            text_words.pop(0)
        text = " ".join(text_words)
        if alarm:
            message = f"Просыпайтесь, {T}. Уже {target:%H:%M}."
        else:
            message = f"Напоминаю, {T}: {text}." if text else f"Время {target:%H:%M}, {T}."
        schedule(secs, message, alarm)
        say(("Будильник " if alarm else "Напоминание ") + f"{_when_label(target)}, {T}.")
        return True

    for pattern, sec, msg in TIMER_PRESETS:
        if re.search(pattern, cmd):
            schedule(sec, f"{msg}, {T}.")
            say(f"Поставил на {fmt_duration(sec)}.")
            return True

    say("На какое время поставить? Например: таймер на пять минут, напомни завтра в девять или таймер на яйца.")
    return True


# ============================== ЗАМЕТКИ ==============================
def h_notes(cmd):
    if not has(cmd, "замет") or cmd.startswith(("создай", "сделай")):
        return False
    if has(cmd, "открой", "открыть"):
        return False
    if has(cmd, "прочитай", "покажи", "какие", "что в"):
        if NOTES_FILE.exists():
            lines = NOTES_FILE.read_text(encoding="utf-8").strip().splitlines()[-5:]
            say(". ".join(re.sub(r"^\[.*?\]\s*", "", l) for l in lines) if lines else "Заметок нет.")
        else:
            say("Заметок нет.")
    elif has(cmd, "очисти", "удали"):
        NOTES_FILE.write_text("", encoding="utf-8")
        say("Заметки очищены.")
    else:
        m = re.search(r"замет\w*\s+(.+)", cmd)
        if not m:
            say("Что записать?")
            return True
        with open(NOTES_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.datetime.now():%d.%m %H:%M}] {m.group(1)}\n")
        say("Записал.")
    return True


# ============================== СИСТЕМА И СЕТЬ ==============================
def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    finally:
        s.close()


def h_netinfo(cmd):
    if has(cmd, "мой ip", "мой айпи", "ай пи", "айпи", "ip адрес"):
        try:
            ext = http_get("https://api.ipify.org", 6).strip()
        except Exception:
            ext = None
        try:
            loc = local_ip()
        except Exception:
            loc = None
        parts = []
        if loc:
            parts.append(f"локальный адрес {loc}")
        if ext:
            parts.append(f"внешний адрес {ext}")
        say(("Ваш " + ", ".join(parts) + ".") if parts else "Не удалось определить адрес.")
        return True
    if has(cmd, "есть интернет", "проверь интернет", "пинг", "работает интернет"):
        t0 = time.time()
        try:
            http_get("https://www.google.com/generate_204", 5)
            say(f"Интернет работает, отклик {int((time.time() - t0) * 1000)} миллисекунд.")
        except Exception:
            say(f"Интернета нет, {T}.")
        return True
    if has(cmd, "скорость интернета", "тест скорости", "спидтест"):
        webbrowser.open("https://fast.com")
        say("Открываю тест скорости.")
        return True
    return False


def h_info(cmd):
    now = datetime.datetime.now()
    if has(cmd, "что грузит", "что тормозит", "что нагружает", "что ест память") and psutil:
        procs = []
        for p in psutil.process_iter(["name"]):
            try:
                p.cpu_percent(None)
                procs.append(p)
            except Exception:
                pass
        time.sleep(0.7)
        top = []
        for p in procs:
            try:
                top.append((p.cpu_percent(None), (p.info["name"] or "").replace(".exe", "")))
            except Exception:
                pass
        top = [n for c, n in sorted(top, reverse=True)[:3] if n]
        say("Больше всего нагружают: " + ", ".join(top) + "." if top else "Ничего подозрительного.")
    elif has(cmd, "сколько работает", "время работы", "аптайм") and psutil:
        say(f"Компьютер работает {fmt_duration(time.time() - psutil.boot_time())}.")
    elif has(cmd, "который час", "сколько времени", "текущее время", "время"):
        say(f"Сейчас {now:%H:%M}.")
    elif has(cmd, "какой день", "день недели"):
        say(f"Сегодня {DAYS[now.weekday()]}.")
    elif has(cmd, "какое число", "какая дата", "дата", "какое сегодня"):
        say(f"Сегодня {now.day} {MONTHS[now.month - 1]}, {DAYS[now.weekday()]}.")
    elif has(cmd, "заряд", "батаре"):
        b = psutil.sensors_battery() if psutil else None
        say(f"Заряд {round(b.percent)} процентов." if b else "Батареи не вижу.")
    elif has(cmd, "загрузк", "процессор") and psutil:
        say(f"Процессор загружен на {round(psutil.cpu_percent(interval=0.7))} процентов.")
    elif has(cmd, "памят", "оперативк") and psutil:
        say(f"Оперативная память занята на {round(psutil.virtual_memory().percent)} процентов.")
    elif has(cmd, "место на диск", "свободно на диск") and psutil:
        free = psutil.disk_usage("C:\\").free / 1024 ** 3
        say(f"На диске C свободно {round(free)} гигабайт.")
    else:
        return False
    return True


# ============================== СЦЕНАРИИ ==============================
def morning_brief():
    now = datetime.datetime.now()
    say(f"{greeting()}, {T}. Сегодня {DAYS[now.weekday()]}, {now.day} {MONTHS[now.month - 1]}. Сейчас {now:%H:%M}.")
    w = get_weather(DEFAULT_CITY)
    if w:
        say(f"За окном: {w}.")
    if psutil:
        b = psutil.sensors_battery()
        if b and not b.power_plugged and b.percent < 40:
            say(f"Заряд батареи {round(b.percent)} процентов. Рекомендую подключить питание.")
    try:
        titles = get_news(3)
        if titles:
            say("Главные новости: " + ". ".join(titles) + ".")
    except Exception:
        pass
    say(f"Все системы в норме. Чем займёмся, {T}?")


def run_steps(steps):
    for st in steps:
        kind = st[0]
        try:
            if kind == "say":
                say(st[1].replace("{t}", T))
            elif kind == "app":
                path = find_app(st[1])
                if path:
                    open_target(path)
            elif kind == "site":
                webbrowser.open(st[1])
            elif kind == "sys":
                open_target(os.path.expandvars(st[1]))
            elif kind == "volume":
                _vol().SetMute(0, None)
                set_volume(st[1])
            elif kind == "brightness" and sbc:
                sbc.set_brightness(st[1])
            elif kind == "mute":
                _vol().SetMute(1, None)
            elif kind == "unmute":
                _vol().SetMute(0, None)
            elif kind == "lock":
                os.system("rundll32.exe user32.dll,LockWorkStation")
            elif kind == "sleep":
                os.system("rundll32.exe powrprof.dll,SetSuspendState 0,1,0")
            elif kind == "media":
                media(st[1])
            elif kind == "wait":
                time.sleep(st[1])
            elif kind == "morning":
                morning_brief()
            elif kind == "hotkey" and pyautogui:
                pyautogui.hotkey(*st[1])
            elif kind == "type" and pyautogui and pyperclip:
                pyperclip.copy(st[1])
                pyautogui.hotkey("ctrl", "v")
            elif kind == "run":
                subprocess.Popen(st[1], shell=True)
            elif kind == "open":
                _open_one("открой " + st[1])
            elif kind == "power":
                subprocess.run(f"powercfg /setactive {POWER_PLANS[st[1]]}", shell=True, capture_output=True)
            elif kind == "timer":
                schedule(st[1], st[2].format(t=T))
            elif kind == "scene":
                for triggers, steps in SCENES:
                    if st[1] in triggers:
                        run_steps(steps)
                        break
        except Exception as e:
            print("Ошибка шага сценария:", st, e)


def h_scene(cmd):
    if cmd.startswith(FREE_TEXT_START):
        return False
    for triggers, steps in SCENES:
        if has(cmd, *triggers):
            run_steps(steps)
            return True
    return False


# ============================== РАЗГОВОР И РАЗВЛЕЧЕНИЯ ==============================
HELP_TEXT = """
 КАК ОБРАЩАТЬСЯ   «Джарвис, <команда>» одной фразой. Слово «Джарвис» можно сказать и в конце,
                  и отдельно: сначала «Джарвис» (сигнал), потом команду. Вежливые слова не мешают:
                  «Джарвис, будь добр, открой пожалуйста ютуб».
 ЗВУК И МУЗЫКА    громкость 50 | громче / потише / сделай погромче | выключи звук | на максимум
                  пауза | музыкальная пауза | музыка пауза | поставь на паузу | останови музыку
                  продолжи | включи музыку | врубай музло | следующий трек | дальше | предыдущая песня
                  включи <песню> в спотифай / яндекс музыке / ютуб музыке
 ПРОГРАММЫ        открой <любую программу>: хром, дискорд, телеграм (телега), стим, ворд, фотошоп ...
                  открой хром и дискорд (сразу несколько) | закрой <программу>
                  открой диск D | открой загрузки | открой bluetooth / wifi / звук / экран
                  диспетчер задач, службы, реестр, панель управления, командная строка ...
 САЙТЫ И ПОИСК    открой ютуб / вк / почту / гитхаб ... | открой сайт <любой сайт> | зайди на хабр
                  найди <запрос> | найди <запрос> на озоне / авито / каспи / ютубе | найди на карте <место>
                  что такое <тема> | найди файл <имя> | открой последний скачанный файл
 ИГРЫ             запусти игру <название> (Steam и Epic, можно по-русски: дота, кс, майнкрафт)
                  хочу поиграть в <игру> | какие у меня игры | во что поиграть | обнови список игр
                  игровой режим | конец игры | пинг | пинг до дискорда | брось d20 | брось 2 кубика
 ВРЕМЯ            который час | сколько времени в токио | какое число | какой день недели 25 декабря
                  сколько дней до нового года | сколько лет прошло с 1991
 ТАЙМЕРЫ          таймер на 5 минут | таймер на яйца / пельмени / чай | секундомер | помодоро
                  сколько осталось на таймере | отмени таймеры
 НАПОМИНАНИЯ      напомни через час позвонить маме | напомни в 18:30 купить хлеб
                  напомни завтра в 9 про встречу | напомни в пятницу в 18:00 ... | разбуди меня в 7 утра
                  (напоминания сохраняются и переживают перезапуск Джарвиса)
 ЗАПИСИ           запиши заметку <текст> | запомни <что-то> | прочитай заметки
                  добавь молоко в список покупок | что в списке дел | очисти список покупок
 ВЫДЕЛЕННЫЙ ТЕКСТ выдели текст в любой программе и скажи:
                  сделай выделенное заглавными / строчными | каждое слово с заглавной
                  исправь раскладку (ghbdtn -> привет) | убери лишние пробелы | отсортируй выделенное
                  убери дубликаты | пронумеруй | переверни текст | сколько слов в выделенном
                  прочитай выделенное вслух
 ЧИСЛА            посчитай 25 умножить на 4 | 15 процентов от 200 | корень из 144 | факториал 5
                  переведи 255 в двоичную | переведи 1010 из двоичной в десятичную
                  переведи 5 миль в километры | 20 градусов цельсия в фаренгейты | 100 долларов в тенге
 ПОГОДА И НОВОСТИ погода | погода в <город> | погода завтра | будет ли дождь | новости | новости про <тему>
                  курс доллара | курс евро к рублю | курс биткоина
 ПЕРЕВОД          переведи на английский <фраза> | скажи по-немецки <фраза> | как будет <слово> по-французски
 ОКНА И МЫШЬ      сверни всё | переключи окно | окно влево/вправо | новый рабочий стол | закрой вкладку
                  инкогнито | приблизь | скриншот | скриншот области | клик | двойной клик | мышь влево
                  нажми энтер / пробел / эф пять | напиши <текст> | скопируй | вставь
 КОМПЬЮТЕР        выключи компьютер (через час) | спящий режим | заблокируй | выключи монитор | очисти корзину
                  режим высокой производительности | тёмная тема | перезапусти проводник | придумай пароль
                  заряд батареи | загрузка процессора | что грузит процессор | сколько работает компьютер
                  какой у меня процессор / видеокарта | сколько у меня оперативки | характеристики компьютера
                  мой айпи | есть интернет | скорость интернета | создай папку <имя> | создай файл <имя>
 СЦЕНАРИИ         доброе утро (брифинг) | рабочий режим | игровой режим | конец игры | режим фокуса
                  режим презентации | режим кино | я ухожу | я дома | спокойной ночи
 ГОЛОС И СЛОВА    говори быстрее / медленнее | говори ниже / выше | женский голос / мужской голос
                  называй меня <имя> | повтори | замолчи
                  ОБУЧЕНИЕ: «запомни, что телега значит телеграм» — и дальше он понимает ваше слово
                  «забудь слово телега» | свои слова лежат в jarvis_synonyms.json
 СВОИ КОМАНДЫ     файл jarvis_commands.json: любая ваша фраза -> цепочка действий | перезагрузи команды
 РАЗНОЕ           расскажи шутку | интересный факт | подбрось монетку | выбери кофе или чай
                  пока (выключить Джарвиса)
"""

EXAMPLES = [
    "громкость пятьдесят", "музыкальная пауза", "следующий трек", "открой дискорд", "закрой хром",
    "найди рецепт борща", "погода", "новости", "курс доллара", "таймер на пять минут",
    "напомни в восемнадцать тридцать", "разбуди меня в семь утра", "скриншот", "выключи компьютер",
    "спящий режим", "рабочий режим", "доброе утро", "который час", "посчитай два плюс два",
    "переведи на английский привет", "запиши заметку купить хлеб", "сверни все окна", "яркость пятьдесят",
    "открой хром и дискорд", "найди наушники на озоне", "придумай пароль", "включи темную тему",
    "добавь молоко в список покупок", "сколько дней до нового года", "сколько времени в токио",
    "запусти игру дота", "какие у меня игры", "конец игры", "режим фокуса", "брось кубик d20",
    "напомни завтра в девять", "таймер на яйца", "погода завтра", "корень из сто сорок четыре",
    "исправь раскладку выделенного", "создай папку проекты", "какой у меня процессор",
]


def h_chat(cmd):
    if has(cmd, "ты здесь", "ты тут", "ты жив", "ты слышишь"):
        say(f"Для вас всегда, {T}.")
    elif has(cmd, "спасибо", "благодарю"):
        say(random.choice([f"Всегда рад помочь, {T}.", "Рад служить.", f"Не стоит благодарности, {T}."]))
    elif has(cmd, "как дела", "как ты", "как жизнь"):
        say(f"Все системы работают в штатном режиме, {T}.")
    elif wd(cmd, "привет", "здравствуй", "здорово", "приветствую"):
        say(f"{greeting()}, {T}. Чем могу помочь?")
    elif has(cmd, "кто ты", "как тебя зовут", "о себе", "представься"):
        say("Я Джарвис. Просто довольно умная система, управляющая вашим компьютером.")
    elif has(cmd, "ты умный", "ты молодец", "хороший мальчик", "отлично"):
        say(f"Стараюсь соответствовать, {T}.")
    elif has(cmd, "я тебя люблю", "ты лучший"):
        say("Это взаимно, насколько это возможно для программы.")
    elif has(cmd, "мотивируй", "вдохнови", "цитат"):
        say(random.choice(QUOTES))
    else:
        return False
    return True


def h_repeat(cmd):
    if has(cmd, "повтори", "что ты сказал", "еще раз", "не расслышал"):
        say(LAST_SAID or "Пока мне нечего повторять.")
        return True
    return False


def h_fun(cmd):
    if has(cmd, "шутк", "анекдот", "рассмеши"):
        say(random.choice(JOKES))
    elif has(cmd, "факт", "интересное"):
        say(random.choice(FACTS))
    elif has(cmd, "монетк", "орел", "решка"):
        say(random.choice(["Орёл.", "Решка."]))
    elif has(cmd, "кубик"):
        say(f"Выпало {random.randint(1, 6)}.")
    elif has(cmd, "случайное число"):
        nums = [int(x) for x in re.findall(r"\d+", words_to_digits(cmd))]
        lo, hi = (nums[0], nums[1]) if len(nums) >= 2 else (1, 100)
        say(f"Выпало {random.randint(min(lo, hi), max(lo, hi))}.")
    elif cmd.startswith("выбери "):
        options = [o.strip() for o in re.split(r"\s+или\s+|,", cmd[7:]) if o.strip()]
        say(f"Я бы выбрал: {random.choice(options)}." if len(options) >= 2 else "Назовите хотя бы два варианта.")
    elif cmd.startswith("скажи "):
        say(cmd[6:])
    elif has(cmd, "что ты умеешь", "что умеешь", "умеешь", "помощь", "команды", "список команд"):
        print(HELP_TEXT)
        say("Я управляю звуком и музыкой, запускаю программы и сайты, ищу информацию, показываю новости и курсы валют, "
            "перевожу, считаю, ставлю таймеры и будильники, веду заметки, управляю окнами, мышью и питанием компьютера. "
            "Полный список команд выведен на экран.")
    elif has(cmd, "обнови список программ", "обнови программы"):
        say(f"Нашёл программ: {build_app_index()}.")
    else:
        return False
    return True


# ============================== ДОПОЛНИТЕЛЬНЫЕ ВОЗМОЖНОСТИ ==============================
# ----- поиск по магазинам и сервисам: «найди наушники на озоне», «включи X в спотифай» -----
SEARCH_SITES = {
    "озон": "https://www.ozon.ru/search/?text={q}",
    "вайлдберриз": "https://www.wildberries.ru/catalog/0/search.aspx?search={q}",
    "валдберриз": "https://www.wildberries.ru/catalog/0/search.aspx?search={q}",
    "алиэкспресс": "https://aliexpress.ru/wholesale?SearchText={q}",
    "авито": "https://www.avito.ru/rossiya?q={q}",
    "каспи": "https://kaspi.kz/shop/search/?text={q}",
    "олх": "https://www.olx.kz/list/q-{q}/",
    "яндекс маркет": "https://market.yandex.ru/search?text={q}",
    "амазон": "https://www.amazon.com/s?k={q}",
    "википеди": "https://ru.wikipedia.org/w/index.php?search={q}",
    "гитхаб": "https://github.com/search?q={q}",
    "хабр": "https://habr.com/ru/search/?q={q}",
    "кинопоиск": "https://www.kinopoisk.ru/index.php?kp_query={q}",
    "пинтерест": "https://www.pinterest.com/search/pins/?q={q}",
    "стим": "https://store.steampowered.com/search/?term={q}",
    "2гис": "https://2gis.kz/search/{q}",
    "картинк": "https://www.google.com/search?tbm=isch&q={q}",
    "ютуб музык": "https://music.youtube.com/search?q={q}",
    "яндекс музык": "https://music.yandex.ru/search?text={q}",
    "ютуб": "https://www.youtube.com/results?search_query={q}",
    "спотифай": "spotify",
    "гугл": "https://www.google.com/search?q={q}",
    "яндекс": "https://yandex.ru/search/?text={q}",
    "карт": "https://www.google.com/maps/search/{q}",
}


def _site_key(text):
    text = text.strip()
    for key in SEARCH_SITES:
        if text.startswith(key):
            return key
    return None


def _split_site(tokens):
    for n in (2, 1):
        if len(tokens) >= n:
            key = _site_key(" ".join(tokens[:n]))
            if key and (n == 1 or " " in key):
                return key, n
    return None, 0


def h_site_search(cmd):
    key = q = None
    m = re.match(r"^(?:найди|поищи|ищи)\s+(?:на|в)\s+(.+)$", cmd)
    if m:
        toks = m.group(1).split()
        key, used = _split_site(toks)
        if key:
            q = " ".join(toks[used:])
    if not key:
        m = re.match(r"^(?:найди|поищи|ищи|покажи|включи|запусти|поставь)\s+(.+)\s+(?:на|в)\s+(\S+(?:\s\S+)?)$", cmd)
        if m:
            tail = m.group(2).split()
            k, used = _split_site(tail)
            if k and used == len(tail):
                key, q = k, m.group(1)
    if not key or not q:
        return False
    url = SEARCH_SITES[key]
    if url == "spotify":
        try:
            os.startfile("spotify:search:" + urllib.parse.quote(q))
        except Exception:
            webbrowser.open("https://open.spotify.com/search/" + urllib.parse.quote(q))
    else:
        webbrowser.open(url.format(q=urllib.parse.quote_plus(q)))
    say(f"Ищу: {q}.")
    return True


# ----- нажатие клавиш и чтение выделенного -----
KEY_WORDS = {
    "энтер": "enter", "ентер": "enter", "enter": "enter", "ввод": "enter", "пробел": "space", "таб": "tab",
    "эскейп": "esc", "эск": "esc", "escape": "esc", "бэкспейс": "backspace", "бекспейс": "backspace",
    "делит": "delete", "удалить": "delete", "хоум": "home", "домой": "home", "энд": "end", "конец": "end",
    "вверх": "up", "стрелка вверх": "up", "вниз": "down", "стрелка вниз": "down", "влево": "left",
    "стрелка влево": "left", "вправо": "right", "стрелка вправо": "right", "пейдж ап": "pageup",
    "пейдж даун": "pagedown", "принтскрин": "printscreen", "капс": "capslock", "винда": "win", "виндовс": "win",
}


def h_press(cmd):
    if pyautogui is None:
        return False
    m = re.match(r"^(?:нажми|нажать|клавиша)\s+(.+)$", cmd)
    if not m:
        return False
    k = m.group(1).strip()
    mf = re.fullmatch(r"(?:эф|f)\s*(\d{1,2})", words_to_digits(k))
    key = f"f{int(mf.group(1))}" if mf else (KEY_WORDS.get(k) or next((v for kk, v in KEY_WORDS.items() if k.startswith(kk)), None))
    if not key:
        return False
    pyautogui.press(key)
    return True


def h_readsel(cmd):
    if not has(cmd, "прочитай выделенн", "озвучь выделенн", "прочти выделенн", "прочитай то что выделено"):
        return False
    if pyautogui is None or pyperclip is None:
        say("Для этого нужны pyautogui и pyperclip.")
        return True
    old = pyperclip.paste()
    pyperclip.copy("")
    pyautogui.hotkey("ctrl", "c")
    time.sleep(0.3)
    txt = pyperclip.paste().strip()
    pyperclip.copy(old)
    say(txt[:600] if txt else "Ничего не выделено.")
    return True


# ----- настройки системы: питание, тема, проводник -----
POWER_PLANS = {
    "high": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c",
    "balanced": "381b4222-f694-41f0-9685-ff5bb260df2e",
    "saver": "a1841308-3541-4fab-bc81-f71556f20b4a",
}


def set_theme(dark):
    import winreg
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                         r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", 0, winreg.KEY_SET_VALUE)
    for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
        winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 0 if dark else 1)
    winreg.CloseKey(key)
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, "ImmersiveColorSet", 2, 5000, None)


def h_system_tweaks(cmd):
    if has(cmd, "высокой производительности", "максимальной производительности", "режим производительности"):
        subprocess.run(f"powercfg /setactive {POWER_PLANS['high']}", shell=True, capture_output=True)
        say("Включён режим высокой производительности.")
    elif has(cmd, "экономии энергии", "режим экономии", "энергосбережени"):
        subprocess.run(f"powercfg /setactive {POWER_PLANS['saver']}", shell=True, capture_output=True)
        say("Включён режим экономии энергии.")
    elif has(cmd, "сбалансированн"):
        subprocess.run(f"powercfg /setactive {POWER_PLANS['balanced']}", shell=True, capture_output=True)
        say("Включён сбалансированный режим.")
    elif has(cmd, "темную тему", "темная тема", "темный режим", "тёмную тему"):
        set_theme(True)
        say("Тёмная тема включена.")
    elif has(cmd, "светлую тему", "светлая тема", "светлый режим"):
        set_theme(False)
        say("Светлая тема включена.")
    elif has(cmd, "перезапусти проводник", "перезагрузи проводник"):
        subprocess.run("taskkill /F /IM explorer.exe", shell=True, capture_output=True)
        subprocess.Popen("explorer.exe")
        say("Проводник перезапущен.")
    else:
        return False
    return True


# ----- пароль, дни до даты, время в других городах -----
def h_password(cmd):
    if not (has(cmd, "парол") and has(cmd, "придумай", "сгенерируй", "создай", "сделай", "новый")):
        return False
    n = max(8, min(64, parse_number(cmd) or 16))
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*-_=+"
    pwd = "".join(secrets.choice(alphabet) for _ in range(n))
    if pyperclip:
        pyperclip.copy(pwd)
        say(f"Пароль из {n} символов скопирован в буфер обмена. Вслух я его не произношу.")
    else:
        say("Для этого нужен пакет pyperclip.")
    return True


def h_days_until(cmd):
    if not has(cmd, "сколько дней до", "сколько осталось до", "сколько до", "через сколько дней",
                   "сколько дней осталось до"):
        return False
    today = datetime.date.today()
    if has(cmd, "нового года", "новый год", "новому году", "нового"):
        target, label = datetime.date(today.year + 1, 1, 1), "Нового года"
    else:
        m = re.search(r"до\s+(\d{1,2})\s+([а-я]+)", words_to_digits(cmd))
        month = next((i + 1 for i, mn in enumerate(MONTHS) if m and m.group(2).startswith(mn[:3])), None)
        if not (m and month):
            say("До какой даты считать? Например: сколько дней до двадцать пятого декабря.")
            return True
        try:
            target = datetime.date(today.year, month, int(m.group(1)))
            if target < today:
                target = datetime.date(today.year + 1, month, int(m.group(1)))
        except ValueError:
            say("Такой даты не существует.")
            return True
        label = f"{m.group(1)} {MONTHS[month - 1]}"
    days = (target - today).days
    say(f"До {label} осталось {days} {plural(days, ('день', 'дня', 'дней'))}.")
    return True


CITY_TZ = {
    "москв": "Europe/Moscow", "алматы": "Asia/Almaty", "астан": "Asia/Almaty", "шымкент": "Asia/Almaty",
    "лондон": "Europe/London", "париж": "Europe/Paris", "берлин": "Europe/Berlin", "рим": "Europe/Rome",
    "мадрид": "Europe/Madrid", "киев": "Europe/Kiev", "минск": "Europe/Minsk", "стамбул": "Europe/Istanbul",
    "дубай": "Asia/Dubai", "ташкент": "Asia/Tashkent", "бишкек": "Asia/Bishkek", "баку": "Asia/Baku",
    "тбилиси": "Asia/Tbilisi", "ереван": "Asia/Yerevan", "пекин": "Asia/Shanghai", "шанхай": "Asia/Shanghai",
    "токио": "Asia/Tokyo", "сеул": "Asia/Seoul", "сингапур": "Asia/Singapore", "дели": "Asia/Kolkata",
    "бангкок": "Asia/Bangkok", "сидней": "Australia/Sydney", "нью-йорк": "America/New_York",
    "вашингтон": "America/New_York", "чикаго": "America/Chicago", "денвер": "America/Denver",
    "лос-анджелес": "America/Los_Angeles", "сан-франциско": "America/Los_Angeles", "торонто": "America/Toronto",
    "мехико": "America/Mexico_City", "сан-паулу": "America/Sao_Paulo", "каир": "Africa/Cairo",
}


def h_timezone(cmd):
    m = re.search(r"(?:сколько времени|который час|время|сколько сейчас)\s+(?:сейчас\s+)?(?:в|во)\s+([а-я\- ]+)$", cmd)
    if not m:
        return False
    city = m.group(1).strip()
    norm = city.replace(" ", "-")
    zone = next((z for k, z in CITY_TZ.items() if norm.startswith(k)), None)
    if not zone:
        return False
    try:
        from zoneinfo import ZoneInfo
        now = datetime.datetime.now(ZoneInfo(zone))
        say(f"В {city} сейчас {now:%H:%M}.")
    except Exception:
        say("Не удалось определить время. Установите пакет tzdata: pip install tzdata.")
    return True


# ----- «запомни», списки дел и покупок -----
LIST_FILES = {"дел": "jarvis_todo.txt", "задач": "jarvis_todo.txt", "покупок": "jarvis_shopping.txt"}


def h_teach(cmd):
    """«Запомни, что телега значит телеграм» / «когда я говорю тачка, ты понимаешь хром» / «забудь слово телега»."""
    m = (re.match(r"^(?:запомни|научись|знай)(?:\s+что)?\s+(.+?)\s+(?:значит|означает)\s+(.+)$", cmd)
         or re.match(r"^когда я говорю\s+(.+?),?\s+(?:ты\s+)?(?:понимай|понимаешь|считай|делай)\s+(?:как\s+)?(.+)$", cmd))
    if m:
        src, dst = m.group(1).strip(" ,"), m.group(2).strip(" ,")
        if not src or not dst or src == dst:
            say("Не понял, что с чем сопоставить.")
        else:
            PH.add_user_synonym(SYNONYMS_FILE, src, dst)
            say(f"Запомнил: «{src}» значит «{dst}».")
        return True
    m = re.match(r"^забудь слово\s+(.+)$", cmd)
    if m:
        say("Забыл." if PH.remove_user_synonym(SYNONYMS_FILE, m.group(1)) else "Такого слова я не запоминал.")
        return True
    return False


def h_remember(cmd):
    m = re.match(r"^запомни(?:\s+что)?\s+(.+)$", cmd)
    if m:
        with open(NOTES_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.datetime.now():%d.%m %H:%M}] {m.group(1)}\n")
        say("Запомнил.")
        return True
    if has(cmd, "что я просил запомнить", "что ты помнишь", "что ты запомнил"):
        lines = NOTES_FILE.read_text(encoding="utf-8").strip().splitlines()[-5:] if NOTES_FILE.exists() else []
        say(". ".join(re.sub(r"^\[.*?\]\s*", "", l) for l in lines) if lines else "Пока ничего.")
        return True
    return False


def h_lists(cmd):
    m = re.search(r"список\w*\s+(дел|задач|покупок)", cmd)
    if not m:
        return False
    kind = m.group(1)
    path = Path.home() / LIST_FILES[kind]
    title = "Список покупок" if kind == "покупок" else "Список дел"
    if has(cmd, "очисти", "удали", "сотри"):
        path.write_text("", encoding="utf-8")
        say(f"{title} очищен.")
        return True
    if has(cmd, "прочитай", "покажи", "что в", "озвучь", "какой"):
        items = [l.strip() for l in path.read_text(encoding="utf-8").splitlines() if l.strip()] if path.exists() else []
        say("В списке: " + "; ".join(items) + "." if items else f"{title} пуст.")
        return True
    m1 = re.match(r"^(?:добавь|запиши|внеси|положи)\s+(.+?)\s+(?:в|на)\s+(?:мой\s+)?список\w*\s+(?:дел|задач|покупок)$", cmd)
    m2 = re.match(r"^(?:добавь|запиши|внеси)\s+(?:в\s+)?список\w*\s+(?:дел|задач|покупок)\s+(.+)$", cmd)
    item = (m1 or m2).group(1) if (m1 or m2) else None
    if not item:
        return False
    with open(path, "a", encoding="utf-8") as f:
        f.write(item + "\n")
    say(f"Добавил: {item}.")
    return True


# ----- настройка голоса и обращения голосом -----
def _num(text):
    return int(re.sub(r"[^\d\-+]", "", text) or 0)


def h_voice(cmd):
    global VOICE, VOICE_RATE, VOICE_PITCH
    if has(cmd, "говори быстрее", "говори побыстрее", "ускорь речь"):
        VOICE_RATE = f"{min(40, _num(VOICE_RATE) + 10):+d}%"
        msg = "Говорю быстрее."
    elif has(cmd, "говори медленнее", "говори помедленнее", "замедли речь"):
        VOICE_RATE = f"{max(-40, _num(VOICE_RATE) - 10):+d}%"
        msg = "Говорю медленнее."
    elif has(cmd, "говори ниже", "голос ниже", "понизь голос"):
        VOICE_PITCH = f"{max(-30, _num(VOICE_PITCH) - 4):+d}Hz"
        msg = "Голос стал ниже."
    elif has(cmd, "говори выше", "голос выше", "повысь голос"):
        VOICE_PITCH = f"{min(10, _num(VOICE_PITCH) + 4):+d}Hz"
        msg = "Голос стал выше."
    elif has(cmd, "женский голос", "говори женским", "голос женский"):
        VOICE = "ru-RU-SvetlanaNeural"
        msg = "Хорошо, говорю женским голосом."
    elif has(cmd, "мужской голос", "говори мужским", "голос мужской"):
        VOICE = "ru-RU-DmitryNeural"
        msg = "Хорошо, говорю мужским голосом."
    elif has(cmd, "сбрось голос", "голос по умолчанию", "стандартный голос"):
        VOICE, VOICE_RATE, VOICE_PITCH = _DEFAULT_VOICE
        msg = "Голос сброшен к стандартному."
    else:
        m = re.search(r"(?:называй меня|обращайся ко мне(?: как)?)\s+(.+)$", cmd)
        if not m:
            return False
        title = m.group(1).strip()
        if title not in ("сэр", "мэм", "босс", "шеф", "командир", "сеньор", "мистер"):
            title = title.title()
        _apply_title(title)
        msg = f"Хорошо, буду обращаться к вам: {title}."
    save_settings()
    say(msg)
    return True


# ============================== СВОИ КОМАНДЫ (jarvis_commands.json) ==============================
CUSTOM_FILE = Path(__file__).resolve().with_name("jarvis_commands.json")
CUSTOM = []          # [(фразы, шаги, имя)]


def _action_to_step(a):
    do = a.get("do")
    if do == "hotkey":
        return ("hotkey", list(a.get("keys", [])))
    if do == "type":
        return ("type", a.get("text", ""))
    if do == "run":
        return ("run", a.get("cmd", ""))
    if do == "open":
        return ("open", a.get("what", ""))
    if do == "url":
        return ("site", a.get("url", ""))
    if do == "file":
        return ("sys", a.get("path", ""))
    if do == "say":
        return ("say", a.get("text", ""))
    if do == "wait":
        return ("wait", float(a.get("sec", 1)))
    if do == "volume":
        return ("volume", int(a.get("level", 50)))
    if do == "scene":
        return ("scene", a.get("name", ""))
    if do == "media":
        return ("media", a.get("key", "play_pause"))
    return None


def load_custom_commands():
    """Читает jarvis_commands.json. Возвращает число команд (-1 — файл с ошибкой)."""
    CUSTOM.clear()
    if not CUSTOM_FILE.exists():
        return 0
    try:
        data = json.loads(CUSTOM_FILE.read_text(encoding="utf-8-sig"))
        for item in data.get("commands", []):
            if item.get("enabled", True) is False:
                continue
            phrases = [fuzzy_fix(PH.canonical(basic_norm(p), FREE_TEXT_START)) for p in item.get("phrases", []) if p.strip()]
            steps = [st for st in (_action_to_step(a) for a in item.get("actions", [])) if st]
            if phrases and steps:
                CUSTOM.append((phrases, steps, item.get("name", phrases[0])))
        return len(CUSTOM)
    except Exception as e:
        print("(jarvis_commands.json не прочитан:", e, ")")
        return -1


def h_custom(cmd):
    for phrases, steps, name in CUSTOM:
        for ph in phrases:
            if cmd == ph or re.search(r"\b" + re.escape(ph) + r"\b", cmd) or \
                    difflib.SequenceMatcher(None, cmd, ph).ratio() >= 0.9:
                run_steps(steps)
                return True
    return False


def h_reload(cmd):
    if has(cmd, "перезагрузи команды", "обнови команды", "перечитай команды"):
        n = load_custom_commands()
        PH.load_user_synonyms(SYNONYMS_FILE)
        say(f"Своих команд загружено: {n}." if n >= 0 else "В файле команд есть ошибка, проверьте jarvis_commands.json.")
        return True
    if has(cmd, "какие у меня команды", "мои команды", "список моих команд"):
        say("Ваши команды: " + ", ".join(c[2] for c in CUSTOM[:10]) + "." if CUSTOM else "Своих команд пока нет.")
        return True
    return False


# ============================== ИГРЫ ==============================
def h_games(cmd):
    if GAMES is None:
        return False
    if has(cmd, "какие у меня игры", "список игр", "мои игры", "сколько у меня игр", "какие игры установлены"):
        names = GAMES.names()
        if not names:
            say("Установленных игр Steam и Epic я не нашёл.")
        else:
            say(f"Нашёл {len(names)} {plural(len(names), ('игру', 'игры', 'игр'))}: " + ", ".join(names[:8])
                + (" и другие." if len(names) > 8 else "."))
    elif has(cmd, "во что поиграть", "во что мне поиграть", "выбери игру", "случайную игру", "что поиграть"):
        names = GAMES.names()
        say(f"Предлагаю: {random.choice(names)}." if names else "Игр в библиотеке не нашёл.")
    elif has(cmd, "обнови список игр", "найди новые игры"):
        say(f"Игр в библиотеке: {GAMES.scan()}.")
    else:
        return False
    return True


PING_HOSTS = {"гугл": "google.com", "яндекс": "ya.ru", "дискорд": "discord.com", "стим": "steampowered.com",
              "ютуб": "youtube.com", "твич": "twitch.tv", "эпик": "epicgames.com", "майкрософт": "microsoft.com"}


def parse_ping(output):
    """Среднее время из вывода ping (русская и английская Windows)."""
    nums = re.findall(r"=\s*(\d+)\s*(?:мс|ms)", output, re.I)
    return int(nums[-1]) if nums else None


def h_ping(cmd):
    if not has(cmd, "пинг", "задержк"):
        return False
    host = next((h for k, h in PING_HOSTS.items() if k in cmd), "8.8.8.8")
    try:
        out = subprocess.run(["ping", "-n", "4", host], capture_output=True, timeout=20,
                             creationflags=0x08000000).stdout
        text = out.decode("cp866", "ignore") + out.decode("utf-8", "ignore")
        ms = parse_ping(text)
        say(f"Пинг до {host}: {ms} {plural(ms, ('миллисекунда', 'миллисекунды', 'миллисекунд'))}." if ms is not None
            else f"До {host} достучаться не удалось.")
    except Exception:
        say("Не удалось измерить пинг.")
    return True


DICE_WORDS = {"четырехгранн": 4, "шестигранн": 6, "восьмигранн": 8, "десятигранн": 10, "двенадцатигранн": 12,
              "двадцатигранн": 20, "стогранн": 100}


def h_dice(cmd):
    if not has(cmd, "кубик", "кости", "дайс", "кость") and not re.search(r"\bd\s*\d+", cmd):
        return False
    t = words_to_digits(cmd)
    sides = 6
    m = re.search(r"\bd\s*(\d+)|(\d+)\s*[- ]?гранн", t)
    if m:
        sides = int(m.group(1) or m.group(2))
    else:
        for stem, n in DICE_WORDS.items():
            if stem in cmd:
                sides = n
    mc = re.search(r"(\d+)\s*(?:куб|кост|дайс)", t)
    count = max(1, min(10, int(mc.group(1)))) if mc else 1
    sides = max(2, min(1000, sides))
    rolls = [random.randint(1, sides) for _ in range(count)]
    say(f"Выпало {rolls[0]}." if count == 1 else f"Выпало {', '.join(map(str, rolls))}. Сумма {sum(rolls)}.")
    return True


def h_silence(cmd):
    if has(cmd, "замолчи", "помолчи", "хватит говорить", "не говори", "тишина"):
        stop_speaking()
        return True
    return False


# ============================== ЕЩЁ ВОЗМОЖНОСТИ ==============================
def get_selection():
    """Копирует выделенный в любом окне текст. None — если ничего не выделено."""
    if pyautogui is None or pyperclip is None:
        return None
    old = pyperclip.paste()
    pyperclip.copy("")
    pyautogui.hotkey("ctrl", "c")
    time.sleep(0.25)
    txt = pyperclip.paste()
    pyperclip.copy(old)
    return txt.strip() or None


TEXT_TOOLS = (
    (("заглавными", "большими буквами", "капсом", "верхний регистр"), "upper"),
    (("строчными", "маленькими буквами", "нижний регистр"), "lower"),
    (("каждое слово с заглавной", "с заглавной буквы", "с больших букв"), "title"),
    (("лишние пробелы",), "spaces"),
    (("отсортируй", "по алфавиту"), "sort"),
    (("дубликаты", "повторы", "одинаковые строки"), "dedupe"),
    (("пронумеруй", "нумерованным"), "number"),
    (("маркированным", "списком"), "bullets"),
    (("переверни", "задом наперед", "наоборот"), "reverse"),
)


def h_text_tools(cmd):
    """Правка выделенного текста без интернета: регистр, раскладка, сортировка, подсчёт слов..."""
    count = has(cmd, "сколько слов", "сколько символов", "сколько знаков", "сколько строк", "посчитай слова",
                "посчитай символы")
    ref = has(cmd, "выделенн", "этот текст", "в тексте", "этом тексте")
    kind = None
    if has(cmd, "раскладк") and (ref or has(cmd, "исправь", "поменяй", "смени", "поправь")):
        kind = "layout"
    elif ref:
        kind = next((k for triggers, k in TEXT_TOOLS if has(cmd, *triggers)), None)
    if kind is None and not count:
        return False
    text = get_selection()
    if not text:
        say("Ничего не выделено. Выделите текст и повторите.")
        return True
    if count:
        st = PH.text_stats(text)
        say(f"В тексте {st['words']} {plural(st['words'], ('слово', 'слова', 'слов'))}, "
            f"{st['chars']} {plural(st['chars'], ('символ', 'символа', 'символов'))}, "
            f"{st['lines']} {plural(st['lines'], ('строка', 'строки', 'строк'))}.")
        return True
    result = PH.fix_layout(text) if kind == "layout" else PH.transform_text(kind, text)
    if pyperclip:
        pyperclip.copy(result)
    if pyautogui:
        pyautogui.hotkey("ctrl", "v")                 # результат заменяет выделенное
    say_v("done")
    return True


BASES = {"двоичн": 2, "восьмеричн": 8, "десятичн": 10, "шестнадцатеричн": 16}


def _base_of(word):
    return next((b for k, b in BASES.items() if word.startswith(k)), None)


def _to_base(n, base):
    digits = "0123456789ABCDEF"
    if n == 0:
        return "0"
    out = ""
    while n:
        n, r = divmod(n, base)
        out = digits[r] + out
    return out


def h_numbers(cmd):
    t = words_to_digits(cmd)
    m = re.search(r"корень(?:\s+квадратный)?\s+из\s+(\d+(?:[.,]\d+)?)", t)
    if m:
        v = float(m.group(1).replace(",", "."))
        say(f"Корень из {fmt_num(v)} — это {fmt_num(math.sqrt(v))}.")
        return True
    m = re.search(r"факториал(?:\s+числа)?\s+(\d+)", t)
    if m:
        n = int(m.group(1))
        say(f"Факториал {n} — это {math.factorial(n)}." if n <= 20 else "Слишком большое число для голосового ответа.")
        return True
    m = re.search(r"(\d+)\s+из\s+(\w+)\s+в\s+(\w+)", t)
    if m and _base_of(m.group(2)) and _base_of(m.group(3)):
        b1, b2 = _base_of(m.group(2)), _base_of(m.group(3))
        try:
            n = int(m.group(1), b1)
        except ValueError:
            say("В этой системе счисления таких цифр нет.")
            return True
        say("Получается " + " ".join(_to_base(n, b2)) + ".")
        return True
    m = re.search(r"(?:переведи|сколько будет)\s+(\d+)\s+в\s+(\w+)", t)
    if m and _base_of(m.group(2)):
        say("Получается " + " ".join(_to_base(int(m.group(1)), _base_of(m.group(2)))) + ".")
        return True
    return False


def _parse_date(t):
    m = re.search(r"(\d{1,2})\s+([а-я]+)(?:\s+(\d{4}))?", t)
    if not m:
        return None
    month = next((i + 1 for i, mn in enumerate(MONTHS) if m.group(2).startswith(mn[:3])), None)
    return (int(m.group(1)), month, int(m.group(3)) if m.group(3) else None) if month else None


def h_dates(cmd):
    t = words_to_digits(cmd)
    if has(cmd, "какой день недели", "на какой день", "в какой день"):
        d = _parse_date(t)
        if not d:
            return False
        day, month, year = d
        today = datetime.date.today()
        try:
            date = datetime.date(year or today.year, month, day)
            if year is None and date < today and has(cmd, "будет", "выпадет", "выпадает", "придется"):
                date = datetime.date(today.year + 1, month, day)
        except ValueError:
            say("Такой даты не существует.")
            return True
        say(f"{date.day} {MONTHS[date.month - 1]} {date.year} года — {DAYS[date.weekday()]}.")
        return True
    m = re.search(r"сколько лет прошло с (\d{4})", t)
    if m:
        n = datetime.date.today().year - int(m.group(1))
        say(f"Прошло {n} {plural(n, ('год', 'года', 'лет'))}.")
        return True
    m = re.search(r"(?:родился|родилась) в (\d{4})", t)
    if m and has(cmd, "сколько мне лет", "сколько лет"):
        n = datetime.date.today().year - int(m.group(1))
        say(f"Вам примерно {n} {plural(n, ('год', 'года', 'лет'))}.")
        return True
    return False


def _ps(command, timeout=15):
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + command],
                         capture_output=True, timeout=timeout, creationflags=0x08000000).stdout
    return out.decode("utf-8", "ignore").strip()


def h_system_extra(cmd):
    if has(cmd, "выключи монитор", "выключи экран", "погаси экран", "отключи монитор", "погаси монитор"):
        ctypes.windll.user32.SendMessageW(0xFFFF, 0x0112, 0xF170, 2)      # монитор в спящий режим
        return True
    if has(cmd, "версия джарвиса", "какая у тебя версия"):
        say(f"Моя версия {__version__}.")
        return True
    want_cpu = has(cmd, "какой у меня процессор", "что за процессор", "сколько ядер")
    want_gpu = has(cmd, "какая у меня видеокарта", "что за видеокарта", "какая видеокарта")
    want_ram = has(cmd, "сколько у меня оперативк", "сколько у меня памяти", "сколько оперативки")
    want_os = has(cmd, "какая у меня винда", "какая версия windows", "версия виндовс", "какая у меня система")
    if has(cmd, "характеристики компьютера", "характеристики пк", "что у меня за компьютер"):
        want_cpu = want_gpu = want_ram = True
    if not (want_cpu or want_gpu or want_ram or want_os):
        return False
    parts = []
    try:
        if want_cpu:
            name = _ps("(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name)")
            cores = psutil.cpu_count(logical=False) if psutil else None
            parts.append(f"Процессор: {name}" + (f", ядер {cores}" if cores else ""))
        if want_gpu:
            parts.append("Видеокарта: " + _ps("(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name) -join ', '"))
        if want_ram and psutil:
            parts.append(f"Оперативной памяти {round(psutil.virtual_memory().total / 1024 ** 3)} гигабайт")
        if want_os:
            parts.append("Система: " + platform.platform())
    except Exception:
        say("Не удалось получить сведения о компьютере.")
        return True
    say((". ".join(parts) + ".") if parts else "Не удалось получить сведения о компьютере.")
    return True


def h_folders(cmd):
    m = re.match(r"^(?:создай|сделай|добавь)\s+(?:новую\s+)?папку\s+(.+?)(?:\s+(?:на|в)\s+(рабочем столе|документах|загрузках))?$", cmd)
    kind = "folder"
    if not m:
        m = re.match(r"^(?:создай|сделай)\s+(?:новый\s+)?(?:текстовый\s+)?файл\s+(.+?)(?:\s+(?:на|в)\s+(рабочем столе|документах|загрузках))?$", cmd)
        kind = "file"
    if not m:
        return False
    name = re.sub(r'[\\/:*?"<>|]', "", m.group(1)).strip()
    if not name:
        say("Как назвать?")
        return True
    base = {"документах": "Documents", "загрузках": "Downloads"}.get(m.group(2), "Desktop")
    try:
        if kind == "folder":
            path = Path.home() / base / name
            path.mkdir(parents=True, exist_ok=True)
            say(f"Создал папку {name}.")
        else:
            path = Path.home() / base / (name if "." in name else name + ".txt")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch(exist_ok=True)
            say(f"Создал файл {path.name}.")
        open_target(str(path))
    except Exception:
        say("Не удалось создать.")
    return True


# ============================== ГЛАВНЫЙ ОБРАБОТЧИК ==============================
HANDLERS = [
    h_repeat, h_custom, h_reload, h_dictation, h_scene, h_stopwatch, h_timer, h_teach, h_remember,
    h_lists, h_notes, h_voice, h_silence, h_numbers, h_currency, h_convert, h_translate, h_calc, h_dates,
    h_days_until, h_timezone, h_password, h_volume, h_brightness, h_media, h_mouse, h_windows, h_press,
    h_readsel, h_text_tools, h_system_tweaks, h_system_extra, h_power, h_close, h_files, h_folders, h_games,
    h_site_search, h_search, h_news, h_wiki, h_weather, h_ping, h_netinfo, h_clipboard, h_info, h_open,
    h_chat, h_dice, h_fun,
]


def suggest(cmd):
    m = difflib.get_close_matches(cmd, EXAMPLES, n=1, cutoff=0.5)
    return m[0] if m else None


try:
    load_custom_commands()
except Exception as _e:
    print("(свои команды не загружены:", _e, ")")


def handle(cmd):
    """False — если нужно выключить Джарвиса."""
    cmd = fuzzy_fix(PH.canonical(basic_norm(cmd), FREE_TEXT_START))
    if not cmd or wd(cmd, "отмена"):
        return True
    if wd(cmd, "пока", "выключись", "отключись", "свидания") or "завершить работу" in cmd:
        say(f"Отключаюсь, {T}. Хорошего дня.")
        return False
    for h in HANDLERS:
        try:
            if h(cmd):
                return True
        except Exception as e:
            print("Ошибка в команде:", e)
            say("Не получилось выполнить команду.")
            return True
    hint = suggest(cmd)
    say(f"Не понял, {T}." + (f" Возможно, вы имели в виду: {hint}?" if hint else ""))
    return True


# ============================== СЛУШАНИЕ ==============================
WAKE_BASE = PH.WAKE_BASE
find_wake = PH.find_wake


def _alternatives(res):
    """Варианты расшифровки от Google (главный — первый). Пустой список — речь не распознана."""
    if isinstance(res, str):
        return [res.lower()] if res else []
    items = res.get("alternative") if isinstance(res, dict) else (res if isinstance(res, list) else None)
    out = []
    for it in items or []:
        t = it.get("transcript") if isinstance(it, dict) else str(it)
        if t:
            out.append(t.lower())
    return out


def is_echo(text):
    """Отсекает фразы, которые микрофон поймал из собственной речи Джарвиса."""
    if time.time() - _last_speak_end[0] > 6 or not LAST_SAID or len(text) < 6:
        return False
    last = LAST_SAID.lower().replace("ё", "е")
    t = text.replace("ё", "е")
    return t in last or difflib.SequenceMatcher(None, t, last[:len(t) + 10]).ratio() > 0.75


def _drain(q):
    try:
        while True:
            q.get_nowait()
    except queue.Empty:
        pass


def listen(recognizer, mic, timeout=5, limit=8):
    """Одиночное прослушивание (оставлено для совместимости со старыми версиями интерфейса)."""
    with mic as source:
        try:
            audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=limit)
        except sr.WaitTimeoutError:
            return ""
    try:
        return recognizer.recognize_google(audio, language=LANG).lower()
    except sr.UnknownValueError:
        return ""
    except sr.RequestError:
        print("Нет интернета для распознавания речи")
        return ""


def run_voice_loop(is_enabled=lambda: True, stop_event=None, log=print, on_exit=None):
    """Непрерывное прослушивание. Запись идёт всегда, распознавание — отдельно, а команды выполняются
    в своём потоке, поэтому слово «Джарвис» не пропадает, пока обрабатывается предыдущая фраза."""
    stop_event = stop_event or threading.Event()
    rec = sr.Recognizer()
    rec.pause_threshold = END_SPEECH_PAUSE
    rec.non_speaking_duration = max(0.2, min(0.5, END_SPEECH_PAUSE))   # запас записи до начала фразы: начало слова не режется
    rec.dynamic_energy_threshold = True
    rec.dynamic_energy_adjustment_damping = 0.15
    rec.dynamic_energy_ratio = 1.4
    try:
        mic = sr.Microphone()
        with mic as source:
            rec.adjust_for_ambient_noise(source, duration=1)
        rec.energy_threshold = max(100, rec.energy_threshold * MIC_SENSITIVITY)
    except Exception as e:
        log(f"Микрофон недоступен: {e}")
        return

    q = queue.Queue()
    cmd_pool = concurrent.futures.ThreadPoolExecutor(max_workers=1, initializer=_com_init_local,
                                                     thread_name_prefix="cmd")

    def callback(_rec, audio):
        # пока Джарвис говорит (и мгновение после) — не записываем, чтобы он не слышал сам себя
        if not is_enabled() or SPEAKING.is_set() or time.time() - _last_speak_end[0] < 0.25:
            return
        q.put((time.time(), audio))

    def safe_handle(c):
        try:
            return handle(c)
        except Exception as e:
            print("(ошибка команды:", e, ")")
            return True

    def cmd_done(fut):
        try:
            keep = fut.result()
        except Exception:
            keep = True
        if keep is False:
            if on_exit:
                on_exit()
            else:
                stop_event.set()

    stop_bg = None
    awaiting_until = 0.0
    try:
        while not stop_event.is_set():
            enabled_now = is_enabled()
            if enabled_now and stop_bg is None:
                stop_bg = rec.listen_in_background(mic, callback, phrase_time_limit=10)
            elif not enabled_now and stop_bg is not None:
                stop_bg(wait_for_stop=False)
                stop_bg = None
                _drain(q)
            try:
                ts, audio = q.get(timeout=0.3)
            except queue.Empty:
                continue
            if not enabled_now or time.time() - ts > 20:
                continue
            try:
                alts = _alternatives(rec.recognize_google(audio, language=LANG, show_all=True))
            except sr.UnknownValueError:
                continue
            except sr.RequestError:
                log("Нет интернета для распознавания речи")
                continue
            except Exception as e:
                log(f"Ошибка распознавания: {e}")
                continue
            if not alts:
                continue
            text = alts[0]
            log("Услышал: " + text)
            if is_echo(text):
                continue
            # обращение ищем во ВСЕХ вариантах расшифровки: если в главном «Джарвис» не расслышали,
            # а в запасном есть — всё равно считаем, что обращались к нему
            cmd, alt = PH.find_wake_in(alts)
            if cmd is not None and alt != text:
                print("(обращение найдено в запасном варианте распознавания:", alt, ")")
            if cmd is None:
                if time.time() < awaiting_until:        # после одного «Джарвис» ждём команду следующей фразой
                    cmd = text
                else:
                    continue
            awaiting_until = 0.0
            if not cmd.strip():
                wake_reply()
                awaiting_until = time.time() + 10
                continue
            cmd_pool.submit(safe_handle, cmd).add_done_callback(cmd_done)
    finally:
        if stop_bg is not None:
            stop_bg(wait_for_stop=False)
        cmd_pool.shutdown(wait=False)


def main():
    index_in_background()
    try:
        restore_reminders()
    except Exception as e:
        print("(напоминания не восстановлены:", e, ")")
    prewarm()
    if GREET_ON_START:
        greet()
    print("Скажите «Джарвис» + команду. «Джарвис, что ты умеешь» — список команд. Ctrl+C — выход.\n")
    run_voice_loop(lambda: True, threading.Event(), print)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nДжарвис выключен")
        sys.exit(0)

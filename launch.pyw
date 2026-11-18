# -*- coding: utf-8 -*-
"""Запускает интерфейс Джарвиса. Порядок: HUD-окно -> (если не вышло) простое окно -> понятное сообщение.
Подробности любой ошибки пишутся в jarvis_error.log (без этого pythonw молча закрывается)."""
import os
import re
import sys
import runpy
import datetime
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)


def write_log(text):
    try:
        with open(os.path.join(HERE, "jarvis_error.log"), "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.datetime.now():%d.%m.%Y %H:%M:%S}]\n{text}\n")
    except Exception:
        pass


def message(text):
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, text, "Джарвис", 0x10)
    except Exception:
        pass


def missing_module(err):
    m = re.search(r"No module named '([^']+)'", err)
    return m.group(1) if m else None


try:
    runpy.run_path(os.path.join(HERE, "jarvis_gui.pyw"), run_name="__main__")
except SystemExit:
    raise
except BaseException:
    err = traceback.format_exc()
    write_log("HUD-интерфейс не запустился:\n" + err)
    mod = missing_module(err)
    if mod:
        message(f"Не хватает библиотеки: {mod}\n\nЗапустите INSTALL.bat — он установит всё необходимое.")
    else:
        try:   # запасной вариант: простое окно с теми же возможностями
            runpy.run_path(os.path.join(HERE, "jarvis_simple.pyw"), run_name="__main__")
        except SystemExit:
            raise
        except BaseException:
            err2 = traceback.format_exc()
            write_log("Простое окно тоже не запустилось:\n" + err2)
            message("Джарвис не смог запуститься.\n\nПодробности записаны в файл jarvis_error.log.\n"
                    "Попробуйте запустить CHECK.bat.")

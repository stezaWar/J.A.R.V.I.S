# -*- coding: utf-8 -*-
"""Библиотека игр Джарвиса: находит установленные игры Steam и Epic Games и запускает их по названию.
Только стандартная библиотека. Работает без запущенных лаунчеров (они стартуют сами)."""

import os
import re
import glob
import json
import difflib
from pathlib import Path

INDEX = {}          # название (нижний регистр) -> (магазин, ссылка запуска)

# Как игры называют вслух -> часть английского названия
GAME_ALIASES = {
    "кс два": "counter-strike 2", "кс го": "counter-strike", "контр страйк": "counter-strike", "кс": "counter-strike",
    "дота два": "dota 2", "дота": "dota 2", "майнкрафт": "minecraft", "гта пять": "grand theft auto v",
    "гта": "grand theft auto", "ведьмак три": "witcher 3", "ведьмак": "witcher", "скайрим": "skyrim",
    "сталкер": "stalker", "киберпанк": "cyberpunk", "фоллаут": "fallout", "рдр два": "red dead redemption 2",
    "ред дед": "red dead", "апекс": "apex legends", "валорант": "valorant", "фортнайт": "fortnite",
    "пабг": "pubg", "овервотч": "overwatch", "рокет лига": "rocket league", "террария": "terraria",
    "раст": "rust", "дейз": "dayz", "геншин": "genshin", "варфрейм": "warframe", "тарков": "tarkov",
    "батлфилд": "battlefield", "фифа": "ea sports fc", "ласт оф ас": "the last of us",
    "балдурс гейт": "baldur's gate 3", "хойка": "hearts of iron", "цивилизация": "civilization",
    "симс": "the sims", "доктор": "doom", "дум": "doom", "эльден ринг": "elden ring", "дарк соулс": "dark souls",
    "хогвартс": "hogwarts legacy", "ведьмак два": "witcher 2", "портал": "portal", "халф лайф": "half-life",
    "лефт фор дед": "left 4 dead", "тф два": "team fortress 2", "гарис мод": "garry's mod",
    "стардью": "stardew valley", "хадес": "hades", "сабнотика": "subnautica", "вальхейм": "valheim",
    "лига легенд": "league of legends", "хартстоун": "hearthstone", "дьябло": "diablo", "варкрафт": "warcraft",
}

_JUNK = ("redistributable", "steamworks", "proton", "steam linux runtime", "directx", "vcredist",
         "soundtrack", "dedicated server", "sdk", "benchmark", "steamvr")


def _steam_roots():
    roots = []
    candidates = [r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam"]
    try:
        import winreg
        for hive, sub in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                          (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")):
            try:
                with winreg.OpenKey(hive, sub) as k:
                    for name in ("SteamPath", "InstallPath"):
                        try:
                            candidates.append(str(winreg.QueryValueEx(k, name)[0]))
                        except OSError:
                            pass
            except OSError:
                pass
    except Exception:
        pass
    for c in candidates:
        c = os.path.normpath(c)
        if os.path.isdir(os.path.join(c, "steamapps")) and c not in roots:
            roots.append(c)
    # дополнительные библиотеки (другие диски)
    for root in list(roots):
        vdf = os.path.join(root, "steamapps", "libraryfolders.vdf")
        try:
            text = Path(vdf).read_text(encoding="utf-8", errors="ignore")
            for m in re.finditer(r'"path"\s+"([^"]+)"', text):
                lib = os.path.normpath(m.group(1).replace("\\\\", "\\"))
                if os.path.isdir(os.path.join(lib, "steamapps")) and lib not in roots:
                    roots.append(lib)
        except Exception:
            pass
    return roots


def _scan_steam(roots=None):
    n = 0
    for lib in (roots if roots is not None else _steam_roots()):
        for acf in glob.glob(os.path.join(lib, "steamapps", "appmanifest_*.acf")):
            try:
                text = Path(acf).read_text(encoding="utf-8", errors="ignore")
                appid = re.search(r'"appid"\s+"(\d+)"', text)
                name = re.search(r'"name"\s+"([^"]+)"', text)
                if not (appid and name):
                    continue
                title = name.group(1).strip()
                if any(j in title.lower() for j in _JUNK):
                    continue
                INDEX.setdefault(title.lower(), ("Steam", f"steam://rungameid/{appid.group(1)}"))
                n += 1
            except Exception:
                continue
    return n


def _scan_epic(manifest_dir=None):
    n = 0
    mdir = manifest_dir or os.path.expandvars(r"%ProgramData%\Epic\EpicGamesLauncher\Data\Manifests")
    for item in glob.glob(os.path.join(mdir, "*.item")):
        try:
            data = json.loads(Path(item).read_text(encoding="utf-8", errors="ignore"))
            title = (data.get("DisplayName") or "").strip()
            app = data.get("AppName") or ""
            if title and app and not any(j in title.lower() for j in _JUNK):
                INDEX.setdefault(title.lower(), ("Epic", f"com.epicgames.launcher://apps/{app}?action=launch&silent=true"))
                n += 1
        except Exception:
            continue
    return n


def scan(steam_roots=None, epic_dir=None):
    """Собирает список установленных игр. Возвращает их количество."""
    INDEX.clear()
    _scan_steam(steam_roots)
    _scan_epic(epic_dir)
    return len(INDEX)


def find(query, translit=lambda s: s):
    """Ищет игру по названию (русскому, английскому, по звучанию). Возвращает (название, магазин, ссылка) или None."""
    q = query.lower().strip()
    if not q or not INDEX:
        return None
    cands = [en for ru, en in GAME_ALIASES.items() if q == ru or q.startswith(ru + " ") or q.startswith(ru)]
    cands += [q, translit(q)]
    names = list(INDEX)
    for c in cands:
        if c in INDEX:
            return (c, *INDEX[c])
    for c in cands:
        if len(c) < 3:
            continue
        hits = [n for n in names if c in n]
        if hits:
            n = min(hits, key=len)
            return (n, *INDEX[n])
    best, best_name = 0.0, None
    for c in cands:
        if len(c) < 4:
            continue
        for n in names:
            r = difflib.SequenceMatcher(None, c, n).ratio()
            for w in n.split():
                if len(w) >= 4:
                    r = max(r, difflib.SequenceMatcher(None, c, w).ratio())
            if r > best:
                best, best_name = r, n
    if best_name and best >= 0.74:
        return (best_name, *INDEX[best_name])
    return None


def launch(url):
    os.startfile(url)


def names():
    return sorted(INDEX)

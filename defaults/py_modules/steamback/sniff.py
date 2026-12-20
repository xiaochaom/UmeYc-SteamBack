"""用户主动开启的文件变更对比；只返回候选，不自动采用或上传。"""
import os
from pathlib import Path
import threading
import time
from .manual import catalog, matched_roots
from .shortcuts import shortcuts, shortcut_roots


class SaveSniffer:
    MAX_FILES = 100000
    MAX_SECONDS = 20
    SKIP = {"cache", "caches", "logs", "log", "shadercache", "gpucache", "webcache", "temp", "tmp",
            "node_modules", ".git", "browsercache", "crashdumps", "crashreportclient", "redist", "__pycache__"}
    IGNORE_EXT = {".log", ".tmp", ".exe", ".dll", ".so", ".pak", ".pdb", ".vpk", ".mp4", ".webm"}

    def __init__(self, engine, home=None):
        self.engine = engine
        self.home = Path(home) if home is not None else Path.home()
        self.sessions = {}
        self.lock = threading.RLock()

    def roots(self, game, account, focused=False):
        steam = Path(self.engine.get_steam_root())
        install = Path(game["install_root"])
        roots = [steam / "userdata" / str(account) / str(game["game_id"])]
        try:
            libraries = [Path(p) for p in self.engine._get_all_library() if Path(p).is_absolute()]
        except (OSError, UnicodeError):
            libraries = []
        for library in dict.fromkeys([steam, install, *libraries]):
            drive = library / "steamapps/compatdata" / str(int(game["game_id"])) / "pfx/drive_c"
            roots.extend([drive / "users/steamuser", drive / "users/Public", drive / "ProgramData"])
        entry = shortcuts(self.engine, account).get(int(game["game_id"]))
        if entry:
            roots.extend(shortcut_roots(entry, self.home))
        _, records = catalog(self.engine, account)
        manual = records.get(str(game['game_id']))
        if manual:
            roots.extend(matched_roots(manual, self.home, dict.fromkeys([steam, install, *libraries])))
        directory = self.engine._parse_installdir(game)
        if directory:
            roots.append(install / "steamapps/common" / directory)
        if focused:
            return list(dict.fromkeys(p.resolve() for p in roots))
        roots += [self.home / name for name in (".local/share", ".config", "Documents", "Saved Games")]
        return list(dict.fromkeys(p.resolve() for p in roots))

    def scan(self, roots):
        result, truncated = {}, False
        deadline = time.monotonic() + self.MAX_SECONDS
        data = Path(self.engine.config.app_data_dir).resolve()
        steam = Path(self.engine.get_steam_root()).resolve()
        # Scan Steam only through explicit game-specific roots, never via home.
        excluded = [data, steam, (self.home / "homebrew").resolve()]
        for root in roots:
            if root.is_symlink() or not root.is_dir():
                continue
            for directory, dirs, files in os.walk(root, followlinks=False):
                if time.monotonic() >= deadline:
                    return result, True
                parent = Path(directory)
                dirs[:] = sorted(d for d in dirs if d.lower() not in self.SKIP and not (parent / d).is_symlink()
                                 and not any((parent / d).resolve() == x for x in excluded))
                for name in sorted(files):
                    path = parent / name
                    if path.suffix.lower() in self.IGNORE_EXT or name == "steam_autocloud.vdf":
                        continue
                    if path.is_symlink() or not path.is_file():
                        continue
                    try:
                        s = path.stat()
                    except OSError:
                        continue
                    result[str(path)] = (s.st_mtime_ns, s.st_size)
                    if len(result) >= self.MAX_FILES or time.monotonic() >= deadline:
                        truncated = True
                        return result, truncated
        return result, truncated

    def existing(self, game, account):
        files, truncated = self.scan(self.roots(game, account, focused=True))
        candidates = []
        for name, (modified, size) in files.items():
            p = Path(name)
            strong = p.suffix.lower() in {".sav", ".save", ".sl2", ".ess", ".rpgsave", ".srm", ".savegame", ".rmmzsave", ".fos"}
            folder = any(part.lower() in {"save", "saves", "savedata", "savegame", "savegames",
                                          "saved games", "save data", "存档"} for part in p.parent.parts)
            if size and (strong or folder or (p.stem.lower().startswith(("save", "slot", "progress"))
                                             and p.suffix.lower() in {".dat", ".bin", ".json", ".xml"})):
                candidates.append(dict(path=name, modified=modified // 1000000, size=size,
                                       score=5 * int(strong) + 3 * int(folder)))
        candidates.sort(key=lambda c: (-c["score"], -c["modified"], c["path"]))
        return dict(state="existing", candidates=candidates[:200], truncated=truncated or len(candidates)>200,
                    message="仅列出疑似存档，请核对路径和时间。确认后将替换该游戏的自选路径。")

    def begin(self, game, account):
        with self.lock:
            key = (account, int(game["game_id"]))
            if len(self.sessions) >= 5 and key not in self.sessions:
                raise ValueError("同时查找的游戏过多，请先结束其他查找")
            roots = self.roots(game, account)
            before, truncated = self.scan(roots)
            self.sessions[key] = {"game": dict(game), "roots": roots, "before": before,
                                  "truncated": truncated, "started": time.monotonic(), "state": "watching"}
            return {"state": "watching", "truncated": truncated,
                    "message": "请启动游戏并保存一次进度，退出游戏后点击完成查找"}

    def finish(self, game, account):
        with self.lock:
            session = self.sessions.get((account, int(game["game_id"])))
            if not session:
                raise ValueError("请先开始查找，再进入游戏保存进度")
            if time.monotonic() - session["started"] > 24 * 3600:
                raise ValueError("查找已超过一天，请重新开始")
            after, truncated = self.scan(session["roots"])
            candidates = []
            for name, (modified, size) in after.items():
                if session["before"].get(name) == (modified, size) or not size:
                    continue
                p = Path(name)
                lower = name.lower()
                score = 0
                if p.suffix.lower() in {".sav", ".save", ".dat", ".sl2", ".ess", ".rpgsave", ".srm"}:
                    score += 5
                if any(s in lower for s in ("saved", "savegame", "saves", "savedata", "profile")):
                    score += 3
                if "compatdata/" + str(game["game_id"]) + "/" in name:
                    score += 2
                candidates.append({"path": name, "modified": modified // 1000000, "size": size, "score": score})
            candidates.sort(key=lambda x: (-x["score"], -x["modified"], x["path"]))
            session.update(state="ready", candidates=candidates[:200])
            return {"state": "ready", "candidates": candidates[:200],
                    "truncated": truncated or session["truncated"] or len(candidates) > 200,
                    "message": "这些是变更文件，可能包含配置或缓存。请选择实际存档；不会自动采用。"}

    def status(self, game, account):
        with self.lock:
            s = self.sessions.get((account, int(game["game_id"])))
            return {"state": s["state"], "candidates": s.get("candidates", []), "truncated": s["truncated"]} if s else {"state": "idle"}

    def cancel(self, game, account):
        with self.lock:
            self.sessions.pop((account, int(game["game_id"])), None)
            return {"state": "idle"}

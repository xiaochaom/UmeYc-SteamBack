"""Read current user's binary Steam shortcuts without running launch commands."""
import re
from pathlib import Path


def parse(data):
    pos = 0

    def take(n):
        nonlocal pos
        if pos + n > len(data):
            raise ValueError("short VDF")
        pos += n
        return data[pos-n:pos]

    def string():
        raw = take(data.index(b'\0', pos) - pos + 1)
        return raw[:-1].decode("utf-8", "replace")

    def obj(depth):
        if depth > 8:
            raise ValueError("deep VDF")
        fields = {}
        while True:
            kind = take(1)[0]
            if kind == 8:
                return fields
            key = string().lower()
            if kind == 0:
                fields[key] = obj(depth + 1)
            elif kind == 1:
                fields[key] = string()
            elif kind in (2, 3, 4, 6, 7, 10):
                fields[key] = int.from_bytes(take(8 if kind in (7, 10) else 4), "little")
            else:
                raise ValueError("unknown VDF field")

    return obj(0).get("shortcuts", {})


def shortcuts(engine, account):
    path = Path(engine.get_steam_root()) / "userdata" / str(int(account)) / "config/shortcuts.vdf"
    try:
        with path.open("rb") as stream:
            entries = parse(stream.read(16 * 1024 * 1024))
    except (ValueError, OSError):
        return {}
    if not isinstance(entries, dict):
        return {}
    return {v["appid"]: v for v in entries.values() if isinstance(v, dict)
            and isinstance(v.get("appid"), int) and 0 < v["appid"] <= 0xffffffff
            and isinstance(v.get("appname"), str) and v["appname"].strip()}


def shortcut_roots(entry, home):
    # Only specific game directories under the user home or mounted media.
    def allowed(path):
        if not path.is_absolute():
            return False
        try:
            p = path.resolve()
        except (OSError, RuntimeError):
            return False
        return any(p.is_relative_to(base) and len(p.relative_to(base).parts) >= depth
                   for base, depth in [(home.resolve(), 2), (Path('/run/media'), 3),
                                       (Path('/mnt'), 2), (Path('/media'), 2)])

    options = str(entry.get('launchoptions', ''))
    for match in re.finditer(r"""(?:^|\s)(WINEPREFIX|STEAM_COMPAT_DATA_PATH)=(?:"([^"]+)"|'([^']+)'|(\S+))""", options):
        prefix = Path(next(x for x in match.groups()[1:] if x))
        if match[1] == 'STEAM_COMPAT_DATA_PATH':
            prefix /= 'pfx'
        if allowed(prefix):
            yield prefix / "drive_c/users"
            yield prefix / "drive_c/ProgramData"
    for field in ("exe", "startdir"):
        path = Path(str(entry.get(field, '')).strip().strip('"'))
        if field == "exe":
            path = path.parent
        if allowed(path) and path.name.lower() not in {"games", "steam", "common", "downloads", "bin", "applications", "compatdata"}:
            yield path

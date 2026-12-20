"""Manual game registrations, independent of the selected backup paths."""
import hashlib
import json
from pathlib import Path
import time
from .custom import write_json
from .shortcuts import shortcuts


def key(s):
    return ''.join(c for c in s.casefold() if c.isalnum())


def catalog(engine, account):
    path = Path(engine.config.app_data_dir) / f'manual-{int(account)}.json'
    return path, json.loads(path.read_text(encoding='utf8')) if path.exists() else {}


def register(engine, account, name, location, appid):
    name = name.strip()
    target = None
    if location.strip():
        target = Path(location.strip().strip('"')).expanduser()
        if not target.is_absolute() or not (target.is_dir() or target.is_file()):
            raise ValueError('请选择已挂载的游戏文件夹或启动文件')
        target = target.resolve()
        name = name or (target.stem if target.is_file() else target.name)
        folder = target if target.is_dir() else target.parent
        data = Path(engine.config.app_data_dir).resolve()
        if (len(folder.parts) < 4 or folder in (Path.home(), Path(engine.get_steam_root()).resolve())
                or folder in data.parents or data == folder or data in folder.parents):
            raise ValueError('请选择该游戏专用的文件夹')
    if not key(name) or len(name) > 160:
        raise ValueError('请填写游戏名称或选择启动文件')
    path, records = catalog(engine, account)
    entries = shortcuts(engine, account)
    matches = [i for i, v in entries.items() if key(v['appname']) == key(name)]
    if target:
        same = [i for i,v in entries.items() if str(v.get('exe','')).strip('"') == str(target)]
        matches = same or matches
    if appid.strip():
        if not appid.strip().isascii() or not appid.strip().isdigit() or not 0 < int(appid) <= 0xffffffff:
            raise ValueError('请填写有效的数字 AppID，或留空')
        gid = int(appid)
    elif len(matches) > 1:
        raise ValueError('有多个同名快捷方式，请填写对应的 AppID')
    elif matches:
        gid = matches[0]
    else:
        # Separate from 32-bit Steam IDs, exact in JS. Keep the same ID on rescan.
        identity = str(account) + ':' + name.casefold()
        gid = 2**32 + int(hashlib.sha256(identity.encode()).hexdigest()[:12],16)
    info = dict(game_name=name, game_id=gid, install_root=engine.get_steam_root(), manual=True)
    info['location'] = str(target) if target else records.get(str(gid),{}).get('location','')
    records[str(gid)] = info
    write_json(path, records)
    return info


def matched_roots(info, home, libraries):
    names = {key(info['game_name'])}
    location = info.get('location')
    if location:
        target = Path(location)
        if target.exists():
            folder = target if target.is_dir() else target.parent
            names.update((key(folder.name), key(target.stem)))
            for prefix in (folder, *folder.parents):
                if prefix.name == 'drive_c':
                    yield prefix/'users'
                    yield prefix/'ProgramData'
                    break
            for drive in (folder/'drive_c',folder/'pfx/drive_c'):
                if drive.is_dir():
                    yield drive/'users'
                    yield drive/'ProgramData'
            yield folder
    names -= {'', 'game', 'games', 'bin', 'win64', 'launcher', 'steam', 'common', 'setup', 'start', 'users', 'config', 'windows', 'data', 'public', 'homebrew'}
    if not names:
        return
    deadline = time.monotonic() + 4
    def children(root):
        try:
            for sub in root.iterdir():
                if time.monotonic() > deadline:
                    break
                if not sub.is_symlink() and sub.is_dir():
                    yield sub
        except OSError:
            return
    def bases():
        for sub in ('Games','.config','.local/share','.local/share/unity3d','Documents','Documents/My Games','Saved Games'):
            yield home/sub
        for lib in libraries:
            yield lib/'steamapps/common'
            for prefix in children(lib/'steamapps/compatdata'):
                if not prefix.name.isdigit():
                    continue
                user = prefix/'pfx/drive_c/users/steamuser'
                for sub in ('AppData/Local','AppData/LocalLow','AppData/Roaming','Saved Games','Documents','Documents/My Games'):
                    yield user/sub
    for base in bases():
        if time.monotonic() > deadline:
            break
        for item in children(base):
            if key(item.name) in names:
                yield item
            elif base.name in ('LocalLow','unity3d','My Games'):
                for sub in children(item):
                    if key(sub.name) in names:
                        yield sub

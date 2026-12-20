import logging
import tempfile
import unittest
from pathlib import Path
from steamback import Engine, Config
from steamback.sniff import SaveSniffer
from steamback.shortcuts import shortcuts
from steamback.cloud import CloudService
from test_cloud import MemoryQuark


class ThirdParty(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.steam = self.home/'Steam'
        self.engine = Engine(Config(logging.getLogger('test'), str(self.home/'data'), str(self.steam)))
        self.engine.account_ids = {123}
        self.scan = SaveSniffer(self.engine, self.home)
        self.game = dict(game_id=4000000001, game_name="第三方", install_root=str(self.steam))
        self.vdf = self.steam/'userdata/123/config/shortcuts.vdf'
        self.vdf.parent.mkdir(parents=True)
        self.install = self.home/'Games/My Game'
        self.install.mkdir(parents=True)
        self.vdf.write_bytes(b'\0shortcuts\0\x000\0\x02appid\0'+(4000000001).to_bytes(4,'little')+
            f'\x01AppName\0第三方\0\x01Exe\0"{self.install}/play.exe"\0\x01LaunchOptions\0WINEPREFIX="{self.home}/prefixes/My Game" %command%\0'.encode()+
            b'\x00tags\0\x08\x08\x08\x08')

    async def test_sd_to_backup_and_cloud(self):
        sd = self.home/'SD Card'
        (self.steam/'steamapps').mkdir()
        (self.steam/'steamapps/libraryfolders.vdf').write_text(f'"path" "{sd}"\n')
        slot = sd/'steamapps/compatdata/4000000001/pfx/drive_c/users/steamuser/AppData/Local/Test/Saved/SaveGames/slot.sav'
        slot.parent.mkdir(parents=True)
        slot.write_bytes(b'first')
        paths = [c['path'] for c in self.scan.existing(self.game,123)['candidates']]
        self.assertEqual(paths,[str(slot)])
        self.engine.set_custom_game(self.game, paths)
        self.assertTrue(await self.engine.find_supported([self.game]))
        self.assertTrue(await self.engine.do_backup(self.game))
        cloud = CloudService(self.engine,MemoryQuark())
        cloud.upload(123,self.game)
        slot.write_bytes(b'changed')
        await cloud.download(123,self.game,cloud.latest(123,self.game)['revision'])
        self.assertEqual(slot.read_bytes(),b'first')

    def test_shortcut_and_custom_wine(self):
        self.assertEqual(shortcuts(self.engine,123)[4000000001]['appname'],'第三方')
        self.assertFalse(shortcuts(self.engine,124))
        self.scan.begin(self.game,123)
        a = self.install/'game.sav'
        b = self.home/'prefixes/My Game/drive_c/users/deck/Saves/1.dat'
        b.parent.mkdir(parents=True)
        for p in (a,b): p.write_bytes(b'progress')
        for result in (self.scan.existing(self.game,123),self.scan.finish(self.game,123)):
            self.assertEqual({x['path'] for x in result['candidates']},{str(a),str(b)})
        self.assertFalse(self.engine.get_custom_games())
        self.vdf.write_bytes(b'\0bad')
        self.assertFalse(shortcuts(self.engine,123))

    async def test_manual_by_name_and_backup(self):
        from steamback.manual import register, catalog
        game=register(self.engine,123,'Test Game','','')
        self.assertEqual(game,register(self.engine,123,'Test Game','',''))
        self.assertFalse(catalog(self.engine,124)[1])
        slot=self.steam/'steamapps/compatdata/3888888888/pfx/drive_c/users/steamuser/AppData/Local/TestGame/Saved/SaveGames/main.sav'
        slot.parent.mkdir(parents=True)
        slot.write_bytes(b'chapter')
        self.assertEqual([str(slot)],[c['path'] for c in self.scan.existing(game,123)['candidates']])
        self.engine.set_custom_game(game,[str(slot)])
        self.assertTrue(await self.engine.do_backup(game))
        cloud=CloudService(self.engine,MemoryQuark())
        cloud.upload(123,game)
        slot.write_bytes(b'changed')
        await cloud.download(123,game,cloud.latest(123,game)['revision'])
        self.assertEqual(slot.read_bytes(),b'chapter')

    def test_manual_exe_folder_match(self):
        from steamback.manual import register
        exe=self.install/'play.exe'
        exe.touch()
        slot=self.install/'slot.sav'
        slot.write_bytes(b'chapter')
        game=register(self.engine,123,'',str(exe),'')
        self.assertEqual(game['game_id'],4000000001)
        self.assertEqual(self.scan.existing(game,123)['candidates'][0]['path'],str(slot))
        self.assertEqual(register(self.engine,123,'Other','','333')['game_id'],333)
        with self.assertRaises(ValueError):
            register(self.engine,123,'Other','/','')

import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "installer"))
import setup_clicker as sc

LUA = os.path.join(ROOT, "src", "obs-scene-cycle.lua")


def make_collection(path, name="Test", modules=None):
    data = {"name": name, "sources": [
        {"id": "scene", "name": "Scene"},
        {"id": "scene", "name": "Scene 2"},
    ]}
    if modules is not None:
        data["modules"] = modules
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=4)


def make_config(base, name="obs-studio"):
    config_dir = os.path.join(base, name)
    scenes = os.path.join(config_dir, "basic", "scenes")
    os.makedirs(scenes)
    with open(os.path.join(config_dir, "user.ini"), "w",
              encoding="utf-8", newline="\n") as fh:
        fh.write("[Basic]\nSceneCollectionFile=1.json\n")
    make_collection(os.path.join(scenes, "1.json"))
    return config_dir, scenes


def log(_message=""):
    pass


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="obs-clicker-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def config(self, name="obs-studio"):
        return make_config(self.tmp, name)

    def test_install_and_uninstall(self):
        config_dir, scenes = self.config()
        collection = os.path.join(scenes, "1.json")

        changed, dest, failures = sc.install(config_dir, [collection], LUA, log)
        self.assertEqual(1, changed)
        self.assertEqual([], failures)
        self.assertTrue(os.path.isfile(dest))
        self.assertTrue(os.path.isfile(os.path.join(config_dir, "scripts",
                                                    sc.SCRIPT_FILENAME)))
        data = sc.load_json(collection)
        self.assertTrue(sc.collection_has_script(data))
        entry = [e for e in data["modules"]["scripts-tool"] if sc.entry_is_ours(e)][0]
        self.assertEqual([{"key": "OBS_KEY_PAGEDOWN"}],
                         entry["settings"][sc.HOTKEY_NEXT])
        self.assertEqual([{"key": "OBS_KEY_PAGEUP"}],
                         entry["settings"][sc.HOTKEY_PREV])

        changed, _dest, failures = sc.install(config_dir, [collection], LUA, log)
        self.assertEqual(0, changed)
        self.assertEqual([], failures)

        changed, failures = sc.uninstall(config_dir, scenes, [collection], True, log)
        self.assertEqual(1, changed)
        self.assertEqual([], failures)
        self.assertFalse(sc.collection_has_script(sc.load_json(collection)))
        self.assertFalse(os.path.isfile(dest))

    def test_custom_bindings_are_preserved(self):
        config_dir, scenes = self.config()
        collection = os.path.join(scenes, "1.json")
        sc.install(config_dir, [collection], LUA, log)

        data = sc.load_json(collection)
        entry = [e for e in data["modules"]["scripts-tool"] if sc.entry_is_ours(e)][0]
        entry["settings"][sc.HOTKEY_NEXT] = [{"key": "OBS_KEY_F9"}]
        with open(collection, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=4)

        sc.install(config_dir, [collection], LUA, log)
        data = sc.load_json(collection)
        entry = [e for e in data["modules"]["scripts-tool"] if sc.entry_is_ours(e)][0]
        self.assertEqual([{"key": "OBS_KEY_F9"}], entry["settings"][sc.HOTKEY_NEXT])
        self.assertEqual([{"key": "OBS_KEY_PAGEUP"}], entry["settings"][sc.HOTKEY_PREV])

    def test_duplicate_entries_are_removed(self):
        config_dir, scenes = self.config()
        collection = os.path.join(scenes, "1.json")
        data = {
            "name": "Test",
            "modules": {"scripts-tool": [
                {"path": "D:/old/obs-scene-cycle.lua", "settings": {}},
                {"path": "E:/old/obs-scene-cycle.lua", "settings": {}},
                {"path": "D:/keep/other.lua", "settings": {}},
            ]},
        }
        with open(collection, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=4)

        sc.install(config_dir, [collection], LUA, log)
        entries = sc.load_json(collection)["modules"]["scripts-tool"]
        ours = [e for e in entries if sc.entry_is_ours(e)]
        self.assertEqual(1, len(ours))
        self.assertTrue(any(e["path"] == "D:/keep/other.lua" for e in entries))

    def test_uninstall_keeps_script_for_other_collections(self):
        config_dir, scenes = self.config()
        collection_b = os.path.join(scenes, "b.json")
        make_collection(collection_b, "B")
        collection_a = os.path.join(scenes, "1.json")

        sc.install(config_dir, [collection_a, collection_b], LUA, log)
        script_path = os.path.join(config_dir, "scripts", sc.SCRIPT_FILENAME)
        self.assertTrue(os.path.isfile(script_path))

        _, failures = sc.uninstall(config_dir, scenes, [collection_a], True, log)
        self.assertEqual([], failures)
        self.assertTrue(os.path.isfile(script_path))
        self.assertTrue(sc.collection_has_script(sc.load_json(collection_b)))

        _, failures = sc.uninstall(config_dir, scenes, [collection_b], True, log)
        self.assertEqual([], failures)
        self.assertFalse(os.path.isfile(script_path))

    def test_custom_locations(self):
        fake_appdata = os.path.join(self.tmp, "appdata")
        std = os.path.join(fake_appdata, "obs-studio")
        os.makedirs(std)
        roaming = os.path.join(self.tmp, "roaming")
        scenes_parent = os.path.join(self.tmp, "scenes-location")
        config_dir = os.path.join(roaming, "obs-studio")
        scenes = os.path.join(scenes_parent, "obs-studio", "basic", "scenes")
        os.makedirs(config_dir)
        os.makedirs(scenes)
        # global.ini остаётся в %APPDATA%\obs-studio, а пути [Locations]
        # указывают на другие папки.
        with open(os.path.join(std, "global.ini"), "w",
                  encoding="utf-8", newline="\n") as fh:
            fh.write("[Locations]\n")
            fh.write("Configuration={}\n".format(roaming))
            fh.write("SceneCollections={}\n".format(scenes_parent))
            fh.write("Profiles={}\n".format(roaming))
        with open(os.path.join(config_dir, "user.ini"), "w",
                  encoding="utf-8", newline="\n") as fh:
            fh.write("[Basic]\nSceneCollectionFile=one.json\n")
        make_collection(os.path.join(scenes, "one.json"))

        with mock.patch.dict(os.environ, {"APPDATA": fake_appdata}):
            paths = sc.paths_from_config_dir(config_dir)
            self.assertEqual(os.path.normcase(config_dir),
                             os.path.normcase(paths["config_dir"]))
            self.assertEqual(os.path.normcase(scenes),
                             os.path.normcase(paths["scenes_dir"]))
            # global.ini в стандартном месте указывает на custom-конфиг.
            std_paths = sc.paths_from_config_dir(std)
            self.assertEqual(os.path.normcase(config_dir),
                             os.path.normcase(std_paths["config_dir"]))
            self.assertEqual(os.path.normcase(config_dir),
                             os.path.normcase(sc.config_dir_from_selection(scenes)))
            discovered = sc.discover_installations()
            self.assertTrue(any(os.path.normcase(item["config_dir"]) ==
                                os.path.normcase(config_dir) for item in discovered))

    def test_portable_mode(self):
        root = os.path.join(self.tmp, "OBS")
        os.makedirs(root)
        open(os.path.join(root, "portable_mode.txt"), "w").close()
        config_dir = os.path.join(root, "config", "obs-studio")
        scenes = os.path.join(config_dir, "basic", "scenes")
        os.makedirs(scenes)
        with open(os.path.join(config_dir, "user.ini"), "w",
                  encoding="utf-8", newline="\n") as fh:
            fh.write("[Basic]\nSceneCollectionFile=p.json\n")
        make_collection(os.path.join(scenes, "p.json"))

        self.assertTrue(sc.is_portable_root(root))
        self.assertEqual(os.path.normcase(config_dir),
                         os.path.normcase(sc.config_dir_from_selection(root)))
        paths = sc.paths_from_config_dir(config_dir)
        self.assertEqual(os.path.normcase(scenes),
                         os.path.normcase(paths["scenes_dir"]))

    def test_scenes_json_is_skipped(self):
        _config_dir, scenes = self.config()
        make_collection(os.path.join(scenes, "scenes.json"), "legacy")
        collections = sc.list_collections(scenes, "1.json")
        self.assertFalse(any(item["file"] == "scenes.json" for item in collections))

    def test_bom_and_crlf(self):
        config_dir, scenes = self.config()
        collection = os.path.join(scenes, "1.json")
        data = {"name": "Юникод", "sources": [{"id": "scene", "name": "Сцена"}],
                "custom": {"value": 1.25}}
        text = json.dumps(data, ensure_ascii=False, indent=4).replace("\n", "\r\n")
        with open(collection, "w", encoding="utf-8-sig", newline="") as fh:
            fh.write(text)

        sc.install(config_dir, [collection], LUA, log)
        stored = sc.load_json(collection)
        self.assertEqual("Юникод", stored["name"])
        self.assertEqual({"value": 1.25}, stored["custom"])
        self.assertTrue(sc.collection_has_script(stored))

    def test_missing_modules(self):
        config_dir, scenes = self.config()
        collection = os.path.join(scenes, "1.json")
        with open(collection, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"name": "x", "sources": []}, fh)
        sc.install(config_dir, [collection], LUA, log)
        self.assertTrue(sc.collection_has_script(sc.load_json(collection)))

    def test_corrupt_json_is_reported(self):
        config_dir, scenes = self.config()
        collection = os.path.join(scenes, "1.json")
        with open(collection, "w", encoding="utf-8") as fh:
            fh.write("{ broken")
        changed, _dest, failures = sc.install(config_dir, [collection], LUA, log)
        self.assertEqual(0, changed)
        self.assertEqual(1, len(failures))

    def test_script_source_is_found(self):
        path = sc.script_source_path()
        self.assertEqual("obs-scene-cycle.lua", os.path.basename(path))
        self.assertTrue(os.path.isfile(path))


if __name__ == "__main__":
    unittest.main()

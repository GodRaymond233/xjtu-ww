import os
import py_compile
import tempfile
import unittest
import zipfile
import json
from pathlib import Path
from unittest.mock import patch

from ok.util.config import Config
from src.Labels import Labels
from src.char.Baizhi import Baizhi
from src.char.Chixia import Chixia
from src.char.CharFactory import apply_team_char_classes
from src.char.CustomCharLoader import (
    TEAM_CODE_MODE_BUILTIN, TEAM_CODE_MODE_IMPORT, TEAM_CODE_STATE_NONE, changed_import_members,
    clear_custom_char_cache, clear_team_char_cache, create_custom_team, delete_custom_team,
    drifted_team_members, export_custom_team,
    get_custom_char_file, get_team_char_file, get_team_code_mode, get_team_import_file,
    import_custom_team, inspect_team_archive, list_custom_teams, load_custom_char_class,
    normalize_custom_teams, normalize_team_code,
    read_builtin_char_code, read_team_char_code, read_team_import_code, read_team_manifest,
    remove_custom_char_code, save_custom_char_code, save_team_char_code, save_team_code_as_import,
    save_team_import_code, set_custom_char_enabled, set_team_code_mode, switch_all_teams_code_mode,
    switch_team_code_mode, team_code_state,
)
from src.char.Mortefi import Mortefi
from src.char.Verina import Verina
from src.char.Lily import Lily
from src.char.CustomCharLoader import get_custom_team_folder, load_team_char_class
from src.char._char_sources import char_source_path, read_char_source


class TestCustomCharLoader(unittest.TestCase):
    def setUp(self):
        self.old_config_folder = Config.config_folder
        self.temp_dir = tempfile.TemporaryDirectory()
        Config.config_folder = self.temp_dir.name
        clear_custom_char_cache()
        clear_team_char_cache()

    def tearDown(self):
        clear_custom_char_cache()
        clear_team_char_cache()
        Config.config_folder = self.old_config_folder
        self.temp_dir.cleanup()

    def test_builtin_sources_prefer_checkout_and_include_lily(self):
        snapshot = Path(self.temp_dir.name) / "snapshot"
        snapshot.mkdir()
        (snapshot / "Lily.py").write_text("stale snapshot", encoding="utf-8")
        source = Path(__file__).resolve().parents[1] / "src" / "char" / "Lily.py"
        with patch("src.char._char_sources.CHAR_SOURCES_DIR", snapshot):
            self.assertEqual(char_source_path("Lily"), source)
            self.assertEqual(read_builtin_char_code(Lily), source.read_text(encoding="utf-8"))
            with patch("src.char._char_sources.CHAR_SOURCE_DIR", snapshot / "missing"):
                self.assertEqual(read_char_source("Lily"), "stale snapshot")

    def test_same_second_same_size_update_ignores_timestamp_bytecode(self):
        path = get_custom_char_file(Mortefi)
        first = self._team_code("first")
        second = self._team_code("other")
        path.write_text(first, encoding="utf-8")
        timestamp = 1_700_000_000_100_000_000
        os.utime(path, ns=(timestamp, timestamp))
        py_compile.compile(str(path), doraise=True)
        set_custom_char_enabled(Mortefi, True)
        self.assertEqual(load_custom_char_class(Mortefi).team_marker, "first")
        path.write_text(second, encoding="utf-8")
        os.utime(path, ns=(timestamp + 100_000_000, timestamp + 100_000_000))
        self.assertEqual(load_custom_char_class(Mortefi).team_marker, "other")

    def test_archive_preview_does_not_execute_and_failed_import_keeps_old_team(self):
        team = (Mortefi, Chixia, Verina)
        self._import_team(team)
        folder = get_custom_team_folder(team)
        before = {path.name: path.read_bytes() for path in folder.iterdir() if path.is_file()}
        previous = load_team_char_class(Mortefi, team)
        archive = Path(self.temp_dir.name) / "invalid.zip"
        marker = Path(self.temp_dir.name) / "executed"
        manifest = dict(read_team_manifest(team), name="New", description="Description",
                        author="Tester", version="2", team="Chixia, Mortefi, Verina")
        for invalid in ("raise RuntimeError('cannot load')\nclass Verina: pass\n",
                        "class Verina: pass\n"):
            with self.subTest(code=invalid):
                with zipfile.ZipFile(archive, "w") as output:
                    output.writestr("team.json", json.dumps(manifest))
                    for char_cls in team:
                        code = invalid if char_cls is Verina else self._char_code(char_cls, "new")
                        if char_cls is Chixia:
                            code = f"from pathlib import Path\nPath({str(marker)!r}).touch()\n" + code
                        output.writestr(f"{char_cls.__name__}.py", code)
                marker.unlink(missing_ok=True)
                info = inspect_team_archive(archive)
                self.assertFalse(marker.exists())
                with self.assertRaises(RuntimeError):
                    import_custom_team(info)
                self.assertTrue(marker.exists())
                self.assertEqual({path.name: path.read_bytes() for path in folder.iterdir()
                                  if path.is_file()}, before)
                self.assertIs(load_team_char_class(Mortefi, team), previous)

    def test_successful_import_loads_classes_from_committed_paths(self):
        team = (Mortefi, Chixia, Verina)
        self._import_team(team)
        previous = load_team_char_class(Mortefi, team)
        codes = {char_cls.__name__: self._char_code(char_cls, "new") +
                 "    source_path = __file__\n    module_name = __name__\n" for char_cls in team}
        folder = import_custom_team({"team": team, "manifest": {"version": "2"}, "codes": codes})
        for char_cls in team:
            loaded = load_team_char_class(char_cls, team)
            self.assertEqual(loaded.team_marker, "new")
            self.assertEqual(Path(loaded.source_path), folder / f"{char_cls.__name__}.py")
            self.assertTrue(Path(loaded.source_path).is_file())
            self.assertEqual(loaded.module_name, loaded.__module__)
            self.assertEqual(read_team_import_code(team, char_cls), codes[char_cls.__name__])
        self.assertIsNot(load_team_char_class(Mortefi, team), previous)
        self.assertEqual(read_team_manifest(team)["version"], "2")
        self.assertFalse(folder.with_name(folder.name + ".backup").exists())

    def test_loads_enabled_custom_char_class(self):
        code = """
from src.char.Mortefi import Mortefi as BuiltinMortefi


class Mortefi(BuiltinMortefi):
    custom_marker = True
"""
        save_custom_char_code(Mortefi, code, use_custom=True)

        custom_cls = load_custom_char_class(Mortefi)

        self.assertIsNot(custom_cls, Mortefi)
        self.assertTrue(custom_cls.custom_marker)
        self.assertTrue(issubclass(custom_cls, Mortefi))

    def test_disabled_custom_char_uses_builtin_class(self):
        code = """
from src.char.Mortefi import Mortefi as BuiltinMortefi


class Mortefi(BuiltinMortefi):
    custom_marker = True
"""
        save_custom_char_code(Mortefi, code, use_custom=True)
        set_custom_char_enabled(Mortefi, False)

        self.assertIs(load_custom_char_class(Mortefi), Mortefi)

    def test_remove_custom_char_code_deletes_file_and_uses_builtin_class(self):
        code = """
from src.char.Mortefi import Mortefi as BuiltinMortefi


class Mortefi(BuiltinMortefi):
    custom_marker = True
"""
        save_custom_char_code(Mortefi, code, use_custom=True)

        remove_custom_char_code(Mortefi)

        self.assertFalse(get_custom_char_file(Mortefi).exists())
        self.assertIs(load_custom_char_class(Mortefi), Mortefi)

    def test_failed_save_restores_previous_custom_code(self):
        code = """
from src.char.Mortefi import Mortefi as BuiltinMortefi


class Mortefi(BuiltinMortefi):
    custom_marker = True
"""
        save_custom_char_code(Mortefi, code, use_custom=True)

        with self.assertRaises(RuntimeError):
            save_custom_char_code(Mortefi, "class NotMortefi: pass", use_custom=True)

        self.assertEqual(get_custom_char_file(Mortefi).read_text(encoding="utf-8"), code)
        self.assertTrue(load_custom_char_class(Mortefi).custom_marker)

    def test_team_code_only_applies_to_matching_team(self):
        class Task:
            chars = []

        team = (Mortefi, Chixia, Verina)
        create_custom_team(team)
        code = """
from src.char.Mortefi import Mortefi as BuiltinMortefi


class Mortefi(BuiltinMortefi):
    custom_marker = "matching-team"
"""
        save_team_char_code(team, Mortefi, code)
        task = Task()
        task.chars = [
            Mortefi(task, 0, char_name=Labels.char_mortefi, confidence=0.99),
            Chixia(task, 1, char_name=Labels.char_chixia, confidence=0.99),
            Verina(task, 2, char_name=Labels.char_verina, confidence=0.99),
        ]

        apply_team_char_classes(task, task.chars)

        self.assertIs(type(task.chars[0]), Mortefi)
        save_team_code_as_import(team, {'Mortefi': code})
        apply_team_char_classes(task, task.chars)
        self.assertEqual(task.chars[0].custom_marker, "matching-team")
        self.assertIsInstance(task.chars[1], Chixia)
        partial = task.chars[:2]
        apply_team_char_classes(task, partial)
        self.assertEqual([type(char) for char in partial], [Mortefi, Chixia])

        other_task = Task()
        other_task.chars = [
            task.chars[0],
            Chixia(other_task, 1, char_name=Labels.char_chixia, confidence=0.99),
            Baizhi(other_task, 2, char_name=Labels.char_baizhi, confidence=0.99),
        ]
        apply_team_char_classes(other_task, other_task.chars)
        self.assertIs(type(other_task.chars[0]), Mortefi)

    def test_team_logging_override_hot_loads_and_restores_existing_instances(self):
        class Task:
            pass

        team = (Mortefi, Chixia, Verina)
        create_custom_team(team)
        baseline = read_team_char_code(team, Mortefi)
        task = Task()
        task.chars = [
            Mortefi(task, 0, char_name=Labels.char_mortefi),
            Chixia(task, 1, char_name=Labels.char_chixia),
            Verina(task, 2, char_name=Labels.char_verina),
        ]
        original_class = type(task.chars[0])
        task.chars[0].last_res = 123.0
        diagnostic = """
from src.char.Mortefi import Mortefi as BuiltinMortefi

class Mortefi(BuiltinMortefi):
    evaluation_logging_marker = True
"""
        try:
            save_team_code_as_import(team, {'Mortefi': diagnostic})
            apply_team_char_classes(task, task.chars)
            self.assertIsNot(type(task.chars[0]), original_class)
            self.assertTrue(task.chars[0].evaluation_logging_marker)
            self.assertEqual(task.chars[0].last_res, 123.0)
        finally:
            switch_team_code_mode(team, TEAM_CODE_MODE_BUILTIN)
            apply_team_char_classes(task, task.chars)
        self.assertIs(type(task.chars[0]), original_class)
        self.assertFalse(hasattr(task.chars[0], 'evaluation_logging_marker'))
        self.assertEqual(task.chars[0].last_res, 123.0)
        self.assertEqual(read_team_char_code(team, Mortefi), baseline)

    def test_replacement_preserves_runtime_and_custom_constructor_settings(self):
        from types import SimpleNamespace
        from src.char.BaseChar import CharType, Elements
        team = (Mortefi, Chixia, Verina)
        create_custom_team(team)
        save_team_code_as_import(team, {'Mortefi': self._team_code('configured') + '''
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.check_f_on_switch = False
        self.ring_index = 3
        self.custom_state = 'fresh'
'''})
        task = SimpleNamespace()
        task.chars = self._chars(task, Verina)
        old = task.chars[0]
        old.last_res, old.current_con, old.is_current_char = 123, 0.75, True
        old.custom_state = 'stale'
        old.set_char_type(CharType.MAIN_DPS)
        apply_team_char_classes(task, task.chars)
        char = task.chars[0]
        self.assertEqual((char.last_res, char.current_con, char.is_current_char), (123, 0.75, True))
        self.assertFalse(char.check_f_on_switch)
        self.assertEqual(char.ring_index, Elements.ICE)
        self.assertEqual(char.custom_state, 'fresh')
        self.assertEqual(char.char_type, CharType.SUB_DPS)

        from src.char.Rover import Rover
        from src.char.Chisa import Chisa
        team = (Rover, Chisa, Mortefi)
        self._import_team(team)
        task.char_config = {'Chisa DPS': True}
        task.chars = [
            Rover(task, 0, char_name=Labels.char_rover),
            Chisa(task, 1, char_name=Labels.char_chisa, char_type=CharType.HEALER, buff_time=20),
            Mortefi(task, 2, char_name=Labels.char_mortefi),
        ]
        apply_team_char_classes(task, task.chars)
        task.chars[0].ring_index = Elements.SPECTRO
        task.char_config['Chisa DPS'] = False
        self.assertEqual(task.chars[0].char_type, CharType.MAIN_DPS)
        self.assertEqual(task.chars[1].char_type, CharType.HEALER)
        self.assertEqual(task.chars[1].buff_time, 20)

    def test_failed_member_load_or_constructor_falls_back_as_a_whole_team(self):
        from types import SimpleNamespace
        team = (Mortefi, Chixia, Verina)
        self._import_team(team)
        original = read_team_char_code(team, Verina)
        for broken in ('this is invalid python!', self._char_code(Verina, 'broken') + '''
    def __init__(self, *args, **kwargs):
        raise RuntimeError('broken constructor')
'''):
            with self.subTest(code=broken):
                task = SimpleNamespace()
                task.chars = self._chars(task, Verina)
                apply_team_char_classes(task, task.chars)
                get_team_char_file(team, Verina).write_text(broken, encoding='utf-8')
                clear_team_char_cache(team)
                apply_team_char_classes(task, task.chars)
                self.assertEqual([type(char) for char in task.chars], list(team))
                get_team_char_file(team, Verina).write_text(original, encoding='utf-8')
                clear_team_char_cache(team)
        apply_team_char_classes(task, task.chars)
        self.assertEqual(task.rotation_status, 'import')
        get_team_import_file(team, Chixia).unlink()
        apply_team_char_classes(task, task.chars)
        self.assertEqual(task.rotation_status, 'fallback')
        self.assertEqual([type(char) for char in task.chars], list(team))

    def test_built_in_mode_and_untouched_new_teams_follow_source_upgrades(self):
        team = (Mortefi, Chixia, Verina)
        create_custom_team(team)
        updated = read_builtin_char_code(Mortefi) + '\n# newer built in source\n'
        with patch('src.char.CustomCharLoader.read_builtin_char_code', return_value=updated):
            self.assertIs(load_team_char_class(Mortefi, team), Mortefi)
            self.assertEqual(read_team_char_code(team, Mortefi), updated)
        self._import_team(team)
        set_team_code_mode(team, TEAM_CODE_MODE_BUILTIN)
        self.assertIs(load_team_char_class(Mortefi, team), Mortefi)

    def test_atomic_save_keeps_previous_code_if_replacement_fails(self):
        team = (Mortefi, Chixia, Verina)
        create_custom_team(team)
        folder = get_custom_team_folder(team)
        before = {p.name: p.read_bytes() for p in folder.iterdir()}
        with patch('src.char.CustomCharLoader.os.replace', side_effect=OSError('disk write failed')):
            with self.assertRaises(OSError):
                save_team_char_code(team, Mortefi, self._team_code('new'))
        self.assertEqual({p.name: p.read_bytes() for p in folder.iterdir()}, before)

    def test_same_character_can_have_different_code_in_two_teams(self):
        first_team = (Mortefi, Chixia, Verina)
        second_team = (Mortefi, Chixia, Baizhi)
        create_custom_team(first_team)
        create_custom_team(second_team)
        first_code = self._team_code("first")
        second_code = self._team_code("second")
        save_team_code_as_import(first_team, {'Mortefi': first_code})
        save_team_code_as_import(second_team, {'Mortefi': second_code})

        class Task:
            chars = []

        first_task = Task()
        first_task.chars = self._chars(first_task, Verina)
        second_task = Task()
        second_task.chars = self._chars(second_task, Baizhi)
        apply_team_char_classes(first_task, first_task.chars)
        apply_team_char_classes(second_task, second_task.chars)

        self.assertEqual(first_task.chars[0].team_marker, "first")
        self.assertEqual(second_task.chars[0].team_marker, "second")
        self.assertIsNot(type(first_task.chars[0]), type(second_task.chars[0]))

    def test_list_custom_teams_skips_unreadable_team_folder(self):
        valid_team = (Mortefi, Chixia, Verina)
        create_custom_team(valid_team)
        unreadable_folder = Path(self.temp_dir.name) / "custom_teams" / "Aemeath__Augusta__Baizhi"
        unreadable_folder.mkdir()
        original_is_file = Path.is_file

        def is_file(path):
            if path.parent == unreadable_folder:
                raise PermissionError(5, "Access is denied", str(path))
            return original_is_file(path)

        with patch.object(Path, "is_file", is_file):
            teams = list_custom_teams()

        self.assertEqual(teams, [tuple(sorted(
            (cls.__name__ for cls in valid_team), key=str.casefold
        ))])

    def test_export_detected_team_without_saved_team_uses_builtin_code(self):
        team = (Mortefi, Chixia, Verina)
        archive = export_custom_team(
            team, self.temp_dir.name, name="Current", description="Rotation",
            author="Tester", version="1", allow_builtin=True,
        )
        info = inspect_team_archive(archive)
        for char_cls in team:
            self.assertEqual(info["codes"][char_cls.__name__], read_builtin_char_code(char_cls))
        self.assertEqual(list_custom_teams(), [])

    def test_export_and_import_team_archive(self):
        team = (Mortefi, Chixia, Verina)
        create_custom_team(team)
        archive = export_custom_team(
            team, self.temp_dir.name, name="My Team", description="Rotation",
            author="Tester", version="1.2.3",
        )
        self.assertEqual(archive.name, "My_Team_Tester_1.2.3.zip")
        with zipfile.ZipFile(archive) as exported:
            manifest = json.loads(exported.read("team.json"))
            self.assertEqual(set(manifest), {"name", "description", "author", "version", "team"})
            self.assertEqual(manifest["name"], "My_Team")
            self.assertEqual(manifest["team"], ", ".join(sorted(manifest["team"].split(", "), key=str.casefold)))

        info = inspect_team_archive(archive)
        self.assertNotIn("\r", info["codes"][Mortefi.__name__])
        import_custom_team(info)
        self.assertEqual(info["team"], tuple(sorted((cls.__name__ for cls in team), key=str.casefold)))
        self.assertNotIn(b"\r\r\n", get_team_char_file(team, Mortefi).read_bytes())

    def test_import_team_keeps_import_code_backup(self):
        team = (Mortefi, Chixia, Verina)
        create_custom_team(team)
        save_team_char_code(team, Mortefi, self._team_code("before import"))
        archive = export_custom_team(
            team, self.temp_dir.name, name="My Team", description="Rotation",
            author="Tester", version="1.2.3",
        )
        info = inspect_team_archive(archive)
        import_custom_team(info)

        self.assertEqual(get_team_code_mode(team), TEAM_CODE_MODE_IMPORT)
        for char_cls in team:
            imported = info["codes"][char_cls.__name__]
            self.assertEqual(read_team_char_code(team, char_cls), imported)
            self.assertEqual(read_team_import_code(team, char_cls), imported)

    def test_set_team_code_mode_keeps_team_manifest(self):
        team = (Mortefi, Chixia, Verina)
        create_custom_team(team)
        manifest_before = read_team_manifest(team)

        set_team_code_mode(team, TEAM_CODE_MODE_IMPORT)
        self.assertEqual(get_team_code_mode(team), TEAM_CODE_MODE_IMPORT)
        set_team_code_mode(team, TEAM_CODE_MODE_BUILTIN)
        self.assertEqual(get_team_code_mode(team), TEAM_CODE_MODE_BUILTIN)
        self.assertEqual(read_team_manifest(team)["code_mode"], TEAM_CODE_MODE_BUILTIN)
        self.assertEqual(read_team_manifest(team)["team"], manifest_before["team"])

    def test_team_code_state_requires_every_imported_copy(self):
        team = (Mortefi, Chixia, Verina)
        create_custom_team(team)
        self.assertEqual(team_code_state(team), TEAM_CODE_STATE_NONE)

        save_team_import_code(team, Mortefi, read_builtin_char_code(Mortefi))
        self.assertEqual(team_code_state(team), TEAM_CODE_STATE_NONE)

        for char_cls in team:
            save_team_import_code(team, char_cls, read_builtin_char_code(char_cls))
        self.assertEqual(team_code_state(team), TEAM_CODE_MODE_BUILTIN)
        set_team_code_mode(team, TEAM_CODE_MODE_IMPORT)
        self.assertEqual(team_code_state(team), TEAM_CODE_MODE_IMPORT)

    def test_imported_code_equal_to_built_in_code_is_still_imported(self):
        """An import may ship the built in code unchanged, the team still runs imported code."""
        team = (Mortefi, Chixia, Verina)
        create_custom_team(team)
        archive = export_custom_team(team, self.temp_dir.name, "Team", "Description", "Tester", "1")
        delete_custom_team(team)
        import_custom_team(inspect_team_archive(archive))

        self.assertEqual(team_code_state(team), TEAM_CODE_MODE_IMPORT)
        self.assertEqual(drifted_team_members(team), [])

    def test_normalize_fills_missing_copies_from_current_code(self):
        team = (Mortefi, Chixia, Verina)
        create_custom_team(team)
        imported_code = self._team_code("imported")
        save_team_import_code(team, Mortefi, imported_code)
        edited_code = read_builtin_char_code(Chixia) + "\n# edited\n"
        save_team_char_code(team, Chixia, edited_code)

        self.assertEqual(normalize_team_code(team), [Chixia.__name__, Verina.__name__])
        self.assertEqual(read_team_import_code(team, Mortefi), imported_code)
        self.assertEqual(read_team_import_code(team, Chixia), edited_code)
        self.assertEqual(read_team_import_code(team, Verina), read_builtin_char_code(Verina))
        self.assertEqual(team_code_state(team), TEAM_CODE_MODE_BUILTIN)
        self.assertEqual(normalize_team_code(team), [])

    def test_normalize_gives_an_import_mode_team_its_copies(self):
        team = (Mortefi, Chixia, Verina)
        create_custom_team(team)
        current_code = self._team_code("current")
        save_team_char_code(team, Mortefi, current_code)
        set_team_code_mode(team, TEAM_CODE_MODE_IMPORT)
        self.assertEqual(team_code_state(team), TEAM_CODE_STATE_NONE)

        normalize_custom_teams()

        self.assertEqual(team_code_state(team), TEAM_CODE_MODE_IMPORT)
        self.assertEqual(read_team_import_code(team, Mortefi), current_code)
        self.assertEqual(read_team_import_code(team, Chixia), read_builtin_char_code(Chixia))

    def test_normalize_leaves_a_never_imported_team_alone(self):
        team = (Mortefi, Chixia, Verina)
        create_custom_team(team)
        save_team_char_code(team, Mortefi, self._team_code("local"))

        self.assertEqual(normalize_team_code(team), [])
        self.assertEqual(team_code_state(team), TEAM_CODE_STATE_NONE)
        self.assertFalse(get_team_import_file(team, Mortefi).is_file())

    def test_switch_team_code_mode_keeps_the_imported_copy(self):
        team = (Mortefi, Chixia, Verina)
        self._import_team(team)

        switch_team_code_mode(team, TEAM_CODE_MODE_BUILTIN)
        for char_cls in team:
            self.assertEqual(read_team_char_code(team, char_cls), read_builtin_char_code(char_cls))
            self.assertEqual(read_team_import_code(team, char_cls), self._char_code(char_cls, "imported"))
        self.assertEqual(team_code_state(team), TEAM_CODE_MODE_BUILTIN)

        switch_team_code_mode(team, TEAM_CODE_MODE_IMPORT)
        for char_cls in team:
            self.assertEqual(read_team_char_code(team, char_cls), self._char_code(char_cls, "imported"))
        self.assertEqual(team_code_state(team), TEAM_CODE_MODE_IMPORT)

    def test_switch_team_code_mode_rolls_the_whole_team_back_on_failure(self):
        team = (Mortefi, Chixia, Verina)
        self._import_team(team)

        with patch("src.char.CustomCharLoader._load_team_char_class_from_file",
                   side_effect=[None, RuntimeError("broken member")]):
            with self.assertRaises(RuntimeError):
                switch_team_code_mode(team, TEAM_CODE_MODE_BUILTIN)

        for char_cls in team:
            self.assertEqual(read_team_char_code(team, char_cls), self._char_code(char_cls, "imported"))
        self.assertEqual(get_team_code_mode(team), TEAM_CODE_MODE_IMPORT)

    def test_switch_team_code_mode_refuses_a_never_imported_team(self):
        team = (Mortefi, Chixia, Verina)
        create_custom_team(team)
        with self.assertRaises(ValueError):
            switch_team_code_mode(team, TEAM_CODE_MODE_IMPORT)
        self.assertEqual(team_code_state(team), TEAM_CODE_STATE_NONE)

    def test_save_as_import_gives_a_never_imported_team_imported_code(self):
        team = (Mortefi, Chixia, Verina)
        create_custom_team(team)
        code = self._team_code("first save")

        save_team_code_as_import(team, {Mortefi.__name__: code})

        self.assertEqual(team_code_state(team), TEAM_CODE_MODE_IMPORT)
        self.assertEqual(read_team_char_code(team, Mortefi), code)
        self.assertEqual(read_team_import_code(team, Mortefi), code)
        for char_cls in (Chixia, Verina):
            self.assertEqual(read_team_import_code(team, char_cls), read_builtin_char_code(char_cls))

    def test_save_as_import_on_built_in_code_replaces_the_whole_team_import(self):
        team = (Mortefi, Chixia, Verina)
        self._import_team(team)
        switch_team_code_mode(team, TEAM_CODE_MODE_BUILTIN)
        code = self._team_code("edited on built in")
        codes = {Mortefi.__name__: code}

        self.assertEqual(changed_import_members(team, codes),
                         [Chixia.__name__, Mortefi.__name__, Verina.__name__])
        save_team_code_as_import(team, codes)

        self.assertEqual(team_code_state(team), TEAM_CODE_MODE_IMPORT)
        self.assertEqual(read_team_import_code(team, Mortefi), code)
        self.assertEqual(read_team_import_code(team, Chixia), read_builtin_char_code(Chixia))

    def test_switch_all_skips_teams_whose_code_neither_side_keeps(self):
        team = (Mortefi, Chixia, Verina)
        self._import_team(team)
        switch_team_code_mode(team, TEAM_CODE_MODE_BUILTIN)
        local_code = self._team_code("local")
        save_team_char_code(team, Mortefi, local_code)
        self.assertEqual(drifted_team_members(team), [Mortefi.__name__])

        summary = switch_all_teams_code_mode(TEAM_CODE_MODE_IMPORT)

        self.assertEqual(summary["drifted"], [(Chixia.__name__, Mortefi.__name__, Verina.__name__)])
        self.assertEqual(summary["switched"], [])
        self.assertEqual(read_team_char_code(team, Mortefi), local_code)
        self.assertEqual(get_team_code_mode(team), TEAM_CODE_MODE_BUILTIN)

    def test_export_ships_the_imported_code_while_built_in_code_runs(self):
        team = (Mortefi, Chixia, Verina)
        self._import_team(team)
        switch_team_code_mode(team, TEAM_CODE_MODE_BUILTIN)

        archive = export_custom_team(team, self.temp_dir.name, "Team", "Description", "Tester", "1")

        self.assertEqual(inspect_team_archive(archive)["codes"][Mortefi.__name__],
                         self._char_code(Mortefi, "imported"))

    def test_read_team_import_code_requires_backup(self):
        team = (Mortefi, Chixia, Verina)
        create_custom_team(team)
        with self.assertRaises(ValueError):
            read_team_import_code(team, Mortefi)

    def test_save_team_import_code_rejects_char_outside_team(self):
        team = (Mortefi, Chixia, Verina)
        create_custom_team(team)
        with self.assertRaises(ValueError):
            save_team_import_code(team, Baizhi, "class Baizhi: pass")

    @staticmethod
    def _team_code(marker):
        return f'''\nfrom src.char.Mortefi import Mortefi as BuiltinMortefi\n\n\nclass Mortefi(BuiltinMortefi):\n    team_marker = "{marker}"\n'''

    @staticmethod
    def _char_code(char_cls, marker):
        name = char_cls.__name__
        return (f"from src.char.{name} import {name} as Builtin{name}\n\n\n"
                f"class {name}(Builtin{name}):\n    team_marker = \"{marker}\"\n")

    def _import_team(self, team):
        """Bring `team` in the way an archive import does: imported code in effect."""
        import_custom_team({
            "team": team, "manifest": {},
            "codes": {char_cls.__name__: self._char_code(char_cls, "imported") for char_cls in team},
        })

    @staticmethod
    def _chars(task, third_cls):
        third_label = Labels.char_verina if third_cls is Verina else Labels.char_baizhi
        return [
            Mortefi(task, 0, char_name=Labels.char_mortefi, confidence=0.99),
            Chixia(task, 1, char_name=Labels.char_chixia, confidence=0.99),
            third_cls(task, 2, char_name=third_label, confidence=0.99),
        ]


if __name__ == "__main__":
    unittest.main()

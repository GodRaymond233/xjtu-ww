import hashlib
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from ok.test.TaskTestCase import TaskTestCase
from ok.util.config import Config
from config import config
from src.char.CharFactory import apply_team_char_classes, char_dict
from src.char.CustomCharLoader import clear_team_char_cache, import_custom_team, inspect_team_archive
from src.task.AutoCombatTask import AutoCombatTask
from src.char import Workshop
from src.char.CustomCharLoader import (TEAM_CODE_MODE_BUILTIN, read_team_import_code,
                                       save_team_code_as_import, switch_team_code_mode)
from src.char.TeamVariants import active_variant_id, activate_variant, get_variant_root, list_variants
from src.endgame.axis_catalog import build_catalog, workshop_entries
from src.endgame.planner import axis_id
from src.endgame.team_code import build_overrides, ensure_local_copy, use_team_code


class TestRotationSelection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = patch.object(Config, 'config_folder', tmp.name)
        folder.start()
        self.addCleanup(folder.stop)
        self.addCleanup(clear_team_char_cache)
        self.codes = Workshop.fetch_all_workshop_teams()

    def test_same_title_and_version_keep_both_scripts_and_local_edits(self):
        codes = [c for c in self.codes if '进入光明2绯' in c['filename']]
        first, second = [Workshop.download_workshop_archive(c) for c in codes]
        team = first['team']
        self.assertEqual(len({axis_id(e) for e in workshop_entries(codes)}), 2)
        import_custom_team(first)
        original = active_variant_id(team)
        edited = first['codes'][team[0]] + '\n# local change\n'
        save_team_code_as_import(team, {team[0]: edited})
        self.assertEqual(Workshop.entry_state(codes[0], Workshop.local_code_states()), 'Locally edited')
        local = active_variant_id(team)
        import_custom_team(second)
        other = active_variant_id(team)
        clear_team_char_cache()
        self.assertEqual({key for key, _ in list_variants(team)}, {original, local, other})
        activate_variant(team, local)
        self.assertEqual(read_team_import_code(team, team[0]), edited)
        damaged = get_variant_root(team) / original / (team[0] + '.py')
        damaged.write_text('pass', encoding='utf-8')
        with self.assertRaises(ValueError):
            activate_variant(team, original)
        self.assertEqual(active_variant_id(team), local)
        self.assertEqual({key for key, _ in list_variants(team)}, {local, other})
        activate_variant(team, other)
        self.assertEqual(read_team_import_code(team, team[0]), second['codes'][team[0]])

    def test_endgame_pins_exact_scripts_and_never_changes_global_mode(self):
        from types import SimpleNamespace
        code = next(c for c in self.codes if '进入光明2绯0洛' in c['filename'])
        info = Workshop.download_workshop_archive(code)
        team = info['team']
        import_custom_team(info)
        live, = build_catalog([code], include_native=False)
        self.assertTrue(live.is_live)
        overrides = build_overrides([live])
        switch_team_code_mode(team, TEAM_CODE_MODE_BUILTIN)
        with self.assertRaises(ValueError):
            build_overrides([live])
        selected = ensure_local_copy(workshop_entries([code])[0])
        self.assertEqual(build_overrides([selected]), overrides)
        task = SimpleNamespace()
        with self.assertRaises(InterruptedError), use_team_code(task, overrides):
            folder = Path(task.team_code_overrides[selected.team_key])
            for name in team:
                self.assertEqual((folder / (name + '.py')).read_text(encoding='utf-8'), info['codes'][name])
            raise InterruptedError()
        self.assertIsNone(task.team_code_overrides)
        self.assertEqual(task.chars, [None] * 3)
        self.assertEqual(Workshop.entry_state(code, Workshop.local_code_states()), 'Imported')

    def test_slots_and_explicit_minimum_are_separate_from_samples(self):
        entries = {e.filename: e for e in workshop_entries(self.codes)}
        old = entries['Aemeath_Lynae_Mornye_楽山_2.0.0.zip']
        new = entries['Aemeath_Lynae_Mornye_楽山_3.2.0.zip']
        self.assertEqual(new.positions, ('Aemeath', 'Linnai', 'Mornye'))
        self.assertEqual(old.positions, new.positions[::-1])
        self.assertIn('wastes', new.modes)
        self.assertEqual(entries['Iuno_Lynae_Verina_天煞_1.0.0.zip'].chain_reqs, {'Iuno': 6})

    def test_refresh_retains_verified_catalog_on_mismatch_or_timeout(self):
        index = json.loads((Workshop.BUNDLE / 'teams.json').read_text(encoding='utf-8'))
        health = {k: index[k] for k in ('repository', 'totalTeams', 'totalCodes')}
        health.update(commit='a' * 40, status='ok')
        responses = [json.dumps(v).encode() for v in (health, index, health)]
        with patch.object(Workshop, '_read', side_effect=responses):
            self.assertEqual(Workshop.refresh_workshop(), len(self.codes))
        cache = Path(Config.config_folder) / 'workshop_cache' / 'index.json'
        verified = cache.read_bytes()
        index['teams'][0]['codes'][0]['sha256'] = '0' * 64
        for error, expected in ((b'corrupt', ValueError), (TimeoutError(), TimeoutError)):
            with patch.object(Workshop, '_read', side_effect=[responses[0], json.dumps(index).encode(), error]), \
                    self.assertRaises(expected):
                Workshop.refresh_workshop()
            self.assertEqual(cache.read_bytes(), verified)
        cache.write_bytes(b'incomplete')
        self.assertEqual(Workshop.fetch_all_workshop_teams(), self.codes)


class TestWorkshopBundle(TaskTestCase):
    task_class = AutoCombatTask
    config = config

    def test_bundled_teams_load_and_select_without_mixed_classes(self):
        root = Path(__file__).resolve().parents[1] / 'workshop_bundle'
        index = json.loads((root / 'teams.json').read_text(encoding='utf-8'))
        entries = [code for team in index['teams'] for code in team['codes']]
        self.assertEqual(len(entries), index['totalCodes'])
        self.assertEqual({code['filename'] for code in entries}, {p.name for p in (root / 'codes').glob('*.zip')})
        registry = {info['cls'].__name__: info for info in char_dict.values()}
        self.set_image('tests/images/in_combat.png')
        initial = self.task.__dict__.copy()
        with tempfile.TemporaryDirectory() as folder, patch.object(Config, 'config_folder', folder), \
                patch('threading.Thread.start'):
            for code in entries:
                with self.subTest(archive=code['filename']):
                    self.task.__dict__.clear()
                    self.task.__dict__.update(initial)
                    archive = root / 'codes' / code['filename']
                    self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(), code['sha256'])
                    info = inspect_team_archive(archive)
                    import_custom_team(info)
                    self.task.chars = [
                        registry[name]['cls'](
                            self.task, pos, char_name=registry[name]['canonical_name'],
                            ring_index=registry[name].get('ring_index', -1),
                            char_type=registry[name]['char_type'], buff_time=registry[name]['buff_time'],
                        ) for pos, name in enumerate(info['team'])
                    ]
                    apply_team_char_classes(self.task, self.task.chars)
                    for char in self.task.chars:
                        self.assertTrue(type(char).__module__.startswith('xjtu_team_'))
                        char.reset_state()
                    for last_full_con_switch in (-1, time.time()):
                        for char in self.task.chars:
                            if char.is_healer:
                                char.last_full_con_switch_time = last_full_con_switch
                        for current in self.task.chars:
                            for has_intro in (False, True):
                                target = self.task._choose_switch_target(current, has_intro)
                                self.assertIn(target, self.task.chars)
        clear_team_char_cache()
        self.task.__dict__.clear()
        self.task.__dict__.update(initial)


if __name__ == '__main__':
    unittest.main()

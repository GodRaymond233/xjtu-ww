import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ok import TaskDisabledException

from src.char.BaseChar import Elements
from src.endgame.axis_catalog import KIND_WHEELCHAIR, MODE_MATRIX, SOURCE_WORKSHOP, AxisEntry
from src.endgame.formation import UNKNOWN_MEMBER
from src.endgame.matrix_buffs import resolve
from src.endgame.matrix_run import choose_team, spend, template_members
from src.endgame.planner import (
    MATRIX_SINGULARITY, WASTES_HALVES, Candidate, PlanOptions, Pools, axis_fits_team, axis_id,
    require_selection, slot_id,
)
from src.endgame.team_code import use_team_code
from src.endgame.wastes_run import Picker
from src.endgame.wastes_tokens import catalog
from src.task.EndgameTask import EndgameTask
from src.task.MatrixTask import MatrixTask
from src.task.TowerTask import TowerTask
from src.task.WastesTask import WastesTask


ROVER_TEAM = ('Buling', 'Hsin', 'Rover')
SECOND_TEAM = ('Carlotta', 'ShoreKeeper', 'Zhezhi')


def candidate(members, form=None):
    entry = AxisEntry(tuple(members), SOURCE_WORKSHOP, KIND_WHEELCHAIR, name='example', author='A',
                      version='1.0.0', content_id='a' * 64, rover_form=form)
    return Candidate(entry, order=members)


class TestEndgame(unittest.TestCase):
    def test_same_label_does_not_allow_a_different_script_or_rover_form(self):
        key = (MODE_MATRIX, MATRIX_SINGULARITY, 1)
        selected = candidate(ROVER_TEAM, Elements.ELECTRIC)
        saved = axis_id(selected.entry)
        options = PlanOptions(manual={slot_id(key): saved})
        require_selection(key, selected, options)
        self.assertTrue(axis_fits_team(saved, ROVER_TEAM, Elements.ELECTRIC))
        self.assertFalse(axis_fits_team(saved, ROVER_TEAM, Elements.WIND))
        for change in ({'content_id': 'b' * 64}, {'rover_form': Elements.WIND}):
            with self.assertRaises(ValueError):
                require_selection(key, replace(selected, entry=replace(selected.entry, **change)), options)

    def test_matrix_reserves_later_teams_and_templates_share_fatigue(self):
        first = candidate(ROVER_TEAM, Elements.ELECTRIC)
        second = candidate(SECOND_TEAM)
        slot = slot_id((MODE_MATRIX, MATRIX_SINGULARITY, 2))
        pool = Pools([first, second], [], {slot: first})
        fatigue = {'Hsin': 1, 'Rover': 1}
        job, _ = choose_team(MATRIX_SINGULARITY, 1, pool, fatigue)
        self.assertEqual(job.order, SECOND_TEAM)
        self.assertEqual(fatigue, {'Hsin': 1, 'Rover': 1})
        job, _ = choose_team(MATRIX_SINGULARITY, 2, pool, fatigue)
        self.assertEqual(template_members(job.order, {'Hsin': 50, 'Rover': 40}, 90), {'Hsin'})
        spend(fatigue, job.order)
        self.assertIsNone(choose_team(MATRIX_SINGULARITY, 2, pool, fatigue)[0])

    def test_invalid_settings_never_expand_the_scope(self):
        task = SimpleNamespace(config={}, CONFIG_ONLY=TowerTask.CONFIG_ONLY, CONFIG_SUB=MatrixTask.CONFIG_SUB)
        for invalid in ('深境5', '残响4, 文字', '深境12'):
            task.config[task.CONFIG_ONLY] = invalid
            with self.assertRaises(ValueError):
                TowerTask.only_floors(task)
        task.config[task.CONFIG_SUB] = '稳态协议'
        with self.assertRaises(ValueError):
            MatrixTask.sub_to_run(task, {})
        self.assertIsNone(resolve('护盾强化', ['伤害强化'], 1))
        self.assertIsNone(resolve('护盾强化', ['护盾强化', '护盾强化'], 1))
        self.assertEqual(resolve('护盾强化', ['伤害强化', '護盾強化'], 1), 2)

    def test_rehearsal_is_fixed_for_the_whole_run(self):
        for cls in (TowerTask, MatrixTask, WastesTask):
            task = SimpleNamespace(config={}, CONFIG_REHEARSAL=cls.CONFIG_REHEARSAL, game_lang='zh_CN',
                                   width=1920, height=1080, report=Mock(), click_box=Mock(), ocr=Mock())
            def edit_config():
                task.config[cls.CONFIG_REHEARSAL] = False
                self.assertFalse(EndgameTask.challenge_button(task, (), None, 'test'))
            task.run_endgame = edit_config
            with patch('src.task.EndgameTask.WWOneTimeTask.run'):
                cls.run(task)
            task.ocr.assert_not_called()
            task.click_box.assert_not_called()

    def test_reserved_token_cannot_be_replaced_or_equipped_on_an_unknown_button(self):
        key = ('wastes', 9, 'upper')
        gold, other = catalog()[:2]
        pick = SimpleNamespace(key=key, slot='9 层上半', candidate=candidate(SECOND_TEAM), issues=(), token=other)
        task = SimpleNamespace(config={WastesTask.CONFIG_TOKENS: True}, CONFIG_TOKENS=WastesTask.CONFIG_TOKENS,
                               options=PlanOptions(wastes_tokens={slot_id(key): gold.name}))
        with self.assertRaises(ValueError):
            WastesTask.check_pick(task, pick)
        pick.token = gold
        WastesTask.check_pick(task, pick)
        self.assertTrue(Picker(button='携 带').usable)
        for label in ('', '未解锁', '数量不足', '重置', '携带 重置'):
            self.assertFalse(Picker(button=label).usable)

    def test_unconfirmed_slots_and_dialogs_stop_the_challenge(self):
        task = SimpleNamespace(read_circles=lambda: (*ROVER_TEAM[:2], UNKNOWN_MEMBER), next_frame=Mock(),
                               read_team=lambda half, frame: ROVER_TEAM, rehearsal=False,
                               click_box=Mock(), capture=Mock(), ocr=Mock(), log_info=Mock())
        self.assertFalse(MatrixTask.check_circles(task, candidate(ROVER_TEAM))[0])
        job = SimpleNamespace(picks=dict(zip(WASTES_HALVES, (candidate(ROVER_TEAM), candidate(SECOND_TEAM)))))
        self.assertFalse(WastesTask.teams_match(task, job))
        task.read_team = lambda half, frame: job.picks[half].order[::-1]
        self.assertFalse(WastesTask.teams_match(task, job))
        task.read_team = lambda half, frame: job.picks[half].order
        self.assertTrue(WastesTask.teams_match(task, job))
        for text in ('重置记录并开始挑战', '确认消耗道具'):
            task.ocr.return_value = [SimpleNamespace(name=name, x=i, y=0)
                                     for i, name in enumerate((text, '取消', '确认'))]
            with self.assertRaises(RuntimeError):
                MatrixTask.handle_dialog(task, True, allowed='开始挑战')
            with self.assertRaises(RuntimeError):
                WastesTask.start_dialog(task)
        task.click_box.assert_not_called()

    def test_cancelling_mode_selection_restores_code_without_sending_escape(self):
        item = candidate(ROVER_TEAM)
        item.entry.char_modes['Hsin'] = '电磁'
        job = SimpleNamespace(pick=item, order=ROVER_TEAM)
        task = SimpleNamespace(team_code_overrides={'saved': 'old'}, endgame_orders=(), click_ref=Mock(),
                               wait_ocr=Mock(return_value=True), ref_box=lambda box: box, send_key=Mock(),
                               apply_modes=Mock(side_effect=TaskDisabledException()))
        with self.assertRaises(TaskDisabledException):
            with use_team_code(task, {'temp': 'builtin'}, [ROVER_TEAM]):
                TowerTask.set_modes(task, job)
        task.send_key.assert_not_called()
        self.assertEqual(task.team_code_overrides, {'saved': 'old'})
        self.assertEqual(task.endgame_orders, ())
        self.assertEqual(task.chars, [None] * 3)

    def test_unknown_result_cannot_overwrite_or_start_the_next_floor(self):
        task = SimpleNamespace(capture=Mock(), click_box=Mock(), log_info=Mock(), send_key=Mock(),
                               wait_page=Mock(return_value=None), handle_result_dialogs=Mock(), back_to_floors=Mock())
        task.ocr = lambda *a, **kw: [SimpleNamespace(name=name, x=i, y=0)
                                     for i, name in enumerate(('是否覆盖成绩', '取消', '确认'))]
        self.assertTrue(TowerTask.handle_overwrite_dialog(task))
        self.assertEqual(task.click_box.call_args.args[0].name, '取消')
        task.handle_overwrite_dialog = Mock(return_value=False)
        with self.assertRaises(RuntimeError):
            TowerTask.after_result(task, SimpleNamespace(tower='left', floor=4))
        task.back_to_floors.assert_not_called()

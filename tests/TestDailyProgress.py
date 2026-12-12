import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from ok import TaskDisabledException

from src.task.DailyTask import DailyTask
from src.task.account.DailyProgress import (
    DONE, FAILED, LIMITS, MET, REMAINDER, RETRY, SKIPPED, UNKNOWN, DailyProgress, account_digest,
    daily_records, identify_player, mark_consumption, waveplate_budget,
)


class TestDailyProgress(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.task = DailyTask.__new__(DailyTask)
        self.task._executor = SimpleNamespace(config_folder=folder.name)
        self.task.config = {}
        self.task.tr = str
        self.task.info = {}
        self.task.support_tasks = ['Tacet Suppression', 'Forgery Challenge', 'Simulation Challenge']
        self.task._daily_stamina_known = True
        for method in ('next_frame', 'ensure_main', 'leave_realm_after_login', 'log_error', 'sleep', 'click_dialog_left_button',
                       'click_dialog_right_button', 'wait_ocr', 'has_claim_stamina', 'click_relative'):
            setattr(self.task, method, Mock())
        self.key = account_digest('player')

    def test_retry_only_explicit_failures_with_same_identity_day_and_plan(self):
        names = ['paid', 'claim', 'no need', 'navigation', 'pending']
        first = DailyProgress(self.task, self.key, {'count': 1}, names)
        def paid():
            mark_consumption()
            return True
        first.run('paid', paid)
        first.satisfied('no need')
        first.run('navigation', lambda: False)

        def interrupted():
            mark_consumption()
            raise TaskDisabledException()

        with self.assertRaises(TaskDisabledException):
            first.run('claim', interrupted, recover=True)
        self.task.ensure_main.assert_not_called()
        self.assertIsNone(waveplate_budget())
        self.assertEqual(list(first.steps.values()), [DONE, UNKNOWN, MET, FAILED, SKIPPED])
        self.task.config[RETRY] = True
        for player, count in ((None, 1), (account_digest('other'), 1), (self.key, 2)):
            with self.assertRaises(ValueError):
                DailyProgress(self.task, player, {'count': count}, names)
        with patch('src.task.account.DailyProgress._day', return_value='next day'), self.assertRaises(ValueError):
            DailyProgress(self.task, self.key, {'count': 1}, names)
        retry = DailyProgress(self.task, self.key, {'count': 1}, names)
        calls = []
        for name in names:
            retry.run(name, lambda: calls.append(name))
        self.assertEqual(calls, ['navigation'])
        self.assertEqual(list(retry.steps.values()), [DONE, UNKNOWN, MET, DONE, SKIPPED])
        self.assertEqual(list(daily_records(self.task, 'other')), [])
        self.assertEqual(list(daily_records(self.task, 'player'))[0][2], retry.steps)

    def test_uid_requires_two_frames_and_result_files_only_store_a_digest(self):
        self.task.ocr = Mock(side_effect=[[SimpleNamespace(name='UID 123456789')],
                                          [SimpleNamespace(name='UID 987654321')]])
        self.assertIsNone(identify_player(self.task))
        self.task.ocr = Mock(return_value=[SimpleNamespace(name='UID 123456789')])
        key = identify_player(self.task)
        self.assertTrue(key)
        record = DailyProgress(self.task, key, {}, ['mail'])
        self.assertNotIn('123456789', record.path.name + record.path.read_text())
        self.task.ocr.side_effect = TaskDisabledException()
        with self.assertRaises(TaskDisabledException):
            identify_player(self.task)

    def test_mail_requires_a_unique_action_and_recognized_result(self):
        task = self.task
        task.info_set = task.back = task.click = Mock()
        task.click_box = Mock()
        claim = SimpleNamespace(name='全部领取', x=170, y=650)
        empty = SimpleNamespace(name='No Mail to claim')
        with patch.object(DailyTask, 'width', 1280), patch.object(DailyTask, 'height', 720):
            for boxes, evidence, state, clicks in (([], [], FAILED, 0), ([empty], [], MET, 0),
                                                   ([claim, claim], [], FAILED, 0), ([claim], [], UNKNOWN, 1),
                                                   ([claim], [empty], DONE, 1)):
                task.click_box.reset_mock()
                task.wait_ocr.side_effect = [boxes, evidence]
                record = DailyProgress(task, self.key, {}, ['mail'])
                record.run('mail', task.claim_mail)
                self.assertEqual(record.steps['mail'], state)
                self.assertEqual(task.click_box.call_count, clicks)

    def test_battle_pass_needs_a_recognized_page_action_and_result(self):
        task = self.task
        task.log_info = task.back = task.send_key_down = Mock()
        task.send_key_up = Mock()
        task.click_box = Mock()
        for screens, state, clicks in (
            ([''], FAILED, 0), (['当前先约电台各频道暂未开播'], MET, 0), (['已满级'], MET, 0),
            (['先约电台', '电台任务', ''], FAILED, 0),
            (['先约电台', '电台任务', '一键领取', ''], UNKNOWN, 1),
            (['先约电台', '电台任务', '一键领取', '获得电台经验20', '先约电台', '一键领取', '获得'], DONE, 2),
            (['Pioneer Podcast', 'Podcast Tasks', 'Claim All', 'No rewards to claim',
              'Pioneer Podcast', 'Claim All', 'No rewards to claim'], MET, 2),
        ):
            with self.subTest(screens=screens):
                task.send_key_up.reset_mock()
                task.click_box.reset_mock()
                def read_screen(*_, match, **kwargs):
                    text = frames.pop(0)
                    patterns = match if isinstance(match, list) else [match]
                    return [SimpleNamespace(name=text)] if any(p.search(text) for p in patterns) else []
                frames = list(screens)
                task.wait_ocr.side_effect = read_screen
                record = DailyProgress(task, self.key, {}, ['pass'])
                record.run('pass', task.claim_battle_pass)
                self.assertEqual(record.steps['pass'], state)
                self.assertEqual(task.click_box.call_count, clicks)
                task.send_key_up.assert_called_once_with('alt')

    def test_daily_claim_verifies_available_milestone_and_does_not_repeat_an_uncertain_click(self):
        task = self.task
        task.info_set = task.openF2Book = Mock()
        task.click = Mock()
        task.ocr = Mock(return_value=[])
        task._wait_for_daily_points = Mock(return_value=60)
        task._read_daily_points = Mock(return_value=60)
        task.wait_ocr.return_value = []
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        task.next_frame.return_value = frame
        with patch.object(DailyTask, 'width', 1280), patch.object(DailyTask, 'height', 720):
            record = DailyProgress(task, self.key, {}, ['claim'])
            record.run('claim', task.claim_daily)
            self.assertEqual(record.steps['claim'], FAILED)
            task.click.assert_called_once_with(.17, .12, after_sleep=1)
            frame[633, 845] = (164, 231, 254)
            record = DailyProgress(task, self.key, {}, ['claim'])
            record.run('claim', task.claim_daily)
            task.click.assert_called_with(844, 639, after_sleep=1)
            self.assertEqual(record.steps['claim'], UNKNOWN)
            task.click.reset_mock()
            frame[633, 845] = (106, 105, 101)
            record = DailyProgress(task, self.key, {}, ['claim'])
            record.run('claim', task.claim_daily)
            self.assertEqual(record.steps['claim'], MET)
            task.click.assert_called_once_with(.17, .12, after_sleep=1)

    def test_no_confirmation_after_sending_an_action_stays_unconfirmed(self):
        record = DailyProgress(self.task, self.key, {}, ['action'])
        record.run('action', mark_consumption)
        self.assertEqual(record.steps['action'], UNKNOWN)

    def test_budget_caps_each_claim_and_never_uses_reserves(self):
        for balance, runs, expected in ((240, 1, [60]), (240, 3, [120, 60]), (60, 2, [60]), (30, 1, [])):
            with self.subTest(balance=balance, runs=runs):
                self.task.get_stamina = Mock(side_effect=lambda: (balance, 480, balance + 480))
                charges = []

                def claim():
                    while True:
                        more, paid = self.task.use_stamina(once=60, must_use=180)
                        charges.append(paid)
                        if not more:
                            break

                journal = DailyProgress(self.task, self.key, {}, ['tacet'])
                journal.run('tacet', claim, recover=True, limit=runs * 60)
                self.assertEqual(charges, expected)
                self.assertEqual(journal.steps['tacet'], DONE if len(expected) and sum(expected) == runs * 60
                                 else UNKNOWN if expected else FAILED)
                self.task.click_relative.assert_not_called()
        self.assertEqual(self.task.click_dialog_right_button.call_count, 1)
        self.assertEqual(self.task.click_dialog_left_button.call_count, 3)

    def test_ambiguous_or_missing_waveplates_never_open_a_claim(self):
        for readings in (['60/240', '120/240'], ['30/30', '246', '0/6000'], ['800/2400']):
            self.task.wait_ocr.return_value = [SimpleNamespace(name=s) for s in readings]
            journal = DailyProgress(self.task, self.key, {}, ['tacet'])
            journal.run('tacet', self.task.use_stamina, recover=True, limit=60)
            self.assertEqual(FAILED, journal.steps['tacet'])
        self.task.click_dialog_left_button.assert_not_called()
        self.task.click_dialog_right_button.assert_not_called()

    def test_unknown_claim_stops_all_remaining_waveplate_actions(self):
        task = self.task
        task.config = {LIMITS[0]: 1, LIMITS[1]: 1, REMAINDER: task.support_tasks[2]}
        schedule = task.waveplate_steps(None)
        journal = DailyProgress(task, self.key, task.config, schedule)
        task.get_stamina = Mock(return_value=(240, 300, 540))
        task.wait_ocr.return_value = []
        task.farm_daily_target = Mock(side_effect=lambda *_: task.use_stamina())
        task.farm_daily_waveplates(journal, schedule, True, 0)
        self.assertEqual(list(journal.steps.values()), [UNKNOWN, SKIPPED, SKIPPED])
        task.click_dialog_left_button.assert_called_once()
        task.click_dialog_right_button.assert_not_called()
        task.farm_daily_target.assert_called_once()
        # If an earlier target failed and a later payment is uncertain, neither is safe to spend again.
        second = DailyProgress(task, self.key, task.config, schedule)
        second.run(LIMITS[0], lambda: False)
        second.run(LIMITS[1], mark_consumption)
        plan = dict(task.config)
        task.config[RETRY] = True
        retry = DailyProgress(task, self.key, plan, schedule)
        task.farm_daily_waveplates(retry, schedule, True, 0)
        self.assertEqual(list(retry.steps.values()), [FAILED, UNKNOWN, SKIPPED])
        task.farm_daily_target.assert_called_once()

    def test_recovery_requires_verified_world_and_retains_unconfirmed_actions(self):
        record = DailyProgress(self.task, self.key, {}, ['claim', 'next'])
        self.task.leave_realm_after_login.return_value = False
        def interrupted():
            mark_consumption()
            raise ValueError('unrecognized dialog')
        with self.assertRaisesRegex(RuntimeError, 'open world'):
            record.run('claim', interrupted, recover=True)
        self.assertEqual(list(record.steps.values()), [UNKNOWN, SKIPPED])
        self.assertIsNone(waveplate_budget())

    def test_failed_allocation_cannot_be_spent_on_the_remainder(self):
        task = self.task
        task.config = {LIMITS[0]: 1, REMAINDER: task.support_tasks[1]}
        schedule = task.waveplate_steps(None)
        journal = DailyProgress(task, self.key, task.config, schedule)
        task.farm_daily_target = Mock(return_value=False)
        task.farm_daily_waveplates(journal, schedule, True, 0)
        self.assertEqual(list(journal.steps.values()), [FAILED, SKIPPED])
        task.farm_daily_target.assert_called_once()
        task.config[RETRY] = True
        retry = DailyProgress(task, self.key, {k: v for k, v in task.config.items() if k != RETRY}, schedule)
        task._daily_stamina_known = False
        task.farm_daily_waveplates(retry, schedule, True, 0)
        task.farm_daily_target.assert_called_once()

import re

from ok import Logger, TaskDisabledException
from src.Labels import Labels
from src.task.CultivationTask import CultivationTask
from src.task.FarmEchoTask import FarmEchoTask
from src.task.ForgeryTask import ForgeryTask
from src.task.GardenTask import GardenTask
from src.task.MergeEchoTask import MergeEchoTask
from src.task.NightmareNestTask import NightmareNestTask
from src.task.TacetTask import TacetTask
from src.task.SimulationTask import SimulationTask
from src.task.WWOneTimeTask import WWOneTimeTask
from src.task.BaseCombatTask import BaseCombatTask
from src.task.EchoBoxMixin import EchoBoxMixin
from src.task.account.DailyProgress import (
    ADVANCED, DONE, LIMITS, MET, NO_REMAINDER, REMAINDER, RETRY, UNKNOWN,
    DailyProgress, identify_player, mark_consumption,
)
from src.task.account.RuntimeTaskConfig import account_task_config
from src.task.NestSelection import NESTS, add_nest_settings, validate_nests
from src.task.task_icons import task_icon

logger = Logger.get_logger(__name__)

CHECK_WEEKLY_GARDEN = 'Check Weekly Garden'
AUTO_FARM_NIGHTMARE_NEST = 'Auto Farm all Nightmare Nest'
MERGE_ECHO_IF_DISCARDED_OVER_1000 = 'Merge Echo If discarded > 1000'
TELEPORT_AND_FARM_4C_ECHO = 'Teleport and Farm 4C Echo'
ADDITIONAL_TASKS = 'Additional Tasks to Run After Daily Task'
USE_ECHO_BOX_FOR_DAILY = 'Use Echo Box for Daily Echo'
CULTIVATION_TARGET = 'Cultivation Target'
DAILY_ECHO = 'Farm Nightmare Nest for Daily Echo'
CLAIM_DAILY, CLAIM_MAIL, CLAIM_PASS = 'claim daily', 'claim mail', 'battle pass'
FARM_SETTINGS = ('Which Tacet Suppression to Farm', 'Which Forgery Challenge to Farm', 'Material Selection')
DAILY_CLAIM = re.compile(r'^\s*(?:领取|領取|Claim)\s*$', re.I)
MAIL_CLAIM = re.compile(r'^\s*(?:全部领取|全部領取|Claim\s*All)\s*$', re.I)
MAIL_EMPTY = re.compile(r'当前没有邮件|當前沒有郵件|暂无可领取|暫無可領取|No\s*Mail\s*to\s*claim', re.I)
PODCAST = re.compile(r'^\s*(?:先约电台|先約電台|Pioneer\s*Podcast)\s*$', re.I)
PODCAST_TASKS = re.compile(r'^\s*(?:电台任务|電台任務|Podcast\s*Tasks)\s*$', re.I)
PODCAST_CLOSED = re.compile(r'先约电台.*暂未开播|先約電台.*暫未開播|Pioneer\s*Podcast.*unavailable'
                            r'|^\s*(?:已满级|已滿級|Max\s*Level\s*Reached)\s*$', re.I)
PODCAST_CLAIM = re.compile(r'^\s*(?:一键领取|一鍵領取|Claim\s*All)\s*$', re.I)
PODCAST_EMPTY = re.compile(r'暂无可领取|暫無可領取|无可领取|無可領取|No\s*(?:rewards?|items?)\s*to\s*claim', re.I)
PODCAST_EXP = re.compile(r'(?:获得电台经验|獲得電台經驗|Podcast\s*EXP\s*(?:obtained|\+))', re.I)
ITEMS_RECEIVED = re.compile(r'^\s*(?:获得|獲得|Items\s*Obtained|[点點][击擊](?:任意)?空白(?:处|處|区域|區域)'
                            r'(?:继续|繼續|关闭|關閉)|(?:Click|Tap)\s+(?:anywhere|(?:the\s+)?blank\s+area)'
                            r'\s+to\s+(?:continue|close))\s*$', re.I)


class DailyTask(EchoBoxMixin, WWOneTimeTask, BaseCombatTask):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "📅 Daily Task"
        self.daily_labels = {}
        self.icon = task_icon('daily')
        self.group_name = 'Daily Activities'
        self.group_icon = task_icon('category-daily')
        self.support_schedule_task = True
        self.support_tasks = ["Tacet Suppression", "Forgery Challenge", "Simulation Challenge", CULTIVATION_TARGET]
        self.default_config = {
            RETRY: False,
            ADVANCED: False,
            'Which to Farm': self.support_tasks[0],
            **dict.fromkeys(LIMITS, 0),
            REMAINDER: NO_REMAINDER,
            'Which Tacet Suppression to Farm': 1,  # starts with 1
            'Which Forgery Challenge to Farm': 1,  # starts with 1
            'Material Selection': 'Shell Credit',
            'Farm Nightmare Nest for Daily Echo': True,
            USE_ECHO_BOX_FOR_DAILY: False,
            ADDITIONAL_TASKS: [CHECK_WEEKLY_GARDEN],
        }
        self.config_description = {
            RETRY: 'Only retry failed steps for the same account, settings and reset day (04:00 UTC+8). '
                   'Unconfirmed actions are never retried. Turn off for the next full run.',
            ADVANCED: 'When daily Waveplates are needed, run in order: Tacet (60), Forgery (40), Simulation (40). '
                      'Only current Waveplates are used. A double claim counts as two runs.',
            REMAINDER: 'Run only after all specified counts are complete.',
            'Which Tacet Suppression to Farm': 'The Tacet Suppression number in the F2 list.',
            'Which Forgery Challenge to Farm': 'The Forgery Challenge number in the F2 list.',
            'Which to Farm': 'Cultivation Target follows the Guidebook cultivation target and the '
                             'Cultivation Resource Farm task settings (Simplified Chinese, 16:9).',
            'Material Selection': 'Resonator EXP / Weapon EXP / Shell Credit',
            'Farm Nightmare Nest for Daily Echo': 'Farm 1 Echo from Nightmare Nest to complete Daily Task when needed.',
            USE_ECHO_BOX_FOR_DAILY: 'When needed, use an Echo box from the Bag to obtain an Echo and complete daily activities.',
            ADDITIONAL_TASKS: 'Nightmare Nest runs after stamina farming. If Tacet Suppression yielded rewards, '
                              'daily rewards are claimed before Nightmare Nest.',
        }
        material_option_list = ['Resonator EXP', 'Weapon EXP', 'Shell Credit']
        self.config_type = {
            ADVANCED: {'sub_configs': {False: ['Which to Farm'], True: [*LIMITS, REMAINDER]}},
            REMAINDER: {'type': 'drop_down', 'options': [NO_REMAINDER, *self.support_tasks[:3]]},
            'Daily results': {'type': 'button', 'text': 'View results', 'callback': self.show_results},
            'Which to Farm': {
                'type': "drop_down",
                'options': self.support_tasks,
            },
            'Material Selection': {
                'type': 'drop_down',
                'options': material_option_list
            },
            ADDITIONAL_TASKS: {
                'type': 'multi_selection',
                'options': [
                    CHECK_WEEKLY_GARDEN,
                    AUTO_FARM_NIGHTMARE_NEST,
                    MERGE_ECHO_IF_DISCARDED_OVER_1000,
                    TELEPORT_AND_FARM_4C_ECHO,
                ],
            },
        }
        add_nest_settings(self)
        self.add_exit_after_config()
        self.description = "Login, claim monthly card, farm echo, and claim daily reward"

    def run(self):
        self.daily_summary = ''
        self.daily_steps = {}
        self.validate_additional_tasks()

        WWOneTimeTask.run(self)
        self.logged_in = False
        self.ensure_main(time_out=180)
        if not self.leave_realm_after_login():
            raise RuntimeError(self.tr('Could not verify the open world. Remaining steps stopped.'))
        player = identify_player(self)
        used_stamina, daily_reward_ready = self.open_daily()
        advanced = self.config.get(ADVANCED) is True
        verified = not (advanced or self.config.get(RETRY)) or self._daily_stamina_known
        need_stamina = not daily_reward_ready and (not verified or used_stamina < 180)
        target = None if advanced else self.config.get('Which to Farm', self.support_tasks[0])
        additional_tasks = self.config.get(ADDITIONAL_TASKS) or []
        farm_all_nests = AUTO_FARM_NIGHTMARE_NEST in additional_tasks
        cultivation_task = self.get_task_by_class(CultivationTask) if target == CULTIVATION_TARGET else None
        if target == CULTIVATION_TARGET and cultivation_task is None:
            # CultivationTask is only registered for zh_CN (supported_languages).
            self.log_info(self.tr('Cultivation Target requires Simplified Chinese; farming Tacet Suppression instead.'),
                          notify=True)
            target = self.support_tasks[0]
        schedule = self.waveplate_steps(target)
        nest_step = AUTO_FARM_NIGHTMARE_NEST if farm_all_nests else DAILY_ECHO
        use_nest = farm_all_nests or (self.config.get(DAILY_ECHO) and target != self.support_tasks[0])
        steps = list(schedule)
        if use_nest:
            steps.append(nest_step)
        steps.extend([CLAIM_DAILY, CLAIM_MAIL, CLAIM_PASS])
        steps.extend(key for key in additional_tasks if key != AUTO_FARM_NIGHTMARE_NEST)
        if self.config.get(USE_ECHO_BOX_FOR_DAILY):
            steps.append(USE_ECHO_BOX_FOR_DAILY)
        plan = {key: self.config.get(key) for key in (
            'Which to Farm', *FARM_SETTINGS, ADVANCED, *LIMITS, REMAINDER, NESTS, DAILY_ECHO,
            ADDITIONAL_TASKS, USE_ECHO_BOX_FOR_DAILY)}
        nested = [cultivation_task]
        if use_nest:
            nested.append(self.get_task_by_class(NightmareNestTask))
        if TELEPORT_AND_FARM_4C_ECHO in additional_tasks:
            nested.append(self.get_task_by_class(FarmEchoTask))
        for task in nested:
            if task and isinstance(task.config, dict):
                plan[type(task).__name__] = {k: v for k, v in task.config.items() if not k.startswith('_')}
        journal = DailyProgress(self, player, plan, steps)
        if not player:
            self.log_info(self.tr('Account not verified. Results are available for this session only.'))
        if journal.retry:
            # The first failed action may be mail or the battle pass, both opened from the world HUD.
            self.ensure_main(time_out=180)
        tacet_farmed = self.farm_daily_waveplates(journal, schedule, need_stamina, used_stamina)
        if tacet_farmed:
            journal.run(CLAIM_DAILY, self.claim_daily, recover=True)
        if (not farm_all_nests and (daily_reward_ready or (advanced and tacet_farmed) or
                (cultivation_task and need_stamina and journal.wants(target) and cultivation_task.nest_result
                 and journal.steps[target] in (DONE, MET)))):
            journal.satisfied(nest_step)
        else:
            journal.run(nest_step, lambda: self.farm_daily_nests(farm_all_nests), recover=True)
        if not tacet_farmed:
            journal.run(CLAIM_DAILY, self.claim_daily, recover=True)
        journal.run(CLAIM_MAIL, self.claim_mail, recover=True)
        self.sleep(1)
        journal.run(CLAIM_PASS, self.claim_battle_pass, recover=True)
        self.run_additional_tasks(journal)
        if journal.steps[CLAIM_DAILY] in (DONE, MET):
            journal.run(USE_ECHO_BOX_FOR_DAILY, self.daily_echo_box)
        self.daily_summary = journal.summary()
        if self.daily_summary:
            self.log_info(self.tr('Daily task incomplete') + ' · ' + self.daily_summary, notify=True)
        else:
            self.log_info(self.tr('Daily Task Completed'), notify=True)

    def waveplate_steps(self, target):
        if target is not None:
            return {target: (target, None)}
        schedule = {}
        for index, key in enumerate(LIMITS):
            count = self.config.get(key, 0)
            if type(count) is not int or count < 0:
                raise ValueError(self.tr('Run counts must be non-negative integers.'))
            if count:
                schedule[key] = (self.support_tasks[index], count * (60, 40, 40)[index])
        remaining = self.config.get(REMAINDER, NO_REMAINDER)
        if remaining != NO_REMAINDER:
            if remaining not in self.support_tasks[:3]:
                raise ValueError(self.tr('Invalid Waveplate target.'))
            schedule[REMAINDER] = (remaining, float('inf'))
        return schedule

    def farm_daily_waveplates(self, journal, schedule, needed, used):
        tacet_farmed = False
        if journal.retry and any(journal.steps[k] == UNKNOWN for k in schedule):
            # An earlier claim could have changed the balance for every remaining target.
            return False
        for name, (target, limit) in schedule.items():
            if not needed:
                journal.satisfied(name)
                continue
            if not journal.wants(name):
                continue
            if name == REMAINDER and any(journal.steps[k] != DONE for k in schedule if k != REMAINDER):
                continue
            if (journal.retry or limit is not None) and not getattr(self, '_daily_stamina_known', False):
                journal.run(name, lambda: False)
                continue
            result = journal.run(name, lambda: self.farm_daily_target(target, used, limit), limit=limit, recover=True)
            if journal.steps[name] == UNKNOWN:
                break
            if target == self.support_tasks[0] and result and result != MET:
                tacet_farmed = True
            elif target == CULTIVATION_TARGET and journal.steps[name] == DONE:
                tacet_farmed = self.get_task_by_class(CultivationTask).tacet_spent > 0
            self.sleep(4)
        return tacet_farmed

    def farm_daily_target(self, target, used, limit):
        if target == CULTIVATION_TARGET:
            task = self.get_task_by_class(CultivationTask)
            spent = task.farm_cultivation(daily=True, used_stamina=used)
            if not spent and task.pending_materials():
                return False
            return spent or task.nest_result or MET
        cls, method = ((TacetTask, 'farm_tacet'), (ForgeryTask, 'farm_forgery'),
                       (SimulationTask, 'farm_simulation'))[self.support_tasks.index(target)]
        result = getattr(self.get_task_by_class(cls), method)(
            daily=limit is None, used_stamina=used if limit is None else 0, config=self.config)
        if not result:
            return MET if limit == float('inf') else False
        return result

    def farm_daily_nests(self, all_nests):
        task = self.get_task_by_class(NightmareNestTask)

        def farm():
            if all_nests:
                self.run_task_by_class(NightmareNestTask)
                return task.daily_result
            return task.run_capture_mode()

        if self.config.get(NESTS):
            with account_task_config(task, {NESTS: self.config[NESTS]}):
                return farm()
        return farm()

    def show_results(self):
        from src.gui.DailyDialogs import show_daily_results
        show_daily_results(self)

    def daily_echo_box(self):
        self._echo_box_result = False
        return self.complete_daily_with_echo_box() or self._echo_box_result

    def complete_daily_with_echo_box(self):
        """原日常领取完成后检查积分，必要时使用一个箱子，成功后复用原领取方法。

        不改变梦魇或体力流程；积分读不清、无箱子或开箱失败时继续后续日常。
        """
        completed = False
        try:
            self._echo_box_step(self.tr('Checking daily activity after claiming rewards'))
            self.open_daily()
            points = self._wait_for_daily_points()
            if points is None:
                self.log_info(self.tr('Could not read daily activity. No Echo box was used.'))
            elif points < 100:
                self.ensure_main()
                if self.use_one_echo_box():
                    self.ensure_main()
                    self.log_info(self.tr('Claiming daily rewards after using one Echo box'))
                    completed = self.claim_daily() in (True, MET)
            else:
                self._echo_box_result = MET
        except TaskDisabledException:
            raise
        except Exception as error:
            self.log_error(self.tr('Echo box daily completion failed; continuing daily tasks: {error}').format(
                error=error))
            self.screenshot('DailyEcho_box_failed')

        # 满分、读不清和无箱子时也可能停留在清单或背包，结束时恢复主界面。
        # 不使用 finally 恢复页面，确保手动停止后不再操作游戏。
        try:
            self.ensure_main()
        except TaskDisabledException:
            raise
        except Exception as error:
            self.log_error(self.tr('Could not return to the open world after the Echo box step: {error}').format(
                error=error))
            self.screenshot('DailyEcho_return_failed')
        return completed

    def validate_additional_tasks(self):
        validate_nests(self)
        if self.config.get(ADVANCED):
            self.waveplate_steps(None)
        additional_tasks = self.config.get(ADDITIONAL_TASKS) or []
        if TELEPORT_AND_FARM_4C_ECHO in additional_tasks:
            farm_echo_task = self.get_task_by_class(FarmEchoTask)
            if farm_echo_task.config.get('Teleport to Boss', 'No') == 'No':
                raise Exception(
                    self.tr(
                        'Teleport and Farm 4C Echo requires "Teleport to Boss" to be enabled in Farm Echo Task.'
                    )
                )
        if AUTO_FARM_NIGHTMARE_NEST in additional_tasks:
            nightmare_task = self.get_task_by_class(NightmareNestTask)
            if not (self.config.get(NESTS) or nightmare_task.config.get(NESTS) or nightmare_task.config.get('Which to Farm')):
                raise Exception(
                    self.tr(
                        'Auto Farm all Nightmare Nest requires at least one "Which to Farm" option.'
                    )
                )
        return True

    def leave_realm_after_login(self, time_out=20):
        """Leave a realm the game logged back into, so the daily starts in the open world.

        ensure_main() sends Esc while the game loads. In a realm that opens the "Leave now?" dialog,
        and right after a login the team HUD is still drawn behind it, so is_main() returns True
        while in_realm() cannot see the realm. The guidebook does not open there (#1802).
        """

        def in_open_world():
            if self.in_world():
                return True
            if self.in_realm():
                self.log_info('Daily Task started inside a realm, leaving it first')
                self.esc_world_confirm()
            elif self.find_one([Labels.confirm_btn_hcenter_vcenter, Labels.confirm_btn_highlight_hcenter_vcenter]):
                self.log_info('a dialog covers the HUD after login, closing it')
                self.back(after_sleep=2)
            return False

        if self.wait_until(in_open_world, time_out=time_out, raise_if_not_found=False) or self.in_world():
            return True
        self.log_info('Cannot confirm the open-world HUD')
        return False

    def run_additional_tasks(self, journal=None):
        additional_tasks = self.config.get(ADDITIONAL_TASKS) or []

        def farm_boss():
            self.log_info(self.tr('Daily task completed, start teleport to farm 4C echo'), notify=True)
            self.run_task_by_class(FarmEchoTask)
            return self.get_task_by_class(FarmEchoTask).daily_result if journal else True

        for name, operation in ((CHECK_WEEKLY_GARDEN, self.check_weekly_garden),
                                (MERGE_ECHO_IF_DISCARDED_OVER_1000, self.check_discarded_echo),
                                (TELEPORT_AND_FARM_4C_ECHO, farm_boss)):
            if name in additional_tasks:
                if journal:
                    journal.run(name, operation, risky=name == TELEPORT_AND_FARM_4C_ECHO)
                else:
                    operation()

    def check_weekly_garden(self):
        self.info_set('current task', 'check weekly garden')
        self.log_info(self.tr('check weekly garden'))
        try:
            garden_task = self.get_task_by_class(GardenTask)
            garden_task.open_garden_weekly_page()
            if garden_task.is_weekly_garden_completed():
                self.log_info(self.tr('weekly garden already completed'))
                return MET
            self.log_info(self.tr('weekly garden not completed, run GardenTask'))
            self.run_task_by_class(GardenTask)
        except TaskDisabledException:
            raise
        except Exception as e:
            self.log_error(self.tr('GardenTask Failed'), e)
            self.screenshot('GardenTask')
            self.ensure_main(time_out=180)
            return False

    def check_discarded_echo(self):
        self.info_set('current task', 'check discarded echo')
        self.log_info(self.tr('check discarded echo'))
        merge_echo_task = self.get_task_by_class(MergeEchoTask)
        old_notify_if_not_enough = merge_echo_task.notify_if_not_enough
        try:
            merge_echo_task.notify_if_not_enough = False
            self.run_task_by_class(MergeEchoTask)
            return merge_echo_task.daily_result
        except TaskDisabledException:
            raise
        except Exception as e:
            self.log_error(self.tr('MergeEchoTask Failed'), e)
            self.screenshot('MergeEchoTask')
            self.ensure_main(time_out=180)
            return False
        finally:
            merge_echo_task.notify_if_not_enough = old_notify_if_not_enough

    def claim_battle_pass(self):
        self.log_info(self.tr('battle pass'))
        self.send_key_down('alt')
        try:
            self.sleep(0.05)
            self.click_relative(0.86, 0.05)
        finally:
            self.send_key_up('alt')
        page = self.wait_ocr(match=[PODCAST, PODCAST_CLOSED], time_out=6, settle_time=.5)
        if not page:
            self.log_error(self.tr('can not battle pass, maybe ended'))
            result = False
        elif any(PODCAST_CLOSED.search(box.name) for box in page):
            result = MET
        else:
            result = self._claim_podcast_pages()
        self.ensure_main()
        return result

    def _claim_podcast_pages(self):
        claimed = False
        for tab, y in ((PODCAST_TASKS, .30), (PODCAST, .17)):
            self.click_relative(.04, y, after_sleep=1)
            if not self.wait_ocr(match=tab, time_out=4, settle_time=.3):
                return False
            buttons = self.wait_ocr(.45, .77, .98, .99, match=PODCAST_CLAIM, time_out=2) or []
            if len(buttons) != 1:
                return False
            mark_consumption()
            self.click_box(buttons[0], after_sleep=.3)
            receipt = self.wait_ocr(match=[ITEMS_RECEIVED, PODCAST_EXP, PODCAST_EMPTY, PODCAST_CLOSED], time_out=4)
            if not receipt:
                return False
            if any(ITEMS_RECEIVED.fullmatch(box.name) for box in receipt):
                claimed = True
                self.back(after_sleep=.5)
            elif any(PODCAST_EXP.search(box.name) for box in receipt):
                claimed = True
            if any(PODCAST_CLOSED.search(box.name) for box in receipt):
                break
        return True if claimed else MET

    def open_daily(self):
        self.log_info(self.tr('open_daily'))
        self.openF2Book("gray_book_quest")
        self.click(0.17, 0.12, after_sleep=1)
        progress = self.ocr(0.1, 0.1, 0.5, 0.75, match=re.compile(r'^(\d+)/180$'))
        if not progress:
            self.click(0.974, 0.6, after_sleep=1)
            progress = self.ocr(0.1, 0.1, 0.5, 0.75, match=re.compile(r'^(\d+)/180$'))
        if progress:
            current = int(progress[0].name.split('/')[0])
        else:
            current = 0
        self._daily_stamina_known = len(progress or []) == 1 and 0 <= current <= 180
        if self._daily_stamina_known and (self.config.get(ADVANCED) or self.config.get(RETRY)):
            self.next_frame()
            confirmation = self.ocr(0.1, 0.1, 0.5, 0.75, match=re.compile(r'^(\d+)/180$'))
            self._daily_stamina_known = (len(confirmation or []) == 1 and
                                         confirmation[0].name == progress[0].name)
        self.info_set('current daily progress', current)
        return current, self.get_total_daily_points() >= 100
        # 请注意：如果任务【累计消耗180点结晶波片】已完成，current 也可能为 0，因为翻页后也有可能识别不到已用体力。

    def get_total_daily_points(self):
        # 保留原有整数接口；开箱判断使用严格接口区分有效的 0 与识别失败。
        points = self._read_daily_points()
        points = points if points is not None else 0
        self.info_set('total daily points', points)
        return points

    def _read_daily_points(self):
        """只读取活跃度数字，不包含下方标题与里程碑；识别失败返回 None。"""
        boxes = self.ocr(0.175, 0.82, 0.285, 0.885,
                         match=re.compile(r'^\s*[0-9]{1,3}\s*$'), threshold=0.8)
        if boxes and len(boxes) == 1 and re.fullmatch(r'\s*[0-9]{1,3}\s*', boxes[0].name):
            return int(boxes[0].name.strip())
        return None

    def _wait_for_daily_points(self):
        """等待连续两帧一致，用元组保留有效的 0 点。"""
        previous = None

        def read_stable():
            nonlocal previous
            points = self._read_daily_points()
            result = (points,) if points is not None and points == previous else None
            previous = points
            return result

        result = self.wait_until(read_stable, time_out=5, settle_time=0)
        if result is not None:
            self.info_set('total daily points', result[0])
            return result[0]
        return None

    def claim_daily(self):
        self.info_set('current task', 'claim daily')
        self.openF2Book('gray_book_quest')
        self.click(0.17, 0.12, after_sleep=1)
        claims = self.ocr(.79, .18, .99, .81, match=DAILY_CLAIM)
        if claims:
            mark_consumption()
            self.click_box(min(claims, key=lambda box: box.y), after_sleep=1)
        points = self._wait_for_daily_points()
        if points is None or (claims and self.ocr(.79, .18, .99, .81, match=DAILY_CLAIM)):
            self.ensure_main(time_out=10)
            return False
        tier = min(5, points // 20)
        if not tier:
            self.ensure_main(time_out=10)
            return True if claims else MET
        # The first and last milestones are anchored to opposite sides of the HUD.
        scale = self.height / 720
        x = 331 * scale + (self.width - (331 + 94) * scale) * tier / 5
        y = self.height - 81 * scale
        state = self._milestone_state(x, y)
        if state != 'available':
            self.ensure_main(time_out=10)
            return (True if claims else MET) if state == 'claimed' else False
        mark_consumption()
        self.click(round(x), round(y), after_sleep=1)
        received = self.wait_ocr(.18, .07, .82, .97, match=ITEMS_RECEIVED, time_out=3, raise_if_not_found=False)
        confirmed = bool(received) or (self._read_daily_points() == points and self._milestone_state(x, y) == 'claimed')
        self.ensure_main(time_out=10)
        return confirmed

    def _milestone_state(self, x, y):
        # The same point on the check mark is yellow before claiming and grey afterwards.
        scale = self.height / 720
        previous = None
        for _ in range(2):
            frame = self.next_frame()
            if frame is None:
                return None
            pixel = frame[round(y - 6 * scale), round(x + scale), :3]
            state = next((label for label, color in (('claimed', (106, 105, 101)), ('available', (164, 231, 254)))
                          if all(abs(int(v) - target) <= 12 for v, target in zip(pixel, color))), None)
            if state is None or (previous is not None and state != previous):
                return None
            previous = state
        return previous

    def claim_mail(self):
        self.info_set('current task', 'claim mail')
        self.back(after_sleep=1.5)
        self.click(0.64, 0.95, after_sleep=1)
        boxes = self.wait_ocr(.01, .1, .94, .98, match=[MAIL_CLAIM, MAIL_EMPTY],
                              time_out=5, raise_if_not_found=False) or []
        if any(MAIL_EMPTY.search(box.name) for box in boxes):
            self.ensure_main(time_out=10)
            return MET
        claim = [box for box in boxes if MAIL_CLAIM.fullmatch(box.name)
                 and box.x < self.width * .35 and box.y > self.height * .75]
        if len(claim) != 1:
            self.ensure_main(time_out=10)
            return False
        mark_consumption()
        self.click_box(claim[0], after_sleep=.5)
        received = self.wait_ocr(.1, .05, .9, .98, match=[ITEMS_RECEIVED, MAIL_EMPTY],
                                 time_out=3, raise_if_not_found=False)
        self.ensure_main(time_out=10)
        return bool(received)


from ok import run_task
from config import config

if __name__ == "__main__":
    run_task(config, task=DailyTask, debug=True)

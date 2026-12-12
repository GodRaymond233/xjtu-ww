import re
import cv2
from dataclasses import dataclass

from ok import Logger
from src.task.BaseCombatTask import BaseCombatTask, CharRevivedException
from src.task.BaseWWTask import TEAM_SCREEN_FEATURES
from src.task.WWOneTimeTask import WWOneTimeTask
from src.task.NestSelection import NAMES, NESTS, NIGHTMARE, TACET, add_nest_settings, stable_rows, validate_nests
from src.task.account.DailyProgress import MET
from src.task.task_icons import task_icon

logger = Logger.get_logger(__name__)
TRAVEL_FEATURES = ['fast_travel_custom', 'gray_teleport', 'remove_custom']
CONFIRM_FEATURES = ['confirm_btn_hcenter_vcenter', 'confirm_btn_highlight_hcenter_vcenter']


@dataclass
class NestTarget:
    box: object
    cache_key: str


class NightmareNestTask(WWOneTimeTask, BaseCombatTask):
    max_nest_deaths = 3

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.default_config = {'_enabled': True}
        self.trigger_interval = 0.1
        self.target_enemy_time_out = 10
        self.name = "🌙 Nightmare Nest Task"
        self.icon = task_icon('nightmare')
        self.group_name = 'Daily Activities'
        self.group_icon = task_icon('category-daily')
        self.description = "Auto Farm all Nightmare Nest"
        self.support_schedule_task = True
        self.count_re = re.compile(r"(\d{1,2})/(\d{1,2})")
        self.queues = []
        self._capture_success = False
        self._capture_mode = False
        self._unreachable_nests = set()
        self._nest_deaths = {}
        self._nest_tab_of_current_nest = 'go_nest'
        self.default_config.update({'Which to Farm': ['Nightmare Purification', 'Tacet Discord Nest']})
        self.config_type['Which to Farm'] = {'type': "multi_selection",
                                             'options': ['Nightmare Purification', 'Tacet Discord Nest']}
        add_nest_settings(self)

    def run(self):
        return self._farm_nests(False)

    def run_capture_mode(self):
        return self._farm_nests(True)

    def _farm_nests(self, capture):
        self.daily_result = False
        self._capture_mode = capture
        self._capture_success = False
        self._unreachable_nests.clear()
        self._nest_deaths.clear()
        self._init_queue()
        WWOneTimeTask.run(self)
        self.ensure_main(time_out=30)
        self.log_info(self.tr('opened gray_book_boss'))
        attempted = False
        while nest := self.get_nest_to_go():
            attempted = True
            self.combat_nest(nest)
            if capture and self._capture_success:
                break
        self.ensure_main(time_out=30)
        if self._pending_nests and not (capture and self._capture_success):
            names = ', '.join(self.tr(name) for name in sorted(self._pending_nests))
            raise ValueError(self.tr('Could not verify the selected nests: {names}').format(names=names))
        if capture:
            self.daily_result = self._capture_success
        elif not self._unreachable_nests and self._categories_verified:
            self.daily_result = True if attempted else MET
        return self.daily_result

    def on_combat_check(self):
        if self._capture_mode:
            self.pick_f(handle_claim=False)
            if self.has_echo_notification():
                return self.reset_to_false(reason='echo captured')
        return True

    def has_echo_notification(self):
        if self.find_best_match_in_box(self.box_of_screen(0.078, 0.488, 0.094, 0.514),
                                       ['char_1_text', 'char_3_text'], 0.6,
                                       frame_processor=convert_image_to_negative):
            self._capture_success = True
        return self._capture_success

    def combat_nest(self, nest):
        target_box = nest.box if isinstance(nest, NestTarget) else nest
        self.click(target_box, after_sleep=2)
        feature = self.wait_feature(['fast_travel_custom', 'gray_teleport', 'remove_custom', *TEAM_SCREEN_FEATURES],
                                    time_out=10, settle_time=0.5, raise_if_not_found=True)
        is_team = feature.name in TEAM_SCREEN_FEATURES
        if is_team:
            self.click_team_challenge()
            self.wait_in_team_and_world(time_out=120)
        else:
            if not self._travel_to_nest_or_skip(nest):
                return
            self.sleep(1)
            while self.find_f_with_text():
                self.send_key('f', after_sleep=1)
                self.wait_in_team_and_world(time_out=40, raise_if_not_found=False)
            self.sleep(2)
            self.run_until(self.in_combat, 'w', time_out=10, running=False, target=True)
        wait_combat_time = 10
        while True:
            try:
                need_find = self.combat_once(wait_combat_time=wait_combat_time, target=True,
                                             raise_if_not_found=False)
            except CharRevivedException:
                if isinstance(nest, NestTarget):
                    deaths = self._nest_deaths.get(nest.cache_key, 0) + 1
                    self._nest_deaths[nest.cache_key] = deaths
                    if deaths >= self.max_nest_deaths:
                        self._unreachable_nests.add(nest.cache_key)
                        self.log_info(self.tr('nightmare nest: died {deaths} times, skip this run: {cache_key}').format(deaths=deaths, cache_key=nest.cache_key),
                                      notify=True)
                        return
                self.log_info(self.tr('nightmare nest: death recovered, re-enter from F2 book'))
                return
            captured_early = False
            if self._capture_mode:
                if self._capture_success or self.wait_until(self.has_echo_notification, time_out=3):
                    self.log_info(self.tr('Captured echo during combat, skipping search.'))
                    captured_early = True
            if not captured_early and need_find:
                self.sleep(3)
                if not self.walk_find_echo(time_out=5, backward_time=2.5):
                    dropped = self.yolo_find_echo(turn=True, use_color=False, time_out=30)[0]
                    logger.info(f'farm echo yolo find {dropped}')
                    if not dropped and not is_team:
                        # 保底：没有收取到声骸时，重新打开图鉴传送回当前聚落（传送点面朝金色声骸群），再搜索一次
                        self.log_info(self.tr('no echo collected, re-teleport to current nest as fallback'))
                        self.ensure_main(time_out=30)
                        self.openF2Book("gray_book_boss")
                        getattr(self, self._nest_tab_of_current_nest)()
                        self.sleep(1)
                        retry_box = self._relocate_nest(nest)
                        if not retry_box:
                            self.log_info(self.tr('Nest location could not be confirmed. Skipping the second teleport.'))
                            self.ensure_main(time_out=30)
                            return
                        self.click(retry_box, after_sleep=2)
                        if self.wait_feature(TRAVEL_FEATURES, time_out=5, settle_time=0.5,
                                            raise_if_not_found=False) and self._travel_to_nest_or_skip(nest):
                            self.sleep(2)
                            self.run_until(lambda: False, 'w', time_out=2, running=True)
                            if not self.walk_find_echo(time_out=5, backward_time=2.5):
                                dropped = self.yolo_find_echo(turn=True, use_color=False, time_out=30)[0]
                                logger.info(f'farm echo yolo find after re-teleport {dropped}')
                            else:
                                dropped = True
                                self.log_info(self.tr('farm echo walk find true after re-teleport'))
                else:
                    dropped = True
                    self.log_info(self.tr('farm echo walk find true'))
                self._capture_success = dropped
            if not self._should_continue_combat_after_pickup():
                break
            self.log_info(self.tr('nightmare nest: combat detected after pickup'))
            wait_combat_time = 1
        # 与刷全部一致：退本后再结束 combat_nest，避免还在巢穴内回 Daily/开书
        if is_team:
            self.esc_world_confirm()
        self.sleep(1)

    def _should_continue_combat_after_pickup(self):
        return not self._capture_mode and self.wait_combat(
            target=True, time_out=3, raise_if_not_found=False)

    def _travel_to_nest_or_skip(self, nest):
        travel = self.wait_until(self._find_travel_button, raise_if_not_found=False, time_out=1)
        if travel:
            self.click(travel, after_sleep=1)
            if confirm := self._find_first_feature(CONFIRM_FEATURES, threshold=0.6):
                self.click(confirm, after_sleep=1)

        button_still_visible = travel and self.find_one(travel.name, threshold=0.7)
        if travel and not button_still_visible and self.wait_in_team_and_world(
                time_out=120, raise_if_not_found=False):
            return True

        if isinstance(nest, NestTarget):
            self._unreachable_nests.add(nest.cache_key)
            self.log_info(self.tr('nightmare nest unreachable, skip this run: {cache_key}').format(cache_key=nest.cache_key))
        else:
            self.log_info(self.tr('nightmare nest unreachable, skip this run'))
        self.back(after_sleep=1)
        return False

    def _find_travel_button(self):
        return self._find_first_feature(TRAVEL_FEATURES, threshold=0.7)

    def _find_first_feature(self, feature_names, threshold):
        for feature_name in feature_names:
            if feature := self.find_one(feature_name, threshold=threshold):
                return feature

    def get_nest_to_go(self):
        self.openF2Book("gray_book_boss")

        while self.queues:
            self.queues[0]()
            if nest := self.find_nest():
                if not self.config.get(NESTS):
                    visits = self._previous_visits.get(nest.cache_key, 0) + 1
                    if visits > self.max_nest_deaths:
                        self._unreachable_nests.add(nest.cache_key)
                        continue
                    self._previous_visits[nest.cache_key] = visits
                self._nest_tab_of_current_nest = self.queues[0].__name__
                return nest
            self.queues.pop(0)

    def _init_queue(self):
        validate_nests(self)
        self._pending_nests = set(self.config.get(NESTS, []))
        self._previous_visits = {}
        self._categories_verified = True
        quests = self.config.get('Which to Farm') or ['Nightmare Purification', 'Tacet Discord Nest']
        actions = []
        if (self._pending_nests & TACET if self._pending_nests else 'Tacet Discord Nest' in quests):
            actions.append(self.go_nest)
            actions.append(self.go_nest_scroll)
        if (self._pending_nests & NIGHTMARE if self._pending_nests else 'Nightmare Purification' in quests):
            actions.append(self.go_nightmare)
            actions.append(self.go_nightmare_scroll)
        self.queues = actions

    def go_nightmare(self):
        self.open_boss_book('mengyan')
        self.log_info(self.tr('go nightmare'))

    def go_nightmare_scroll(self):
        self.open_boss_book('mengyan')
        self.click(3737 / 3840, 0.54, after_sleep=1)
        self.log_info(self.tr('go nightmare scroll'))

    def go_nest(self):
        self.open_boss_book('canxiang')

    def go_nest_scroll(self):
        self.open_boss_book('canxiang')
        self.click(0.9730, 0.8806, after_sleep=1)

    def _relocate_nest(self, nest):
        if not isinstance(nest, NestTarget):
            return None
        if nest.cache_key in NAMES:
            return next((button for name, _, _, button in stable_rows(self) if name == nest.cache_key), None)
        candidate = self.find_nest()
        if candidate and candidate.cache_key == nest.cache_key:
            return candidate.box

    def _find_selected_nest(self):
        allowed = TACET if self.queues[0].__name__.startswith('go_nest') else NIGHTMARE
        for name, current, total, button in stable_rows(self):
            if name not in self._pending_nests or name not in allowed or name in self._unreachable_nests:
                continue
            self.info_set(self.tr(name), f'{current}/{total}')
            if current == total:
                self._pending_nests.remove(name)
                continue
            previous, visits = self._previous_visits.get(name, (None, 0))
            visits = visits + 1 if previous == current else 1
            if visits > self.max_nest_deaths:
                self._unreachable_nests.add(name)
                continue
            self._previous_visits[name] = (current, visits)
            return NestTarget(button, name)

    def find_nest(self):
        if getattr(self, 'config', None) and self.config.get(NESTS):
            return self._find_selected_nest()
        counts = self.ocr(0.35, 0.25, 1, 0.96, match=self.count_re)
        progress = []
        for count_box in counts or []:
            for match in re.finditer(self.count_re, count_box.name):
                numerator, denominator = match.groups()
                if denominator not in ('24', '36', '48', '41'):
                    continue
                progress.append(numerator == denominator)
                if numerator == '0':
                    cache_key = self._make_nest_cache_key(count_box, denominator)
                    if cache_key in self._unreachable_nests:
                        self.log_info(self.tr('skip cached unreachable nightmare nest: {cache_key}').format(cache_key=cache_key))
                        continue
                    self.log_info(self.tr('{count_box} is not complete').format(count_box=count_box))
                    count_box.x = self.width_of_screen(0.9)
                    count_box.y -= count_box.height * 0.9
                    count_box.height = 1
                    count_box.width = 1
                    return NestTarget(count_box, cache_key)
        if not progress or not all(progress):
            self._categories_verified = False

    def _make_nest_cache_key(self, count_box, denominator):
        action_name = self.queues[0].__name__ if self.queues else 'unknown'
        screen_height = max(self.height_of_screen(1), 1)
        row_y = (count_box.y + count_box.height / 2) / screen_height
        row_slot = round(row_y / 0.02)
        # 使用粗粒度行槽位，避免 OCR 坐标轻微抖动导致同一目标被重复点击。
        return f'{action_name}:{denominator}:{row_slot}'


def convert_image_to_negative(img):
    to_gray = False
    _mat = img
    if len(_mat.shape) == 3:
        to_gray = True
        _mat = cv2.cvtColor(_mat, cv2.COLOR_BGR2GRAY)
    _, _mat = cv2.threshold(_mat, 80, 255, cv2.THRESH_BINARY)
    _mat = cv2.bitwise_not(_mat)
    if to_gray:
        _mat = cv2.cvtColor(_mat, cv2.COLOR_GRAY2BGR)
    return _mat


from ok import run_task
from config import config

if __name__ == "__main__":
    run_task(config, task=NightmareNestTask, debug=True)

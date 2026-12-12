"""Shared execution boundaries for the three endgame modes."""
import time
from pathlib import Path

import cv2
from ok import Logger, og

from src.endgame.characters import DUAL_MODES, member_zh
from src.endgame.formation import mode_icon_point, mode_selected_side
from src.task.BaseCombatTask import BaseCombatTask
from src.task.WWOneTimeTask import WWOneTimeTask

logger = Logger.get_logger(__name__)


class EndgameTask(WWOneTimeTask, BaseCombatTask):
    CONFIG_REHEARSAL = '只编队不开打'
    CONFIG_SHOTS = '存过程截图'
    rehearsal = True
    endgame_orders = ()

    def run(self):
        if self.game_lang != 'zh_CN' or not self.height or abs(self.width / self.height - 16 / 9) > .01:
            raise ValueError(self.tr('Endgame requires Simplified Chinese and 16:9.'))
        # Editing a setting while an instance is running must never turn rehearsal into a challenge.
        self.rehearsal = self.config.get(self.CONFIG_REHEARSAL) is not False
        WWOneTimeTask.run(self)
        self.results = []
        try:
            self.run_endgame()
        finally:
            self.report()

    def capture(self, tag):
        if self.config.get(self.CONFIG_SHOTS) is not True:
            return
        frame = self.frame
        if frame is None:
            return
        # Omit the UID strip, including in failed recognition samples.
        frame = frame[:int(frame.shape[0] * .96)]
        try:
            directory = Path(og.config.get('screenshots_folder') or 'screenshots') / self.mode
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / f'{time.strftime("%Y%m%d_%H%M%S")}_{tag}.png'
            ok, data = cv2.imencode('.png', frame)
            if ok:
                data.tofile(str(path))
                return str(path)
        except (cv2.error, OSError) as error:
            logger.warning(f'Cannot save {self.mode} screenshot: {error}')

    def challenge_button(self, box, pattern, name):
        if self.rehearsal:
            return False
        buttons = self.ocr(*box, match=pattern, name=name)
        if not buttons or len(buttons) != 1:
            return False
        self.click_box(buttons[0], after_sleep=2)
        return True

    def apply_modes(self, wanted):
        """仅在已打开的模态面板内切换。停止或异常时直接交还界面。"""
        for slot, name, mode in wanted:
            for attempt in range(3):
                if self.read_mode(slot, DUAL_MODES.get(name, (mode,))) == mode:
                    self.log_info(f'{member_zh(name)}用{mode}模态')
                    break
                side = mode_selected_side(self.next_frame(), slot)
                target = 1 - side if side is not None else attempt % 2
                self.click_ref(*mode_icon_point(slot, target), after_sleep=1.0)
            else:
                return False, f'{member_zh(name)}没切到{mode}模态'
        return True, ''

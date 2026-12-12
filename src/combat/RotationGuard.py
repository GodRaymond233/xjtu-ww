"""Observe task-generated inputs and interrupt stalled built-in rotations cooperatively."""
import time

from ok import Logger, TaskDisabledException
from src.combat.Review import reviews

logger = Logger.get_logger(__name__)


class RotationInterrupted(Exception):
    pass


class RotationTimeout(RotationInterrupted):
    pass


class RotationGuard:
    combat_review = None
    _watch = None
    _held = None
    _next_party_probe = 0
    _party_candidate = None
    _longest_turn = 30

    def _guard_rotation(self):
        watch = self._watch
        if watch is None:
            return
        char, start, paused_at = watch
        if getattr(self.executor, 'pause_start', None) != paused_at:
            self._watch = (char, time.time(), getattr(self.executor, 'pause_start', None))
            return
        if time.time() - start < self._longest_turn or self.in_liberation:
            return
        if self.time_elapsed_accounting_for_freeze(start, intro_motion_freeze=True) >= self._longest_turn:
            raise RotationTimeout()

    def next_frame(self):
        frame = super().next_frame()
        if self._watch is not None:
            self._guard_rotation()
        return frame

    def _release_rotation_inputs(self):
        held, self._held = self._held, None
        for kind, key in held or ():
            try:
                if kind == 'mouse':
                    self.executor.interaction.mouse_up(key=key)
                else:
                    self.executor.interaction.send_key_up(key)
            except Exception as error:
                logger.warning(f'Could not release held {kind}: {error}')

    def send_key_down(self, key, after_sleep=0):
        super().send_key_down(key)
        if self._held is not None:
            self._held.add(('key', self.validate_key(key)))
        if after_sleep > 0:
            self.sleep(after_sleep)

    def send_key_up(self, key, after_sleep=0):
        super().send_key_up(key)
        if self._held is not None:
            self._held.discard(('key', self.validate_key(key)))
        if after_sleep > 0:
            self.sleep(after_sleep)

    def mouse_down(self, x=-1, y=-1, name=None, key='left'):
        super().mouse_down(x, y, name, key)
        if self._held is not None:
            self._held.add(('mouse', key))
        if self.combat_review:
            self.combat_review.record('hold', self.combat_review.last_slot)

    def mouse_up(self, name=None, key='left'):
        super().mouse_up(name, key)
        if self._held is not None:
            self._held.discard(('mouse', key))

    def send_key(self, key, down_time=.02, interval=-1, after_sleep=0):
        sent = super().send_key(key, down_time, interval, after_sleep)
        run = self.combat_review
        if sent and run:
            for skill in ('Resonance', 'Echo', 'Liberation'):
                if key == self.key_config.get(skill + ' Key'):
                    run.record(skill.lower(), run.last_slot)
                    break
        return sent

    def click(self, x=-1, y=-1, *args, **kwargs):
        result = super().click(x, y, *args, **kwargs)
        if self.combat_review and x == y == -1 and result is not False:
            self.combat_review.record('attack', self.combat_review.last_slot)
        return result

    def perform_current(self, char):
        if char is None:
            self.raise_not_in_combat('no active character')
            return
        reviews.begin(self)
        if self.combat_review:
            self.combat_review.record('actor', char.index)
        self._held = set()
        native = type(char).__module__.startswith('src.char.') and getattr(self, 'rotation_status', '') == 'builtin'
        if native:
            self._watch = (char, time.time(), getattr(getattr(self, 'executor', None), 'pause_start', None))
        try:
            self.check_team_changed()
            try:
                char.perform()
            except RotationTimeout:
                self._watch = None
                self._release_rotation_inputs()
                self.skip_combat_check = False
                logger.warning(f'Rotation timeout: {char}')
                if self.combat_review:
                    self.combat_review.record('timeout', char.index)
                if self.get_current_char() is char and self.in_combat():
                    self.switch_next_char(char)
        except TaskDisabledException:
            reviews.finish(self, 'cancelled')
            raise
        except BaseException as error:
            from src.task.BaseCombatTask import NotInCombatException, CharDeadException, TeamChangedException
            if isinstance(error, TeamChangedException):
                reviews.finish(self, 'team_changed')
            elif isinstance(error, CharDeadException):
                reviews.finish(self, 'fallen')
            elif not isinstance(error, NotInCombatException):
                reviews.finish(self, 'interrupted')
            raise
        finally:
            self._watch = None
            self._release_rotation_inputs()

    def check_team_changed(self):
        if not getattr(self, 'auto_refresh_team', False) or not getattr(self, '_in_combat', False) or self.in_liberation:
            return
        now = time.monotonic()
        if now < self._next_party_probe:
            return
        self._next_party_probe = now + 1.5
        in_team, _, count = self.in_team()
        if not in_team or count != len(self.chars):
            self._party_candidate = None
            return
        from src.char.CharFactory import char_dict, char_names, _find_registered_char
        candidate = []
        for i, old in enumerate(self.chars):
            box = self.get_box_by_name(f'box_char_{i + 1}')
            name = getattr(old, 'char_name', None)
            if name in char_dict and _find_registered_char(self, box, char_dict[name]):
                continue
            best = self.find_best_match_in_box(box, char_names, threshold=.84)
            if best and char_dict[best.name]['canonical_name'] != name:
                candidate.append((i, char_dict[best.name]['canonical_name']))
        if not candidate:
            self._party_candidate = None
            return
        if self._party_candidate != candidate:
            self._party_candidate = candidate
            self._next_party_probe = now + .25
            return
        from src.task.BaseCombatTask import TeamChangedException
        self._party_candidate = None
        self.chars = [None, None, None]
        self.cds = {}
        self.freeze_durations = []
        self.reset_to_false('party changed')
        self.rotation_status = 'unconfirmed'
        self.rotation_id = None
        self.rotation_title = ''
        raise TeamChangedException('Party changed on consecutive frames')

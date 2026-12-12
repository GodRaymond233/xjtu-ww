"""Daily step journal shared by the one-time task and both account runners."""
import hashlib
import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ok import TaskDisabledException
from ok.util.config import Config
from src.task.account.MultiAccountConfigStore import MultiAccountConfigStore

DONE, MET, SKIPPED, FAILED, UNKNOWN = 'completed', 'satisfied', 'not_run', 'failed', 'unconfirmed'
STATUS = {DONE: 'Completed', MET: 'Already satisfied', SKIPPED: 'Not run', FAILED: 'Failed',
          UNKNOWN: 'Needs verification'}
RETRY = 'Retry failed steps only'
ADVANCED = 'Allocate Waveplates by runs'
LIMITS = ('Tacet runs', 'Forgery runs', 'Simulation runs')
REMAINDER = 'Remaining Waveplates'
NO_REMAINDER = 'Keep remaining Waveplates'
_account = ContextVar('daily_account', default=None)
_current = ContextVar('daily_progress', default=None)


def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def account_digest(key):
    return _digest('login:' + key)


@contextmanager
def daily_account(key):
    token = _account.set(account_digest(key))
    try:
        yield
    finally:
        _account.reset(token)


def identify_player(task):
    if _account.get():
        return _account.get()
    if not getattr(task, 'executor', None):
        return None
    # Read the UID only while the open-world HUD is visible. Only a digest is persisted.
    try:
        previous = None
        for _ in range(2):
            task.next_frame()
            boxes = task.ocr(.865, .969, 1, 1, threshold=.85)
            digits = re.findall(r'(?<!\d)\d{9,10}(?!\d)', ''.join(b.name for b in boxes))
            if len(digits) != 1:
                return None
            if previous == digits[0]:
                return _digest('uid:' + previous)
            previous = digits[0]
    except TaskDisabledException:
        raise
    except Exception:
        return None
    return None


def mark_consumption():
    journal = _current.get()
    if journal:
        journal.check_day()
        journal.mark(UNKNOWN)


def waveplate_budget():
    return _current.get()


def _day():
    # The Chinese server resets at 04:00 UTC+8.
    return (datetime.now(timezone.utc) + timedelta(hours=4)).date().isoformat()


class DailyProgress:
    def __init__(self, task, player, plan, steps):
        self.task = task
        self.key = player
        self.retry = task.config.get(RETRY) is True
        self.day = _day()
        self.plan = _digest(json.dumps(plan, sort_keys=True, ensure_ascii=False))
        self.path = results_folder(task) / (player + '.json') if player else None
        self.steps = {name: SKIPPED for name in steps}
        self.initial = {}
        self.active = None
        self.limit = None
        self.spent = 0
        if self.retry:
            if not self.path or not self.path.is_file():
                raise ValueError(task.tr('No verified daily record for this account.'))
            stored = json.loads(self.path.read_text(encoding='utf-8'))
            if (not isinstance(stored, dict) or stored.get('day') != self.day or stored.get('plan') != self.plan
                    or stored.get('player') != self.key or not isinstance(stored.get('steps'), dict)
                    or set(stored['steps']) != set(self.steps) or any(v not in STATUS for v in stored['steps'].values())):
                raise ValueError(task.tr('The account, reset day or daily settings changed. Retry cancelled.'))
            self.steps = stored['steps']
            self.initial = dict(self.steps)
        task.daily_steps = self.steps
        task.daily_day = self.day
        task.daily_player = player
        self.save()

    def check_day(self):
        if _day() != self.day:
            raise ValueError(self.task.tr('Daily reset detected. Start a new daily run.'))

    def save(self):
        if self.path:
            MultiAccountConfigStore._write_json(self.path, {
                'day': self.day, 'player': self.key, 'plan': self.plan, 'steps': self.steps,
            })
        if getattr(self.task, 'info', None) is not None:
            for name, state in self.steps.items():
                self.task.info[self.task.tr(name)] = self.task.tr(STATUS[state])

    def mark(self, state):
        if self.steps[self.active] != state:
            self.steps[self.active] = state
            self.save()

    def wants(self, name):
        return name in self.steps and (not self.retry or self.initial.get(name) == FAILED)

    def satisfied(self, name):
        if self.wants(name):
            self.active = name
            self.mark(MET)

    def run(self, name, operation, *, risky=False, recover=False, limit=None):
        if not self.wants(name):
            return
        self.check_day()
        self.active = name
        self.limit, self.spent = limit, 0
        self.mark(UNKNOWN if risky else FAILED)
        token = _current.set(self)
        try:
            value = operation()
            if value is None and self.steps[name] == UNKNOWN and not self.spent:
                return UNKNOWN
            if value == UNKNOWN or value is False:
                self.mark(UNKNOWN if value == UNKNOWN or self.steps[name] == UNKNOWN else FAILED)
            elif limit is not None and limit != float('inf') and self.spent != limit:
                self.mark(UNKNOWN if self.spent else FAILED)
            else:
                self.mark(MET if value == MET else DONE)
            return value
        except TaskDisabledException:
            raise
        except Exception as error:
            if not recover:
                raise
            self.task.log_error(self.task.tr('Daily step failed') + ' · ' + self.task.tr(name), error)
            self.task.ensure_main(time_out=180)
            if not self.task.leave_realm_after_login():
                raise RuntimeError(self.task.tr('Could not verify the open world. Remaining steps stopped.')) from error
        finally:
            self.limit = None
            _current.reset(token)

    def summary(self):
        return ' · '.join(f'{self.task.tr(k)} ({self.task.tr(STATUS[v])})'
                          for k, v in self.steps.items() if v not in (DONE, MET))


def results_folder(task):
    folder = getattr(getattr(task, 'executor', None), 'config_folder', None)
    return Path(folder or Config.config_folder) / 'daily_results'


def daily_records(task, account=None):
    key = account_digest(account) if account is not None else None
    seen = set()
    if getattr(task, 'daily_steps', None) and (not key or task.daily_player == key):
        seen.add(task.daily_player)
        yield task.daily_player, task.daily_day, dict(task.daily_steps)
    for path in sorted(results_folder(task).glob((key or '*') + '.json'), key=lambda p: p.stat().st_mtime, reverse=True):
        if path.stem in seen or not re.fullmatch('[a-f0-9]{64}', path.stem):
            continue
        try:
            record = json.loads(path.read_text(encoding='utf-8'))
            if record['player'] == path.stem and all(s in STATUS for s in record['steps'].values()):
                yield path.stem, record['day'], record['steps']
        except (OSError, ValueError, AttributeError, KeyError, TypeError):
            continue

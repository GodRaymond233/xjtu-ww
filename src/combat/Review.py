"""Bounded, session-only combat observations. No keyboard listener or log scraping."""
import json
import re
import time
from collections import deque
from datetime import datetime
from itertools import zip_longest
from threading import Lock
from zipfile import ZipFile, ZIP_DEFLATED


def capture_name(task):
    capture = getattr(getattr(getattr(task, 'executor', None), 'device_manager', None), 'capture_method', None)
    if capture is None:
        return '?'
    name = type(capture).__name__
    if getattr(capture, 'hdr', False) is True:
        name += ' HDR'
    return name


def party(task):
    from src.char.CharFactory import char_dict
    return tuple(char_dict[c.char_name]['cls'].__name__ if c and getattr(c, 'char_name', None) in char_dict
                 and not getattr(c, '_workshop_portrait_missing', False) else '?' for c in task.chars)


def hud_preview(frame):
    """Keep just the skill strip above the UID and the central encounter timer."""
    if frame is None or frame.ndim != 3:
        return None
    import cv2
    import numpy as np
    height, width = frame.shape[:2]
    if height < 360 or abs(width / height - 16 / 9) > .01:
        return None
    strips = [frame[int(y * height):int((y + .1) * height), int(x * width):int((x + .2) * width), :3]
              for x, y in ((.4, .07), (.79, .84))]
    image = np.concatenate([cv2.resize(a, (384, 108)) for a in strips])
    ok, encoded = cv2.imencode('.png', image)
    return encoded.tobytes() if ok else None


class CombatRun:
    MAX_EVENTS = 4096

    def __init__(self, task):
        self.team = party(task)
        self.capture = capture_name(task)
        self.mode = getattr(task, 'rotation_status', 'unconfirmed')
        self.rotation = getattr(task, 'rotation_id', None)
        self.title = getattr(task, 'rotation_title', '')
        self.label = datetime.now().strftime('%H:%M:%S')
        self.started = time.monotonic()
        self.events = []
        self.duration = self.longest_gap = self.last_action = 0
        self.last_slot = self.requested = None
        self.active_since = self.request_count = self.relocks = 0
        self.latencies = []
        self.field = [0] * len(self.team)
        self.readings = {}
        self.outcome = 'running'
        self.preview = None
        self.truncated = False
        self.discarded = False

    def elapsed(self):
        return round(time.monotonic() - self.started, 3)

    def record(self, event, slot=None, value=None):
        if self.discarded:
            return
        now = self.elapsed()
        if event in ('attack', 'resonance', 'echo', 'liberation', 'switch', 'hold'):
            self.longest_gap = max(self.longest_gap, round(now - self.last_action, 3))
            self.last_action = now
        if event in ('cd', 'concerto', 'attack'):
            sample = self.readings.get((event, slot))
            if sample and (now - sample[0] < .25 or (sample[1] == value and event != 'attack')):
                return
            self.readings[event, slot] = (now, value)
        if event == 'request':
            self.request_count += 1
            self.requested = (slot, now)
        if event == 'relock':
            self.relocks += 1
        if event in ('actor', 'switch', 'end'):
            if event == 'actor' and self.last_slot == slot:
                return
            if self.last_slot is not None and 0 <= self.last_slot < len(self.field):
                self.field[self.last_slot] += now - self.active_since
            self.last_slot, self.active_since = slot, now
            if event == 'switch' and self.requested and slot == self.requested[0]:
                value = round(now - self.requested[1], 3)
                if len(self.latencies) < self.MAX_EVENTS:
                    self.latencies.append(value)
                self.requested = None
        if len(self.events) >= self.MAX_EVENTS - 1 and event != 'end':
            self.truncated = True
            return
        self.events.append((now, event, slot, value))

    def finish(self, outcome):
        self.record('end', value=outcome)
        self.duration = self.events[-1][0]
        self.longest_gap = max(self.longest_gap, round(self.duration - self.last_action, 3))
        self.outcome = outcome

    def export(self, path, image=False):
        # Titles, authors, paths, account data, absolute time and application logs stay out.
        payload = dict(version=1, team=self.team, capture=self.capture, mode=self.mode,
                       rotation=self.rotation if re.fullmatch('[0-9a-f]{64}', self.rotation or '') else None,
                       duration=self.duration, field=[round(x, 3) for x in self.field], outcome=self.outcome,
                       switch_requests=self.request_count, switches=len(self.latencies), relocks=self.relocks,
                       longest_input_gap=self.longest_gap, truncated=self.truncated, events=self.events)
        with ZipFile(path, 'w', compression=ZIP_DEFLATED) as archive:
            archive.writestr('combat.json', json.dumps(payload, ensure_ascii=False, indent=2))
            if image and self.preview:
                archive.writestr('hud.png', self.preview)


def first_difference(left, right):
    def actions(run):
        for when, event, slot, value in run.events:
            if event in ('request', 'switch', 'actor', 'resonance', 'liberation', 'echo', 'relock', 'timeout'):
                yield when, event, run.team[slot] if slot is not None else '', value if event in ('request', 'switch') else None

    for a, b in zip_longest(actions(left), actions(right)):
        if not a or not b or a[1:3] != b[1:3] or abs((a[3] or 0) - (b[3] or 0)) >= .25:
            return a, b
    return None


class ReviewHistory:
    def __init__(self):
        self.enabled = self.images = False
        self.history = deque(maxlen=20)
        self.lock = Lock()
        self.active = None
        self.live_task = None

    def stop(self):
        with self.lock:
            self.enabled = False
            if self.active:
                self.active.discarded = True
                self.active.preview = None

    def clear(self):
        with self.lock:
            if self.active:
                self.active.discarded = True
                self.active.preview = None
            self.history.clear()

    def completed(self):
        with self.lock:
            return list(self.history)

    def begin(self, task):
        # A daily or account runner stays current while a nested task fights.
        self.live_task = task
        if self.enabled and getattr(task, 'combat_review', None) is None:
            run = CombatRun(task)
            with self.lock:
                if not self.enabled:
                    return
                self.active = task.combat_review = run
            if self.images:
                try:
                    frame = task.executor.nullable_frame()
                    preview = hud_preview(frame)
                    with self.lock:
                        if self.images and run is self.active and not run.discarded:
                            run.preview = preview
                except Exception:
                    run.preview = None

    def finish(self, task, outcome):
        if self.live_task is task:
            self.live_task = None
        run = getattr(task, 'combat_review', None)
        if run is None:
            return
        task.combat_review = None
        with self.lock:
            if run is self.active:
                self.active = None
            if self.enabled and not run.discarded:
                run.finish(outcome)
                self.history.appendleft(run)


reviews = ReviewHistory()

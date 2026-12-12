from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QFileDialog, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ok.ui.qt.kit.buttons import Button
from ok.ui.qt.kit.feedback import show_toast
from ok.ui.qt.kit.icons import icon
from ok.ui.qt.kit.inputs import ComboBox
from ok.ui.qt.widget.CustomTab import CustomTab

from src.char.CustomCharLoader import get_english_char_name
from src.combat.Review import first_difference, reviews


EVENTS = {'actor': 'On field', 'switch': 'Switch confirmed', 'request': 'Switch requested',
          'choice': 'Switch decision', 'resonance': 'Resonance', 'liberation': 'Liberation', 'echo': 'Echo',
          'attack': 'Attack', 'hold': 'Hold', 'concerto': 'Concerto', 'cd': 'Cooldowns',
          'timeout': 'Rotation timeout', 'relock': 'Retarget', 'end': 'End'}
MODES = {'builtin': 'Built in', 'import': 'Imported', 'fallback': 'Loading failed · using built-in code',
         'unconfirmed': 'Team not confirmed'}
OUTCOMES = {'ended': 'Ended', 'interrupted': 'Interrupted', 'team_changed': 'Team changed',
            'cancelled': 'Cancelled', 'fallen': 'Character down'}
REASONS = {
    'healer_lockout_fallback': 'Healer available first',
    'no_candidate_above_no_priority': 'No eligible switch',
    'off_field_timeout': 'Long time off field',
    'intro_role_order_main_sub_healer': 'Intro by role priority',
    'support_chain_limit_return_to_main_dps': 'Support switch limit reached',
    'lowest_support_buff_remaining': 'Shortest remaining support buff',
    'support_buffs_active_return_to_main_dps': 'Buffs active, return to main DPS',
    'fallback_role_order': 'Role priority',
}


def _label(text=''):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(Qt.PlainText)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return label


class CombatReviewTab(CustomTab):
    @property
    def name(self):
        return self.tr('Combat review')

    @property
    def icon(self):
        return icon('history')

    def __init__(self):
        super().__init__()
        self.runs = []
        controls = QWidget()
        layout = QVBoxLayout(controls)
        self.live = _label()
        layout.addWidget(self.live)
        row = QHBoxLayout()
        self.enable = QCheckBox(self.tr('Record combat events this session'))
        self.capture = QCheckBox(self.tr('Include timer and skills preview'))
        self.enable.setChecked(reviews.enabled)
        self.capture.setChecked(reviews.images)
        self.enable.toggled.connect(self._toggle)
        self.capture.toggled.connect(self._toggle)
        self._toggle()
        row.addWidget(self.enable)
        row.addWidget(self.capture)
        row.addStretch()
        clear = Button(self.tr('Clear history'), icon='trash')
        clear.clicked.connect(self._clear)
        row.addWidget(clear)
        layout.addLayout(row)
        layout.addWidget(_label(self.tr('Keeps the last 20 fights in memory. No automatic uploads. Times include animations and pauses.')))
        self.add_card(self.tr('Live combat'), controls)
        summary = QWidget()
        grid = QGridLayout(summary)
        self.primary, self.reference = ComboBox(), ComboBox()
        for i, box in enumerate((self.primary, self.reference)):
            grid.addWidget(box, 0, i)
            grid.setColumnStretch(i, 1)
            box.currentIndexChanged.connect(self._show_runs)
        self.details = [_label(), _label()]
        for i, label in enumerate(self.details):
            grid.addWidget(label, 1, i)
        self.diff = _label()
        grid.addWidget(self.diff, 2, 0, 1, 2)
        self.add_card(self.tr('Compare fights'), summary)
        events = QWidget()
        layout = QVBoxLayout(events)
        self.table = QTableWidget(0, 4)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().hide()
        self.table.setHorizontalHeaderLabels([self.tr(k) for k in ('Time', 'Character', 'Event', 'Details')])
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.setColumnWidth(1, 170)
        self.table.setColumnWidth(2, 185)
        self.table.setFixedHeight(265)
        layout.addWidget(self.table)
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.image)
        row = QHBoxLayout()
        self.include = QCheckBox(self.tr('Add the displayed image to the ZIP'))
        row.addWidget(self.include)
        row.addStretch()
        self.export = Button(self.tr('Export selected fight'), icon='download', variant='primary')
        self.export.clicked.connect(self._export)
        row.addWidget(self.export)
        layout.addLayout(row)
        layout.addWidget(_label(self.tr('The ZIP contains the selected events and metrics. Names of accounts, paths, scripts and other fights are excluded.')))
        self.add_card(self.tr('Event preview'), events)
        self.timer = QTimer(self)
        self.timer.setInterval(800)
        self.timer.timeout.connect(self._refresh)
        self._refresh(force=True)

    def showEvent(self, event):
        super().showEvent(event)
        self._refresh()
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def _toggle(self):
        if self.enable.isChecked():
            reviews.enabled = True
        else:
            reviews.stop()
        self.capture.setEnabled(reviews.enabled)
        reviews.images = reviews.enabled and self.capture.isChecked()

    def _clear(self):
        reviews.clear()
        self._refresh(force=True)

    def _refresh(self, force=False):
        task = reviews.live_task or getattr(self.executor, 'current_task', None)
        live = getattr(task, '_last_rotation_label', '') if getattr(task, '_in_combat', False) else ''
        self.live.setText(live or self.tr('Waiting for combat'))
        runs = reviews.completed()
        if not force and runs == self.runs:
            return
        selected = self.primary.currentData()
        reference = self.reference.currentData()
        self.runs = runs
        for box in (self.primary, self.reference):
            box.blockSignals(True)
            box.clear()
            if box is self.reference:
                box.addItem(self.tr('Compare with…'), userData=None)
            for run in runs:
                team = ' / '.join(self._actor(run, i) for i in range(len(run.team)))
                box.addItem(f'{run.label}  {team}', userData=run)
            box.blockSignals(False)
        if selected in runs:
            self.primary.setCurrentIndex(runs.index(selected))
        if reference in runs:
            self.reference.setCurrentIndex(runs.index(reference) + 1)
        self._show_runs()

    def _actor(self, run, slot):
        return self.tr(get_english_char_name(run.team[slot])) if slot is not None else ''

    def _summary(self, run):
        if run is None:
            return ''
        delay = f'{max(run.latencies):.2f}s' if run.latencies else '—'
        mode = self.tr(MODES.get(run.mode, 'Team not confirmed'))
        title = ' · '.join(filter(None, (mode, run.title, (run.rotation or '')[:7], run.capture)))
        switches = self.tr('Switches {done}/{requested} · slowest {delay}').format(
            done=len(run.latencies), requested=run.request_count, delay=delay)
        gaps = self.tr('Longest input gap {gap}s · retargets {count}').format(gap=run.longest_gap, count=run.relocks)
        field = ' · '.join(f'{self._actor(run, i)} {duration:.1f}s' for i, duration in enumerate(run.field))
        return '\n'.join((title, f'{self.tr(OUTCOMES[run.outcome])} · {run.duration:.1f}s', switches, gaps, field))

    def _event(self, event, value):
        if event == 'choice':
            if value.startswith('priority_'):
                return self.tr('Priority {value}').format(value=value.removeprefix('priority_'))
            if value.startswith(('intro_unbuffed_', 'unbuffed_')):
                return self.tr('Intro to apply buff' if value.startswith('intro_') else 'Apply buff')
            return self.tr(REASONS.get(value, value))
        if event == 'cd':
            return '  '.join(f'{key} {v if v is not None else "?"}' for key, v in zip('EQR', value))
        if event == 'concerto':
            return f'{value:.0%}'
        if event == 'request':
            return self.tr('Intro') if value else ''
        if event == 'switch':
            return f'{value:.3f}s' if value is not None else '—'
        if event == 'end':
            return self.tr(OUTCOMES[value])
        return str(value or '')

    def _show_runs(self, *_):
        run, other = self.primary.currentData(), self.reference.currentData()
        self.details[0].setText(self._summary(run) if run else self.tr('No recorded fights'))
        self.details[1].setText(self._summary(other))
        message = ''
        if run and other:
            difference = first_difference(run, other)
            if difference:
                message = self.tr('First difference') + ' · ' + '  ↔  '.join(
                    f'{row[0]:.2f}s {self.tr(EVENTS[row[1]])} {self.tr(get_english_char_name(row[2])) if row[2] else ""} {self._event(row[1], row[3])}'
                    if row else '—' for row in difference)
            else:
                message = self.tr('No action difference or switch delay of 0.25 s or more')
        if run and (run.truncated or (other and other.truncated)):
            message += '  ' + self.tr('The event list was truncated.')
        self.diff.setText(message)
        self.table.setRowCount(len(run.events) if run else 0)
        self.export.setEnabled(run is not None)
        self.image.setVisible(bool(run and run.preview))
        self.include.setVisible(bool(run and run.preview))
        self.include.setChecked(False)
        self.image.clear()
        if not run:
            return
        if run.preview:
            pixmap = QPixmap()
            pixmap.loadFromData(run.preview)
            self.image.setPixmap(pixmap)
        for row, (when, event, slot, value) in enumerate(run.events):
            for column, text in enumerate((f'{when:.2f}s', self._actor(run, slot), self.tr(EVENTS[event]),
                                           self._event(event, value))):
                self.table.setItem(row, column, QTableWidgetItem(text))

    def _export(self):
        run = self.primary.currentData()
        if run is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, self.tr('Export selected fight'), 'combat.zip', 'ZIP (*.zip)')
        if path:
            try:
                run.export(path, image=self.include.isChecked())
            except OSError as error:
                show_toast(self.window(), str(error), tone='danger')
            else:
                show_toast(self.window(), self.tr('Saved'), tone='success')

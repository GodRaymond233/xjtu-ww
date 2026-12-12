"""F2 nest picker and read-only daily results for both task settings and account drafts."""
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QGridLayout, QHBoxLayout, QHeaderView,
    QLabel, QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)
from ok.ui.qt.kit.buttons import Button
from ok.ui.qt.kit.dialogs import Dialog
from ok.ui.qt.kit.inputs import ComboBox

from src.task.NestSelection import NESTS, PICK_NESTS, REGIONS
from src.task.account.DailyProgress import STATUS, daily_records

ICONS = Path(__file__).resolve().parents[2] / 'assets' / 'nests'


class NestDialog(Dialog):
    def __init__(self, task, config):
        super().__init__(QApplication.activeWindow(), task.tr(PICK_NESTS), task.tr(task.config_description[PICK_NESTS]),
                         ok_text=task.tr('Save'), cancel_text=task.tr('Cancel'), width=620)
        self.checks = {}
        holder = QWidget()
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        for region, names, icons in REGIONS:
            header = QHBoxLayout()
            title = QLabel(task.tr(region))
            title.setProperty('role', 'strong')
            header.addWidget(title)
            header.addStretch()
            individual = len(names) == len(icons)
            if not individual:
                for icon in icons:
                    image = QLabel()
                    image.setPixmap(QIcon(str(ICONS / (icon + '.png'))).pixmap(29, 29))
                    header.addWidget(image)
            layout.addLayout(header)
            grid = QGridLayout()
            for i, name in enumerate(names):
                box = QCheckBox(task.tr(name))
                if individual:
                    box.setIcon(QIcon(str(ICONS / (icons[i] + '.png'))))
                    box.setIconSize(QSize(30, 30))
                box.setChecked(name in config.get(NESTS, []))
                self.checks[name] = box
                grid.addWidget(box, i // 2, i % 2)
            layout.addLayout(grid)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setWidget(holder)
        holder.setAutoFillBackground(False)
        self.scroll.viewport().setAutoFillBackground(False)
        self.body.addWidget(self.scroll)
        clear = Button(task.tr('Clear selection'), variant='subtle')
        clear.clicked.connect(self.clear_selection)
        self.body.addWidget(clear, alignment=Qt.AlignLeft)

    def _fit(self):
        self.panel.setFixedWidth(min(620, self.parentWidget().width() - 36))
        self.scroll.setFixedHeight(min(self.scroll.widget().sizeHint().height() + 12,
                                       max(100, self.parentWidget().height() - 280)))
        self.panel.layout().activate()
        super()._fit()

    def selection(self):
        return [name for name, box in self.checks.items() if box.isChecked()]

    def clear_selection(self):
        for box in self.checks.values():
            box.setChecked(False)


def show_daily_results(task, account=None):
    records = list(daily_records(task, account))
    parent = QApplication.activeWindow()
    message = ('Only failed steps can be retried. Check unconfirmed actions in the game.'
               if records else 'No daily results yet.')
    dialog = Dialog(parent, task.tr('Daily results'), task.tr(message), ok_text=task.tr('Close'),
                    width=min(620, parent.width() - 36))
    dialog.set_cancel_visible(False)
    if records:
        picker = ComboBox()
        for player, day, _ in records:
            label = account or getattr(task, 'daily_labels', {}).get(player)
            label = label or (player[:8] if player else task.tr('Current session'))
            picker.addItem(f'{day}  ·  {label}')
        dialog.body.addWidget(picker)
        table = QTableWidget(0, 2)
        table.setHorizontalHeaderLabels([task.tr('Step'), task.tr('Result')])
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.verticalHeader().hide()
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        table.setFixedHeight(min(360, max(140, parent.height() - 280)))

        def display(index):
            steps = records[index][2]
            table.setRowCount(len(steps))
            for row, (name, status) in enumerate(steps.items()):
                table.setItem(row, 0, QTableWidgetItem(task.tr(name)))
                table.setItem(row, 1, QTableWidgetItem(task.tr(STATUS[status])))
            table.resizeRowsToContents()

        picker.currentIndexChanged.connect(display)
        dialog.body.addWidget(table)
        display(0)
    try:
        dialog.exec()
    finally:
        dialog.deleteLater()

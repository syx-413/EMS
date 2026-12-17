"""设备点表编辑和只读显示。导入、排序、隐藏操作都在草稿中完成。"""
from __future__ import annotations

import csv
from dataclasses import asdict, replace
import json
import struct
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QGridLayout, QGroupBox, QHeaderView, QHBoxLayout, QLabel,
    QMessageBox, QPushButton, QStyledItemDelegate, QStackedWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from .dashboard import Canvas
from .device_layout import DeviceLayout
from ..core.station import point_label
from ..core.point_table import parse_station, FORMATS, HEADERS, LIMIT, Point, defaults, import_csv, parse_point, validate

DISPLAY_COLUMNS = ("地址", "定义", "数值", "单位", "数据类型", "字长", "HMI描述", "倍率", "来源", "从站地址")

NOTES = {
    "PCS": "3x 表地址 1–66（从 1 开始）。仿真提供 1–8、10。4x 暂未采集。",
    "CMS": "4x 地址 42601–42620（0xA669–0xA67C），取自当前 CMS 采集快照。",
    "BMS": "仅本地仿真，3x 地址 1、3、…、23 为 12 个 float32 值。尚未接入真实 BMS。",
}


def make_table(headers):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    table.verticalHeader().setDefaultSectionSize(30)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setAlternatingRowColors(True)
    table.setWordWrap(False)
    return table


class ChoiceDelegate(QStyledItemDelegate):
    """使用固定选项编辑数据类型和寄存器区，按类型同步字长。"""

    def createEditor(self, parent, option, index):
        combo = QComboBox(parent)
        combo.addItems(list(FORMATS) if index.column() == 3 else ["3x", "4x"])
        combo.activated.connect(lambda: self.commitData.emit(combo))
        return combo

    def setEditorData(self, editor, index):
        editor.setCurrentText(index.data())

    def setModelData(self, editor, model, index):
        value = editor.currentText()
        model.setData(index, value)
        if index.column() == 3:
            size = struct.calcsize(">" + FORMATS[value]) // 2
            model.setData(index.siblingAtColumn(5), str(size))


SOURCE_ROLE = Qt.ItemDataRole.UserRole + 1


class BitEditor(QDialog):
    def __init__(self, point, device, parent, points=(), *, direct=False):
        super().__init__(parent)
        self.setWindowTitle(f"{device} · {point.name} · 位解析")
        self.resize(1040, 650)
        self.sources = {p.key: p.name for p in points if p.words == 1}
        self.sources[point.key] = point.name
        self.point = point
        self.device = device
        layout = QVBoxLayout(self)
        self.enabled = QCheckBox("启用位解析 · BIT0 为最低位")
        layout.addWidget(self.enabled)
        self.table = make_table(("显示", "位号", "位名称", "值为 0", "值为 1", "预览寄存器", "预览位"))
        self.table.verticalHeader().hide()
        for col, width in ((0, 58), (1, 72), (5, 250), (6, 105)):
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(col, width)
        layout.addWidget(self.table)
        self.enabled.toggled.connect(self.table.setEnabled)
        self.fill(point)
        self.info = QLabel("双击修改名称和状态文字。显示勾选、预览寄存器和预览位只影响点表展开区，设备告警仍按协议判断。")
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.info)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        for text, callback in (("恢复协议定义", lambda: self.fill(replace(point, bits=None, bit_sources=None))),
                               ("取消", self.reject), ("保存并显示" if direct else "应用到草稿", self.apply)):
            button = QPushButton(text)
            button.setAutoDefault(False)
            button.clicked.connect(callback)
            bar.addWidget(button)

    def fill(self, point):
        rows = point.bit_rows(self.device)
        self.enabled.setChecked(bool(rows) or point.bits is None)
        self.table.setEnabled(self.enabled.isChecked())
        self.table.setRowCount(16)
        for i in range(16):
            _, name, low, high, shown = rows[i] if rows else (i, "未定义", "0", "1", True)
            for col, text in enumerate(("", f"BIT{i}", name, low, high)):
                item = QTableWidgetItem(text)
                if col < 2:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if col == 0:
                    item.setCheckState(Qt.CheckState.Checked if shown else Qt.CheckState.Unchecked)
                self.table.setItem(i, col, item)
            key, bit = point.preview_source(i)
            register = QComboBox()
            register.addItem(f"本寄存器 · {point_label(point.key)}", point.key)
            for candidate, name in self.sources.items():
                if candidate != point.key:
                    register.addItem(f"{point_label(candidate)} · {name}", candidate)
            if key not in self.sources:
                register.addItem(f"已失效 · {point_label(key)}", key)
            register.setCurrentIndex(next(n for n in range(register.count()) if register.itemData(n) == key))
            self.table.setCellWidget(i, 5, register)
            selector = QComboBox()
            selector.addItems([f"BIT{n}" for n in range(16)])
            selector.setCurrentIndex(bit)
            self.table.setCellWidget(i, 6, selector)

    def apply(self):
        self.bits = []
        bindings = []
        if self.enabled.isChecked():
            for i in range(16):
                cells = [self.table.item(i, col) for col in range(5)]
                key = self.table.cellWidget(i, 5).currentData()
                bit = self.table.cellWidget(i, 6).currentIndex()
                if key not in self.sources:
                    self.info.setText(f"BIT{i} 的预览来源已失效，请重新选择。")
                    return
                bindings.append(None if key == self.point.key and bit == i else [*key, bit])
                self.bits.append([i, *(c.text().strip() for c in cells[2:] if c),
                                  bool(cells[0] and cells[0].checkState() == Qt.CheckState.Checked)])
        self.bit_sources = bindings if any(bindings) else None
        try:
            parse_point(self.point.fields(), self.point.source, bits=self.bits, bit_sources=self.bit_sources)
        except ValueError as exc:
            self.info.setText(str(exc))
            return
        self.accept()


class PointEditor(QDialog):
    def __init__(self, device: str, points: list[Point], parent=None, *, display_columns=None):
        super().__init__(parent)
        self.device = device
        self.result_points: list[Point] = []
        self.display_only = display_columns is not None
        self.column_checks: dict[str, QCheckBox] = {}
        self.setWindowTitle(f"{device} · 显示设置" if self.display_only else f"{device} · 编辑点表")
        self.resize(1000, 590)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        tools = QHBoxLayout()
        layout.addLayout(tools)
        actions_list = []
        if display_columns is not None:
            columns = QHBoxLayout()
            columns.addWidget(QLabel("显示列"))
            for name in DISPLAY_COLUMNS:
                check = QCheckBox(name)
                check.setChecked(name in display_columns)
                check.setEnabled(name not in ("定义", "数值"))
                self.column_checks[name] = check
                columns.addWidget(check)
            layout.insertLayout(0, columns)
        else:
            actions_list.extend([("手动新增", self.add), ("导入 CSV", self.load_csv), ("删除所选", self.remove)])
        actions_list.append(("位解析配置", self.edit_bits))
        actions_list.extend([("上移", lambda: self.move(-1)), ("下移", lambda: self.move(1))])
        if not self.display_only:
            actions_list.append(("恢复内置", lambda: self.populate(defaults(device))))
        for title, handler in actions_list:
            btn = QPushButton(title)
            btn.clicked.connect(handler)
            tools.addWidget(btn)
        tools.addStretch()
        layout.addWidget(QLabel(NOTES[device]))
        self.table = make_table(("显示", *HEADERS, "来源", "从站地址"))
        for column in (3, 6):
            self.table.setItemDelegateForColumn(column, ChoiceDelegate(self.table))
        header = self.table.horizontalHeader()
        for col, width in ((0, 58), (1, 92), (3, 110), (4, 80), (5, 68), (6, 108), (7, 88), (8, 70), (9, 90)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(col, width)
        layout.addWidget(self.table, 1)
        if self.display_only:
            for col in (3, 5, 7, 8):
                self.table.hideColumn(col)
            layout.addWidget(QLabel("勾选要显示的行，双击定义修改名称。地址、类型和倍率请在系统配置中修改。"))
        else:
            layout.addWidget(QLabel("从站地址 1–247，留空跟随默认站。保存后，真实采集会轮询表中指定的附加站。3x 输入寄存器，4x 保持寄存器。"))
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.info = QLabel("勾选需要显示的条目。保存后可在设备页右键测量行绑定点位。")
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.info.setWordWrap(True)
        actions.addWidget(self.info, 1)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        save = QPushButton("保存并显示")
        save.setObjectName("btnPrimary")
        save.clicked.connect(self.save)
        actions.addWidget(save)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.populate(points)

    def insert(self, fields, source, visible, bits=None, bit_sources=None, slave_id=None):
        row = self.table.rowCount()
        self.table.insertRow(row)
        for col, value in enumerate(["", *fields, source, str(slave_id or "")]):
            item = QTableWidgetItem(value)
            if col in (0, 5, 8) or (self.display_only and col != 2):
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            if col == 0:
                item.setData(Qt.ItemDataRole.UserRole, bits)
                item.setData(SOURCE_ROLE, bit_sources)
                item.setCheckState(Qt.CheckState.Checked if visible else Qt.CheckState.Unchecked)
            if col != 2:
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, col, item)

    def populate(self, points):
        self.table.setRowCount(0)
        for point in points:
            self.insert(point.fields(), point.source, point.visible, point.bits, point.bit_sources, point.slave_id)

    def add(self):
        if self.table.rowCount() >= LIMIT:
            self.info.setText(f"最多 {LIMIT} 项")
            return
        area = "4x" if self.device == "CMS" else "3x"
        self.insert(["", "", "uint16", "", "1", area, "1"], "手动", True)
        self.table.setCurrentCell(self.table.rowCount() - 1, 1)
        self.table.editItem(self.table.currentItem())

    def remove(self):
        if self.table.currentRow() >= 0:
            self.table.removeRow(self.table.currentRow())

    def move(self, delta):
        row = self.table.currentRow()
        target = row + delta
        if row < 0 or not 0 <= target < self.table.rowCount():
            return
        for col in range(self.table.columnCount()):
            item = self.table.takeItem(row, col)
            self.table.setItem(row, col, self.table.takeItem(target, col))
            self.table.setItem(target, col, item)
        self.table.setCurrentCell(target, 2)

    def load_csv(self):
        filename, _ = QFileDialog.getOpenFileName(self, "选择点表", "", "CSV 点表 (*.csv *.CSV)")
        if not filename:
            return
        try:
            points = import_csv(Path(filename))
        except (ValueError, OSError, csv.Error) as exc:
            self.info.setText(f"导入失败：{exc}")
            return
        prompt = QMessageBox(self)
        prompt.setWindowTitle("导入 CSV")
        prompt.setText(f"已读取 {len(points)} 项。请选择如何更新 {self.device} 草稿。")
        replace = prompt.addButton("替换草稿", QMessageBox.ButtonRole.ActionRole)
        append = prompt.addButton("追加条目", QMessageBox.ButtonRole.ActionRole)
        cancel = prompt.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        prompt.setDefaultButton(cancel)
        prompt.exec()
        if prompt.clickedButton() == replace:
            self.populate(points)
        elif prompt.clickedButton() == append:
            if self.table.rowCount() + len(points) > LIMIT:
                self.info.setText(f"追加后超过 {LIMIT} 项")
                return
            for point in points:
                self.insert(point.fields(), point.source, True, slave_id=point.slave_id)
        else:
            return
        self.info.setText(f"已导入 {len(points)} 项，请核对后保存。")

    def _item(self, row, col):
        item = self.table.item(row, col)
        assert item is not None
        return item

    def point_at(self, row):
        item = self._item(row, 0)
        return parse_point([self._item(row, col).text() for col in range(1, 8)],
                           self._item(row, 8).text(), item.checkState() == Qt.CheckState.Checked,
                           item.data(Qt.ItemDataRole.UserRole), item.data(SOURCE_ROLE),
                           parse_station(self._item(row, 9).text()))

    def edit_bits(self):
        row = self.table.currentRow()
        if row < 0:
            self.info.setText("请先选择一个 16 位寄存器。")
            return
        try:
            point = self.point_at(row)
        except ValueError as exc:
            self.info.setText(str(exc))
            return
        if point.words != 1 or point.scale != 1:
            self.info.setText("位解析需要 16 位整数且倍率为 1。")
            return
        candidates = []
        for index in range(self.table.rowCount()):
            try:
                candidates.append(self.point_at(index))
            except ValueError:
                continue  # 允许其他草稿行尚未填完。
        dialog = BitEditor(point, self.device, self, candidates)
        if dialog.exec():
            self._item(row, 0).setData(Qt.ItemDataRole.UserRole, dialog.bits)
            self._item(row, 0).setData(SOURCE_ROLE, dialog.bit_sources)
            self.info.setText(f"{point.name} 位配置已更新，请保存草稿。")
        dialog.deleteLater()

    def save(self):
        points = []
        for row in range(self.table.rowCount()):
            try:
                points.append(self.point_at(row))
            except ValueError as exc:
                self.info.setText(f"第 {row + 1} 项：{exc}")
                self.table.setCurrentCell(row, 2)
                return
        try:
            validate(points)
        except ValueError as exc:
            self.info.setText(str(exc))
            return
        self.result_points = points
        self.accept()


class PointSettings(QWidget):
    """系统配置中的点表预览，管理员通过编辑模式更改草稿。"""

    def __init__(self, views):
        super().__init__()
        self.views = views
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        toolbar = QHBoxLayout()
        layout.addLayout(toolbar)
        toolbar.addWidget(QLabel("设备"))
        self.device = QComboBox()
        self.device.addItems(list(views))
        self.device.setMinimumWidth(130)
        toolbar.addWidget(self.device)
        self.count = QLabel()
        toolbar.addWidget(self.count)
        toolbar.addStretch()
        self.edit_mode = QCheckBox("编辑模式")
        self.edit_mode.setToolTip("仅管理员可开启。允许修改三个设备的点表和显示设置，切换用户或重启后自动关闭。")
        toolbar.addWidget(self.edit_mode)
        self.edit = QPushButton("编辑点表")
        self.edit.setObjectName("btnPrimary")
        self.import_button = QPushButton("导入 CSV")
        toolbar.addWidget(self.import_button)
        toolbar.addWidget(self.edit)
        self.design = QPushButton("前往设备页编辑")
        toolbar.addWidget(self.design)
        self.note = QLabel()
        layout.addWidget(self.note)
        self.table = make_table(("显示", *HEADERS, "来源", "从站地址"))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(2, 230)
        layout.addWidget(self.table, 1)
        layout.addWidget(QLabel("设备页右键测量行修改绑定，拖动面板右上角移动、右下角缩放。关闭编辑前请保存布局。"))
        self.show_editing(False)
        self.device.currentTextChanged.connect(self.refresh)
        self.refresh()

    def set_admin(self, admin: bool):
        self.edit_mode.setChecked(False)
        self.edit_mode.setEnabled(admin)
        for view in self.views.values():
            view.designer.enter_button.setVisible(admin and not self.edit_mode.isChecked())

    def show_editing(self, enabled):
        allowed = enabled and self.edit_mode.isEnabled()
        self.design.setEnabled(allowed)
        self.edit.setEnabled(allowed)
        self.import_button.setEnabled(allowed)
        for view in self.views.values():
            view.display_button.setVisible(allowed)
            view.toggle.setVisible(allowed)
            if not allowed:
                view.toggle.setChecked(False)

    def refresh(self):
        name = self.device.currentText()
        view = self.views[name]
        self.count.setText(f"共 {len(view.points)} 项，已显示 {len(view.displayed)} 项")
        self.note.setText(NOTES[name] if not view.invalid else "已保存的点表无效，已回退到内置点表。")
        self.table.setRowCount(len(view.points))
        for row, point in enumerate(view.points):
            for col, value in enumerate(["显示" if point.visible else "隐藏", *point.fields(), point.source, str(point.slave_id or "默认")]):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, col, item)


class BitLabel(QLabel):
    edit_requested = Signal(int)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.edit_requested.emit(self.bit)
        else:
            super().mouseDoubleClickEvent(event)


class DevicePoints(QWidget):
    """将已有监测区域与点表视图并列保留，设备操作仍在原页面中。"""

    def __init__(self, device, widgets, saved, columns):
        page = widgets[f"page{device}"]
        super().__init__(page)
        self.device = device
        self.designer: DeviceLayout
        self.points = defaults(device)
        invalid = False
        if saved:
            try:
                items = [Point(**item) for item in json.loads(saved)]
                for item in items:
                    if parse_point(item.fields(), item.source, item.visible, item.bits, item.bit_sources, item.slave_id) != item:
                        raise ValueError
                validate(items)
                self.points = items
            except (ValueError, TypeError, AttributeError):
                invalid = True

        outer = page.layout()
        title = widgets[f"page{device}_title"]
        outer.removeWidget(title)
        self.header = header = QHBoxLayout()
        header.addWidget(title, 1)
        self.toggle = QPushButton("点表预览")
        self.toggle.setCheckable(True)
        header.addWidget(self.toggle)
        self.display_button = QPushButton("显示设置")
        header.addWidget(self.display_button)
        # 保留原始布局及其全部控件，避免改变原表中的固定行号和告警绑定。
        self.original = original = QWidget()
        body = QVBoxLayout(original)
        body.setContentsMargins(0, 0, 0, 0)
        while outer.count():
            child = outer.takeAt(0)
            if child.layout() is not None:
                body.addLayout(child.layout())
            else:
                body.addWidget(child.widget(), 1)
        self.stack = QStackedWidget(page)
        self.stack.addWidget(original)
        self.stack.addWidget(self)
        outer.addLayout(header)
        outer.addWidget(self.stack, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.canvas = Canvas(device, self.points)
        self.status = QLabel()
        layout.addWidget(self.status)
        self.table = make_table(DISPLAY_COLUMNS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 240)
        self.canvas.hide()
        layout.addWidget(self.table, 1)
        self.bits_box = QGroupBox()
        grid = QGridLayout(self.bits_box)
        self.bit_labels = []
        for i in range(16):
            label = BitLabel()
            label.bit = i
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setMinimumWidth(0)
            grid.addWidget(label, i % 4, i // 4)
            self.bit_labels.append(label)
        layout.addWidget(self.bits_box)
        self.table.currentCellChanged.connect(self.refresh_bits)
        self.hint = QLabel(NOTES[device] + "  — 表示没有对应数据。双击倍率为 1 的 16 位整数或下方状态可编辑位解析。")
        layout.addWidget(self.hint)
        self.set_columns(columns.split(",") if columns else DISPLAY_COLUMNS)
        self.toggle.toggled.connect(self.switch)
        self.show_points(self.points)
        self.invalid = invalid

    def set_columns(self, names):
        self.columns = [name for name in DISPLAY_COLUMNS if name in names or name in ("定义", "数值")]
        for col, name in enumerate(DISPLAY_COLUMNS):
            self.table.setColumnHidden(col, name not in self.columns)

    def switch(self, enabled):
        self.stack.setCurrentIndex(int(enabled))
        self.toggle.setText("返回监测" if enabled else "点表预览")
        for button in self.designer.buttons:
            button.setVisible(not enabled and self.designer.editing)

    def show_points(self, points, *, keep_selection=None):
        snapshot = self._last_snapshot if keep_selection is not None else None
        self._last_snapshot = None
        self.status.clear()
        self.points = points
        self.stations = {p.slave_id for p in points if p.slave_id is not None}
        self.canvas.set_points(points)
        self.displayed = [point for point in points if point.visible]
        self.table.setCurrentCell(-1, -1)
        self.bits_box.hide()
        self.bit_rows = [p.bit_rows(self.device) for p in self.displayed]
        self.table.setRowCount(len(self.displayed))
        for row, point in enumerate(self.displayed):
            address, name, kind, unit, size, area, factor = point.fields()
            if self.bit_rows[row]:
                unit = "位解析 ▾"
            elif unit == "按位解析":
                unit = ""
            for col, value in enumerate((address, name, "—", unit, kind, size, area, factor, point.source, str(point.slave_id or "默认"))):
                item = QTableWidgetItem(value)
                if col == 1:
                    item.setToolTip(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, col, item)

        if keep_selection is not None:
            for row, point in enumerate(self.displayed):
                if point.key == keep_selection:
                    self.table.setCurrentCell(row, 2)
                    break
            if snapshot is not None:
                self.display(*snapshot)

    def refresh_bits(self):
        row = self.table.currentRow()
        if row < 0 or not self.bit_rows[row]:
            self.bits_box.hide()
            return
        point = self.displayed[row]
        raw = point.raw_word(self._last_snapshot[0] if self._last_snapshot else {})
        status = "无数据" if raw is None else f"0x{raw:04X}"
        self.bits_box.setTitle(f"{point.name}  ·  {status}")
        shown = [b for b in self.bit_rows[row] if b[4]]
        for index, label in enumerate(self.bit_labels):
            label.setVisible(index < len(shown))
            if index < len(shown):
                bit, name, low, high, _ = shown[index]
                label.bit = bit
                key, source_bit = point.preview_source(bit)
                word = self._last_snapshot[0].get(key) if self._last_snapshot else None
                active = word is not None and bool(word & (1 << source_bit))
                text = "—" if word is None else high if active else low
                origin = "" if (key, source_bit) == (point.key, bit) else f" ← {point_label(key).replace(' / ', '/')} BIT{source_bit}"
                label.setText(f"{'●' if active else '○'}  BIT{bit}{origin}  {name}  ·  {text}")
                label.setToolTip(label.text())
                font = label.font()
                font.setBold(active)
                label.setFont(font)
        if self.bits_box.isHidden():
            self.bits_box.show()
            layout = self.layout()
            item = self.table.item(row, 2)
            if layout and item:
                layout.activate()
                self.table.scrollToItem(item)

    def display(self, registers, state):
        if self._last_snapshot == (registers, state):
            return
        self._last_snapshot = (registers, state)
        self.canvas.registers = registers
        self.canvas.update()
        missing = 0
        for row, point in enumerate(self.displayed):
            if self.bit_rows[row]:
                word = point.raw_word(registers)
                value = "—" if word is None else f"0x{word:04X}"
            else:
                value = point.read(registers)
            missing += value == "—"
            cell = self.table.item(row, 2)
            if cell is not None and cell.text() != value:
                cell.setText(value)
        self.refresh_bits()
        self.status.setText(f"{self.device} · {state}   |   显示 {len(self.displayed)} 项   |   无数据 {missing} 项")

    @staticmethod
    def serialize(points):
        return json.dumps([asdict(point) for point in points], ensure_ascii=False)

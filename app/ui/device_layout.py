"""在设备原监测页面编辑面板布局、测量行和浮动控件。"""
from __future__ import annotations

from dataclasses import asdict
import json
import sqlite3

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QGroupBox, QLabel, QMenu, QMessageBox, QPushButton, QTableWidgetItem

from protocols.cms_modbus import REG_START
from protocols.pcs_modbus import STATUS_STARTS
from ..core.point_table import defaults
from .dashboard import BindingDialog, MAX_ITEMS, Tile
from .theme import current_theme


class DeviceLayout(QObject):
    def __init__(self, window, view):
        super().__init__(view.original)
        self.window = window
        self.view = view
        self.root = view.original
        self.canvas = view.canvas
        self.prefix = f"points.{view.device}"
        self.editing = False
        self.drag = None
        self.panels = {}
        self.handles = {}
        self.tables = {}
        self.bindings = {}
        self.buttons = []
        self.reflow = QTimer(self)
        self.reflow.setSingleShot(True)
        self.reflow.timeout.connect(self.arrange)
        self.root.installEventFilter(self)
        self.canvas.setParent(self.root)
        self.canvas.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.canvas.customContextMenuRequested.connect(self.tile_menu)
        for panel in self.root.findChildren(QGroupBox):
            key = panel.objectName() or panel.title()
            self.panels[key] = panel
            panel.installEventFilter(self)
            for resize in (False, True):
                grip = QLabel("◢" if resize else "✥ 移动", panel)
                grip.setFixedSize(18 if resize else 58, 18)
                grip.setCursor(Qt.CursorShape.SizeFDiagCursor if resize else Qt.CursorShape.SizeAllCursor)
                grip.setToolTip("拖动调整大小" if resize else "拖动面板")
                grip.hide()
                self.handles[grip] = (key, resize)
                grip.installEventFilter(self)
        names = {"PCS": ("pcs_table",), "BMS": ("bms_table",), "CMS": ("cms_data1", "cms_data2")}
        self.tables = {name: window.w[name] for name in names[view.device]}
        if view.device == "PCS":
            self.tables["pcs_main"] = window.pcs_monitor.main
            words = window.pcs_monitor.words
            words.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            words.customContextMenuRequested.connect(self.word_menu)
        if view.device == "CMS":
            for offset, key in ((17, "cms_warn"), (18, "cms_alarm")):
                table = window.w[key]
                table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                table.customContextMenuRequested.connect(
                    lambda pos, i=offset: self.edit_bits(("4x", REG_START + i)))
        for name, table in self.tables.items():
            table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            table.customContextMenuRequested.connect(lambda pos, n=name: self.row_menu(n, pos))
        for text, slot in (("添加控件", self.add), ("恢复默认", self.reset),
                           ("撤销更改", self.restore), ("保存布局", self.save)):
            button = QPushButton(text)
            button.clicked.connect(slot)
            button.hide()
            view.header.addWidget(button)
            self.buttons.append(button)
        self.restore()
        window.settings_page.point_page.edit_mode.toggled.connect(self.set_editing)

    def allowed(self):
        return self.window._is_admin() and self.window.settings_page.point_page.edit_mode.isChecked()

    def set_editing(self, enabled):
        self.editing = enabled and self.allowed()
        self.canvas.editing = self.editing
        self.canvas.current = -1
        self.canvas.drag = self.drag = None
        for widget in [*self.handles, *self.buttons]:
            widget.setVisible(self.editing)
        if not self.editing:
            self.restore()
        self.arrange()

    def restore(self):
        db = self.window.db
        self.rects = {}
        for key in self.bindings:
            self.clear_tips(key)
        self.bindings = {}
        try:
            data = json.loads(db.get_setting(self.prefix + ".layout") or "{}")
            for name, rect in data.get("panels", {}).items():
                if name in self.panels and len(rect) == 4 and all(type(v) in (float, int) and 0 <= v <= 1 for v in rect):
                    self.rects[name] = rect
            for key, values in data.get("rows", {}).items():
                tile = Tile(**values)
                if tile.valid():
                    self.bindings[key] = tile
            tiles = [Tile(**item) for item in json.loads(db.get_setting(self.prefix + ".dashboard") or "[]")]
            if len(tiles) > MAX_ITEMS or not all(t.valid() for t in tiles):
                raise ValueError
            self.canvas.tiles = tiles
        except (ValueError, TypeError, AttributeError):
            self.rects.clear()
            self.bindings.clear()
            self.canvas.tiles = []
            self.buttons[-1].setToolTip("原配置损坏，保存将覆盖原配置")
        self.rebuild()

    def rebuild(self):
        self.canvas.current = -1
        for parent in {panel.parentWidget() for panel in self.panels.values()}:
            layout = parent.layout()
            if layout:
                layout.invalidate()
                layout.activate()
        self.arrange()
        self.window._pcs_dirty = self.window._cms_dirty = True

    def save(self):
        if not self.allowed():
            return
        data = {"panels": self.rects, "rows": {k: asdict(v) for k, v in self.bindings.items()}}
        try:
            self.window.db.set_settings({self.prefix + ".layout": json.dumps(data, ensure_ascii=False),
                                         self.prefix + ".dashboard": self.canvas.serialize()})
        except sqlite3.Error as exc:
            QMessageBox.warning(self.root, "保存失败", str(exc))
            return
        self.window._log_op("点表管理", "保存页面布局", self.view.device, f"{len(self.canvas.tiles)} 个控件")
        self.buttons[-1].setText("已保存")
        QTimer.singleShot(1400, self.buttons[-1], lambda: self.buttons[-1].setText("保存布局"))

    def clear_tips(self, key):
        name, _, row = key.partition("/")
        if name in self.tables and row.isdecimal() and int(row) < self.tables[name].rowCount():
            table = self.tables[name]
            for col in range(table.columnCount()):
                item = table.item(int(row), col)
                if item:
                    item.setToolTip("")

    def reset(self):
        if not self.allowed():
            return
        self.rects.clear()
        for key in self.bindings:
            self.clear_tips(key)
        self.bindings.clear()
        self.canvas.tiles.clear()
        self.rebuild()

    def arrange(self):
        self.canvas.setGeometry(self.root.rect())
        self.canvas.sync_mask()
        for key, (x, y, w, h) in self.rects.items():
            panel = self.panels[key]
            parent = panel.parentWidget()
            width, height = parent.width(), parent.height()
            panel.setGeometry(round(x * width), round(y * height), round(w * width), round(h * height))
        if self.editing:
            for handle, (key, resize) in self.handles.items():
                panel = self.panels[key]
                handle.move(panel.width() - handle.width() - 2, panel.height() - 19 if resize else 0)
                handle.raise_()

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.LayoutRequest, QEvent.Type.Move):
            if obj not in self.handles:
                if self.editing or self.rects or self.canvas.tiles:
                    self.reflow.start(0)
        if not self.editing or obj not in self.handles:
            return False
        key, resize = self.handles[obj]
        panel = self.panels[key]
        if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self.drag = (event.globalPosition(), panel.geometry())
            panel.raise_()
            self.canvas.raise_()
            return True
        if kind == QEvent.Type.MouseMove and self.drag:
            start, rect = self.drag
            delta = (event.globalPosition() - start).toPoint()
            parent = panel.parentWidget()
            width, height = max(1, parent.width()), max(1, parent.height())
            x, y, w, h = rect.getRect()
            if resize:
                w = min(width - x, max(160, panel.minimumSizeHint().width(), w + delta.x()))
                h = min(height - y, max(64, panel.minimumSizeHint().height(), h + delta.y()))
            else:
                x = max(0, min(width - w, x + delta.x()))
                y = max(0, min(height - h, y + delta.y()))
            self.rects[key] = [x / width, y / height, w / width, h / height]
            self.arrange()
            return True
        if kind == QEvent.Type.MouseButtonRelease:
            self.drag = None
        return False

    def add(self):
        if not self.allowed():
            return
        n = len(self.canvas.tiles)
        if n >= MAX_ITEMS:
            QMessageBox.warning(self.root, "添加控件", f"最多 {MAX_ITEMS} 个控件")
            return
        tile = Tile(*next(iter(self.canvas.sources)), x=10 + n % 4 * 245, y=10 + n // 4 % 5 * 115)
        dialog = BindingDialog(self.canvas, tile)
        if dialog.exec() and self.allowed():
            self.canvas.tiles.append(dialog.tile)
            self.canvas.current = n
            self.canvas.sync_mask()

    def tile_menu(self, pos):
        if not self.allowed():
            return
        tiles = self.canvas.tiles
        for i in reversed(range(len(tiles))):
            if self.canvas.bounds(tiles[i]).contains(pos):
                menu = QMenu(self.root)
                edit = menu.addAction("控件属性")
                front = menu.addAction("置于顶层")
                back = menu.addAction("置于底层")
                delete = menu.addAction("删除控件")
                action = menu.exec(self.canvas.mapToGlobal(pos))
                if not action or not self.allowed():
                    return
                if action == edit:
                    dialog = BindingDialog(self.canvas, tiles[i])
                    if dialog.exec() and self.allowed():
                        tiles[i] = dialog.tile
                elif action == delete:
                    tiles.pop(i)
                else:
                    tiles.insert(len(tiles) if action == front else 0, tiles.pop(i))
                self.canvas.current = -1
                self.canvas.sync_mask()
                return

    def word_menu(self, pos):
        words = self.window.pcs_monitor.words
        row, col = words.rowAt(pos.y()), words.columnAt(pos.x())
        if row >= 0 and col > 0 and (row or col <= 2):
            self.edit_bits(("3x", STATUS_STARTS[col - 1] + row - 1))

    def edit_bits(self, key):
        if not self.allowed():
            return
        if key not in self.canvas.sources:
            QMessageBox.information(self.root, "位解析", "当前点表没有此寄存器，请先在系统配置中添加。")
            return
        self.window._edit_points(device=self.view.device, bit_key=key)

    def row_menu(self, name, pos):
        table = self.tables[name]
        row = table.rowAt(pos.y())
        if not self.allowed() or row < 0:
            return
        key = f"{name}/{row}"
        menu = QMenu(table)
        edit = menu.addAction("修改名称、单位和点位绑定")
        reset = menu.addAction("恢复此行默认设置")
        reset.setEnabled(key in self.bindings)
        action = menu.exec(table.viewport().mapToGlobal(pos))
        if not action or not self.allowed():
            return
        if action == edit:
            self.edit_row(name, row)
        else:
            self.clear_tips(key)
            self.bindings.pop(key, None)
            self.window._pcs_dirty = self.window._cms_dirty = True

    def edit_row(self, name, row):
        if not self.allowed():
            return
        key = f"{name}/{row}"
        index = row + (10 if name == "cms_data2" else 1 if name == "pcs_table" and row == 8 else 0)
        point = defaults(self.view.device)[index]
        tile = self.bindings.get(key, Tile(*point.key))
        dialog = BindingDialog(self.canvas, tile, row=True)
        if dialog.exec() and self.allowed():
            self.bindings[key] = dialog.tile
            self.render()

    def render(self):
        for key, tile in self.bindings.items():
            name, _, number = key.partition("/")
            if name not in self.tables or not number.isdecimal():
                continue
            table = self.tables[name]
            row = int(number)
            if row >= table.rowCount():
                continue
            title, value, active = tile.reading(self.canvas.sources, self.canvas.registers)
            source = self.canvas.sources.get(tile.key)
            unit = ""
            if source and not source[1] and tile.bit < 0:
                unit = tile.unit or source[0].unit
                value = value.removesuffix(" " + unit)
            if tile.bit >= 0:
                value = ("● " if active else "○ ") + value
            fields = [title, value, unit]
            if name == "pcs_main":
                fields.insert(0, str(tile.address))
            for col, text in enumerate(fields):
                item = table.item(row, col)
                if item is None:
                    item = QTableWidgetItem()
                    table.setItem(row, col, item)
                item.setText(text)
                item.setToolTip(f"{tile.area} / {tile.address}  {title}  {value} {unit}")
                if col == len(fields) - 2 and active:
                    item.setForeground(QColor(current_theme().red if tile.alarm else current_theme().green))
                else:
                    item.setData(Qt.ItemDataRole.ForegroundRole, None)

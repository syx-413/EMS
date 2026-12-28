"""在设备原监测页面编辑面板布局、测量行和浮动控件。"""
from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import QGroupBox, QLabel, QMenu, QMessageBox, QPushButton, QTableWidgetItem, QToolTip

from protocols.cms_modbus import REG_START
from protocols.pcs_modbus import STATUS_STARTS
from ..core.ems_core import (
    ALARM_COMM_FAULT, ALARM_OVER_FREQ, ALARM_UNDER_FREQ, ALARM_SOC_HIGH, ALARM_SOC_LOW,
    ST_CHARGE, ST_DISCHARGE, ST_FAULT,
)
from ..core.point_table import defaults
from ..core.station import point_label
from ..core.layout.status import TABLES, StatusRow, status_key
from .status_binding import StatusBindingDialog
from ..core.layout.schema import DeviceLayoutConfig, GRID, HEIGHT, WIDTH, MAX_ITEMS, TableCell, Tile
from .dashboard import BindingDialog, TableDialog
from .layout_tools import EditOutline, PanelDialog
from .theme import current_theme


class DeviceLayout(QObject):
    def __init__(self, window, view):
        super().__init__(view.original)
        self.window = window
        self.view = view
        self.root = view.original
        self.canvas = view.canvas
        self.controller = window.layout_controller
        self.session = self.controller.session
        self.device = view.device
        self.rects = {}
        self.drag = None
        self.panels = {}
        self.handles = {}
        self.tables = {}
        self.bindings = {}
        self.statuses = {}
        self.buttons = []
        self.reflow = QTimer(self)
        self.reflow.setSingleShot(True)
        self.reflow.timeout.connect(self.arrange)
        self.outlines = {}
        self.panel_keys = {}
        self.row_names = {}
        self.root.installEventFilter(self)
        self.canvas.setParent(self.root)
        self.canvas.changed.connect(self.mark_dirty)
        self.canvas.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.canvas.customContextMenuRequested.connect(self.tile_menu)
        for panel in self.root.findChildren(QGroupBox):
            key = panel.objectName() or panel.title()
            self.panels[key] = panel
            self.panel_keys[panel] = key
            self.outlines[panel] = EditOutline(panel)
            panel.installEventFilter(self)
            for resize in (False, True):
                grip = QLabel("◢" if resize else "✥ 移动", panel)
                grip.setFixedSize(18 if resize else 58, 18)
                grip.setCursor(Qt.CursorShape.SizeFDiagCursor if resize else Qt.CursorShape.SizeAllCursor)
                grip.setToolTip("拖动调整大小" if resize else "拖动面板")
                grip.hide()
                self.handles[grip] = (key, resize)
                grip.installEventFilter(self)
        names = {"PCS": ("pcs_table", "pcs_fault"), "BMS": ("bms_table", "bms_state", "bms_fault"),
                 "CMS": ("cms_data1", "cms_data2")}
        self.tables = {name: window.w[name] for name in names[view.device]}
        self.status_defaults = {}
        for name in self.tables:
            if name in TABLES:
                for index in range(len(TABLES[name])):
                    key = f"{name}/{index}"
                    self.status_defaults[key] = StatusRow.default(key)
        self.canvas.table_reference = self.tables[names[view.device][0]]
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
            viewport = table.viewport()
            self.row_names[viewport] = name
            self.outlines[viewport] = EditOutline(viewport, table)
            viewport.installEventFilter(self)
        self.canvas.selected.connect(self.clear_outlines)
        self.canvas.edit_requested.connect(self.edit_tile)
        self.canvas.delete_requested.connect(self.delete_selected)
        self.enter_button = QPushButton("编辑画面")
        self.enter_button.clicked.connect(lambda: self.controller.page.edit_mode.setChecked(True))
        view.header.addWidget(self.enter_button)
        self.mode_label = QLabel("● 编辑模式")
        self.mode_label.setStyleSheet("font-weight: 600;")
        self.mode_label.setToolTip("单击选中，双击编辑属性，右键打开菜单。拖动时按住 Shift 暂停吸附。")
        self.mode_label.hide()
        view.header.addWidget(self.mode_label)
        for text, slot in (("完成编辑", self.finish), ("添加控件", self.add), ("恢复默认", self.reset),
                           ("撤销", self.undo), ("重做", self.redo), ("放弃全部", self.restore), ("保存布局", self.save)):
            button = QPushButton(text)
            button.clicked.connect(slot)
            button.hide()
            view.header.addWidget(button)
            self.buttons.append(button)
        self.add_button = self.buttons[1]
        self.add_button.clicked.disconnect()
        add_menu = QMenu(self.add_button)
        add_menu.addAction("数值 / 状态灯 / 固定文本", self.add)
        add_menu.addAction("自定义表格", self.add_table)
        self.add_button.setMenu(add_menu)
        self.save_button = self.buttons[-1]
        self.undo_button, self.redo_button = self.buttons[3:5]
        self.layer_button = QPushButton("隐藏浮层")
        self.layer_button.setCheckable(True)
        self.layer_button.toggled.connect(self.hide_layer)
        self.layer_button.hide()
        view.header.insertWidget(view.header.indexOf(self.add_button) + 1, self.layer_button)
        self.buttons.append(self.layer_button)
        self.shortcuts = []
        for key, slot in (("Ctrl+Z", self.undo), ("Ctrl+Y", self.redo)):
            shortcut = QShortcut(QKeySequence(key), self.root)
            shortcut.activated.connect(slot)
            shortcut.setEnabled(False)
            self.shortcuts.append(shortcut)
        if self.device in self.controller.repository.errors:
            self.save_button.setToolTip(self.controller.repository.errors[self.device])
        self.load_snapshot()

    @property
    def editing(self):
        return self.session.editing

    @property
    def dirty(self):
        return self.session.dirty(self.device)

    def allowed(self):
        return self.window.session.is_admin() and self.editing

    def set_editing(self, enabled):
        if self.device == "PCS":
            self.window.w["pcsRun"].setVisible(enabled)
            self.window.pcs_monitor.setVisible(not enabled or self.window.pcs_config.collecting)
        self.layer_button.setChecked(False)
        self.canvas.setToolTip("Ctrl 单击多选，Esc 清空选择。右键对齐或锁定，双击编辑。Shift 拖动取消吸附" if enabled else "")
        self.clear_outlines()
        for parent, outline in self.outlines.items():
            outline.setGeometry(parent.rect())
            outline.setVisible(enabled)
            outline.raise_()
        self.canvas.editing = enabled
        self.canvas.current = -1
        self.canvas.drag = self.drag = None
        self.enter_button.setVisible(not enabled and self.window.session.is_admin())
        for widget in [self.mode_label, *self.handles, *self.buttons]:
            widget.setVisible(enabled)
        if not enabled:
            self.load_snapshot()
        self.update_actions()
        self.arrange()

    def hide_layer(self, hidden):
        self.layer_button.setText("显示浮层" if hidden else "隐藏浮层")
        self.canvas.layer_hidden = hidden
        self.canvas.current = -1
        self.canvas.sync_mask()

    def clear_outlines(self):
        for outline in self.outlines.values():
            if outline.selected is not None:
                outline.selected = None
                outline.update()

    def select(self, parent, row=0):
        self.clear_outlines()
        self.canvas.current = -1
        self.canvas.update()
        if parent in self.outlines:
            outline = self.outlines[parent]
            outline.selected = row
            outline.update()

    def edit_panel(self, key):
        panel = self.panels[key]
        self.select(panel)
        dialog = PanelDialog(panel)
        if dialog.exec() and self.allowed():
            self.session.set_panel_rect(self.device, key, dialog.fractions())
            self.load_snapshot()
        dialog.deleteLater()

    def update_actions(self):
        self.save_button.setEnabled(self.dirty)
        self.save_button.setText("保存布局 *" if self.dirty else "保存布局")
        for button, shortcut, available in zip((self.undo_button, self.redo_button),
                                               self.shortcuts, self.session.history(self.device)):
            button.setEnabled(available)
            shortcut.setEnabled(self.editing and available)

    def mark_dirty(self):
        if self.allowed():
            self.session.apply(self.device, DeviceLayoutConfig(self.rects, self.bindings, self.canvas.tiles, self.statuses))
            self.update_actions()

    def finish(self):
        if self.allowed():
            self.controller.request_exit()

    def restore(self):
        if self.allowed():
            self.clear_outlines()
            self.session.discard(self.device)
            self.load_snapshot()

    def undo(self):
        if self.allowed():
            self.session.undo(self.device)
            self.load_snapshot()

    def redo(self):
        if self.allowed():
            self.session.redo(self.device)
            self.load_snapshot()

    def load_snapshot(self):
        for key in self.bindings:
            self.clear_tips(key)
        config = self.session.snapshot(self.device)
        self.rects = config.panels
        self.bindings = config.row_bindings
        self.statuses = config.statuses
        ids = self.canvas.selection
        self.canvas.tiles = config.widgets
        self.canvas.drag = self.drag = None
        self.rebuild()
        self.canvas.restore_selection(ids)
        self.update_actions()
        self.render()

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
        return self.controller.save([self.device])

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
        self.clear_outlines()
        self.session.reset_device(self.device)
        self.load_snapshot()

    def arrange(self):
        self.canvas.setGeometry(self.root.rect())
        self.canvas.sync_mask()
        for key, (x, y, w, h) in self.rects.items():
            if key not in self.panels:
                continue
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
        if kind == QEvent.Type.Resize and obj in self.outlines:
            self.outlines[obj].setGeometry(obj.rect())
        if self.editing and obj in self.row_names:
            name = self.row_names[obj]
            if kind == QEvent.Type.ToolTip:
                table = self.tables[name]
                item = table.itemAt(event.pos())
                detail = item.toolTip() if item else ""
                hint = "双击修改状态绑定，右键恢复默认" if name in TABLES else "双击修改行绑定，右键可恢复此行默认设置"
                QToolTip.showText(event.globalPos(), (detail + "\n" if detail else "") + hint, obj)
                return True
            if kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
                pos = event.position().toPoint()
                row = self.tables[name].rowAt(pos.y())
                col = self.tables[name].columnAt(pos.x())
                if row >= 0 and col >= 0:
                    self.select(obj, row)
                    if kind == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton:
                        self.edit_row(name, row, col)
                        return True
            return False
        if self.editing and obj in self.panel_keys:
            if kind == QEvent.Type.ToolTip:
                QToolTip.showText(event.globalPos(), "双击面板修改位置与大小，拖动右上角手柄移动", obj)
                return True
            if kind == QEvent.Type.MouseButtonPress:
                self.select(obj)
            if kind == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton:
                self.edit_panel(self.panel_keys[obj])
                return True
        if kind in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.LayoutRequest, QEvent.Type.Move):
            if obj not in self.handles:
                if self.editing or self.rects or self.canvas.tiles:
                    self.reflow.start(0)
        if not self.editing or obj not in self.handles:
            return False
        key, resize = self.handles[obj]
        panel = self.panels[key]
        if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self.select(panel)
            self.drag = (event.globalPosition(), panel.geometry())
            panel.raise_()
            self.canvas.raise_()
            return True
        if kind == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton:
            self.drag = None
            self.edit_panel(key)
            return True
        if kind == QEvent.Type.MouseMove and self.drag:
            start, rect = self.drag
            delta = (event.globalPosition() - start).toPoint()
            parent = panel.parentWidget()
            width, height = max(1, parent.width()), max(1, parent.height())
            x, y, w, h = rect.getRect()
            snap = not event.modifiers() & Qt.KeyboardModifier.ShiftModifier

            def aligned(value, extent, logical):
                step = GRID * extent / logical
                return round(round(value / step) * step) if snap else value

            if resize:
                w = min(width - x, max(160, panel.minimumSizeHint().width(), aligned(w + delta.x(), width, WIDTH)))
                h = min(height - y, max(64, panel.minimumSizeHint().height(), aligned(h + delta.y(), height, HEIGHT)))
            else:
                x = max(0, min(width - w, aligned(x + delta.x(), width, WIDTH)))
                y = max(0, min(height - h, aligned(y + delta.y(), height, HEIGHT)))
            self.rects[key] = [max(0, min(1, v)) for v in
                               (x / width, y / height, w / width, h / height)]
            self.arrange()
            return True
        if kind == QEvent.Type.MouseButtonRelease and self.drag:
            if key in self.rects and self.allowed():
                self.session.set_panel_rect(self.device, key, self.rects[key])
                self.update_actions()
            self.drag = None
        return False

    def add(self):
        if not self.allowed():
            return
        if not self.canvas.sources:
            QMessageBox.information(self.root, "添加控件", "当前点表没有可绑定项，请先在系统配置中添加点表。")
            return
        n = len(self.canvas.tiles)
        if n >= MAX_ITEMS:
            QMessageBox.warning(self.root, "添加控件", f"最多 {MAX_ITEMS} 个控件")
            return
        point = next(iter(self.canvas.sources.values()))[0]
        tile = Tile(point.area, point.address, slave_id=point.slave_id, x=10 + n % 4 * 245, y=10 + n // 4 % 5 * 115)
        dialog = BindingDialog(self.canvas, tile)
        if dialog.exec() and self.allowed():
            self.session.add_widget(self.device, dialog.tile)
            self.load_snapshot()
            self.layer_button.setChecked(False)
            self.clear_outlines()
            self.canvas.current = n

    def add_table(self):
        if not self.allowed():
            return
        if not self.canvas.sources:
            QMessageBox.information(self.root, "添加表格", "当前点表没有可绑定项，请先在系统配置中添加点表。")
            return
        n = len(self.canvas.tiles)
        if n >= MAX_ITEMS:
            QMessageBox.warning(self.root, "添加表格", f"最多 {MAX_ITEMS} 个控件")
            return
        area, address = next(iter(self.canvas.sources))[:2]
        rows = [[TableCell(text=f"项目{row + 1}") if column == 0 else TableCell()
                 for column in range(3)] for row in range(4)]
        tile = Tile(area, address, x=20 + n % 3 * 30, y=20 + n % 3 * 30, width=420, height=200,
                    kind="table", columns=["项目", "数值", "单位"], rows=rows)
        dialog = TableDialog(self.canvas, tile)
        if dialog.exec() and self.allowed():
            self.session.add_widget(self.device, dialog.tile)
            self.load_snapshot()
            self.layer_button.setChecked(False)
            self.clear_outlines()
            self.canvas.current = n

    def edit_tile(self, index):
        if not self.allowed():
            return
        tile = self.canvas.tiles[index]
        if tile.locked:
            return
        dialog = TableDialog(self.canvas, tile) if tile.kind == "table" else BindingDialog(self.canvas, tile)
        if dialog.exec() and self.allowed():
            self.session.update_widget(self.device, dialog.tile)
            self.load_snapshot()
        dialog.deleteLater()

    def copy_tile(self, tile):
        if not self.allowed() or len(self.canvas.tiles) >= MAX_ITEMS:
            return
        copy = replace(tile, widget_id=uuid4().hex, locked=False,
                       x=min(WIDTH - tile.width, tile.x + 2 * GRID),
                       y=min(HEIGHT - tile.height, tile.y + 2 * GRID))
        self.clear_outlines()
        self.session.add_widget(self.device, copy)
        self.load_snapshot()
        self.canvas.current = len(self.canvas.tiles) - 1

    def delete_selected(self):
        if self.allowed() and self.canvas.selection:
            self.session.remove_widgets(self.device, self.canvas.selection)
            self.load_snapshot()

    def tile_menu(self, pos):
        if not self.allowed():
            return
        canvas = self.canvas
        index = next((i for i in reversed(range(len(canvas.tiles)))
                      if canvas.bounds(canvas.tiles[i]).contains(pos)), None)
        if index is None:
            return
        self.clear_outlines()
        tile = canvas.tiles[index]
        if tile.widget_id not in canvas.selection:
            canvas.current = index
        canvas.setFocus()
        items = canvas.selected_tiles()
        ids = canvas.selection.copy()
        locked = any(t.locked for t in items)
        menu = QMenu(self.root)
        actions = {}
        if len(items) == 1:
            if not locked:
                actions[menu.addAction("控件属性")] = "edit"
                actions[menu.addAction("置于顶层")] = "front"
                actions[menu.addAction("置于底层")] = "back"
            duplicate = menu.addAction("复制控件")
            duplicate.setEnabled(len(canvas.tiles) < MAX_ITEMS)
            actions[duplicate] = "copy"
        elif not locked:
            align = menu.addMenu(f"对齐 {len(items)} 个控件")
            for title, mode in (("左对齐", "left"), ("水平居中", "center_x"), ("右对齐", "right"),
                                ("顶端对齐", "top"), ("垂直居中", "center_y"), ("底端对齐", "bottom")):
                actions[align.addAction(title)] = mode
        actions[menu.addAction("解锁选中控件" if locked else "锁定选中控件")] = "lock"
        if not locked:
            actions[menu.addAction("删除控件" if len(items) == 1 else f"删除 {len(items)} 个控件")] = "delete"
        command = actions.get(menu.exec(canvas.mapToGlobal(pos)))
        menu.deleteLater()
        if not command or not self.allowed():
            return
        if command == "edit":
            return self.edit_tile(index)
        if command == "copy":
            return self.copy_tile(tile)
        if command == "delete":
            return self.delete_selected()
        if command == "lock":
            self.session.set_locked(self.device, ids, not locked)
        elif command in ("front", "back"):
            self.session.reorder_widget(self.device, tile.widget_id, front=command == "front")
        else:
            self.session.align(self.device, ids, command)
        self.load_snapshot()

    def word_menu(self, pos):
        words = self.window.pcs_monitor.words
        row, col = words.rowAt(pos.y()), words.columnAt(pos.x())
        if row >= 0 and col > 0:
            self.edit_bits(("3x", STATUS_STARTS[col - 1] + row))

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
        col = table.columnAt(pos.x())
        if not self.allowed() or row < 0 or col < 0:
            return
        status = name in TABLES
        key = status_key(name, row, col) if status else f"{name}/{row}"
        menu = QMenu(table)
        edit = menu.addAction("修改状态绑定" if status else "修改名称、单位和点位绑定")
        reset = menu.addAction("恢复此项默认设置" if name == "pcs_fault" else "恢复此行默认设置")
        reset.setEnabled(key in (self.statuses if status else self.bindings))
        action = menu.exec(table.viewport().mapToGlobal(pos))
        menu.deleteLater()
        if not action or not self.allowed():
            return
        if action == edit:
            self.edit_row(name, row, col)
        else:
            if status:
                self.session.set_status(self.device, key, None)
            else:
                self.session.set_row_binding(self.device, key, None)
            self.load_snapshot()

    def edit_row(self, name, row, col=0):
        if not self.allowed():
            return
        if name in TABLES:
            key = status_key(name, row, col)
            default = self.status_defaults[key]
            dialog = StatusBindingDialog(self.canvas, self.statuses.get(key, default), col)
            if dialog.exec() and self.allowed():
                self.session.set_status(self.device, key, None if dialog.status == default else dialog.status)
                self.load_snapshot()
            dialog.deleteLater()
            return
        key = f"{name}/{row}"
        index = row + (10 if name == "cms_data2" else 1 if name == "pcs_table" and row == 8 else 0)
        point = defaults(self.view.device)[index]
        tile = self.bindings.get(key, Tile(*point.key))
        dialog = BindingDialog(self.canvas, tile, row=True)
        if dialog.exec() and self.allowed():
            self.session.set_row_binding(self.device, key, dialog.tile)
            self.load_snapshot()

    def render_status(self):
        if not self.status_defaults:
            return
        core = self.window.core
        signals = {
            "comm": bool(core.alarm & ALARM_COMM_FAULT),
            "freq": bool(core.alarm & (ALARM_OVER_FREQ | ALARM_UNDER_FREQ)),
            "charge": core.state == ST_CHARGE,
            "discharge": core.state == ST_DISCHARGE,
            "high": bool(core.alarm & ALARM_SOC_HIGH),
            "low": bool(core.alarm & ALARM_SOC_LOW),
            "fault": core.state == ST_FAULT,
        }
        theme = current_theme()
        for key, default in self.status_defaults.items():
            name, _, index = key.partition("/")
            table = self.tables[name]
            row = int(index)
            col = 0
            if name == "pcs_fault" and row >= 12:
                row -= 12
                col = 2
            status = self.statuses.get(key, default)
            self._status_cell(table, row, col, status.title, theme.text, status.title)
            for offset, channel in enumerate(status.channels, 1):
                text, color, tip = channel.read(key, self.canvas.sources, self.canvas.registers, signals)
                self._status_cell(table, row, col + offset, text, getattr(theme, color), tip)

    @staticmethod
    def _status_cell(table, row, col, text, color, tip):
        item = table.item(row, col)
        if item is None:
            item = QTableWidgetItem()
            item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            table.setItem(row, col, item)
        if item.text() != text:
            item.setText(text)
        if item.toolTip() != tip:
            item.setToolTip(tip)
        if item.foreground().color() != QColor(color):
            item.setForeground(QColor(color))

    def render(self):
        self.render_status()
        for key, tile in self.bindings.items():
            name, _, number = key.partition("/")
            if name in TABLES or name not in self.tables or not number.isdecimal():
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
                item.setToolTip(f"{point_label(tile.key)}  {title}  {value} {unit}")
                if col == len(fields) - 2 and tile.binding_error(self.canvas.sources):
                    item.setForeground(QColor(current_theme().red))
                elif col == len(fields) - 2 and active:
                    item.setForeground(QColor(tile.lamp_color(current_theme())))
                else:
                    item.setData(Qt.ItemDataRole.ForegroundRole, None)

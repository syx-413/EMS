"""设备组态画面。以 1000 × 600 为布局坐标，按可用空间缩放。"""
from __future__ import annotations

from dataclasses import replace
import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QRegion
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..core.layout.schema import GRID, HEIGHT, WIDTH, LAMP_COLORS, LAMP_COLOR_KEYS, TableCell, Tile
from .theme import current_theme


class Canvas(QWidget):

    changed = Signal()
    selected = Signal()
    edit_requested = Signal(int)

    def __init__(self, device, points):
        super().__init__()
        self.layer_hidden = False
        self.editing = False
        self.current = -1
        self.drag = None
        self.registers = {}
        self.device = device
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.set_points(points)
        self.tiles: list[Tile] = []

    def set_points(self, points):
        self.sources = {p.key: (p, p.bit_rows(self.device)) for p in points}
        self.registers = {}
        self.update()

    def bounds(self, tile):
        sx, sy = self.width() / WIDTH, self.height() / HEIGHT
        return QRectF(tile.x * sx, tile.y * sy, tile.width * sx, tile.height * sy)

    def sync_mask(self):
        region = QRegion()
        for tile in self.tiles:
            region |= QRegion(self.bounds(tile).toAlignedRect())
        self.setMask(region)
        self.setVisible(bool(self.tiles) and not self.layer_hidden)
        self.raise_()
        self.update()

    def paintEvent(self, event):
        theme = current_theme()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(theme.bg))
        center = Qt.AlignmentFlag.AlignCenter
        for i, tile in enumerate(self.tiles):
            rect = self.bounds(tile)
            selected = self.editing and i == self.current
            pen = QPen(QColor(theme.accent if self.editing else theme.border), 2 if selected else 1)
            if self.editing and not selected:
                pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(QColor(theme.panel))
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 5, 5)
            if tile.kind == "table":
                self.paint_table(painter, rect, tile, theme)
                if selected:
                    painter.fillRect(QRectF(rect.right() - 11, rect.bottom() - 11, 11, 11), QColor(theme.accent))
                continue
            name, value, active = tile.reading(self.sources, self.registers)
            font = self.font()
            font.setPixelSize(max(10, min(18, int(rect.height() * .21))))
            painter.setFont(font)
            painter.setPen(QColor(theme.text))
            title = painter.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, int(rect.width()) - 10)
            painter.drawText(QRectF(rect.x(), rect.y(), rect.width(), rect.height() * .44), center, title)
            font.setBold(True)
            font.setPixelSize(max(11, min(34, int(rect.height() * .31))))
            painter.setFont(font)
            area = rect.adjusted(5, rect.height() * .4, -5, -3)
            if tile.static:
                area = rect.adjusted(5, 2, -5, -2)
            color = theme.accent
            if tile.bit >= 0:
                color = tile.lamp_color(theme) if active else theme.muted
                value = ("● " if active else "○ ") + value
            painter.setPen(QColor(theme.red if tile.binding_error(self.sources) else color))
            while font.pixelSize() > 11 and painter.fontMetrics().horizontalAdvance(value) > area.width():
                font.setPixelSize(font.pixelSize() - 1)
                painter.setFont(font)
            painter.drawText(area, center, painter.fontMetrics().elidedText(
                value, Qt.TextElideMode.ElideRight, int(area.width())))
            if selected:
                painter.fillRect(QRectF(rect.right() - 11, rect.bottom() - 11, 11, 11), QColor(theme.accent))
        painter.end()

    def paint_table(self, painter, rect, tile, theme):
        painter.save()
        painter.setClipRect(rect.adjusted(3, 3, -3, -3))
        inner = rect.adjusted(5, 4, -5, -4)
        title_height = min(24.0, inner.height() * 0.16) if tile.title else 0.0
        header_height = min(24.0, max(15.0, inner.height() * 0.15))
        row_height = max(1.0, (inner.height() - title_height - header_height) / len(tile.rows))
        column_width = inner.width() / len(tile.columns)
        font = self.font()
        font.setPixelSize(max(8, min(13, int(row_height * .58))))
        painter.setFont(font)
        top = inner.top()
        if title_height:
            painter.setPen(QColor(theme.text))
            bold = QFont(font)
            bold.setBold(True)
            painter.setFont(bold)
            painter.drawText(QRectF(inner.left(), top, inner.width(), title_height),
                             Qt.AlignmentFlag.AlignCenter, tile.title)
            top += title_height
            painter.setFont(font)
        header_bg = QColor(theme.accent)
        header_bg.setAlpha(90)
        painter.fillRect(QRectF(inner.left(), top, inner.width(), header_height), header_bg)
        painter.setPen(QPen(QColor(theme.border), 1))
        for column, name in enumerate(tile.columns):
            cell = QRectF(inner.left() + column * column_width, top, column_width, header_height)
            painter.drawRect(cell)
            text = painter.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, int(cell.width()) - 6)
            painter.drawText(cell.adjusted(3, 0, -3, 0), Qt.AlignmentFlag.AlignCenter, text)
        top += header_height
        for row_index, row in enumerate(tile.rows):
            row_bg = QColor(theme.panel if row_index % 2 == 0 else theme.bg)
            painter.fillRect(QRectF(inner.left(), top + row_index * row_height, inner.width(), row_height), row_bg)
            for column, cell_model in enumerate(row):
                cell_rect = QRectF(inner.left() + column * column_width, top + row_index * row_height,
                                   column_width, row_height)
                painter.setPen(QPen(QColor(theme.border), 1))
                painter.drawRect(cell_rect)
                value, active, chosen = cell_model.reading(self.sources, self.registers)
                color = theme.text
                if active is not None:
                    color = chosen if chosen in LAMP_COLOR_KEYS else ("green" if active else "muted")
                    value = ("● " if active else "○ ") + value
                elif chosen in LAMP_COLOR_KEYS:
                    color = chosen
                if cell_model.binding_error(self.sources):
                    color = theme.red
                painter.setPen(QColor(getattr(theme, color) if color in LAMP_COLOR_KEYS else color))
                text = painter.fontMetrics().elidedText(value, Qt.TextElideMode.ElideRight,
                                                        int(cell_rect.width()) - 8)
                painter.drawText(cell_rect.adjusted(4, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter, text)
        painter.restore()

    def mouseDoubleClickEvent(self, event):
        if self.editing and event.button() == Qt.MouseButton.LeftButton:
            self.drag = None
            for i in reversed(range(len(self.tiles))):
                if self.bounds(self.tiles[i]).contains(event.position()):
                    self.current = i
                    self.selected.emit()
                    self.update()
                    self.edit_requested.emit(i)
                    return

    def mousePressEvent(self, event):
        if not self.editing or event.button() != Qt.MouseButton.LeftButton:
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        pos = event.position()
        for i in reversed(range(len(self.tiles))):
            tile = self.tiles[i]
            rect = self.bounds(tile)
            if rect.contains(pos):
                resize = (rect.right() - pos.x() < 15 and rect.bottom() - pos.y() < 15)
                self.drag = (pos, QPointF(tile.x, tile.y), tile.width, tile.height, resize)
                self.current = i
                self.selected.emit()
                self.update()
                return
        self.current = -1
        self.update()

    def mouseMoveEvent(self, event):
        if not self.drag or self.current < 0:
            return
        pos, origin, width, height, resize = self.drag
        delta = event.position() - pos
        dx = round(delta.x() * WIDTH / self.width())
        dy = round(delta.y() * HEIGHT / self.height())
        tile = self.tiles[self.current]
        snap = not bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if resize:
            tile.width = min(WIDTH - tile.x, max(100, width + dx))
            tile.height = min(HEIGHT - tile.y, max(60, height + dy))
            if snap:
                tile.width = round(tile.width / GRID) * GRID
                tile.height = round(tile.height / GRID) * GRID
            tile.width = min(WIDTH - tile.x, max(100, tile.width))
            tile.height = min(HEIGHT - tile.y, max(60, tile.height))
        else:
            tile.x = max(0, min(WIDTH - width, int(origin.x()) + dx))
            tile.y = max(0, min(HEIGHT - height, int(origin.y()) + dy))
            if snap:
                tile.x = round(tile.x / GRID) * GRID
                tile.y = round(tile.y / GRID) * GRID
            tile.x = max(0, min(WIDTH - tile.width, tile.x))
            tile.y = max(0, min(HEIGHT - tile.height, tile.y))
        self.sync_mask()

    def mouseReleaseEvent(self, event):
        if self.drag:
            self.drag = None
            self.changed.emit()

    def keyPressEvent(self, event):
        if not self.editing or not 0 <= self.current < len(self.tiles):
            super().keyPressEvent(event)
            return
        tile = self.tiles[self.current]
        key = event.key()
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.tiles.pop(self.current)
            self.current = -1
            self.sync_mask()
            self.changed.emit()
            return
        if key not in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            super().keyPressEvent(event)
            return
        step = GRID if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        if key == Qt.Key.Key_Left:
            tile.x = max(0, tile.x - step)
        elif key == Qt.Key.Key_Right:
            tile.x = min(WIDTH - tile.width, tile.x + step)
        elif key == Qt.Key.Key_Up:
            tile.y = max(0, tile.y - step)
        else:
            tile.y = min(HEIGHT - tile.height, tile.y + step)
        self.sync_mask()
        self.changed.emit()


class BindingDialog(QDialog):
    """只修改当前显示项，不回写数据源和采集参数。"""

    def __init__(self, canvas, tile, row=False):
        super().__init__(canvas.parentWidget())
        self.setWindowTitle("测量行属性" if row else "控件属性")
        self.setMinimumWidth(440)
        self.tile = tile
        self.sources = canvas.sources
        self.row = row
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("输入名称、地址或 3x/4x 筛选")
        self.point = QComboBox()
        self.point.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.point.setMinimumContentsLength(20)
        self.mode = QComboBox()
        self.title = QLineEdit(tile.title)
        self.title.setMaxLength(64)
        self.title.setPlaceholderText("留空跟随点位名称")
        self.unit = QLineEdit(tile.unit)
        self.unit.setMaxLength(32)
        self.scale = QLineEdit("" if tile.scale is None else str(tile.scale))
        self.color = QComboBox()
        for label, key in LAMP_COLORS:
            self.color.addItem(label, key)
        self.color.setCurrentIndex(max(0, self.color.findData(tile.color or ("red" if tile.alarm else "green"))))
        for label, field in (("搜索点位", self.search), ("绑定点位", self.point), ("显示方式", self.mode), ("名称或文本", self.title),
                             ("单位", self.unit), ("倍率", self.scale), ("亮灯颜色", self.color)):
            form.addRow(label, field)
        self.note = QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        bar = QDialogButtonBox()
        bar.addButton("应用", QDialogButtonBox.ButtonRole.AcceptRole)
        bar.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        bar.accepted.connect(self.apply)
        bar.rejected.connect(self.reject)
        layout.addWidget(bar)
        self.point.currentIndexChanged.connect(self.fill)
        self.mode.currentIndexChanged.connect(self.sync)
        self.search.textChanged.connect(self.filter_points)
        self.filter_points()
        selected = -1 if tile.static else self.find_point(tile.key)
        if selected >= 0:
            self.point.setCurrentIndex(selected)
        elif not row:
            static_index = next((i for i in range(self.point.count()) if self.point.itemData(i) is None), -1)
            if static_index >= 0:
                self.point.setCurrentIndex(static_index)
        self.fill()
        if tile.bit + 1 < self.mode.count():
            self.mode.setCurrentIndex(tile.bit + 1)

    def find_point(self, key):
        for index in range(self.point.count()):
            data = self.point.itemData(index)
            if data is not None and tuple(data) == key:
                return index
        return -1

    def filter_points(self):
        selected = self.point.currentData()
        query = self.search.text().strip().casefold()
        self.point.blockSignals(True)
        self.point.clear()
        for p, _ in self.sources.values():
            text = f"{p.area} {p.address} {p.name}".casefold()
            if not query or query in text:
                self.point.addItem(f"{p.area} / {p.address}   {p.name}", p.key)
        if not self.row:
            self.point.addItem("固定文本", None)
        index = self.find_point(selected) if selected is not None else -1
        if index < 0:
            index = 0 if self.point.count() else -1
        self.point.setCurrentIndex(index)
        self.point.blockSignals(False)
        self.fill()

    def fill(self):
        self.mode.clear()
        if self.point.currentData():
            p, rows = self.sources[tuple(self.point.currentData())]
            self.unit.setPlaceholderText(p.unit)
            self.scale.setPlaceholderText(str(p.scale))
            self.mode.addItem("十六进制" if rows else "数值")
            if p.words == 1:
                by_bit = {row[0]: row for row in rows}
                for bit in range(16):
                    row = by_bit.get(bit)
                    name = row[1] if row else "未定义"
                    self.mode.addItem(f"状态灯 · BIT{bit} {name}")
                self.note.setText("16 位寄存器可直接选择 BIT0–BIT15；已配置的位会显示协议名称。")
            else:
                self.note.setText("组合量只提供数值显示；如需状态灯，请选择单寄存器点位。")
        else:
            self.mode.addItem("文本")
            self.note.setText("固定文本只用于标题或说明，不读取设备数据。")
        self.sync()

    def sync(self):
        numeric = self.mode.currentIndex() == 0
        self.unit.setEnabled(numeric)
        self.scale.setEnabled(numeric)
        self.color.setEnabled(self.mode.currentIndex() > 0)

    def apply(self):
        if self.point.currentIndex() < 0 or self.mode.currentIndex() < 0:
            self.note.setText("请选择有效点位和显示方式。")
            return
        static = not self.point.currentData()
        title = self.title.text().strip()
        if static and not title:
            self.note.setText("请填写文本。")
            return
        scale = None
        if self.scale.isEnabled() and self.scale.text().strip():
            try:
                scale = float(self.scale.text())
                if not math.isfinite(scale) or scale == 0 or abs(scale) > 1e100:
                    raise ValueError
            except ValueError:
                self.note.setText("请填写有效的非零倍率。")
                return
        area, address = self.point.currentData() or ("3x", 0)
        color = self.color.currentData() or "green"
        self.tile = replace(self.tile, area=area, address=address, bit=self.mode.currentIndex() - 1,
                            static=static, title=title, unit=self.unit.text().strip() if self.unit.isEnabled() else "",
                            scale=scale, alarm=color == "red", color=color)
        self.accept()


class TableDialog(QDialog):
    """编辑自定义表格的行列和单元格绑定。"""

    def __init__(self, canvas, tile):
        super().__init__(canvas.parentWidget())
        self.setWindowTitle("自定义表格")
        self.setMinimumSize(760, 520)
        self.canvas = canvas
        self.tile = tile
        layout = QVBoxLayout(self)

        form = QFormLayout()
        layout.addLayout(form)
        self.title = QLineEdit(tile.title if tile.kind == "table" else "")
        self.title.setMaxLength(64)
        self.title.setPlaceholderText("可选，显示在表格上方")
        form.addRow("表格标题", self.title)

        structure = QHBoxLayout()
        self.column_count = QSpinBox()
        self.column_count.setRange(1, 8)
        self.row_count = QSpinBox()
        self.row_count.setRange(1, 30)
        self.headers = QLineEdit()
        structure.addWidget(QLabel("列数"))
        structure.addWidget(self.column_count)
        structure.addWidget(QLabel("行数"))
        structure.addWidget(self.row_count)
        structure.addWidget(QLabel("列标题"))
        structure.addWidget(self.headers, 1)
        layout.addLayout(structure)

        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.doubleClicked.connect(lambda index: self.edit_cell(index.row(), index.column()))
        layout.addWidget(self.table, 1)

        actions = QHBoxLayout()
        edit = QPushButton("编辑所选单元格")
        clear = QPushButton("清空所选单元格")
        edit.clicked.connect(self.edit_selected)
        clear.clicked.connect(self.clear_selected)
        actions.addWidget(edit)
        actions.addWidget(clear)
        actions.addStretch()
        layout.addLayout(actions)
        note = QLabel("双击单元格可绑定数值、BIT 状态灯或填写固定文本。首列通常用作行标题。")
        note.setWordWrap(True)
        layout.addWidget(note)

        bar = QDialogButtonBox()
        bar.addButton("应用", QDialogButtonBox.ButtonRole.AcceptRole)
        bar.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        bar.accepted.connect(self.apply)
        bar.rejected.connect(self.reject)
        layout.addWidget(bar)

        self.columns = list(tile.columns) if tile.kind == "table" else ["项目", "数值", "单位"]
        self.rows = ([[replace(cell) for cell in row] for row in tile.rows]
                     if tile.kind == "table" else self.default_rows(4))
        self.column_count.setValue(len(self.columns))
        self.row_count.setValue(len(self.rows))
        self.headers.setText(",".join(self.columns))
        self.column_count.valueChanged.connect(self.resize_columns)
        self.row_count.valueChanged.connect(self.resize_rows)
        self.refresh()

    def default_rows(self, count):
        return [[TableCell(text=f"项目{index + 1}") if column == 0 else TableCell()
                 for column in range(len(self.columns))] for index in range(count)]

    def resize_columns(self, count):
        names = [name.strip() for name in self.headers.text().split(",") if name.strip()]
        while len(names) < count:
            names.append(f"列{len(names) + 1}")
        self.columns = names[:count]
        self.headers.setText(",".join(self.columns))
        for row in self.rows:
            while len(row) < count:
                row.append(TableCell())
            del row[count:]
        self.refresh()

    def resize_rows(self, count):
        while len(self.rows) < count:
            index = len(self.rows) + 1
            self.rows.append([TableCell(text=f"项目{index}") if column == 0 else TableCell()
                              for column in range(len(self.columns))])
        del self.rows[count:]
        self.refresh()

    def refresh(self):
        self.table.setRowCount(len(self.rows))
        self.table.setColumnCount(len(self.columns))
        self.table.setHorizontalHeaderLabels(self.columns)
        for row_index, row in enumerate(self.rows):
            for column, cell in enumerate(row):
                if cell.static:
                    value = cell.text or "（空）"
                else:
                    mode = f"BIT{cell.bit} 状态灯" if cell.bit >= 0 else "数值"
                    value = f"{cell.area} / {cell.address}  ·  {mode}"
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self.table.setItem(row_index, column, item)
        if self.table.currentRow() < 0 and self.rows:
            self.table.setCurrentCell(0, 0)

    def edit_selected(self):
        row, column = self.table.currentRow(), self.table.currentColumn()
        if row >= 0 and column >= 0:
            self.edit_cell(row, column)

    def edit_cell(self, row, column):
        cell = self.rows[row][column]
        tile = Tile(cell.area, cell.address, bit=cell.bit, title=cell.text, width=220, height=90,
                    alarm=cell.color == "red", unit=cell.unit, scale=cell.scale,
                    static=cell.static, color=cell.color)
        dialog = BindingDialog(self.canvas, tile)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        tile = dialog.tile
        self.rows[row][column] = TableCell(
            text=tile.title if tile.static else "",
            area=tile.area,
            address=tile.address,
            bit=tile.bit,
            unit=tile.unit,
            scale=tile.scale,
            static=tile.static,
            color=tile.color,
        )
        self.refresh()
        self.table.setCurrentCell(row, column)

    def clear_selected(self):
        row, column = self.table.currentRow(), self.table.currentColumn()
        if row >= 0 and column >= 0:
            self.rows[row][column] = TableCell()
            self.refresh()
            self.table.setCurrentCell(row, column)

    def apply(self):
        names = [name.strip() for name in self.headers.text().split(",")]
        if len(names) != len(self.columns) or any(not name or len(name) > 32 for name in names):
            QMessageBox.warning(self, "表格列标题", "请填写与列数一致的列标题，每列最多 32 个字符。")
            return
        title = self.title.text().strip()
        if len(title) > 64:
            QMessageBox.warning(self, "表格标题", "表格标题最多 64 个字符。")
            return
        self.tile = replace(self.tile, kind="table", title=title, columns=names,
                            rows=[[replace(cell) for cell in row] for row in self.rows],
                            static=False, unit="", scale=None, color="")
        if not self.tile.valid():
            QMessageBox.warning(self, "表格属性", "表格结构无效，请检查行列和单元格设置。")
            return
        self.accept()

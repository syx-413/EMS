"""仅在编辑时显示的轮廓与面板属性。"""
from PySide6.QtCore import Qt, QRect
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QSpinBox, QWidget

from .theme import current_theme


class EditOutline(QWidget):
    """独立绘制选中态，实时采集刷新表格时不改动底层单元格。"""

    def __init__(self, parent, table=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.table = table
        self.selected = None
        self.hide()
        if table is not None:
            table.verticalScrollBar().valueChanged.connect(self.update)
            table.verticalHeader().sectionResized.connect(self.update)

    def paintEvent(self, event):
        painter = QPainter(self)
        accent = QColor(current_theme().accent)
        table = self.table
        for row in range(table.rowCount() if table is not None else 1):
            rect = self.rect() if table is None else QRect(
                0, table.rowViewportPosition(row), self.width(), table.rowHeight(row))
            if not rect.intersects(event.rect()):
                continue
            selected = row == self.selected
            if table is not None and not selected:
                accent.setAlpha(18)
                painter.fillRect(rect, accent)
                accent.setAlpha(140)
                painter.fillRect(rect.adjusted(0, 2, 2 - rect.width(), -2), accent)
                continue
            accent.setAlpha(255 if selected else 135)
            pen = QPen(accent, 2 if selected else 1)
            if not selected:
                pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawRect(rect.adjusted(1, 1, -2, -2))
            if selected and table is not None:
                accent.setAlpha(32)
                painter.fillRect(rect, accent)
        painter.end()


class PanelDialog(QDialog):
    def __init__(self, panel):
        super().__init__(panel)
        self.setWindowTitle(f"面板属性 · {panel.title() or panel.objectName()}")
        layout = QFormLayout(self)
        parent = panel.parentWidget()
        self.bounds = parent.size()
        minimum = panel.minimumSizeHint().expandedTo(panel.minimumSize())
        self.fields = []
        for label, value, low, high in zip(
                ("横坐标", "纵坐标", "宽度", "高度"), panel.geometry().getRect(),
                (0, 0, max(160, minimum.width()), max(64, minimum.height())),
                (parent.width(), parent.height()) * 2):
            box = QSpinBox()
            box.setRange(min(low, high), high)
            box.setValue(value)
            box.setSuffix(" px")
            layout.addRow(label, box)
            self.fields.append(box)
        x, y, w, h = self.fields
        w.valueChanged.connect(lambda v: x.setMaximum(self.bounds.width() - v))
        h.valueChanged.connect(lambda v: y.setMaximum(self.bounds.height() - v))
        x.setMaximum(parent.width() - w.value())
        y.setMaximum(parent.height() - h.value())
        button = QDialogButtonBox.StandardButton
        buttons = QDialogButtonBox(button.Ok | button.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def fractions(self):
        return [field.value() / max(1, size) for field, size in
                zip(self.fields, (self.bounds.width(), self.bounds.height()) * 2)]

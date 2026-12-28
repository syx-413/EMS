"""监控表格通用单元格。"""
from typing import Optional

from PySide6.QtCore import Qt

from .theme import current_theme


def set_cell(table, row, col, text, color=None, bold=False):
    """复用已有单元格并按需更新前景色，减少定时刷新时的对象分配。"""
    from PySide6.QtWidgets import QTableWidgetItem
    from PySide6.QtGui import QColor
    item = table.item(row, col)
    if item is None:
        item = QTableWidgetItem()
        item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        table.setItem(row, col, item)
    item.setText(str(text))
    if color:
        item.setForeground(QColor(color))
    elif item.data(Qt.ItemDataRole.ForegroundRole) is not None:
        item.setData(Qt.ItemDataRole.ForegroundRole, None)
    if bold and not item.font().bold():
        font = item.font()
        font.setBold(True)
        item.setFont(font)


def set_indicator(table, row, col, state: Optional[bool], label: str) -> None:
    """用三种状态显示告警位。None 表示未知，True 表示置位，False 表示未置位。"""
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QTableWidgetItem

    color = current_theme().muted if state is None else (current_theme().red if state else current_theme().green)
    item = QTableWidgetItem("—" if state is None else label)
    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
    item.setForeground(QColor(color))
    item.setToolTip(label)
    table.setItem(row, col, item)

"""只读 PCS 监控页。地址、量纲、倍率及状态位均取自协议模块。"""
from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView,
    QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .theme import current_theme
from protocols.pcs_modbus import (
    FAULT_ADDRESSES, MODULE_STARTS, REGISTERS_BY_ADDRESS, STATUS_STARTS, PcsData,
)


def _table(parent: QWidget, rows: int, headers: list[str]) -> QTableWidget:
    """创建只读监测表。列宽随面板缩放，完整值可在单元格提示中查看。"""
    table = QTableWidget(rows, len(headers), parent)
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(24)
    if rows:
        table.verticalHeader().setMinimumSectionSize(21)
        table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    table.setAlternatingRowColors(True)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setWordWrap(False)
    return table


def _cell(table: QTableWidget, row: int, col: int, text: str, color: str = "", tip: str = "") -> None:
    """复用单元格并同步文字、颜色和提示，防止上一帧的故障颜色留在正常值上。"""
    item = table.item(row, col)
    if item is None:
        item = QTableWidgetItem()
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        table.setItem(row, col, item)
    item.setText(text)
    item.setForeground(QColor(color or current_theme().text))
    item.setToolTip(tip or text)


def _reading(table: QTableWidget, row: int, col: int, address: int, data: PcsData | None) -> None:
    """输入点表地址，显示换算后的测量值，并在提示中保留地址及原始十六进制值。"""
    reg = REGISTERS_BY_ADDRESS[address]
    value = "—"
    tip = f"表地址 {address} · {reg.name}"
    if data is not None:
        # 倍率只在 engineering_value 中应用一次。这里仅根据倍率选择显示精度。
        decimals = 3 if reg.scale == 0.001 else 1 if reg.scale == 0.1 else 0
        value = f"{data.engineering_value(address):.{decimals}f}"
        tip += f"\n原始值 0x{data.raw_value(address):04X} · {value} {reg.unit}"
    _cell(table, row, col, value, tip=tip)


class PcsMonitor(QWidget):
    """展示主控和五个单元的全部 67 个输入寄存器。"""

    def __init__(self, parent: QWidget):
        """建立主控数据、状态与故障字、单元数据和活动故障四个区域。"""
        super().__init__(parent)
        self.setObjectName("pcsMonitor")
        root = QGridLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)
        root.setColumnStretch(0, 1)
        root.setColumnStretch(1, 1)
        root.setRowStretch(1, 3)
        root.setRowStretch(2, 2)

        toolbar = QHBoxLayout()
        self.connection = QLabel(self)
        self.connection.setTextFormat(Qt.TextFormat.PlainText)
        self.connection.setWordWrap(True)
        self.count = QLabel(self)
        self.count.setWordWrap(False)
        toolbar.addWidget(self.connection, 1)
        self.grid_state = QLabel(self)
        toolbar.addWidget(self.grid_state)
        toolbar.addSpacing(18)
        toolbar.addWidget(self.count)
        root.addLayout(toolbar, 0, 0, 1, 2)

        def panel(title: str, row: int, column: int, table: QTableWidget) -> QVBoxLayout:
            """将只读表格放入指定网格位置，返回面板布局以便追加状态详情。"""
            box = QGroupBox(title, self)
            layout = QVBoxLayout(box)
            layout.setContentsMargins(6, 10, 6, 6)
            layout.addWidget(table, 1)
            root.addWidget(box, row, column)
            return layout

        self.main = _table(self, 10, ["表地址", "电网侧测量项", "数值", "单位"])
        header = self.main.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        panel("电网侧  ·  3x  1–10", 1, 0, self.main)

        self.words = _table(self, 6, ["寄存器", "ACDC1", "ACDC2", "ACDC3", "ACDC4", "ACDC5"])
        right = panel("状态与故障字 · 选中数值查看置位说明", 1, 1, self.words)
        self.detail = QLabel(self)
        self.detail.setWordWrap(True)
        self.detail.setMaximumHeight(50)
        self.detail.setMinimumHeight(38)
        right.addWidget(self.detail)
        self.words.currentCellChanged.connect(self._show_detail)
        self.words.setCurrentCell(3, 1)

        self.modules = _table(self, len(MODULE_STARTS), [
            "单元", "A相 (A)", "B相 (A)", "C相 (A)", "直压 (V)", "温度 (℃)",
        ])
        panel("单元运行数据  ·  三相输出电流、直压与温度", 2, 0, self.modules)
        self.faults = _table(self, 0, ["设备", "表地址", "位号", "故障说明"])
        self.faults.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.faults.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.faults.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        panel("当前故障  ·  全部单元", 2, 1, self.faults)

    def _show_detail(self) -> None:
        """取当前选中状态字的完整提示。选中标题列时只显示操作说明。"""
        item = self.words.currentItem()
        text = item.toolTip() if item and self.words.currentColumn() > 0 else ""
        self.detail.setToolTip(text)
        self.detail.setText(text or "选择状态字或故障字可查看表地址和置位说明。")

    def display(self, port: str, data: PcsData | None, error: str, stats: str, sources=None, *, collecting=True) -> None:
        """用同一份采集快照刷新四个区域。无有效帧时清空读数并显示等待或中断原因。"""
        th = current_theme()
        if not collecting:
            state, color = "已停采", th.muted
        elif data is None:
            state = f"通信中断 · {error}" if error else "等待首次响应"
            color = th.red if error else th.muted
        else:
            stamp = time.strftime("%H:%M:%S", time.localtime(data.timestamp))
            state = f"通信正常 · 最近采集 {stamp}"
            color = th.green
        self.connection.setText(f"{port}   /   {state}")
        self.connection.setToolTip(self.connection.text())
        self.connection.setStyleSheet(f"color:{color};font-weight:bold;")
        self.count.setText(stats)

        io = f"0x{data.raw_value(11):04X}" if data else "—"
        run = f"0x{data.raw_value(12):04X}" if data else "—"
        self.grid_state.setText(f"IO 状态  {io}     运行状态  {run}")
        self.grid_state.setToolTip("3x 11 / 12 · 原表未注明状态含义，显示原始字")
        for row in range(10):
            address = row + 1
            reg = REGISTERS_BY_ADDRESS[address]
            _cell(self.main, row, 0, str(address), th.muted)
            _cell(self.main, row, 1, reg.name)
            _reading(self.main, row, 2, address, data)
            _cell(self.main, row, 3, reg.unit)

        for row, start in enumerate(MODULE_STARTS):
            _cell(self.modules, row, 0, f"ACDC{row + 1}")
            for col, address in enumerate(range(start, start + 5), 1):
                _reading(self.modules, row, col, address, data)
                if address == 57:
                    item = self.modules.item(row, col)
                    item.setText(item.text() + " *")
                    item.setToolTip(item.toolTip() + "\n原表标为 4#AC，暂按连续地址归入第五组，待确认。")

        for row, label in enumerate(("状态字 1", "状态字 2", "状态字 3", "状态字 4", "故障 L", "故障 H")):
            _cell(self.words, row, 0, label)
            for col, start in enumerate(STATUS_STARTS, 1):
                address = start + row
                reg = REGISTERS_BY_ADDRESS[address]
                tip = f"表地址 {address} · {reg.device} · {reg.name}"
                text, color = "—", th.muted
                if data is not None:
                    word = data.raw_value(address)
                    text = f"0x{word:04X}"
                    bits = data.active_bits(address)
                    names = "、".join(f"BIT{i} {name}" for i, name in bits.items())
                    source = sources.get(("3x", address)) if sources else None
                    if source and source[0].bits:
                        names = "、".join(f"BIT{i} {source[1][i][1]} · {source[1][i][3]}" for i in bits)
                    tip += "\n" + (names or "无置位")
                    if address in FAULT_ADDRESSES:
                        color = th.red if any(v != "预留" for v in bits.values()) else (th.yellow if word else th.text)
                    else:
                        color = th.accent if word else th.text
                _cell(self.words, row, col, text, color, tip)
        # 选择不变时 Qt 不会触发 currentCellChanged，新帧到达后也要刷新所选位的说明。
        self._show_detail()

        faults = data.active_faults() if data is not None else {}
        # 无故障时使用跨四列的提示行，出现故障后必须先解除合并才能逐列显示详情。
        self.faults.clearSpans()
        self.faults.setRowCount(max(1, len(faults)))
        if not faults:
            self.faults.setSpan(0, 0, 1, 4)
            if data is None:
                message, color = "故障状态未知，等待有效数据", th.muted
            # 仅有预留位置位时给出黄色提示，不推断设备故障含义，也不显示绿色正常状态。
            elif any(data.raw_value(address) for address in FAULT_ADDRESSES):
                message, color = "故障字有预留位置位，请核对协议", th.yellow
            else:
                message, color = "未检测到已定义的故障位", th.green
            _cell(self.faults, 0, 0, message, color)
        for row, ((address, bit), message) in enumerate(faults.items()):
            device = REGISTERS_BY_ADDRESS[address].device
            for col, value in enumerate((device, str(address), f"BIT{bit}", message)):
                _cell(self.faults, row, col, value, th.red)

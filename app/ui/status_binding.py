"""PCS 和 BMS 原生状态表的显示绑定。"""
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QTabWidget, QVBoxLayout, QWidget,
)

from ..core.station import point_key, point_label
from ..core.layout.schema import LAMP_COLORS
from ..core.layout.status import SIGNALS, StatusChannel, StatusRow


class ChannelEditor(QWidget):
    def __init__(self, sources, channel):
        super().__init__()
        layout = QFormLayout(self)
        self.source = QComboBox()
        self.source.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.source.setMinimumContentsLength(24)
        self.source.addItem("原模拟状态", "default")
        for signal, title in SIGNALS.items():
            self.source.addItem(f"本地仿真 · {title}", signal)
        selected = channel.source
        if selected in ("3x", "4x"):
            selected = point_key(selected, channel.address, channel.slave_id)
        for key, (point, _) in sources.items():
            if point.words == 1:
                self.source.addItem(f"{point_label(key)} · {point.name}", key)
        index = next((i for i in range(self.source.count()) if self.source.itemData(i) == selected), -1)
        if index < 0:
            self.source.addItem(f"绑定失效 · {point_label(selected)}", selected)
            index = self.source.count() - 1
        self.source.setCurrentIndex(index)
        self.bit = QComboBox()
        self.bit.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.bit.setMinimumContentsLength(24)
        self.sources = sources
        self.fill_bits(channel.bit)
        self.source.currentIndexChanged.connect(lambda: self.fill_bits(max(0, self.bit.currentIndex())))
        layout.addRow("数据来源", self.source)
        layout.addRow("位号", self.bit)
        self.low = QLineEdit(channel.low)
        self.high = QLineEdit(channel.high)
        self.low_color = QComboBox()
        self.high_color = QComboBox()
        for label, text, combo, color in (("0", self.low, self.low_color, channel.low_color),
                                          ("1", self.high, self.high_color, channel.high_color)):
            text.setMaxLength(64)
            for name, key in LAMP_COLORS:
                combo.addItem(name, key)
            combo.setCurrentIndex(combo.findData(color))
            layout.addRow(f"值为 {label} · 文字", text)
            layout.addRow(f"值为 {label} · 颜色", combo)

    def fill_bits(self, bit):
        key = self.source.currentData()
        self.bit.clear()
        self.bit.setEnabled(isinstance(key, tuple))
        if isinstance(key, tuple):
            source = self.sources.get(key)
            names = {r[0]: r[1] for r in source[1]} if source else {}
            for n in range(16):
                self.bit.addItem(f"BIT{n}  {names.get(n, '')}")
            self.bit.setCurrentIndex(bit)
        else:
            self.bit.addItem("跟随模拟状态")

    def value(self):
        key = self.source.currentData()
        area, address = key[:2] if isinstance(key, tuple) else (key, 0)
        return StatusChannel(area, address, self.bit.currentIndex(), self.low.text().strip(),
                             self.high.text().strip(), self.low_color.currentData(), self.high_color.currentData(),
                             key[2] if isinstance(key, tuple) and len(key) == 3 else None)


class StatusBindingDialog(QDialog):
    def __init__(self, canvas, status, column):
        super().__init__(canvas)
        self.setWindowTitle("修改状态绑定")
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        self.title = QLineEdit(status.title)
        self.title.setMaxLength(64)
        form = QFormLayout()
        form.addRow("显示名称", self.title)
        layout.addLayout(form)
        self.editors = [ChannelEditor(canvas.sources, ch) for ch in status.channels]
        if len(self.editors) == 1:
            layout.addWidget(self.editors[0])
        else:
            self.tabs = QTabWidget()
            for name, editor in zip(("轻度", "中度", "重度"), self.editors):
                self.tabs.addTab(editor, name)
            self.tabs.setCurrentIndex(max(0, column - 1))
            layout.addWidget(self.tabs)
        note = "仅修改显示。寄存器取原始 16 位值，无采样显示 —。点击「保存布局」可保留配置。"
        if not any(point.words == 1 for point, _ in canvas.sources.values()):
            note += " 当前点表无单寄存器点位，可选本地仿真信号，或先在点表中添加 16 位整数。"
        self.note = QLabel(note)
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        buttons = QDialogButtonBox()
        buttons.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.addButton("应用", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.apply)
        layout.addWidget(buttons)

    def apply(self):
        title = self.title.text().strip()
        channels = [editor.value() for editor in self.editors]
        if not title or any(not ch.low or not ch.high for ch in channels):
            self.note.setText("请填写显示名称和各状态的 0、1 文字。")
            return
        self.status = StatusRow(title, channels)
        self.accept()

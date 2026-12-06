# -*- coding: utf-8 -*-
"""应用右下角的告警通知"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPropertyAnimation, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .alarm_popup import AlarmRecord
from .db import LEVEL_ALARM, LEVEL_ERROR
from .theme import current_theme


class AlarmNotificationCard(QFrame):
    """通知；鼠标悬停暂停倒计时"""

    dismissed = Signal(object)
    details_requested = Signal(int)

    def __init__(self, record: AlarmRecord, duration_ms: int, parent: QWidget):
        super().__init__(parent)
        self.record = record
        self.repeat_count = 1
        self._duration_ms = duration_ms
        self._remaining_ms = duration_ms
        self._hovered = False
        self.setObjectName("alarmNotificationCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 12, 12)
        root.setSpacing(8)
        header = QHBoxLayout()
        self.title_label = QLabel(self)
        self.title_label.setObjectName("notificationTitle")
        header.addWidget(self.title_label, 1)
        self.close_button = QPushButton("×", self)
        self.close_button.setObjectName("notificationClose")
        self.close_button.setToolTip("收起通知（告警内容查看告警中心）")
        self.close_button.setFixedSize(24, 24)
        self.close_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.close_button.clicked.connect(lambda: self.dismissed.emit(self))
        header.addWidget(self.close_button)
        root.addLayout(header)

        self.message_label = QLabel(self)
        self.message_label.setWordWrap(True)
        self.message_label.setTextFormat(Qt.TextFormat.PlainText)
        self.message_label.setMaximumHeight(68)
        root.addWidget(self.message_label)

        footer = QHBoxLayout()
        self.meta_label = QLabel(self)
        self.meta_label.setObjectName("notificationMeta")
        footer.addWidget(self.meta_label, 1)
        self.details_button = QPushButton("查看详情", self)
        self.details_button.setObjectName("notificationDetails")
        self.details_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.details_button.clicked.connect(self._show_details)
        footer.addWidget(self.details_button)
        root.addLayout(footer)

        self.dismiss_timer = QTimer(self)
        self.dismiss_timer.setSingleShot(True)
        self.dismiss_timer.timeout.connect(lambda: self.dismissed.emit(self))
        opacity = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(opacity)
        self._fade_in = QPropertyAnimation(opacity, b"opacity", self)
        self._fade_in.setDuration(180)
        self._fade_in.setStartValue(0.0)
        self._fade_in.setEndValue(1.0)
        self.apply_theme()

    @property
    def notification_key(self) -> str:
        return self.record.key or f"{self.record.source}:{self.record.message}"

    def start(self) -> None:
        self.show()
        self.raise_()
        self._fade_in.start()
        self.dismiss_timer.start(self._duration_ms)

    def update_record(self, record: AlarmRecord) -> None:
        self.record = record
        self.repeat_count += 1
        self._remaining_ms = self._duration_ms
        if not self._hovered:
            self.dismiss_timer.start(self._duration_ms)
        self.apply_theme()

    def apply_theme(self) -> None:
        theme = current_theme()
        is_alarm = self.record.level in (LEVEL_ALARM, LEVEL_ERROR)
        color = (
            theme.green
            if self.record.cleared
            else (theme.red if is_alarm else theme.yellow)
        )
        level = (
            "错误"
            if self.record.level == LEVEL_ERROR
            else ("告警" if is_alarm else "警告")
        )
        title = f"{level}通知 · {self.record.source}"
        if self.record.cleared:
            title += " · 已恢复"
        self.title_label.setText(title)
        message = self.record.message
        self.message_label.setText(
            message if len(message) <= 120 else message[:117] + "…"
        )
        self.message_label.setToolTip(message)
        meta = self.record.ts[-8:]
        if self.repeat_count > 1:
            meta += f" · 连续 {self.repeat_count} 次"
        self.meta_label.setText(meta)
        self.setStyleSheet(
            f"QFrame#alarmNotificationCard {{background:{theme.panel};"
            f"border:1px solid {theme.border};border-left:4px solid {color};border-radius:8px;}}"
            f"QFrame#alarmNotificationCard QLabel {{background:transparent;color:{theme.text};}}"
            f"QFrame#alarmNotificationCard QLabel#notificationTitle {{color:{color};font-size:14px;font-weight:bold;}}"
            f"QFrame#alarmNotificationCard QLabel#notificationMeta {{color:{theme.muted};font-size:11px;}}"
            f"QPushButton#notificationClose {{background:transparent;border:none;"
            f"color:{theme.muted};padding:0;font-size:19px;}}"
            f"QPushButton#notificationClose:hover {{background:{theme.btn_hover};color:{theme.text};}}"
            f"QPushButton#notificationDetails {{background:{theme.btn_bg};border:1px solid {theme.btn_border};"
            f"color:{theme.accent};padding:4px 9px;font-size:12px;}}"
            f"QPushButton#notificationDetails:hover {{background:{theme.btn_hover};}}"
        )

    def _show_details(self) -> None:
        self.details_requested.emit(self.record.seq)
        self.dismissed.emit(self)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._show_details()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def enterEvent(self, event) -> None:
        self._hovered = True
        if self.dismiss_timer.isActive():
            self._remaining_ms = max(1, self.dismiss_timer.remainingTime())
            self.dismiss_timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.dismiss_timer.start(max(200, self._remaining_ms))
        super().leaveEvent(event)


class AlarmNotificationCenter(QObject):
    """三条通知；记录和确认状态由告警中心继续管理。"""

    details_requested = Signal(int)

    def __init__(self, parent: QWidget, duration_ms: int = 8000, max_visible: int = 3):
        super().__init__(parent)
        self._host = parent
        self._duration_ms = max(200, duration_ms)
        self._max_visible = max(1, max_visible)
        self._cards: list[AlarmNotificationCard] = []
        self._enabled = True
        parent.installEventFilter(self)

    @property
    def active_count(self) -> int:
        return len(self._cards)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        if not enabled:
            self.dismiss_all()

    def notify(self, record: AlarmRecord) -> None:
        if not self._enabled or not self._host.isVisible() or self._host.isMinimized():
            return
        key = record.key or f"{record.source}:{record.message}"
        for card in self._cards:
            if card.notification_key == key:
                card.update_record(record)
                self._reposition()
                return
        card = AlarmNotificationCard(record, self._duration_ms, self._host)
        card.dismissed.connect(self._dismiss)
        card.details_requested.connect(self.details_requested.emit)
        self._cards.append(card)
        while len(self._cards) > self._max_visible:
            self._remove(self._cards[0])
        self._reposition()
        if card in self._cards:
            card.start()

    def refresh_states(self) -> None:
        for card in tuple(self._cards):
            if card.record.acked:
                self._remove(card)
            else:
                card.apply_theme()
        self._reposition()

    def dismiss_all(self) -> None:
        for card in tuple(self._cards):
            self._remove(card)

    def _remove(self, card: AlarmNotificationCard) -> None:
        if card not in self._cards:
            return
        self._cards.remove(card)
        card.dismiss_timer.stop()
        card.hide()
        card.deleteLater()

    def _dismiss(self, card: AlarmNotificationCard) -> None:
        self._remove(card)
        self._reposition()

    def _reposition(self) -> None:
        width = min(420, max(200, self._host.width() - 32))
        bottom = self._host.height() - 52
        for card in reversed(tuple(self._cards)):
            card.setFixedWidth(width)
            layout = card.layout()
            height = card.sizeHint().height()
            if layout is not None and layout.hasHeightForWidth():
                height = max(height, layout.totalHeightForWidth(width))
            top = bottom - height
            if top < 76:
                self._remove(card)
                continue
            card.setGeometry(self._host.width() - width - 16, top, width, height)
            card.raise_()
            bottom = top - 10

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._host:
            if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
                self._reposition()
            elif event.type() == QEvent.Type.Hide:
                self.dismiss_all()
            elif (
                event.type() == QEvent.Type.WindowStateChange
                and self._host.isMinimized()
            ):
                self.dismiss_all()
        return super().eventFilter(watched, event)

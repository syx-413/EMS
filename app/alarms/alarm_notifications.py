# -*- coding: utf-8 -*-
"""应用右下角的告警通知（堆叠样式）"""

from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPropertyAnimation,
    QRect,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QCursor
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
from ..storage.db import LEVEL_ALARM, LEVEL_ERROR
from ..ui.theme import current_theme


class AlarmNotificationCard(QFrame):
    """通知卡片；暂停/恢复倒计时由 AlarmNotificationCenter 统一控制"""

    dismissed = Signal(object)
    details_requested = Signal(int)
    hover_changed = Signal(bool)

    def __init__(self, record: AlarmRecord, duration_ms: int, parent: QWidget):
        """持有告警中心的同一条记录，在主窗口内显示，不抢走当前输入焦点。"""
        super().__init__(parent)
        self.record = record
        self.repeat_count = 1
        self.started = False
        self._duration_ms = duration_ms
        self._remaining_ms = duration_ms
        self._paused = False
        self._stack_extra = 0  # 折叠时被压在后面的通知数量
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
        # 消息可能包含设备名或驱动返回的特殊字符，始终按纯文本显示。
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

        # 位置/大小过渡动画（堆叠展开、收起、上移）
        self.geo_anim = QPropertyAnimation(self, b"geometry", self)
        self.geo_anim.setDuration(200)
        self.geo_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self.apply_theme()

    @property
    def notification_key(self) -> str:
        """优先使用告警的稳定标识，缺少标识时按来源和完整消息合并通知。"""
        return self.record.key or f"{self.record.source}:{self.record.message}"

    # ---------- 生命周期 / 倒计时 ----------
    def start(self) -> None:
        """定位完成后显示卡片并开始倒计时，避免创建控件时提前消耗展示时间。"""
        self.started = True
        self.show()
        self.raise_()
        self._fade_in.start()
        self.dismiss_timer.start(self._duration_ms)

    def pause(self) -> None:
        """保存剩余毫秒数，重复进入悬停状态时保留第一次暂停的时间。"""
        if self._paused:
            return
        self._paused = True
        if self.dismiss_timer.isActive():
            self._remaining_ms = max(1, self.dismiss_timer.remainingTime())
            self.dismiss_timer.stop()

    def resume(self) -> None:
        """按暂停前的剩余时间恢复倒计时，至少留出 200 毫秒。"""
        if not self._paused:
            return
        self._paused = False
        if self.started:
            self.dismiss_timer.start(max(200, self._remaining_ms))

    def update_record(self, record: AlarmRecord) -> None:
        """同一告警再次触发时复用卡片，详情跳转到最新记录，并重置显示时长。"""
        self.record = record
        self.repeat_count += 1
        self._remaining_ms = self._duration_ms
        if not self._paused:
            self.dismiss_timer.start(self._duration_ms)
        self.apply_theme()

    def set_stack_extra(self, count: int) -> None:
        """更新前排卡片显示的其他通知数量，数量不变时跳过文字刷新。"""
        if count != self._stack_extra:
            self._stack_extra = count
            self._refresh_meta()

    # ---------- 外观 ----------
    def _refresh_meta(self) -> None:
        """分别显示同一告警的重复次数和折叠在后面的其他卡片数。"""
        meta = self.record.ts[-8:]
        if self.repeat_count > 1:
            meta += f" · 连续 {self.repeat_count} 次"
        if self._stack_extra > 0:
            meta += f" · 另有 {self._stack_extra} 条通知"
        self.meta_label.setText(meta)

    def apply_theme(self) -> None:
        """按告警等级和恢复状态着色，正文只展示摘要，提示框保留完整消息。"""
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
        self._refresh_meta()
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

    # ---------- 交互 ----------
    def _show_details(self) -> None:
        """传递告警序号后收起当前卡片，查看详情不会自动确认。"""
        self.details_requested.emit(self.record.seq)
        self.dismissed.emit(self)

    def mouseReleaseEvent(self, event) -> None:
        """左键点击卡片主体时打开详情，其他鼠标操作沿用 Qt 行为。"""
        if event.button() == Qt.MouseButton.LeftButton:
            self._show_details()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def enterEvent(self, event) -> None:
        """让通知中心统一展开堆叠并暂停所有卡片计时。"""
        self.hover_changed.emit(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        """离开一张卡片时交给通知中心判断是否已移出整个通知区。"""
        self.hover_changed.emit(False)
        super().leaveEvent(event)


class AlarmNotificationCenter(QObject):
    """堆叠显示最近的通知：默认折叠（最新在前，旧的露边），鼠标悬停展开。

    记录与确认仍在告警中心处理。
    """

    details_requested = Signal(int)

    # 堆叠参数
    PEEK = 9          # 折叠时，每层向上露出的高度
    INSET = 10        # 折叠时，每层左右各收窄的宽度
    MAX_BEHIND = 2    # 折叠时，最前面那条后面最多露出几层
    GAP = 10          # 展开时卡片之间的间距
    TOP_LIMIT = 76    # 展开时卡片顶部不得越过的位置

    def __init__(self, parent: QWidget, duration_ms: int = 8000, max_visible: int = 5):
        """管理主窗口内的通知顺序、悬停状态及显示上限。时间参数的单位为毫秒。"""
        super().__init__(parent)
        self._host = parent
        self._duration_ms = max(200, duration_ms)
        self._max_visible = max(1, max_visible)
        self._cards: list[AlarmNotificationCard] = []
        self._enabled = True
        self._expanded = False

        # 鼠标离开后稍等一下再收起，避免在卡片间隙里来回闪烁
        self._collapse_timer = QTimer(self)
        self._collapse_timer.setSingleShot(True)
        self._collapse_timer.timeout.connect(self._maybe_collapse)

        parent.installEventFilter(self)

    @property
    def active_count(self) -> int:
        """返回当前保留的卡片数，包括折叠或因空间不足而暂时隐藏的卡片。"""
        return len(self._cards)

    @property
    def max_visible(self) -> int:
        """告警批量刷新时按此上限创建卡片，避免创建后立即移除。"""
        return self._max_visible

    def set_enabled(self, enabled: bool) -> None:
        """停用时收起现有通知，告警中心的记录仍然保留。"""
        self._enabled = enabled
        if not enabled:
            self.dismiss_all()

    def notify(self, record: AlarmRecord) -> None:
        """窗口可见时合并同一标识的通知，超过上限则优先移除最早加入的卡片。"""
        if not self._enabled or not self._host.isVisible() or self._host.isMinimized():
            return
        key = record.key or f"{record.source}:{record.message}"
        for card in self._cards:
            if card.notification_key == key:
                card.update_record(record)
                self._reposition(animate=True)
                return
        card = AlarmNotificationCard(record, self._duration_ms, self._host)
        card.dismissed.connect(self._dismiss)
        card.details_requested.connect(self.details_requested.emit)
        card.hover_changed.connect(self._on_card_hover)
        self._cards.append(card)
        while len(self._cards) > self._max_visible:
            self._remove(self._cards[0])
        self._reposition(animate=True)
        if card in self._cards:
            card.start()
            if self._expanded:
                card.pause()

    def refresh_states(self) -> None:
        """移除已确认记录对应的卡片，其他卡片根据恢复状态更新颜色。"""
        # 移除卡片会改变原列表，遍历快照才能处理相邻的多条已确认记录。
        for card in tuple(self._cards):
            if card.record.acked:
                self._remove(card)
            else:
                card.apply_theme()
        self._reposition(animate=True)

    def dismiss_all(self) -> None:
        """清空主窗口上的通知并重置悬停状态，不改变告警的确认结果。"""
        for card in tuple(self._cards):
            self._remove(card)
        self._collapse_timer.stop()
        self._expanded = False

    # ---------- 悬停展开 / 收起 ----------
    def _on_card_hover(self, hovered: bool) -> None:
        """进入时立即展开，离开时稍后复查，允许鼠标跨越卡片间隙。"""
        if hovered:
            self._collapse_timer.stop()
            self._set_expanded(True)
        else:
            self._collapse_timer.start(150)

    def _maybe_collapse(self) -> None:
        """把全局鼠标位置换算为主窗口坐标，确认离开整个堆叠区域后再折叠。"""
        pos = self._host.mapFromGlobal(QCursor.pos())
        for card in self._cards:
            if card.isVisible() and card.geometry().adjusted(0, -self.GAP, 0, self.GAP).contains(pos):
                return  # 鼠标仍在堆叠区域内（含卡片间隙）
        self._set_expanded(False)

    def _set_expanded(self, expanded: bool) -> None:
        """展开时暂停整组通知，折叠时恢复倒计时并重新排列。"""
        if expanded == self._expanded:
            return
        self._expanded = expanded
        for card in self._cards:
            if expanded:
                card.pause()
            else:
                card.resume()
        self._reposition(animate=True)

    # ---------- 移除 ----------
    def _remove(self, card: AlarmNotificationCard) -> None:
        """停止计时器及位置动画，延迟释放卡片，避免在其信号回调中直接销毁控件。"""
        if card not in self._cards:
            return
        self._cards.remove(card)
        card.dismiss_timer.stop()
        card.geo_anim.stop()
        card.hide()
        card.deleteLater()
        if not self._cards:
            self._expanded = False
        elif self._expanded:
            # 被移除的卡片可能正被鼠标悬停（不会再收到 leave），主动检查一次
            self._collapse_timer.start(150)

    def _dismiss(self, card: AlarmNotificationCard) -> None:
        """响应超时或手动关闭，移除单张卡片并让其他卡片补位。"""
        self._remove(card)
        self._reposition(animate=True)

    # ---------- 布局 ----------
    @staticmethod
    def _height_for(card: AlarmNotificationCard, width: int) -> int:
        """根据可用宽度估算换行后的卡片高度，避免多行消息互相覆盖。"""
        height = card.sizeHint().height()
        layout = card.layout()
        if layout is not None and layout.hasHeightForWidth():
            height = max(height, layout.totalHeightForWidth(width))
        return height

    def _place(self, card: AlarmNotificationCard, rect: QRect, animate: bool) -> None:
        """可见卡片从当前位置过渡，新卡片先设置目标位置再显示。"""
        if animate and card.isVisible() and card.geometry() != rect:
            # 快速移动鼠标会反复改变目标位置。先停掉旧动画，再从当前几何位置启动。
            card.geo_anim.stop()
            card.geo_anim.setStartValue(card.geometry())
            card.geo_anim.setEndValue(rect)
            card.geo_anim.start()
        else:
            card.geo_anim.stop()
            card.setGeometry(rect)

    def _reposition(self, animate: bool = False) -> None:
        """以主窗口右下角为基准排布，给底部告警按钮和顶部导航留出空间。"""
        cards = list(self._cards)
        if not cards:
            return
        host_w = self._host.width()
        width = min(420, max(200, host_w - 32))
        left = host_w - width - 16
        bottom = self._host.height() - 52

        if self._expanded:
            # 展开：完整列表，最新在最下面；放不下的旧通知暂时隐藏
            overflow = False
            for card in reversed(cards):
                card.set_stack_extra(0)
                height = self._height_for(card, width)
                top = bottom - height
                if overflow or top < self.TOP_LIMIT:
                    overflow = True
                    card.hide()
                    continue
                self._place(card, QRect(left, top, width, height), animate)
                if card.started:
                    card.show()
                card.raise_()
                bottom = top - self.GAP
            return

        # 折叠：最新一条完整显示，其余在其后逐层收窄、向上露边
        front = cards[-1]
        front_h = self._height_for(front, width)
        front_top = bottom - front_h
        front.set_stack_extra(len(cards) - 1)

        behind = list(reversed(cards[:-1]))  # 由近到远
        # 先放最远的，保证层级顺序正确（后 raise 的在上面）
        for depth in range(len(behind), 0, -1):
            card = behind[depth - 1]
            card.set_stack_extra(0)
            if depth > self.MAX_BEHIND:
                card.hide()
                continue
            w = max(120, width - 2 * self.INSET * depth)
            x = left + (width - w) // 2
            top = front_top - self.PEEK * depth
            self._place(card, QRect(x, top, w, front_h), animate)
            if card.started:
                card.show()
            card.raise_()

        self._place(front, QRect(left, front_top, width, front_h), animate)
        if front.started:
            front.show()
        front.raise_()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """主窗口改变尺寸时重新布局，隐藏或最小化时收起所有通知。"""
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

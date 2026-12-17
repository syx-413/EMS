# -*- coding: utf-8 -*-
"""EMS 界面配色、主题注册和全局 Qt 样式表生成。

默认菜单只注册深蓝和浅色两套主题。使用自定义 JSON 时，需在构建菜单前
显式调用 load_custom_theme。切换后还要更新自绘控件和局部样式。
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, Optional, Tuple

from PySide6.QtCore import QEvent, QObject, QPointF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap, QRadialGradient
from PySide6.QtWidgets import QWidget


@dataclass(frozen=True)
class Theme:
    """一套不可变的配色与样式参数，key 用于保存选择，name 用于菜单显示。"""
    key: str
    name: str
    is_dark: bool

    # 基础表面与边框
    bg: str
    header_bg: str
    footer_bg: str
    panel: str
    panel_alt: str
    border: str
    grid: str

    # 文本与语义色
    text: str
    muted: str
    accent: str  # 标题 / 高亮青蓝
    highlight: str  # 大字 KPI（功率 / 状态）
    green: str
    red: str
    yellow: str

    # 按钮
    btn_bg: str
    btn_hover: str
    btn_border: str
    btn_text: str
    btn_checked_bg: str
    btn_checked_border: str
    btn_checked_text: str
    btn_disabled_bg: str
    btn_disabled_border: str
    btn_disabled_text: str

    # 主操作 / 危险操作按钮
    primary_bg: str
    primary_hover: str
    primary_border: str
    primary_text: str
    danger_bg: str
    danger_hover: str
    danger_border: str
    danger_text: str

    # 输入框 / 表格 / 选项卡
    input_bg: str
    input_text: str
    input_border: str
    input_focus: str
    table_header_bg: str
    table_header_fg: str
    table_sel_bg: str
    table_sel_fg: str
    tab_bg: str
    tab_fg: str
    tab_sel_bg: str
    tab_sel_fg: str

    # 计划表高亮 & 告警横幅
    plan_active_bg: str
    plan_active_fg: str
    banner_alarm_bg: str
    banner_warn_bg: str
    banner_normal_bg: str

    # 趋势图 / LED / 接线图
    chart_bg: str
    led_off: str
    led_border: str
    wiring_bg: str
    wiring_wire: str
    wiring_dev_border: str
    wiring_dev_active: str
    wiring_dev_fill: str
    wiring_text: str
    wiring_led_on: str
    wiring_led_off: str

    glass: bool = False
    minimal: bool = False


THEME_DARK_BLUE = Theme(
    key="dark_blue",
    name="深蓝工业",
    is_dark=True,
    bg="#071a40",
    header_bg="#0a2860",
    footer_bg="#082252",
    panel="#0a2a5e",
    panel_alt="#0e316e",
    border="#2d6bb0",
    grid="#497dbd",
    text="#d7ebff",
    muted="#9ab8d8",
    accent="#78dcff",
    highlight="#ffe65a",
    green="#46eb82",
    red="#ff5f5f",
    yellow="#ffe65a",
    btn_bg="#16488f",
    btn_hover="#1d5aa8",
    btn_border="#497dbd",
    btn_text="#f5faff",
    btn_checked_bg="#c98a00",
    btn_checked_border="#ffe65a",
    btn_checked_text="#ffffff",
    btn_disabled_bg="#0c254f",
    btn_disabled_border="#264672",
    btn_disabled_text="#5e7a9c",
    primary_bg="#1962b8",
    primary_hover="#2176d8",
    primary_border="#78dcff",
    primary_text="#ffffff",
    danger_bg="#7a1f2b",
    danger_hover="#a32838",
    danger_border="#ff5f5f",
    danger_text="#ffffff",
    input_bg="#0e316e",
    input_text="#f5faff",
    input_border="#497dbd",
    input_focus="#78dcff",
    table_header_bg="#16488f",
    table_header_fg="#78dcff",
    table_sel_bg="#16488f",
    table_sel_fg="#ffffff",
    tab_bg="#0e316e",
    tab_fg="#9ab8d8",
    tab_sel_bg="#16488f",
    tab_sel_fg="#78dcff",
    plan_active_bg="#ffe65a",
    plan_active_fg="#071a40",
    banner_alarm_bg="#4a1020",
    banner_warn_bg="#4a3908",
    banner_normal_bg="#0a2a5e",
    chart_bg="#061a44",
    led_off="#243a5c",
    led_border="#8fb4d8",
    wiring_bg="#071a40",
    wiring_wire="#ff4040",
    wiring_dev_border="#2ba8e0",
    wiring_dev_active="#4fc3f7",
    wiring_dev_fill="#11395c",
    wiring_text="#a9dcf5",
    wiring_led_on="#21e06a",
    wiring_led_off="#3c5668",
)

THEME_DARK_SLATE = Theme(
    key="dark_slate",
    name="暗夜极黑",
    is_dark=True,
    bg="#11161f",
    header_bg="#161d29",
    footer_bg="#131924",
    panel="#1a2230",
    panel_alt="#202a3b",
    border="#334155",
    grid="#475569",
    text="#e2e8f0",
    muted="#94a3b8",
    accent="#38bdf8",
    highlight="#fbbf24",
    green="#34d399",
    red="#f87171",
    yellow="#fbbf24",
    btn_bg="#263348",
    btn_hover="#334561",
    btn_border="#475569",
    btn_text="#f8fafc",
    btn_checked_bg="#d97706",
    btn_checked_border="#fbbf24",
    btn_checked_text="#ffffff",
    btn_disabled_bg="#171f2c",
    btn_disabled_border="#2b3648",
    btn_disabled_text="#64748b",
    primary_bg="#0284c7",
    primary_hover="#0ea5e9",
    primary_border="#38bdf8",
    primary_text="#ffffff",
    danger_bg="#7f1d1d",
    danger_hover="#991b1b",
    danger_border="#f87171",
    danger_text="#ffffff",
    input_bg="#1e293b",
    input_text="#f8fafc",
    input_border="#475569",
    input_focus="#38bdf8",
    table_header_bg="#243044",
    table_header_fg="#38bdf8",
    table_sel_bg="#1d4ed8",
    table_sel_fg="#ffffff",
    tab_bg="#1e293b",
    tab_fg="#94a3b8",
    tab_sel_bg="#263348",
    tab_sel_fg="#38bdf8",
    plan_active_bg="#fbbf24",
    plan_active_fg="#11161f",
    banner_alarm_bg="#450a0a",
    banner_warn_bg="#422006",
    banner_normal_bg="#1a2230",
    chart_bg="#0f1520",
    led_off="#2d3748",
    led_border="#94a3b8",
    wiring_bg="#11161f",
    wiring_wire="#f43f5e",
    wiring_dev_border="#38bdf8",
    wiring_dev_active="#7dd3fc",
    wiring_dev_fill="#1e293b",
    wiring_text="#cbd5e1",
    wiring_led_on="#34d399",
    wiring_led_off="#475569",
)

THEME_DARK_GREEN = Theme(
    key="dark_green",
    name="深绿能源",
    is_dark=True,
    bg="#062121",
    header_bg="#092e2d",
    footer_bg="#072626",
    panel="#0b3634",
    panel_alt="#0f4240",
    border="#1d6f6a",
    grid="#2c8f88",
    text="#d8f5f0",
    muted="#8ec5be",
    accent="#4ef2d2",
    highlight="#fde047",
    green="#4ade80",
    red="#fb7185",
    yellow="#fde047",
    btn_bg="#11524e",
    btn_hover="#166a64",
    btn_border="#2c8f88",
    btn_text="#f0fdfa",
    btn_checked_bg="#ca8a04",
    btn_checked_border="#fde047",
    btn_checked_text="#ffffff",
    btn_disabled_bg="#0a2b2a",
    btn_disabled_border="#1a4d4a",
    btn_disabled_text="#5b8a85",
    primary_bg="#0d7a6f",
    primary_hover="#0f9688",
    primary_border="#4ef2d2",
    primary_text="#ffffff",
    danger_bg="#7f1d2d",
    danger_hover="#9f2438",
    danger_border="#fb7185",
    danger_text="#ffffff",
    input_bg="#0f4240",
    input_text="#f0fdfa",
    input_border="#2c8f88",
    input_focus="#4ef2d2",
    table_header_bg="#11524e",
    table_header_fg="#4ef2d2",
    table_sel_bg="#0d7a6f",
    table_sel_fg="#ffffff",
    tab_bg="#0f4240",
    tab_fg="#8ec5be",
    tab_sel_bg="#11524e",
    tab_sel_fg="#4ef2d2",
    plan_active_bg="#fde047",
    plan_active_fg="#062121",
    banner_alarm_bg="#4c0f1d",
    banner_warn_bg="#453708",
    banner_normal_bg="#0b3634",
    chart_bg="#051c1c",
    led_off="#1f4442",
    led_border="#8ec5be",
    wiring_bg="#062121",
    wiring_wire="#ff5252",
    wiring_dev_border="#2dd4bf",
    wiring_dev_active="#5eead4",
    wiring_dev_fill="#0f3d3b",
    wiring_text="#b2f0e6",
    wiring_led_on="#4ade80",
    wiring_led_off="#395c59",
)

THEME_LIGHT = Theme(
    key="light",
    name="浅色明亮",
    is_dark=False,
    bg="#e9eff6",
    header_bg="#d8e4f2",
    footer_bg="#dde7f3",
    panel="#ffffff",
    panel_alt="#f3f7fc",
    border="#b5c7dc",
    grid="#c9d7e8",
    text="#16283f",
    muted="#526a86",
    accent="#0a58ca",
    highlight="#b45309",
    green="#15803d",
    red="#c81e1e",
    yellow="#b45309",
    btn_bg="#e2ecf7",
    btn_hover="#cfe0f3",
    btn_border="#9cb6d4",
    btn_text="#102540",
    btn_checked_bg="#0a58ca",
    btn_checked_border="#084298",
    btn_checked_text="#ffffff",
    btn_disabled_bg="#eef2f6",
    btn_disabled_border="#d0dae6",
    btn_disabled_text="#94a3b8",
    primary_bg="#0d6efd",
    primary_hover="#0b5ed7",
    primary_border="#0a58ca",
    primary_text="#ffffff",
    danger_bg="#dc2626",
    danger_hover="#b91c1c",
    danger_border="#991b1b",
    danger_text="#ffffff",
    input_bg="#ffffff",
    input_text="#16283f",
    input_border="#9cb6d4",
    input_focus="#0d6efd",
    table_header_bg="#dce7f5",
    table_header_fg="#0a469e",
    table_sel_bg="#cfe2ff",
    table_sel_fg="#0a2540",
    tab_bg="#e2ecf7",
    tab_fg="#4a6380",
    tab_sel_bg="#ffffff",
    tab_sel_fg="#0a58ca",
    plan_active_bg="#fde68a",
    plan_active_fg="#78350f",
    banner_alarm_bg="#fee2e2",
    banner_warn_bg="#fef3c7",
    banner_normal_bg="#dcfce7",
    chart_bg="#f8fbff",
    led_off="#cbd5e1",
    led_border="#64748b",
    wiring_bg="#f4f8fc",
    wiring_wire="#dc2626",
    wiring_dev_border="#0284c7",
    wiring_dev_active="#0369a1",
    wiring_dev_fill="#e0f2fe",
    wiring_text="#1e3a5f",
    wiring_led_on="#16a34a",
    wiring_led_off="#94a3b8",
)

THEME_GLASS_DARK = Theme(
    key="glass_dark",
    name="深海磨砂",
    is_dark=True,
    glass=True,
    bg="#08152e",
    header_bg="rgba(16, 42, 88, 155)",
    footer_bg="rgba(12, 34, 72, 160)",
    panel="rgba(18, 48, 96, 132)",
    panel_alt="rgba(26, 64, 122, 138)",
    border="rgba(130, 210, 255, 95)",
    grid="rgba(120, 195, 255, 70)",
    text="#e6f4ff",
    muted="#a6c8e8",
    accent="#7ee8ff",
    highlight="#ffe66d",
    green="#4ff29b",
    red="#ff6b7a",
    yellow="#ffe66d",
    btn_bg="rgba(34, 90, 168, 145)",
    btn_hover="rgba(56, 126, 214, 185)",
    btn_border="rgba(148, 220, 255, 115)",
    btn_text="#f7fcff",
    btn_checked_bg="rgba(217, 140, 0, 210)",
    btn_checked_border="#ffe66d",
    btn_checked_text="#ffffff",
    btn_disabled_bg="rgba(18, 40, 78, 110)",
    btn_disabled_border="rgba(100, 150, 210, 55)",
    btn_disabled_text="#6d8eb5",
    primary_bg="rgba(24, 118, 210, 200)",
    primary_hover="rgba(42, 144, 240, 230)",
    primary_border="rgba(140, 230, 255, 190)",
    primary_text="#ffffff",
    danger_bg="rgba(146, 30, 48, 190)",
    danger_hover="rgba(184, 40, 62, 225)",
    danger_border="rgba(255, 120, 135, 185)",
    danger_text="#ffffff",
    input_bg="rgba(12, 36, 78, 165)",
    input_text="#f4faff",
    input_border="rgba(130, 205, 255, 105)",
    input_focus="#7ee8ff",
    table_header_bg="rgba(28, 76, 148, 175)",
    table_header_fg="#8cecff",
    table_sel_bg="rgba(40, 118, 208, 175)",
    table_sel_fg="#ffffff",
    tab_bg="rgba(18, 48, 96, 125)",
    tab_fg="#a6c8e8",
    tab_sel_bg="rgba(34, 86, 162, 175)",
    tab_sel_fg="#8cecff",
    plan_active_bg="#ffe66d",
    plan_active_fg="#08152e",
    banner_alarm_bg="rgba(110, 18, 36, 185)",
    banner_warn_bg="rgba(102, 76, 10, 185)",
    banner_normal_bg="rgba(16, 56, 98, 165)",
    chart_bg="rgba(10, 30, 68, 125)",
    led_off="#264066",
    led_border="#9ac6eb",
    wiring_bg="rgba(10, 30, 68, 95)",
    wiring_wire="#ff4d5a",
    wiring_dev_border="#56d4ff",
    wiring_dev_active="#90ebff",
    wiring_dev_fill="rgba(22, 62, 118, 165)",
    wiring_text="#c7ebff",
    wiring_led_on="#3ef28b",
    wiring_led_off="#466582",
)

THEME_GLASS_LIGHT = Theme(
    key="glass_light",
    name="冰川磨砂",
    is_dark=False,
    glass=True,
    bg="#dce8f8",
    header_bg="rgba(255, 255, 255, 165)",
    footer_bg="rgba(255, 255, 255, 170)",
    panel="rgba(255, 255, 255, 155)",
    panel_alt="rgba(240, 248, 255, 165)",
    border="rgba(255, 255, 255, 215)",
    grid="rgba(148, 182, 222, 130)",
    text="#122845",
    muted="#4b6789",
    accent="#0958c8",
    highlight="#b45309",
    green="#137a3a",
    red="#c81e2b",
    yellow="#b45309",
    btn_bg="rgba(255, 255, 255, 175)",
    btn_hover="rgba(224, 240, 255, 220)",
    btn_border="rgba(120, 166, 220, 165)",
    btn_text="#102845",
    btn_checked_bg="rgba(13, 110, 253, 215)",
    btn_checked_border="#084298",
    btn_checked_text="#ffffff",
    btn_disabled_bg="rgba(235, 242, 250, 130)",
    btn_disabled_border="rgba(180, 198, 220, 110)",
    btn_disabled_text="#8da2bc",
    primary_bg="rgba(13, 110, 253, 215)",
    primary_hover="rgba(11, 94, 215, 240)",
    primary_border="#0a58ca",
    primary_text="#ffffff",
    danger_bg="rgba(220, 38, 38, 210)",
    danger_hover="rgba(185, 28, 28, 235)",
    danger_border="#991b1b",
    danger_text="#ffffff",
    input_bg="rgba(255, 255, 255, 200)",
    input_text="#122845",
    input_border="rgba(130, 172, 222, 175)",
    input_focus="#0d6efd",
    table_header_bg="rgba(220, 236, 255, 195)",
    table_header_fg="#0a469e",
    table_sel_bg="rgba(13, 110, 253, 55)",
    table_sel_fg="#0a2540",
    tab_bg="rgba(255, 255, 255, 125)",
    tab_fg="#4b6789",
    tab_sel_bg="rgba(255, 255, 255, 215)",
    tab_sel_fg="#0958c8",
    plan_active_bg="#fde68a",
    plan_active_fg="#78350f",
    banner_alarm_bg="rgba(254, 226, 226, 215)",
    banner_warn_bg="rgba(254, 243, 199, 215)",
    banner_normal_bg="rgba(220, 252, 231, 205)",
    chart_bg="rgba(255, 255, 255, 145)",
    led_off="#cbd5e1",
    led_border="#64748b",
    wiring_bg="rgba(255, 255, 255, 125)",
    wiring_wire="#dc2626",
    wiring_dev_border="#0284c7",
    wiring_dev_active="#0369a1",
    wiring_dev_fill="rgba(224, 242, 254, 190)",
    wiring_text="#133457",
    wiring_led_on="#16a34a",
    wiring_led_off="#94a3b8",
)

THEME_MINIMAL_TEAL = Theme(
    key="minimal_teal",
    name="简约青绿",
    is_dark=False,
    minimal=True,
    bg="#fbfcfc",
    header_bg="#fbfcfc",
    footer_bg="#fbfcfc",
    panel="#ffffff",
    panel_alt="#f5f8f7",
    border="#cfd6dd",
    grid="#e1e6e9",
    text="#1c2530",
    muted="#6b7785",
    accent="#0e7c72",
    highlight="#0e7c72",
    green="#16806b",
    red="#b64141",
    yellow="#b4531a",
    btn_bg="#ffffff",
    btn_hover="#edf5f2",
    btn_border="#cfd6dd",
    btn_text="#344451",
    btn_checked_bg="#e7f2ee",
    btn_checked_border="#0e7c72",
    btn_checked_text="#0e665e",
    btn_disabled_bg="#f5f7f8",
    btn_disabled_border="#e1e6e9",
    btn_disabled_text="#9aa5af",
    primary_bg="#0e7c72",
    primary_hover="#0b665e",
    primary_border="#0e7c72",
    primary_text="#ffffff",
    danger_bg="#f9eeee",
    danger_hover="#f3e0e0",
    danger_border="#d9b8b8",
    danger_text="#a43737",
    input_bg="#ffffff",
    input_text="#1c2530",
    input_border="#cfd6dd",
    input_focus="#0e7c72",
    table_header_bg="#f2f5f4",
    table_header_fg="#42534f",
    table_sel_bg="#e1f0ea",
    table_sel_fg="#174c43",
    tab_bg="#fbfcfc",
    tab_fg="#6b7785",
    tab_sel_bg="#e7f2ee",
    tab_sel_fg="#0e665e",
    plan_active_bg="#e7f2ee",
    plan_active_fg="#0e665e",
    banner_alarm_bg="#f9eeee",
    banner_warn_bg="#fbf4e9",
    banner_normal_bg="#edf5f2",
    chart_bg="#ffffff",
    led_off="#d5dddf",
    led_border="#84959e",
    wiring_bg="#ffffff",
    wiring_wire="#b5473c",
    wiring_dev_border="#748b94",
    wiring_dev_active="#0e7c72",
    wiring_dev_fill="#f2f7f6",
    wiring_text="#344451",
    wiring_led_on="#18806f",
    wiring_led_off="#c9d3d8",
)


# 主题常量定义与菜单注册分开。新增可选主题时在这里登记，并使用稳定且唯一的 key。
BUILTIN_THEMES: Dict[str, Theme] = {
    t.key: t
    for t in (
        THEME_DARK_BLUE,
        THEME_LIGHT,
    )
}

_THEMES: Dict[str, Theme] = dict(BUILTIN_THEMES)
_CURRENT: Theme = THEME_DARK_BLUE


def load_custom_theme(json_path: str | Path) -> Theme | None:
    """从可选 JSON 文件加载自定义主题（字段缺省自动继承深蓝主题）。"""
    path = Path(json_path)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        base = asdict(THEME_DARK_BLUE)
        # 只接受已有字段。这里不会逐项校验颜色和类型，编辑 JSON 时需遵循 Theme 的字段约定。
        base.update({k: v for k, v in data.items() if k in base})
        base["key"] = str(data.get("key") or "custom")
        base["name"] = str(data.get("name") or "自定义主题")
        custom = Theme(**base)
        # 相同 key 会替换已注册的主题，自定义配色建议使用独立标识。
        _THEMES[custom.key] = custom
        return custom
    except Exception:
        return None


def list_themes() -> list[Theme]:
    """按注册顺序返回主题列表副本，供主题菜单构建选项。"""
    return list(_THEMES.values())


def get_theme(key: str) -> Theme:
    """按保存的标识查找主题，旧配置中的未知标识回退到深蓝主题。"""
    return _THEMES.get(key, THEME_DARK_BLUE)


def current_theme() -> Theme:
    """供自绘控件和动态创建的页面读取当前配色。"""
    return _CURRENT


def set_current_theme(key: str) -> Theme:
    """更新进程内的主题引用，样式表应用、控件重绘和保存由调用方负责。"""
    global _CURRENT
    _CURRENT = get_theme(key)
    return _CURRENT


def parse_qcolor(spec: str) -> QColor:
    """支持 #RRGGBB 与 rgba(r, g, b, a) 格式解析为 QColor。"""
    s = (spec or "").strip()
    if s.startswith("rgba(") and s.endswith(")"):
        parts = [p.strip() for p in s[5:-1].split(",")]
        if len(parts) == 4:
            r, g, b = int(float(parts[0])), int(float(parts[1])), int(float(parts[2]))
            af = float(parts[3])
            # 带小数点的 0.0～1.0 表示不透明度比例，整数按 0～255 读取。完全不透明用 1.0 或 255。
            a = int(af * 255) if 0.0 <= af <= 1.0 and "." in parts[3] else int(af)
            return QColor(r, g, b, max(0, min(255, a)))
    return QColor(s)


class GlassBackdropFilter(QObject):
    """为玻璃主题绘制渐变背景，按窗口尺寸和主题标识缓存 QPixmap。"""

    def __init__(self, target: QWidget):
        """将过滤器挂到目标控件上，由 Qt 的父子对象关系管理其生命周期。"""
        super().__init__(target)
        self._cache_key: Optional[Tuple[int, int, str]] = None
        self._cache_pm: Optional[QPixmap] = None
        target.installEventFilter(self)

    def _build_pixmap(self, w: int, h: int, th: Theme) -> QPixmap:
        """用渐变、径向光晕和高光绘制一次背景，结果可在后续绘制时复用。"""
        pm = QPixmap(max(1, w), max(1, h))
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 1) 对角渐变底色
        base = QLinearGradient(0, 0, w, h)
        if th.is_dark:
            base.setColorAt(0.0, QColor("#040d21"))
            base.setColorAt(0.45, QColor("#0b2248"))
            base.setColorAt(1.0, QColor("#071530"))
        else:
            base.setColorAt(0.0, QColor("#c8ddf7"))
            base.setColorAt(0.5, QColor("#e6effb"))
            base.setColorAt(1.0, QColor("#d2e6f5"))
        p.fillRect(0, 0, w, h, base)

        # 2) 柔和环境光晕球（透过半透明卡片形成真实磨砂玻璃层次感）
        orbs = (
            [
                (0.16, 0.18, 0.42, QColor(56, 189, 248, 82), QColor(56, 189, 248, 0)),
                (0.84, 0.24, 0.44, QColor(99, 102, 241, 78), QColor(99, 102, 241, 0)),
                (0.54, 0.85, 0.48, QColor(16, 185, 129, 62), QColor(16, 185, 129, 0)),
            ]
            if th.is_dark
            else [
                (0.15, 0.20, 0.44, QColor(96, 165, 250, 115), QColor(96, 165, 250, 0)),
                (0.85, 0.22, 0.46, QColor(167, 139, 250, 95), QColor(167, 139, 250, 0)),
                (0.52, 0.86, 0.48, QColor(52, 211, 153, 85), QColor(52, 211, 153, 0)),
            ]
        )
        diag = max(w, h)
        for rx, ry, rr, c_in, c_out in orbs:
            cx, cy, rad = w * rx, h * ry, diag * rr
            rg = QRadialGradient(QPointF(cx, cy), rad)
            rg.setColorAt(0.0, c_in)
            rg.setColorAt(1.0, c_out)
            p.fillRect(0, 0, w, h, rg)

        # 3) 细微斜向玻璃高光带
        sheen = QLinearGradient(0, 0, w * 0.7, h * 0.6)
        sheen.setColorAt(0.0, QColor(255, 255, 255, 18 if th.is_dark else 55))
        sheen.setColorAt(0.45, QColor(255, 255, 255, 0))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 10 if th.is_dark else 30))
        p.fillRect(0, 0, w, h, sheen)
        p.end()
        return pm

    def eventFilter(self, obj, event):
        """仅为启用玻璃效果的目标控件处理绘制事件，其他事件交回 Qt。"""
        # 窗口销毁期间 Qt 仍可能派发事件，此时 Python 实例属性可能已清理。
        if event.type() != QEvent.Type.Paint or not hasattr(self, "_cache_key"):
            return False
        th = current_theme()
        if not th.glass or obj is not self.parent():
            return False

        # 直接使用 Qt 传入的控件，避免过滤器再持有父窗口的强引用。
        w, h = obj.width(), obj.height()
        key = (w, h, th.key)
        if self._cache_key != key or self._cache_pm is None:
            self._cache_pm = self._build_pixmap(w, h, th)
            self._cache_key = key
        painter = QPainter(obj)
        painter.drawPixmap(0, 0, self._cache_pm)
        painter.end()
        return True


def install_glass_backdrop(widget: QWidget) -> GlassBackdropFilter:
    """为窗口或弹窗安装磨砂流光背景绘制器。"""
    return GlassBackdropFilter(widget)


def build_qss(t: Theme) -> str:
    """根据主题配色生成全局 QSS（统一覆盖主窗口、弹窗、表格、日志页与告警横幅）。"""
    check_icon = Path(__file__).resolve().with_name("check.svg").as_posix()
    # 弹窗菜单（顶层系统窗口）保持高不透明度，避免部分桌面环境出现黑底
    menu_bg = (
        ("rgba(12, 34, 72, 242)" if t.is_dark else "rgba(250, 253, 255, 246)")
        if t.glass
        else t.panel
    )
    if t.glass:
        top_sheen = (
            "rgba(255, 255, 255, 36)" if t.is_dark else "rgba(255, 255, 255, 225)"
        )
        surface_bg = "transparent"
        group_bg = (
            f"qlineargradient(x1:0, y1:0, x2:0, y2:1, "
            f"stop:0 {'rgba(42, 92, 165, 145)' if t.is_dark else 'rgba(255, 255, 255, 195)'}, "
            f"stop:0.15 {t.panel}, stop:1 {t.panel})"
        )
        header_style = (
            f"background: qlineargradient(x1:0, y1:0, x2:0, y2:1, "
            f"stop:0 {'rgba(32, 74, 138, 175)' if t.is_dark else 'rgba(255, 255, 255, 210)'}, "
            f"stop:1 {t.header_bg}); border-bottom: 1px solid {t.border};"
        )
        card_radius = "8px"
        btn_radius = "5px"
        group_extra = f"border-top: 1px solid {top_sheen};"
    else:
        surface_bg = t.bg
        group_bg = t.panel
        header_style = (
            f"background: {t.header_bg}; border-bottom: 2px solid {t.border};"
        )
        card_radius = "4px"
        btn_radius = "3px"
        group_extra = ""

    qss = f"""
QWidget {{
    background: {surface_bg};
    color: {t.text};
    font-family: 'Microsoft YaHei','Noto Sans CJK SC','WenQuanYi Zen Hei','SimSun',sans-serif;
    font-size: 13px;
}}
QMainWindow, QDialog {{
    background: {t.bg};
    color: {t.text};
}}
QStackedWidget {{
    background: transparent;
}}
QFrame#header {{
    {header_style}
}}
QFrame#footer {{
    background: {t.footer_bg};
    border-top: 1px solid {t.border};
}}
QFrame#loginBanner {{
    background: {t.header_bg};
    border: 1px solid {t.border};
    border-radius: {card_radius};
}}
QFrame#alarmBannerAlarm {{
    background: {t.banner_alarm_bg};
    border: 1px solid {t.red};
    border-radius: {card_radius};
}}
QFrame#alarmBannerWarn {{
    background: {t.banner_warn_bg};
    border: 1px solid {t.yellow};
    border-radius: {card_radius};
}}
QFrame#alarmBannerNormal {{
    background: {t.banner_normal_bg};
    border: 1px solid {t.green};
    border-radius: {card_radius};
}}
QGroupBox {{
    background: {group_bg};
    border: 1px solid {t.border};
    {group_extra}
    border-radius: {card_radius};
    margin-top: 10px;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 6px;
    color: {t.accent};
    font-weight: bold;
    background: transparent;
}}
QPushButton {{
    background: {t.btn_bg};
    border: 1px solid {t.btn_border};
    border-radius: {btn_radius};
    color: {t.btn_text};
    padding: 6px 9px;
    font-size: 13px;
}}
QPushButton:hover {{ background: {t.btn_hover}; }}
QPushButton:checked {{
    background: {t.btn_checked_bg};
    border-color: {t.btn_checked_border};
    color: {t.btn_checked_text};
    font-weight: bold;
}}
QPushButton:disabled {{
    background: {t.btn_disabled_bg};
    border-color: {t.btn_disabled_border};
    color: {t.btn_disabled_text};
}}
QPushButton#userBtn, QPushButton#themeBtn {{
    background: {t.panel_alt};
    border: 1px solid {t.accent};
    border-radius: {btn_radius};
    color: {t.text};
    padding: 5px 10px;
    font-size: 12px;
}}
QPushButton#userBtn:hover, QPushButton#themeBtn:hover {{
    background: {t.btn_hover};
}}
QPushButton#btnPrimary, QPushButton#btnAck {{
    background: {t.primary_bg};
    border: 1px solid {t.primary_border};
    border-radius: {btn_radius};
    color: {t.primary_text};
    font-weight: bold;
    padding: 6px 14px;
}}
QPushButton#btnPrimary:hover, QPushButton#btnAck:hover {{
    background: {t.primary_hover};
}}
QPushButton#btnReset {{
    background: {t.btn_checked_bg};
    border: 1px solid {t.btn_checked_border};
    border-radius: {btn_radius};
    color: {t.btn_checked_text};
    font-weight: bold;
}}
QPushButton#exitBtn, QPushButton#btnDanger {{
    background: {t.danger_bg};
    border: 1px solid {t.danger_border};
    border-radius: {btn_radius};
    color: {t.danger_text};
    padding: 5px 12px;
    font-size: 12px;
    font-weight: bold;
}}
QPushButton#exitBtn:hover, QPushButton#btnDanger:hover {{
    background: {t.danger_hover};
}}
QMenu {{
    background: {menu_bg};
    color: {t.text};
    border: 1px solid {t.border};
    border-radius: {btn_radius};
    padding: 4px 0;
}}
QMenu::item {{ padding: 6px 20px; background: transparent; }}
QMenu::item:selected {{ background: {t.btn_hover}; color: {t.btn_text}; }}
QMenu::separator {{ height: 1px; background: {t.border}; margin: 4px 8px; }}
QTableWidget {{
    background: {t.panel};
    gridline-color: {t.grid};
    color: {t.text};
    alternate-background-color: {t.panel_alt};
    selection-background-color: {t.table_sel_bg};
    selection-color: {t.table_sel_fg};
    border: 1px solid {t.border};
    border-radius: {btn_radius};
}}
QHeaderView::section {{
    background: {t.table_header_bg};
    color: {t.table_header_fg};
    border: 1px solid {t.grid};
    padding: 3px;
    font-weight: bold;
}}
QLineEdit, QComboBox, QDateTimeEdit, QDoubleSpinBox, QSpinBox {{
    background: {t.input_bg};
    color: {t.input_text};
    border: 1px solid {t.input_border};
    border-radius: {btn_radius};
    padding: 3px 6px;
    min-height: 22px;
}}
QLineEdit:focus, QComboBox:focus, QDateTimeEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus {{
    border: 1px solid {t.input_focus};
}}
QLineEdit:disabled, QComboBox:disabled, QDateTimeEdit:disabled, QDoubleSpinBox:disabled, QSpinBox:disabled {{
    background: {t.btn_disabled_bg};
    color: {t.btn_disabled_text};
    border-color: {t.btn_disabled_border};
}}
QComboBox QAbstractItemView {{
    background: {menu_bg};
    color: {t.text};
    selection-background-color: {t.table_sel_bg};
    selection-color: {t.table_sel_fg};
    border: 1px solid {t.border};
}}
QLabel#settingsHeading {{ color: {t.muted}; padding: 4px; }}
QGroupBox#serialForm {{ border: none; margin: 0; background: transparent; }}
QTabWidget::pane {{
    border: 1px solid {t.border};
    background: {t.panel};
    border-radius: {card_radius};
}}
QTabBar::tab {{
    background: {t.tab_bg};
    color: {t.tab_fg};
    border: 1px solid {t.border};
    padding: 6px 18px;
    margin-right: 4px;
    border-top-left-radius: {btn_radius};
    border-top-right-radius: {btn_radius};
    font-weight: bold;
}}
QTabBar::tab:selected {{
    background: {t.tab_sel_bg};
    color: {t.tab_sel_fg};
    border-bottom-color: {t.tab_sel_bg};
}}
QTabBar::tab:hover {{ background: {t.btn_hover}; color: {t.btn_text}; }}
QSlider::groove:horizontal {{ background: {t.panel_alt}; height: 6px; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: {t.accent}; width: 14px; margin:-4px 0; border-radius: 3px; }}
QCheckBox, QRadioButton {{ color: {t.text}; spacing: 5px; background: transparent; }}
QCheckBox::indicator {{
    width: 16px; height: 16px; border: 1px solid {t.muted};
    border-radius: 3px; background: {t.panel_alt};
}}
QCheckBox::indicator:checked {{
    background: {t.primary_bg}; border-color: {t.primary_border};
    image: url("{check_icon}");
}}
QCheckBox::indicator:disabled {{
    background: {t.btn_disabled_bg}; border-color: {t.btn_disabled_text};
}}
QCheckBox::indicator:disabled:checked {{ background: #738096; }}
QCheckBox:disabled, QRadioButton:disabled {{ color: {t.btn_disabled_text}; }}
QTextEdit {{ background: {t.panel_alt}; color: {t.text}; border: 1px solid {t.border}; border-radius: {btn_radius}; }}
QProgressBar {{ background: {t.panel_alt}; border: 1px solid {t.border}; border-radius: 5px; text-align: center; color: {t.text}; }}
QProgressBar::chunk {{ background: {t.green}; border-radius: 4px; }}
QLabel {{ background: transparent; }}
QLabel#title {{ color: {t.accent}; font-size: 21px; font-weight: bold; }}
QLabel#subtitle {{ color: {t.muted}; font-size: 11px; }}
QLabel#ov_power, QLabel#cms_state, QLabel#bms_state_txt {{ color: {t.highlight}; font-size: 26px; font-weight: bold; }}
QLabel#status {{ color: {t.green}; font-size: 13px; }}
"""
    if t.minimal:
        qss += f"""
QFrame#header {{ background:{t.header_bg};border-bottom:1px solid {t.border}; }}
QGroupBox {{ border-radius:5px; }}
QGroupBox::title {{ color:{t.muted};font-weight:normal; }}
QPushButton {{ border-radius:4px; }}
QPushButton:checked {{ font-weight:normal; }}
QPushButton#userBtn, QPushButton#themeBtn {{ border-color:{t.border}; }}
QLabel#title {{ color:{t.text};font-size:20px;font-weight:normal; }}
QLabel#ov_power {{ color:{t.highlight};font-size:30px;font-weight:normal; }}
QHeaderView::section {{ font-weight:normal;padding:5px; }}
QTabBar::tab {{ font-weight:normal; }}
"""
    return qss

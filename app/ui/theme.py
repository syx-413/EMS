# -*- coding: utf-8 -*-
"""EMS 界面配色、主题注册和全局 Qt 样式表生成。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict

from PySide6.QtGui import QColor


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

# 主题常量定义与菜单注册分开。新增可选主题时在这里登记，并使用稳定且唯一的 key。
BUILTIN_THEMES: Dict[str, Theme] = {
    t.key: t
    for t in (
        THEME_DARK_BLUE,
        THEME_LIGHT,
    )
}

_CURRENT: Theme = THEME_DARK_BLUE


def list_themes() -> list[Theme]:
    """按注册顺序返回主题列表副本，供主题菜单构建选项。"""
    return list(BUILTIN_THEMES.values())


def get_theme(key: str) -> Theme:
    """按保存的标识查找主题，旧配置中的未知标识回退到深蓝主题。"""
    return BUILTIN_THEMES.get(key, THEME_DARK_BLUE)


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


def build_qss(t: Theme) -> str:
    """根据主题配色生成全局 QSS（统一覆盖主窗口、弹窗、表格、日志页与告警横幅）。"""
    check_icon = Path(__file__).resolve().with_name("check.svg").as_posix()
    menu_bg = t.panel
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
    return qss

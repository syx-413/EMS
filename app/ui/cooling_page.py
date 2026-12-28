"""液冷与消防页面的布局、静态数据和仿真读数。"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QHeaderView

from ..core.ems_core import EmsCore
from .table_cells import set_cell
from .theme import current_theme
from .ui_ems_hmi import Ui_MainWindow


def layout_cooling(ui: Ui_MainWindow) -> None:
    """左侧集中液冷参数，右侧集中消防和告警。"""
    ui.cool_h.removeWidget(ui.coolRun)
    ui.cool_left.removeWidget(ui.coolFire)
    ui.cool_right.removeWidget(ui.coolSet)
    ui.cool_left.removeWidget(ui.cool_alarm_level)
    ui.cool_left.addWidget(ui.coolRun, 2)
    ui.cool_left.addWidget(ui.coolSet, 1)
    ui.cool_right.insertWidget(0, ui.coolFire, 4)
    ui.cool_right.setStretch(1, 3)
    ui.coolFire_vl.insertWidget(0, ui.cool_alarm_level)
    ui.cool_fire.setRowCount(11)
    ui.cool_alarm.setRowCount(8)
    ui.cool_left.setSpacing(4)
    ui.cool_right.setSpacing(4)
    ui.cool_h.setStretch(0, 4)
    ui.cool_h.setStretch(1, 5)
    ui.cool_alarm.setColumnCount(4)
    ui.cool_alarm.setColumnWidth(3, 60)
    ui.cool_alarm.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
    ui.cool_alarm.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
    for box, title, table, labels in (
        (ui.coolFire, "消防系统", ui.cool_fire, ["监测项目", "状态"]),
        (ui.coolSet, "液冷运行设定", ui.cool_set, ["设定项目", "设定值"]),
        (ui.coolRun, "液冷运行数据", ui.cool_run, ["运行参数", "数值", "单位"]),
        (ui.coolAlarm, "液冷告警信息", ui.cool_alarm, ["告警项目", "数值"] * 2),
    ):
        box.setTitle(title)
        box.layout().setContentsMargins(6, 9, 6, 6)
        table.setHorizontalHeaderLabels(labels)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        height = ui.cms_data1.verticalHeader().defaultSectionSize()
        table.verticalHeader().setDefaultSectionSize(height)
        table.setMinimumHeight(height * table.rowCount() + max(32, table.horizontalHeader().sizeHint().height())
                               + 2 * table.frameWidth())
        table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)


def init_cooling(ui: Ui_MainWindow) -> None:
    fire = ["VOC预警","H2预警","烟感预警","火情已故障","灭火装置启动",
            "传感器1故障","温度传感器2异常","VOC传感器异常","CO传感器异常",
            "H2传感器异常","硬件故障"]
    t = ui.cool_fire
    t.setRowCount(len(fire))
    for i, s in enumerate(fire):
        set_cell(t, i, 0, s)
        set_cell(t, i, 1, "●", current_theme().green)
    run = ["制冷点","加热点","制冷回差","加热回差","水泵档位适配","出水温度",
           "回水温度","环境温度","回水压力","出水压力","压缩机运行转速",
           "水泵运行状态","压缩机停机状态"]
    t = ui.cool_run
    for i, s in enumerate(run):
        set_cell(t, i, 0, s)
        if i in (0, 1, 2, 3, 5, 6, 7):
            set_cell(t, i, 2, "℃")
    st = ["系统开关机","运行模式","控制温度适配","制冷点","加热点"]
    t = ui.cool_set
    for i, s in enumerate(st):
        set_cell(t, i, 0, s)
        set_cell(t, i, 1, "—", current_theme().muted)
    al = ["出水高温","出水低温","出水温度传感器故障","回水温度传感器故障",
          "出水回水压差低","压缩机通信异常","系统高压设定","系统低压设定",
          "排气过热度设定","压缩机过载启动设定","压缩机启动频率设定",
          "压缩机蒸发压力设定","压缩机冷凝压力设定","环境温度传感器异常",
          "压缩机启动频率","缺相逆相故障"]
    t = ui.cool_alarm
    t.setRowCount((len(al) + 1) // 2)
    for i, name in enumerate(al):
        group, row = divmod(i, t.rowCount())
        set_cell(t, row, 2 * group, name)
        set_cell(t, row, 2 * group + 1, "0", current_theme().muted)

    for table in (ui.cool_fire, ui.cool_set, ui.cool_alarm, ui.cool_run):
        for row in range(table.rowCount()):
            for column in range(1, table.columnCount()):
                if table is ui.cool_alarm and column == 2:
                    continue
                if table.item(row, column) is None:
                    set_cell(table, row, column, "")
                table.item(row, column).setTextAlignment(Qt.AlignmentFlag.AlignCenter)


def refresh_cooling(ui: Ui_MainWindow, c: EmsCore) -> None:
    # 液冷页只模拟功率变化对温度的影响。读数顺序与 init_cooling 中的运行数据行一致。
    temp = 25.0 + abs(c.power_kw) * 0.02
    runv = ["25.00","2.00","2.00","2.00","0",f"{temp:.2f}",f"{temp:.2f}",
            "25.00","2.50","2.50","0","停止","停止"]
    for i, v in enumerate(runv):
        set_cell(ui.cool_run, i, 1, v)
    set_cell(ui.cool_set, 0, 1, "on" if c.run else "off")

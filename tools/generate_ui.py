# -*- coding: utf-8 -*-
"""生成 ui/ems_hmi.ui —— 供 Qt Designer 可视化编辑的主界面文件。

执行或导入本脚本都会重写基础布局，可能覆盖在 Qt Designer 中所做的修改。
仅在要从这里的七页定义重建布局时运行 python tools/generate_ui.py。
直接编辑 .ui 后，运行 build_ui.sh 或 build_ui.bat 生成主窗口导入的 Python 模块。
Led、DualTrendChart 和 WiringDiagram 的实现位于 app.ui.hmi_widgets。
"""

import xml.etree.ElementTree as ET
from pathlib import Path
from xml.dom import minidom

OUT = Path(__file__).resolve().parent.parent / "ui" / "ems_hmi.ui"

# 这里只列出固定的七个页面。日志管理页及其导航按钮由主窗口在运行时添加。
PAGE_NAMES = ["总览", "PCS", "BMS", "CMS", "液冷消防", "通讯/IO状态", "充放电策略"]
_spacer_seq = [0]


# ---------------- XML 辅助 ----------------
def prop(parent, name, vtype, value, stdset=False):
    """写入一个带类型的属性，传入 stdset=True 时生成 stdset="0"，让 Qt 通过属性名赋值。"""
    e = ET.SubElement(parent, "property", {"name": name})
    if stdset:
        e.set("stdset", "0")
    v = ET.SubElement(e, vtype)
    if vtype == "bool":
        v.text = "true" if value else "false"
    else:
        v.text = str(value)
    return e


def widget(parent, cls, name, text=None, objname_style=None, extra=None):
    """构建具名控件，可传入 extra 回调补充控件特有的 XML 属性。"""
    # 控件名还用于 hmi.py 的事件绑定和主题选择器，改名须同步更新引用。
    w = ET.SubElement(parent, "widget", {"class": cls, "name": name})
    if text is not None:
        prop(w, "text", "string", text)
    if objname_style:
        w.set("class", cls)  # noqa
        # 这段旧样式代码未启用，目前依靠实际 objectName 匹配 QSS 选择器。
        prop(
            w, "styleSheet", "string", "QLabel { background:transparent; }"
        ) if False else None
    if extra:
        extra(w)
    return w


def style(w, sheet):
    """为当前控件写入局部样式表，注意与运行时全局主题的优先级。"""
    prop(w, "styleSheet", "string", sheet)


def fixedsize(w, width=None, height=None):
    """将指定维度的最小值和最大值设为相同尺寸，未指定的维度交给布局。"""
    if width is not None:
        prop(w, "minimumWidth", "number", width)
        prop(w, "maximumWidth", "number", width)
    if height is not None:
        prop(w, "minimumHeight", "number", height)
        prop(w, "maximumHeight", "number", height)


def expand(w, horizontal=True, vertical=True):
    """分别设置水平和垂直的伸缩策略，允许控件占用剩余空间。"""
    sp = ET.SubElement(w, "property", {"name": "sizePolicy"})
    e = ET.SubElement(
        sp,
        "sizepolicy",
        {
            "hsizetype": "Expanding" if horizontal else "Preferred",
            "vsizetype": "Expanding" if vertical else "Preferred",
        },
    )
    ET.SubElement(e, "horstretch").text = "0"
    ET.SubElement(e, "verstretch").text = "0"


def layout(parent, cls, name, margins=None, spacing=None):
    """创建具名布局，按左、上、右、下的顺序写入四边留白。"""
    l = ET.SubElement(parent, "layout", {"class": cls, "name": name})
    if margins is not None:
        for k, v in zip(
            ("leftMargin", "topMargin", "rightMargin", "bottomMargin"), margins
        ):
            prop(l, k, "number", v)
    if spacing is not None:
        prop(l, "spacing", "number", spacing)
    return l


def item(parent):
    """为布局中的控件、子布局或间隔项创建一层 item 包装。"""
    return ET.SubElement(parent, "item")


def label(parent, name, text="", role=None, align=None, wrap=False):
    """生成文字标签，可选居中或自动换行，样式角色由运行时代码处理。"""
    w = ET.SubElement(parent, "widget", {"class": "QLabel", "name": name})
    prop(w, "text", "string", text)
    if align == "center":
        e = ET.SubElement(w, "property", {"name": "alignment"})
        ET.SubElement(e, "set").text = "Qt::AlignHCenter|Qt::AlignVCenter"
    if wrap:
        prop(w, "wordWrap", "bool", True)
    return w


def button(parent, name, text, checkable=False, checked=False, shortcut=None):
    """生成按钮，分别指定是否可切换、初始选中状态和快捷键。"""
    w = ET.SubElement(parent, "widget", {"class": "QPushButton", "name": name})
    prop(w, "text", "string", text)
    if checkable:
        prop(w, "checkable", "bool", True)
    if checked:
        prop(w, "checked", "bool", True)
    if shortcut:
        prop(w, "shortcut", "string", shortcut)
    return w


def checkbox(parent, name, text, checked=False):
    """生成复选框，初始勾选状态只影响加载布局时的默认值。"""
    w = ET.SubElement(parent, "widget", {"class": "QCheckBox", "name": name})
    prop(w, "text", "string", text)
    if checked:
        prop(w, "checked", "bool", True)
    return w


def table(parent, name, headers, nrows, widths, stretch_col=None, editable=False):
    """声明表头和初始行数，默认整行选择、禁止编辑，计划表可单独开启编辑。"""
    w = ET.SubElement(parent, "widget", {"class": "QTableWidget", "name": name})
    prop(w, "alternatingRowColors", "bool", True)
    prop(
        w,
        "editTriggers",
        "enum",
        "QAbstractItemView::DoubleClicked"
        if editable
        else "QAbstractItemView::NoEditTriggers",
    )
    prop(w, "selectionBehavior", "enum", "QAbstractItemView::SelectRows")
    prop(w, "verticalScrollBarPolicy", "enum", "Qt::ScrollBarAlwaysOff")
    prop(w, "horizontalScrollBarPolicy", "enum", "Qt::ScrollBarAlwaysOff")
    expand(w)
    # 默认列宽只读取 widths[0]，因此 widths 不能为空。各列拉伸策略在运行时设置。
    ha = ET.SubElement(w, "attribute", {"name": "horizontalHeaderDefaultSectionSize"})
    ET.SubElement(ha, "number").text = str(widths[0])
    va = ET.SubElement(w, "attribute", {"name": "verticalHeaderVisible"})
    ET.SubElement(va, "bool").text = "false"
    va = ET.SubElement(w, "attribute", {"name": "verticalHeaderDefaultSectionSize"})
    ET.SubElement(va, "number").text = "22"
    for _ in range(nrows):
        ET.SubElement(w, "row")
    # zip 会在较短序列结束时停止，表头与宽度列表长度必须相等，以免丢列。
    for txt, wd in zip(headers, widths):
        c = ET.SubElement(w, "column")
        p = ET.SubElement(c, "property", {"name": "text"})
        ET.SubElement(p, "string").text = txt
        if stretch_col is not None and headers.index(txt) == stretch_col:
            pass  # 列拉伸在代码中设置
    return w


def spinbox(parent, name, lo, hi, dec, val):
    """将小数位数、上下界和初值写入数值框，单位应与相邻标签保持一致。"""
    w = ET.SubElement(parent, "widget", {"class": "QDoubleSpinBox", "name": name})
    prop(w, "decimals", "number", dec)
    prop(w, "minimum", "double", lo)
    prop(w, "maximum", "double", hi)
    prop(w, "value", "double", val)
    return w


def group(parent, name, title):
    """创建带标题的分组框，内部布局由调用方添加。"""
    w = ET.SubElement(parent, "widget", {"class": "QGroupBox", "name": name})
    prop(w, "title", "string", title)
    return w


def frame(parent, name):
    """创建具名 QFrame，供布局嵌套和样式表选择器定位。"""
    return ET.SubElement(parent, "widget", {"class": "QFrame", "name": name})


def led(parent, name, text="", color="#46eb82", width=70):
    """生成 Led 提升控件，属性名须与 hmi_widgets.Led 的 Qt 属性一致。"""
    w = ET.SubElement(parent, "widget", {"class": "Led", "name": name})
    prop(w, "ledText", "string", text, stdset=True)
    prop(w, "ledColor", "string", color, stdset=True)
    fixedsize(w, width=width, height=22)
    return w


def chart(parent, name):
    """生成可伸缩的双段趋势图，采样值在运行时由主窗口推送。"""
    w = ET.SubElement(parent, "widget", {"class": "DualTrendChart", "name": name})
    expand(w)
    return w


def spacer(parent, vertical=True):
    """为每个间隔项生成唯一名称，默认沿垂直方向伸展。"""
    _spacer_seq[0] += 1
    s = ET.SubElement(parent, "spacer", {"name": f"spacer_{_spacer_seq[0]}"})
    prop(s, "orientation", "enum", "Qt::Vertical" if vertical else "Qt::Horizontal")
    sh = ET.SubElement(
        ET.SubElement(s, "property", {"name": "sizeHint", "stdset": "0"}), "size"
    )
    ET.SubElement(sh, "width").text = "20"
    ET.SubElement(sh, "height").text = "40"
    return s


def page(parent, name, title):
    """创建带页标题的堆叠页面，返回页面和用于追加内容的垂直布局。"""
    w = ET.SubElement(parent, "widget", {"class": "QWidget", "name": name})
    vl = layout(w, "QVBoxLayout", f"{name}_vl", margins=(12, 10, 12, 10), spacing=6)
    h = label(item(vl), f"{name}_title", title, align="center")
    h.set("name", f"{name}_title")
    return w, vl


# =================== 构建 .ui ===================
ui = ET.Element("ui", {"version": "4.0"})
# 将维护提示放到 Qt 表单的 comment 中，pyside6-uic 会自动把它带入生成文件的头部。
ET.SubElement(ui, "comment").text = (
    "基础布局来自 ui/ems_hmi.ui。修改布局后运行 build_ui.sh 或 build_ui.bat 重新生成 Python 文件。\n"
    "setupUi 创建控件，retranslateUi 更新可翻译文字。请保留 app/ui/hmi.py 引用的 objectName。\n"
    "日志页、PCS 只读监测面板和账号弹窗由运行时代码组装，请勿手工编辑生成文件。"
)
ET.SubElement(ui, "class").text = "MainWindow"

mw = ET.SubElement(ui, "widget", {"class": "QMainWindow", "name": "MainWindow"})
prop(mw, "windowTitle", "string", "储能柜EMS  —  台区储能频率响应系统")
geo = ET.SubElement(ET.SubElement(mw, "property", {"name": "geometry"}), "rect")
for k, v in (("x", 0), ("y", 0), ("width", 1360), ("height", 860)):
    ET.SubElement(geo, k).text = str(v)

central = ET.SubElement(mw, "widget", {"class": "QWidget", "name": "centralwidget"})
root = layout(central, "QVBoxLayout", "root", margins=(0, 0, 0, 0), spacing=0)

# ---------------- 顶部标题栏 ----------------
hdr = frame(item(root), "header")
prop(
    hdr,
    "styleSheet",
    "string",
    "QFrame#header{background:#0a2860;border-bottom:2px solid #2d6bb0;}",
)
fixedsize(hdr, height=58)
hl = layout(hdr, "QHBoxLayout", "header_hl", margins=(16, 4, 12, 4), spacing=6)
t = label(item(hl), "title", "储能柜EMS")
s = label(item(hl), "subtitle", "台区储能 · 频率响应型")
# 导航按钮顺序须与下方堆叠页面一致。
nav_group = "navGroup"
for i, name in enumerate(PAGE_NAMES):
    b = button(
        item(hl),
        f"navBtn{i}",
        name,
        checkable=True,
        checked=(i == 0),
        shortcut=f"Ctrl+{i + 1}",
    )
spacer(item(hl), vertical=False)
label(item(hl), "clock", "")

# ---------------- 主页面堆栈 ----------------
stack = ET.SubElement(
    item(root), "widget", {"class": "QStackedWidget", "name": "stack"}
)

# ========== 页 0 总览 ==========
pg, vl = page(stack, "pageOverview", "总览  /  系统主接线图")
body = layout(item(vl), "QHBoxLayout", "ov_body", spacing=12)
left = group(item(body), "ovLeft", "储能状态")
fixedsize(left, width=250)
gl = layout(left, "QGridLayout", "ovLeft_gl", margins=(9, 9, 9, 9), spacing=6)
label(gl, "lbl_ov_power", "充放电功率设置")
big = label(gl, "ov_power", "0.00 kW")
big.set("name", "ov_power")


# 用 row/column 需要 item 带 row/col 属性；grid 辅助
def gitem(gl, row, col, rowSpan=1, colSpan=1):
    """在网格布局中按从 0 开始的行列坐标创建条目，可指定跨行或跨列。"""
    it = ET.SubElement(gl, "item", {"row": str(row), "column": str(col)})
    if rowSpan > 1:
        it.set("rowspan", str(rowSpan))
    if colSpan > 1:
        it.set("colspan", str(colSpan))
    return it


# 重写：上面的 label 直接进 gl 默认 0,0；下面用 gitem
# 清理：删除刚才两个直接子级 widget（它们没有 row/col，uic 会报错）
for w in list(gl):
    if w.tag == "widget":
        gl.remove(w)
label(gitem(gl, 0, 0, colSpan=3), "lbl_ov_power", "充放电功率设置")
label(gitem(gl, 1, 0, colSpan=3), "ov_power", "0.00 kW")
for r, (lab, sw, btn, txt) in enumerate(
    [
        ("PCS开关机设置", "ov_pcs_sw", "运行", "ov_pcs_txt"),
        ("电网侧断路器", "ov_brk_sw", "合闸", "ov_brk_txt"),
        ("充放电功能投退", "ov_en_sw", "投入", "ov_en_txt"),
    ],
    start=2,
):
    label(gitem(gl, r, 0, colSpan=2), f"lbl_{lab}", lab)
    button(gitem(gl, r, 2), sw, btn, checkable=True)
    label(gitem(gl, r, 3), txt, "OFF")
label(gitem(gl, 5, 0, colSpan=2), "lbl_ov_mode", "控制模式")
button(gitem(gl, 5, 2), "ov_auto", "自动", checkable=True, checked=True)
button(gitem(gl, 5, 3), "ov_manual", "手动", checkable=True)
button(gitem(gl, 6, 0, colSpan=2), "ov_btn_start", "启动")
button(gitem(gl, 6, 2, colSpan=2), "ov_btn_stop", "停机")
button(gitem(gl, 7, 0, colSpan=4), "ov_btn_reset", "SOC=50%")
label(gitem(gl, 8, 0, colSpan=4), "lbl_ov_alarm", "系统故障告警信号")
ledrow = layout(gitem(gl, 9, 0, colSpan=4), "QHBoxLayout", "ov_ledrow")
for k, txt, col in [
    ("led_run", "运行", "#46eb82"),
    ("led_charge", "充电", "#78dcff"),
    ("led_discharge", "放电", "#ffe65a"),
    ("led_fault", "故障", "#ff5f5f"),
]:
    led(item(ledrow), k, txt, col)

right = group(item(body), "ovRight", "系统主接线图")
expand(right)
gr = layout(right, "QGridLayout", "ovRight_gl", margins=(9, 9, 9, 9), spacing=5)
wd = ET.SubElement(
    gitem(gr, 0, 0, colSpan=6),
    "widget",
    {"class": "WiringDiagram", "name": "wiring_diagram"},
)
expand(wd)
# 接线图下方不再重复显示电网电压/频率/充放电功率等文字信息，
# 这些数值已集成在接线图右侧数据框中；此处为 2 行 3 列布置的通信状态灯，
# 每项占相邻两列（标签 + 指示灯）。
_comm = [
    ("PCS通信", "led_pcs"),
    ("BMS通信", "led_bms"),
    ("CMS通信", "led_cms"),
    ("IO通信", "led_io"),
    ("液冷通信", "led_cool"),
    ("消防通信", "led_fire"),
]
for i, (lab, key) in enumerate(_comm):
    r = 2 + i // 3
    c = i % 3
    cell = widget(gitem(gr, r, c), "QFrame", f"cell_{key}")
    hl = layout(cell, "QHBoxLayout", f"hl_{key}", margins=(0, 0, 0, 0), spacing=4)
    label(item(hl), f"lbl_{key}", lab)
    led(item(hl), key, "", "#46eb82", width=22)
    spacer(item(hl), vertical=False)
chart(gitem(gr, 4, 0, colSpan=6), "trend_chart")

# ========== 页 1 PCS ==========
# 这里定义的是模拟操作区。连接只读串口时，主窗口切换到运行时创建的 PCS 监测面板。
pg, vl = page(stack, "pagePCS", "PCS  /  设备信息")
h = layout(item(vl), "QHBoxLayout", "pcs_h", spacing=10)
g1 = group(item(h), "pcsRun", "运行数据")
l1 = layout(g1, "QVBoxLayout", "pcsRun_vl", margins=(4, 4, 4, 4))
table(item(l1), "pcs_table", ["项目", "数值", "单位"], 9, [200, 120, 70])
g2 = group(item(h), "pcsFault", "故障信息")
l2 = layout(g2, "QVBoxLayout", "pcsFault_vl", margins=(4, 4, 4, 4))
table(
    item(l2),
    "pcs_fault",
    ["故障信息", "状态", "故障信息", "状态"],
    12,
    [180, 85, 180, 85],
)
bottom = layout(item(vl), "QHBoxLayout", "pcs_bottom")
gb = group(item(bottom), "pcsSet", "状态设定")
lb = layout(gb, "QHBoxLayout", "pcsSet_hl")
button(item(lb), "pcs_btn_run", "PCS开关机指令")
button(item(lb), "pcs_btn_reset", "PCS故障复位指令")
led(item(lb), "led_pcs_run", "PCS运行", "#46eb82")
gs = group(item(bottom), "pcsRunSet", "运行设定")
ls = layout(gs, "QHBoxLayout", "pcsRunSet_hl")
label(item(ls), "lbl_pcs_set", "有功功率设置 (kW)")
spinbox(item(ls), "pcs_set", -100, 100, 2, 0)
label(item(ls), "lbl_pcs_hint", "正值放电 / 负值充电；修改后自动切换手动模式")

# ========== 页 2 BMS ==========
pg, vl = page(stack, "pageBMS", "BMS  /  电池管理系统")
h = layout(item(vl), "QHBoxLayout", "bms_h", spacing=10)
g1 = group(item(h), "bmsRun", "运行数据")
l1 = layout(g1, "QVBoxLayout", "bmsRun_vl", margins=(4, 4, 4, 4))
table(item(l1), "bms_table", ["项目", "数值", "单位"], 12, [190, 100, 60])
g2 = group(item(h), "bmsState", "运行状态")
l2 = layout(g2, "QVBoxLayout", "bmsState_vl", margins=(4, 4, 4, 4))
table(item(l2), "bms_state", ["运行状态", "信号"], 9, [140, 80])
g3 = group(item(h), "bmsFault", "电池故障")
l3 = layout(g3, "QVBoxLayout", "bmsFault_vl", margins=(4, 4, 4, 4))
table(
    item(l3), "bms_fault", ["电池故障", "轻度", "中度", "重度"], 12, [160, 60, 60, 60]
)
for g, stretch in ((g1, 2), (g2, 1), (g3, 2)):
    # 通过 sizePolicy 近似 stretch
    pass
bottom = layout(item(vl), "QHBoxLayout", "bms_bottom")
gb = group(item(bottom), "bmsBatState", "电池状态")
lb = layout(gb, "QHBoxLayout", "bmsBatState_hl")
label(item(lb), "lbl_bms_state", "充放电状态")
label(item(lb), "bms_state_txt", "待机")
for name, title in (("bms_soc", "SOC (%)"), ("bms_soh", "SOH (%)")):
    g = group(item(bottom), f"g_{name}", title)
    l = layout(g, "QHBoxLayout", f"{name}_hl")
    bar = ET.SubElement(item(l), "widget", {"class": "QProgressBar", "name": name})
    prop(bar, "minimum", "number", 0)
    prop(bar, "maximum", "number", 100)
    prop(bar, "value", "number", 98 if name == "bms_soh" else 0)

# ========== 页 3 CMS ==========
pg, vl = page(stack, "pageCMS", "CMS  /  电容管理系统（Modbus RTU 采集）")
h = layout(item(vl), "QHBoxLayout", "cms_h", spacing=10)
left = layout(item(h), "QHBoxLayout", "cms_left", spacing=10)
g1 = group(item(left), "cmsData1", "CMS 电池堆数据 ①  (0xA669~0xA672)")
l1 = layout(g1, "QVBoxLayout", "cmsData1_vl", margins=(4, 4, 4, 4))
table(
    item(l1),
    "cms_data1",
    ["数据名称", "数值", "单位"],
    10,
    [170, 80, 55],
    stretch_col=0,
)
g2 = group(item(left), "cmsData2", "CMS 电池堆数据 ②  (0xA673~0xA67C)")
l2 = layout(g2, "QVBoxLayout", "cmsData2_vl", margins=(4, 4, 4, 4))
table(
    item(l2),
    "cms_data2",
    ["数据名称", "数值", "单位"],
    10,
    [170, 80, 55],
    stretch_col=0,
)
mid = layout(item(h), "QVBoxLayout", "cms_mid", spacing=6)
gb = group(item(mid), "cmsStateBox", "系统运行状态")
lb = layout(gb, "QHBoxLayout", "cmsStateBox_hl")
label(item(lb), "cms_state", "初始化")
label(item(mid), "cms_fault", "故障代码: 0  无故障")
gp = group(item(mid), "cmsProtocol", "Modbus RTU 规约")
lp = layout(gp, "QVBoxLayout", "cmsProtocol_vl", margins=(4, 4, 4, 4))
protocol = (
    "通信规约（485通信版本_CMS）\n从站号 1  功能码 03H\n115200 / 8 / N / 1\n"
    "起始 0xA669  数量 0x14\n字节序 高字节在前\nCRC16 低字节在前\n"
    "请求帧 01 03 A6 69 00 14 B7 51\n全部寄存器只读（无 10H 写）"
)
label(item(lp), "cms_protocol_text", protocol, wrap=True)
label(item(mid), "cms_comm", "数据源: 模拟")
bottom = layout(item(vl), "QHBoxLayout", "cms_bottom", spacing=10)
g3 = group(item(bottom), "cmsWarnBox", "预警状态字 0xA67A（1=预警）")
l3 = layout(g3, "QVBoxLayout", "cmsWarn_vl", margins=(4, 4, 4, 4))
table(
    item(l3),
    "cms_warn",
    ["BIT", "预警定义", "状态", "BIT", "预警定义", "状态"],
    8,
    [42, 300, 46, 42, 300, 46],
    stretch_col=1,
)
g4 = group(item(bottom), "cmsAlarmBox", "报警状态字 0xA67B（1=报警）")
l4 = layout(g4, "QVBoxLayout", "cmsAlarm_vl", margins=(4, 4, 4, 4))
table(
    item(l4),
    "cms_alarm",
    ["BIT", "报警定义", "状态", "BIT", "报警定义", "状态"],
    8,
    [42, 300, 46, 42, 300, 46],
    stretch_col=1,
)
ctrl = layout(item(vl), "QHBoxLayout", "cms_ctrl")
checkbox(item(ctrl), "cms_sim", "模拟数据源", checked=True)
label(item(ctrl), "lbl_cms_port", "串口:")
pe = ET.SubElement(item(ctrl), "widget", {"class": "QLineEdit", "name": "cms_port"})
prop(pe, "text", "string", "COM3")
fixedsize(pe, width=90)
prop(pe, "enabled", "bool", False)
label(item(ctrl), "cms_baud", "115200 8N1")
cms_btn = button(item(ctrl), "cms_btn", "开始采集")
prop(cms_btn, "enabled", "bool", False)
config_btn = button(item(ctrl), "cms_config_btn", "串口配置")
prop(config_btn, "toolTip", "string", "打开 CMS 串口配置窗口")
label(item(ctrl), "cms_stat", "采集: 成功 0 / 失败 0")
spacer(item(ctrl), vertical=False)

# ========== 页 4 液冷消防 ==========
pg, vl = page(stack, "pageCooling", "液冷消防  /  液冷机组与消防系统")
h = layout(item(vl), "QHBoxLayout", "cool_h", spacing=10)
left = layout(item(h), "QVBoxLayout", "cool_left")
label(item(left), "cool_alarm_level", "报警等级  0")
g1 = group(item(left), "coolFire", "消防系统")
l1 = layout(g1, "QVBoxLayout", "coolFire_vl", margins=(4, 4, 4, 4))
table(item(l1), "cool_fire", ["项目", "数值"], 12, [170, 70])
g2 = group(item(h), "coolRun", "运行数据")
l2 = layout(g2, "QVBoxLayout", "coolRun_vl", margins=(4, 4, 4, 4))
table(item(l2), "cool_run", ["运行数据", "数值", "单位"], 13, [170, 90, 60])
right = layout(item(h), "QVBoxLayout", "cool_right")
g3 = group(item(right), "coolSet", "运行设定")
l3 = layout(g3, "QVBoxLayout", "coolSet_vl", margins=(4, 4, 4, 4))
table(item(l3), "cool_set", ["运行设定", "数值"], 5, [140, 80])
g4 = group(item(right), "coolAlarm", "告警信息")
l4 = layout(g4, "QVBoxLayout", "coolAlarm_vl", margins=(4, 4, 4, 4))
table(item(l4), "cool_alarm", ["告警信息", "数值"], 16, [170, 60])

# ========== 页 5 通讯 IO ==========
pg, vl = page(stack, "pageIO", "通讯 / IO状态")
h = layout(item(vl), "QHBoxLayout", "io_h", spacing=10)
for title, name, headers, nrows, widths in [
    ("设备通讯状态", "io_comm", ["设备通讯状态", "信号"], 9, [220, 70]),
    ("DI信号状态", "io_di", ["DI信号状态", "状态"], 8, [240, 70]),
    ("DO动作状态", "io_do", ["DO动作状态", "状态"], 8, [250, 70]),
]:
    g = group(item(h), f"g_{name}", title)
    l = layout(g, "QVBoxLayout", f"{name}_vl", margins=(4, 4, 4, 4))
    table(item(l), name, headers, nrows, widths)
gb = group(item(vl), "ioFaultBox", "故障注入")
lb = layout(gb, "QHBoxLayout", "ioFault_hl")
checkbox(item(lb), "io_fault", "模拟通信故障（注入后系统保护停机）")

# ========== 页 6 充放电策略 ==========
pg, vl = page(stack, "pageStrategy", "充放电策略  /  策略选择与计划功率曲线")
gs = group(item(vl), "stStrategyBox", "控制策略选择")
ls = layout(gs, "QHBoxLayout", "stStrategy_hl")
rb1 = ET.SubElement(
    item(ls), "widget", {"class": "QRadioButton", "name": "st_strategy_freq"}
)
prop(rb1, "text", "string", "根据频率充放电（f>50Hz 充电 / f<50Hz 放电）")
prop(rb1, "checked", "bool", True)
rb2 = ET.SubElement(
    item(ls), "widget", {"class": "QRadioButton", "name": "st_strategy_plan"}
)
prop(rb2, "text", "string", "计划充放电（按下方 24 小时功率曲线运行）")
label(item(ls), "st_strategy_hint", "当前策略：频率响应")
g = group(item(vl), "stPlanBox", "充放电计划功率曲线设置")
l = layout(g, "QVBoxLayout", "stPlan_vl", margins=(4, 4, 4, 4))
table(
    item(l),
    # 24 个小时分成三组，每组 8 行。改动行列顺序时同时检查主窗口的计划读写逻辑。
    "st_plan",
    ["时间", "值 (kW)", "时间", "值 (kW)", "时间", "值 (kW)"],
    8,
    [170, 90, 170, 90, 170, 90],
    editable=True,
)
bottom = layout(item(vl), "QHBoxLayout", "st_bottom", spacing=10)
gp = group(item(bottom), "stParams", "SOC 与频率响应参数")
lp = layout(gp, "QGridLayout", "stParams_gl", margins=(9, 9, 9, 9), spacing=6)
for i, (lab, key, lo, hi, dec, val) in enumerate(
    [
        ("SOC上限 (%)", "st_soc_max", 50, 100, 1, 95),
        ("SOC下限 (%)", "st_soc_min", 0, 50, 1, 10),
        ("最大功率 (kW)", "st_pmax", 10, 500, 1, 100),
        ("死区 (Hz)", "st_dead", 0.01, 0.5, 3, 0.05),
        ("下垂 (kW/Hz)", "st_droop", 10, 2000, 1, 250),
    ]
):
    label(gitem(lp, i, 0), f"lbl_{key}", lab)
    spinbox(gitem(lp, i, 1), key, lo, hi, dec, val)
button(gitem(lp, 5, 0), "st_btn_edit", "参数修改")
button(gitem(lp, 5, 1), "st_btn_save", "参数保存")
gs = group(item(bottom), "stSource", "频率源与运行控制")
ls = layout(gs, "QGridLayout", "stSource_gl", margins=(9, 9, 9, 9), spacing=6)
checkbox(gitem(ls, 0, 0), "st_sim", "模拟频率源", checked=True)
checkbox(gitem(ls, 0, 1), "st_sweep", "自动扫频演示", checked=True)
checkbox(gitem(ls, 0, 2), "st_csv", "记录 CSV")
label(gitem(ls, 1, 0, colSpan=3), "lbl_st_sim", "模拟频率 (Hz)")
sl = ET.SubElement(
    gitem(ls, 2, 0, colSpan=3), "widget", {"class": "QSlider", "name": "st_sim_slider"}
)
prop(sl, "orientation", "enum", "Qt::Horizontal")
prop(sl, "minimum", "number", 4800)
prop(sl, "maximum", "number", 5200)
prop(sl, "value", "number", 5000)
label(gitem(ls, 3, 0), "st_sim_val", "50.000 Hz")
button(gitem(ls, 3, 1), "st_btn_clear", "清空日志")
label(
    gitem(ls, 4, 0, colSpan=3),
    "lbl_st_strategy",
    "策略：f > 50Hz 充电 | f < 50Hz 放电 | 死区 ±0.05Hz",
)
log = ET.SubElement(item(vl), "widget", {"class": "QTextEdit", "name": "log"})
prop(log, "readOnly", "bool", True)

# ---------------- 底部状态栏 ----------------
ftr = frame(item(root), "footer")
prop(
    ftr,
    "styleSheet",
    "string",
    "QFrame#footer{background:#082252;border-top:1px solid #2d6bb0;}",
)
fixedsize(ftr, height=34)
fl = layout(ftr, "QHBoxLayout", "footer_hl", margins=(16, 0, 12, 0))
label(item(fl), "status", "系统就绪")

# ---------------- 自定义控件注册 ----------------
# header 字段会成为生成文件中的 Python 导入路径，移动自绘控件后要同步修改。
cws = ET.SubElement(ui, "customwidgets")
for cls, base, header in [
    ("Led", "QWidget", "app.ui.hmi_widgets"),
    ("DualTrendChart", "QWidget", "app.ui.hmi_widgets"),
    ("WiringDiagram", "QWidget", "app.ui.hmi_widgets"),
]:
    cw = ET.SubElement(cws, "customwidget")
    ET.SubElement(cw, "class").text = cls
    ET.SubElement(cw, "extends").text = base
    ET.SubElement(cw, "header").text = header

ET.SubElement(ui, "resources")
ET.SubElement(ui, "connections")

# ---------------- 输出（格式化） ----------------
raw = ET.tostring(ui, encoding="utf-8")
pretty = minidom.parseString(raw).toprettyxml(indent=" ", encoding="utf-8")
# 脚本在这里直接覆盖基础布局。若已在 Designer 中改动，请先将改动合并回此脚本。
with open(OUT, "wb") as f:
    f.write(pretty)
print("已生成:", OUT.resolve())

# -*- coding: utf-8 -*-
# 将运行时组装的页面导出为设计快照。不要用快照覆盖基础布局 ui/ems_hmi.ui。
"""Export the assembled EMS pages and dialogs as standalone Qt Designer forms.

Run: .venv/Scripts/python.exe tools/export_current_ui.py
The application keeps using its existing forms and Python logic. Exports are
design snapshots in ui/exported; painting widgets have bundled image previews.
"""

from __future__ import annotations

import argparse
from contextlib import closing
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
# 在创建 QApplication 前选择离屏平台，避免导出过程中弹出真实窗口。
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QBuffer, QDir, QIODevice, QObject, Qt
from PySide6.QtDesigner import QFormBuilder
from PySide6.QtGui import QFont, QFontDatabase
from PySide6 import QtWidgets
from PySide6.QtWidgets import (
    QApplication, QBoxLayout, QDialog, QFormLayout, QGridLayout, QLabel,
    QLayout, QMainWindow, QTableWidget, QWidget, QAbstractSpinBox,
    QAbstractScrollArea, QComboBox, QDialogButtonBox, QStackedWidget,
    QTabWidget,
)

from app.ui import hmi
from app.alarms.alarm_notifications import AlarmNotificationCard
from app.alarms.alarm_popup import AlarmRecord
from app.ui.auth_ui import (
    AdminAuthDialog, ChangePasswordDialog, LoginDialog, UserManageDialog,
    _ResetPasswordDialog, _UserEditDialog,
)
from app.communications.cms_config import CmsConfig
from app.storage.db import EmsDatabase, LEVEL_ALARM, LEVEL_WARN
from app.ui.hmi_widgets import DualTrendChart, Led, WiringDiagram
from app.ui.theme import build_qss, current_theme, load_custom_theme, set_current_theme


def set_property(element: ET.Element, name: str, kind: str, value) -> ET.Element:
    """先删除同名属性，再按 Qt Designer 要求的类型和值重写属性节点。"""
    for old in element.findall("property"):
        if old.get("name") == name:
            element.remove(old)
    prop = ET.SubElement(element, "property", {"name": name})
    child = ET.SubElement(prop, kind)
    if kind == "bool":
        child.text = "true" if value else "false"
    else:
        child.text = str(value)
    return prop


class FormExporter:
    """将运行中的控件树转换为独立的 Designer 表单，并记录预览图与校验清单。"""
    def __init__(self, output: Path, application: QApplication):
        """准备导出目录与图片子目录，所有表单共享同一个 Qt 应用实例。"""
        self.output = output
        self.output.mkdir(parents=True, exist_ok=True)
        (self.output / "previews").mkdir(exist_ok=True)
        self.application = application
        self.forms: list[dict] = []
        self.counter = 0

    def _name_objects(self, root: QWidget) -> dict[str, QObject]:
        """为匿名对象补名，同名对象保留原样式标识并分配唯一的 objectName。"""
        objects = [root, *root.findChildren(QObject)]
        for owner in objects:
            for attr, value in vars(owner).items():
                if isinstance(value, (QWidget, QLayout)) and not value.objectName():
                    value.setObjectName(attr.lstrip("_") or "control")
        used: dict[str, QObject] = {}
        for obj in objects:
            name = obj.objectName()
            if not name:
                self.counter += 1
                name = f"{obj.metaObject().className()}_{self.counter}"
            original = name
            index = 2
            while name in used and used[name] is not obj:
                name = f"{original}_{index}"
                index += 1
            # 原来的 QSS 可能按对象名选中多个控件，改名后用动态属性恢复这组匹配关系。
            if name != original:
                used[original].setProperty("exportStyleRole", original)
                obj.setProperty("exportStyleRole", original)
            obj.setObjectName(name)
            used[name] = obj
        return used

    @staticmethod
    def _base_class(widget: QWidget) -> str:
        """沿继承链寻找 Qt 原生控件类，使导出文件可在没有项目插件时打开。"""
        for cls in type(widget).__mro__:
            name = cls.__name__
            if name.startswith("Q") and getattr(QtWidgets, name, None) is cls:
                return name
        return "QWidget"

    def _normalize(self, document: ET.Element, root: QWidget,
                   objects: dict[str, QObject], stem: str) -> None:
        """整理运行时属性、容器、图像和布局，让导出的 XML 可在 Designer 中重载。"""
        root_node = document.find("widget")
        assert root_node is not None
        self._containers(root_node, objects)
        # 只保存设计属性，剔除运行状态和 Qt 内部实现细节。
        omit = {
            "objectName", "visible", "pos", "size", "windowFilePath",
            "windowModality", "modal", "windowOpacity", "windowModified",
            "updatesEnabled", "windowIconText", "accessibleIdentifier",
            "horizontalSizeConstraint", "verticalSizeConstraint",
            "currentText", "currentData", "currentRow", "currentColumn",
            "selectedText", "acceptableInput", "displayText", "modified",
            "palette",
        }
        for element in document.iter():
            obj = objects.get(element.get("name", ""))
            for prop in element.findall("property"):
                if prop.get("name") in omit:
                    element.remove(prop)
                    continue
                # QFormBuilder 可能只输出 NoFocus 等短名。为每个枚举值补上所属作用域，
                # 让 Designer 和 pyside6-uic 都能识别 Qt::NoFocus 这样的完整名称。
                for value in prop:
                    if value.tag not in {"enum", "set"} or not value.text:
                        continue
                    scope = ""
                    if obj is not None:
                        meta = obj.metaObject()
                        index = meta.indexOfProperty(prop.get("name", ""))
                        if index >= 0 and meta.property(index).isEnumType():
                            scope = meta.property(index).enumerator().scope()
                    elif element.tag == "spacer":
                        scope = "Qt" if prop.get("name") == "orientation" else "QSizePolicy"
                    if scope:
                        value.text = "|".join(
                            f"{scope}::{key.strip().split('::')[-1]}"
                            for key in value.text.split("|"))
            if element.tag in ("widget", "layout"):
                obj = objects.get(element.get("name", ""))
                if obj is not None and obj.property("exportStyleRole"):
                    prop = set_property(element, "exportStyleRole", "string",
                                        obj.property("exportStyleRole"))
                    prop.set("stdset", "0")

        # 子控件中还可能包含独立弹窗，这些窗口单独导出，避免混进当前表单。
        for parent in document.iter():
            for child in list(parent):
                if child.tag != "widget" or child is root_node:
                    continue
                obj = objects.get(child.get("name", ""))
                if isinstance(obj, QWidget) and obj.isWindow():
                    parent.remove(child)

        for element in document.iter("widget"):
            widget = objects.get(element.get("name", ""))
            if not isinstance(widget, QWidget):
                continue
            element.set("class", self._base_class(widget))
            # 自绘控件以图片保留当时的画面。移动 .ui 时需要一并保留相对路径下的 previews 目录。
            if isinstance(widget, (Led, WiringDiagram, DualTrendChart)):
                image_name = f"{stem}_{widget.objectName()}.png"
                image_path = self.output / "previews" / image_name
                if not widget.grab().save(str(image_path)):
                    raise RuntimeError(f"Cannot save {image_path}")
                element.set("class", "QLabel")
                for prop in list(element.findall("property")):
                    if prop.get("name") in {"ledText", "ledColor", "text"}:
                        element.remove(prop)
                set_property(element, "pixmap", "pixmap", f"previews/{image_name}")
                set_property(element, "scaledContents", "bool", True)
                set_property(element, "alignment", "set", "Qt::AlignCenter")
                prop = set_property(element, "sourceWidgetClass", "string",
                                    type(widget).__name__)
                prop.set("stdset", "0")
            if isinstance(widget, QTableWidget):
                self._table_items(element, widget)

        # 补回 QFormBuilder 未完整保留的边距、伸缩因子与间隔项策略。
        for element in document.iter("layout"):
            layout = objects.get(element.get("name", ""))
            if not isinstance(layout, QLayout):
                continue
            margins = layout.contentsMargins()
            for name, value in zip(
                ("leftMargin", "topMargin", "rightMargin", "bottomMargin"),
                (margins.left(), margins.top(), margins.right(), margins.bottom()),
            ):
                set_property(element, name, "number", value)
            if isinstance(layout, QBoxLayout):
                element.set("stretch", ",".join(str(layout.stretch(i))
                                               for i in range(layout.count())))
            for index, item in enumerate(element.findall("item")):
                spacer_node = item.find("spacer")
                layout_item = layout.itemAt(index) if index < layout.count() else None
                spacer = layout_item.spacerItem() if layout_item is not None else None
                if spacer_node is not None and spacer is not None:
                    spacer_node.set("name", f"{layout.objectName()}_spacer_{index}")
                    policy = spacer.sizePolicy()
                    horizontal = spacer_node.findtext("property[@name='orientation']/enum", "").endswith("Horizontal")
                    size_type = policy.horizontalPolicy() if horizontal else policy.verticalPolicy()
                    set_property(spacer_node, "sizeType", "enum", f"QSizePolicy::{size_type.name}")
            if isinstance(layout, (QGridLayout, QFormLayout)):
                set_property(element, "horizontalSpacing", "number", layout.horizontalSpacing())
                set_property(element, "verticalSpacing", "number", layout.verticalSpacing())
            if isinstance(layout, QGridLayout):
                element.set("rowstretch", ",".join(str(layout.rowStretch(i))
                                                  for i in range(layout.rowCount())))
                element.set("columnstretch", ",".join(str(layout.columnStretch(i))
                                                     for i in range(layout.columnCount())))

        # 保留窗口尺寸，去掉导出时的屏幕位置，以免在不同分辨率下打开到屏幕外。
        geometry = root_node.find("property[@name='geometry']/rect")
        if geometry is not None:
            for child in geometry:
                if child.tag in ("x", "y"):
                    child.text = "0"
        font = set_property(root_node, "font", "font", "")[0]
        font.text = None
        ET.SubElement(font, "family").text = self.application.font().family()
        ET.SubElement(font, "pointsize").text = "10"
        qss = build_qss(current_theme()) + "\n" + root.styleSheet()
        qss += f"\n#{root.objectName()} {{ background: {current_theme().bg}; color: {current_theme().text}; }}\n"
        roles = {obj.property("exportStyleRole") for obj in objects.values()
                 if obj.property("exportStyleRole")}
        for role in roles:
            qss = re.sub(r"#" + re.escape(role) + r"\b",
                         f'[exportStyleRole="{role}"]', qss)
        set_property(root_node, "styleSheet", "string", qss)
        # 快照只使用 Qt 标准控件，移除原有的自定义控件声明和运行时信号连接。
        for node in list(document.findall("customwidgets")):
            document.remove(node)
        for node in list(document.findall("connections")):
            document.remove(node)
        ET.SubElement(document, "connections")
        if document.find("resources") is None:
            ET.SubElement(document, "resources")

    def _containers(self, element: ET.Element, objects: dict[str, QObject]) -> None:
        """按 Designer 的页面顺序和条目结构重建容器，剔除 Qt 自动创建的内部控件。"""
        widget = objects.get(element.get("name", "")) if element.tag == "widget" else None
        if isinstance(widget, QMainWindow):
            nodes = {node.get("name"): node for node in element.iter("widget")}
            central = widget.centralWidget()
            children = [deepcopy(nodes[central.objectName()])] if central is not None else []
            for child in list(element):
                if child.tag in {"layout", "widget"}:
                    element.remove(child)
            element.extend(children)
        elif isinstance(widget, (QStackedWidget, QTabWidget)):
            nodes = {node.get("name"): node for node in element.iter("widget")}
            pages = []
            for index in range(widget.count()):
                page = widget.widget(index)
                if page is None:
                    raise RuntimeError(f"找不到 {widget.objectName()} 的第 {index + 1} 页")
                node = deepcopy(nodes[page.objectName()])
                if isinstance(widget, QTabWidget):
                    attribute = ET.SubElement(node, "attribute", {"name": "title"})
                    ET.SubElement(attribute, "string").text = widget.tabText(index)
                    if widget.tabToolTip(index):
                        attribute = ET.SubElement(node, "attribute", {"name": "toolTip"})
                        ET.SubElement(attribute, "string").text = widget.tabToolTip(index)
                pages.append(node)
            for child in list(element):
                if child.tag in {"layout", "widget"}:
                    element.remove(child)
            element.extend(pages)
        elif isinstance(widget, (QAbstractScrollArea, QAbstractSpinBox,
                                 QComboBox, QDialogButtonBox)):
            # 这些控件会自动生成视口、表头、滚动条、输入框或按钮。
            # 如果把内部控件再次写入 .ui，重新加载时会出现重复子控件。
            for child in list(element):
                if child.tag in {"layout", "widget"}:
                    element.remove(child)
            if isinstance(widget, QComboBox):
                for child in list(element.findall("item")):
                    element.remove(child)
                for index in range(widget.count()):
                    item = ET.SubElement(element, "item")
                    set_property(item, "text", "string", widget.itemText(index))
        for child in list(element):
            self._containers(child, objects)

    @staticmethod
    def _table_items(element: ET.Element, table: QTableWidget) -> None:
        """将表头、单元格文字和显式颜色等写入静态表格，保留行列位置。"""
        for node in list(element):
            if node.tag in {"row", "column", "item"}:
                element.remove(node)
        for row in range(table.rowCount()):
            node = ET.SubElement(element, "row")
            header = table.verticalHeaderItem(row)
            if header:
                set_property(node, "text", "string", header.text())
        for column in range(table.columnCount()):
            node = ET.SubElement(element, "column")
            header = table.horizontalHeaderItem(column)
            if header:
                set_property(node, "text", "string", header.text())
        for row in range(table.rowCount()):
            for column in range(table.columnCount()):
                item = table.item(row, column)
                if item is None:
                    continue
                node = ET.SubElement(element, "item", {"row": str(row), "column": str(column)})
                set_property(node, "text", "string", item.text())
                if item.toolTip():
                    set_property(node, "toolTip", "string", item.toolTip())
                color = item.foreground().color()
                if item.foreground().style() != Qt.BrushStyle.NoBrush:
                    prop = ET.SubElement(node, "property", {"name": "foreground"})
                    brush = ET.SubElement(prop, "brush", {"brushstyle": "SolidPattern"})
                    color_node = ET.SubElement(brush, "color", {"alpha": str(color.alpha())})
                    for channel, value in (("red", color.red()), ("green", color.green()), ("blue", color.blue())):
                        ET.SubElement(color_node, channel).text = str(value)
                if item.font().bold():
                    prop = ET.SubElement(node, "property", {"name": "font"})
                    ET.SubElement(ET.SubElement(prop, "font"), "bold").text = "true"

    def export(self, widget: QWidget | None, filename: str, title: str,
               size: tuple[int, int] | None = None) -> None:
        """完成布局后保存一份 .ui 和对应预览图，成功后才登记到导出清单。"""
        if widget is None:
            raise RuntimeError(f"{filename} 缺少待导出的控件")
        if not widget.objectName():
            widget.setObjectName(Path(filename).stem)
        if size:
            widget.resize(*size)
        widget.ensurePolished()
        layout = widget.layout()
        if layout is not None:
            layout.activate()
        # 先处理待完成的布局事件，再取控件树和截图，避免页面切换后仍沿用旧尺寸。
        self.application.processEvents()
        objects = self._name_objects(widget)
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        QFormBuilder().save(buffer, widget)
        document = ET.fromstring(bytes(buffer.data().data()))
        self._normalize(document, widget, objects, Path(filename).stem)
        ET.indent(document, space=" ")
        path = self.output / filename
        path.write_bytes(ET.tostring(document, encoding="utf-8", xml_declaration=True) + b"\n")
        screenshot = f"previews/{path.stem}.png"
        if not widget.grab().save(str(self.output / screenshot)):
            raise RuntimeError(f"Cannot save preview for {filename}")
        self.forms.append({"file": filename, "title": title, "preview": screenshot,
                           "widgets": len(list(document.iter("widget")))})
        print(f"已导出：{filename}（{title}）", flush=True)

    def verify(self) -> None:
        """逐个重载表单，检查控件和图片，并用 pyside6-uic 生成代码后实际执行 setupUi。"""
        uic = Path(sys.executable).with_name("pyside6-uic.exe" if os.name == "nt" else "pyside6-uic")
        if not uic.is_file():
            found = shutil.which("pyside6-uic")
            if not found:
                raise RuntimeError("pyside6-uic is required to verify the exports")
            uic = Path(found)
        for form in self.forms:
            loader = QFormBuilder()
            loader.setWorkingDirectory(QDir(str(self.output)))
            buffer = QBuffer()
            buffer.setData((self.output / form["file"]).read_bytes())
            buffer.open(QIODevice.OpenModeFlag.ReadOnly)
            loaded = loader.load(buffer)
            if loaded is None:
                raise RuntimeError(f'{form["file"]}: {loader.errorString()}')
            document = ET.parse(self.output / form["file"]).getroot()
            expected = {node.attrib["name"]: node for node in document.iter("widget")}
            actual = {obj.objectName(): obj for obj in [loaded, *loaded.findChildren(QWidget)]}
            missing = set(expected) - set(actual)
            if missing:
                raise RuntimeError(f'{form["file"]}: missing widgets {missing}')
            for name, node in expected.items():
                image = node.find("property[@name='pixmap']/pixmap")
                if image is not None:
                    obj = actual[name]
                    if not isinstance(obj, QLabel) or obj.pixmap().isNull():
                        raise RuntimeError(f'{form["file"]}: missing image for {name}')
            with tempfile.TemporaryDirectory(prefix="ems_uic_check_") as temporary:
                generated = Path(temporary) / "form.py"
                result = subprocess.run([str(uic), str(self.output / form["file"]), "-o", str(generated)],
                                        capture_output=True, text=True, encoding="utf-8", errors="replace")
                if result.returncode:
                    raise RuntimeError(f'{form["file"]}: {result.stderr}')
                # 仅执行本次在临时目录内由 uic 生成的代码。此校验流程不用于运行外部提供的 Python 文件。
                code = compile(generated.read_text(encoding="utf-8"), str(generated), "exec")
                namespace = {}
                exec(code, namespace)
                class_name = document.findtext("class")
                root = document.find("widget")
                if not class_name or root is None:
                    raise RuntimeError(f'{form["file"]}: missing class or root widget')
                ui_class = namespace["Ui_" + class_name]
                root_type = getattr(QtWidgets, root.attrib["class"])
                generated_widget = root_type()
                ui_class().setupUi(generated_widget)
                generated_widget.deleteLater()
            loaded.deleteLater()
            self.application.processEvents()
            print(f'检查通过：{form["file"]}', flush=True)
        print(f"验证通过：{len(self.forms)} 个 .ui 文件均可在 Designer 加载并生成 Python，控件和图片完整。", flush=True)

    def write_index(self) -> None:
        """写出供脚本使用的 JSON 清单和可浏览的 Markdown 文件索引。"""
        manifest = {"theme": current_theme().key, "theme_name": current_theme().name,
                    "forms": self.forms}
        (self.output / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        lines = [
            "# 当前 EMS 界面导出", "",
            f"共 {len(self.forms)} 个可在 Qt Designer 打开的 `.ui` 文件，主题：{current_theme().name}。", "",
            "`ems_hmi_full.ui` 包含当前完整主界面与八个页面；页面和弹窗另有独立文件。", "",
            "文件保留控件、布局、主题样式、表格内容和示例数据。接线图、趋势图和状态灯由 Python 自绘，导出时转换为附带 PNG 的 QLabel 静态预览；其位置和大小仍可编辑。", "",
            "导出文件是设计快照，按钮动作、权限、数据刷新和通信由原 Python 代码处理。修改导出文件不会自动修改当前程序；不要用完整快照覆盖现有 `ui/ems_hmi.ui` 或运行 `build_ui.bat` 编译它，避免与运行时追加页面重复。", "",
            "请保留 `previews` 目录，以免自绘控件的预览图片丢失。", "",
            "在项目目录执行：", "", "```powershell",
            ".\\.venv\\Scripts\\pyside6-designer.exe ui\\exported\\ems_hmi_full.ui", "```", "",
            "重新导出：", "", "```powershell",
            ".\\.venv\\Scripts\\python.exe tools\\export_current_ui.py",
            "# 指定主题（可选）：",
            ".\\.venv\\Scripts\\python.exe tools\\export_current_ui.py --theme light", "```", "",
            "默认读取已保存的主题；未保存时使用深蓝工业。导出使用临时数据库和模拟数据。", "",
            "| 文件 | 界面 | 预览 |", "| --- | --- | --- |",
        ]
        for form in self.forms:
            lines.append(f'| [{form["file"]}]({form["file"]}) | {form["title"]} | [图片]({form["preview"]}) |')
        (self.output / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def saved_theme() -> str:
    """只读查询项目数据库中的主题偏好，文件缺失或查询失败时返回深蓝主题。"""
    path = BASE_DIR / "data" / "ems.db"
    if path.is_file():
        try:
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as connection:
                row = connection.execute("SELECT value FROM settings WHERE key = ?", ("theme",)).fetchone()
                if row:
                    return row[0]
        except sqlite3.Error:
            pass
    return "dark_blue"


def main() -> None:
    """使用临时数据库组装主窗口、页面和各类弹窗，离屏导出并验证所有表单。"""
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--theme", help="Theme key; defaults to the saved theme")
    parser.add_argument("--output", type=Path, default=BASE_DIR / "ui" / "exported")
    args = parser.parse_args()
    load_custom_theme(BASE_DIR / "data" / "custom_theme.json")
    set_current_theme(args.theme or saved_theme())
    application = QApplication([])
    font_path = Path("C:/Windows/Fonts/msyh.ttc")
    if font_path.is_file():
        font_id = QFontDatabase.addApplicationFont(str(font_path))
        families = QFontDatabase.applicationFontFamilies(font_id)
        if families:
            application.setFont(QFont(families[0], 10))
    application.setStyleSheet(build_qss(current_theme()))
    exporter = FormExporter(args.output.resolve(), application)
    # 所有示例账号和日志都写入临时库，避免导出真实用户或现场历史数据。
    with tempfile.TemporaryDirectory(prefix="ems_ui_export_") as temporary:
        database = EmsDatabase(Path(temporary) / "ems.db")
        window = None
        dialogs = []
        try:
            CmsConfig(simulate=True, collecting=False).save(database)
            admin = database.get_user("admin")
            operator = database.get_user("operator")
            assert admin is not None and operator is not None
            window = hmi.HmiWindow(db=database, current_user=admin)
            # 固定导出时的显示状态，避免逐页截图时轮询或仿真定时器改写数据。
            window.timer.stop()
            window.cms_worker.stop_polling()
            window.pcs_worker.stop_polling()
            # 只读监控与模拟操作互斥。拆成两个设计快照，避免导出后并排显示。
            monitor = window.pcs_monitor
            window.w["pagePCS_vl"].removeWidget(monitor)
            monitor.setParent(None)
            dialogs.append(monitor)
            monitor.display("离线示例", None, "", "成功 0 / 失败 0")
            exporter.export(monitor, "pcs_monitor.ui", "PCS 串口只读监测", (1360, 660))
            window.resize(1920, 1080)
            window.show()
            application.processEvents()
            window.log_page.lbl_db_info.setText("数据库：data/ems.db（导出示例数据）")

            # 文件名与 PAGE_NAMES 及堆叠窗口顺序一一对应，增删页面时需同时维护这三处。
            page_files = ["page_overview.ui", "page_pcs.ui", "page_bms.ui", "page_cms.ui",
                          "page_cooling_fire.ui", "page_communication_io.ui",
                          "page_strategy.ui", "page_logs.ui"]
            for index, (filename, title) in enumerate(zip(page_files, hmi.PAGE_NAMES)):
                window.w["stack"].setCurrentIndex(index)
                application.processEvents()
                exporter.export(window.w["stack"].widget(index), filename, title)
            window.log_page.tabs.setCurrentIndex(0)
            exporter.export(window.log_page.tabs.widget(0), "logs_operations_tab.ui", "操作日志标签页")
            window.log_page.tabs.setCurrentIndex(1)
            exporter.export(window.log_page.tabs.widget(1), "logs_system_tab.ui", "系统与告警日志标签页")
            window.log_page.tabs.setCurrentIndex(0)
            window.w["stack"].setCurrentIndex(0)
            exporter.export(window, "ems_hmi_full.ui", "完整主界面（八页）")

            exporter.export(window.settings_dialog, "cms_settings_dialog.ui", "设备串口配置弹窗", (720, 700))
            exporter.export(window.settings_dialog.page, "cms_settings_panel.ui", "设备串口配置面板")
            exporter.export(window.alarm_popup, "alarm_center_dialog.ui", "告警与警告处理中心", (900, 440))

            constructors = [
                ("login_dialog.ui", "用户登录", lambda: LoginDialog(database)),
                ("switch_user_dialog.ui", "切换用户", lambda: LoginDialog(database, switch_mode=True)),
                ("change_password_dialog.ui", "修改密码", lambda: ChangePasswordDialog(database, admin)),
                ("user_manage_dialog.ui", "用户管理", lambda: UserManageDialog(database, admin)),
                ("user_add_dialog.ui", "新增用户", lambda: _UserEditDialog(database, admin.username)),
                ("user_edit_dialog.ui", "编辑用户", lambda: _UserEditDialog(database, admin.username, operator)),
                ("reset_password_dialog.ui", "重置密码", lambda: _ResetPasswordDialog(database, operator.username)),
                ("admin_auth_dialog.ui", "管理员授权验证", lambda: AdminAuthDialog(database, operator)),
            ]
            for filename, title, constructor in constructors:
                dialog = constructor()
                dialogs.append(dialog)
                dialog.adjustSize()
                exporter.export(dialog, filename, title)

            for filename, title, level, cleared in [
                ("alarm_notification.ui", "告警通知卡片", LEVEL_ALARM, False),
                ("warning_notification.ui", "警告通知卡片", LEVEL_WARN, False),
                ("recovered_notification.ui", "已恢复告警通知卡片", LEVEL_ALARM, True),
            ]:
                record = AlarmRecord(1, "2026-12-06 12:00:00", level, "EMS", "告警通知示例", cleared=cleared)
                card = AlarmNotificationCard(record, 8000, window)
                effect = card.graphicsEffect()
                if effect is not None:
                    effect.setEnabled(False)
                card.resize(380, card.sizeHint().height())
                exporter.export(card, filename, title)
                card.hide()
                card.setParent(None)
                dialogs.append(card)

            exporter.verify()
            exporter.write_index()
        finally:
            # 即使校验失败也要先让窗口和排队的 Qt 事件收尾，再关闭临时数据库。
            for dialog in dialogs:
                dialog.hide()
                dialog.deleteLater()
            if window is not None:
                window.close()
            application.processEvents()
            database.close()


if __name__ == "__main__":
    main()

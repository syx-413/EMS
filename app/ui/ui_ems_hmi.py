# -*- coding: utf-8 -*-

# 基础布局来自 ui/ems_hmi.ui。修改布局后运行 build_ui.sh 或 build_ui.bat 重新生成 Python 文件。
# setupUi 创建控件，retranslateUi 更新可翻译文字。请保留 app/ui/hmi.py 引用的 objectName。
# 日志页、PCS 只读监测面板和账号弹窗由运行时代码组装，请勿手工编辑生成文件。

################################################################################
## Form generated from reading UI file 'ems_hmi.ui'
##
## Created by: Qt User Interface Compiler version 6.12.1
##
## WARNING! All changes made in this file will be lost when recompiling UI file!
################################################################################

from PySide6.QtCore import (QCoreApplication, QDate, QDateTime, QLocale,
    QMetaObject, QObject, QPoint, QRect,
    QSize, QTime, QUrl, Qt)
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QCursor,
    QFont, QFontDatabase, QGradient, QIcon,
    QImage, QKeySequence, QLinearGradient, QPainter,
    QPalette, QPixmap, QRadialGradient, QTransform)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QDoubleSpinBox,
    QFrame, QGridLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMainWindow,
    QProgressBar, QPushButton, QRadioButton, QSizePolicy,
    QSlider, QSpacerItem, QStackedWidget, QTableWidget,
    QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget)

from app.ui.hmi_widgets import (DualTrendChart, Led, WiringDiagram)

class Ui_MainWindow(object):
    def setupUi(self, MainWindow):
        if not MainWindow.objectName():
            MainWindow.setObjectName(u"MainWindow")
        MainWindow.resize(1360, 860)
        self.centralwidget = QWidget(MainWindow)
        self.centralwidget.setObjectName(u"centralwidget")
        self.root = QVBoxLayout(self.centralwidget)
        self.root.setSpacing(0)
        self.root.setObjectName(u"root")
        self.root.setContentsMargins(0, 0, 0, 0)
        self.header = QFrame(self.centralwidget)
        self.header.setObjectName(u"header")
        self.header.setMinimumHeight(58)
        self.header.setMaximumHeight(58)
        self.header_hl = QHBoxLayout(self.header)
        self.header_hl.setSpacing(6)
        self.header_hl.setObjectName(u"header_hl")
        self.header_hl.setContentsMargins(16, 4, 12, 4)
        self.title = QLabel(self.header)
        self.title.setObjectName(u"title")

        self.header_hl.addWidget(self.title)

        self.subtitle = QLabel(self.header)
        self.subtitle.setObjectName(u"subtitle")

        self.header_hl.addWidget(self.subtitle)

        self.navBtn0 = QPushButton(self.header)
        self.navBtn0.setObjectName(u"navBtn0")
        self.navBtn0.setCheckable(True)
        self.navBtn0.setChecked(True)

        self.header_hl.addWidget(self.navBtn0)

        self.navBtn1 = QPushButton(self.header)
        self.navBtn1.setObjectName(u"navBtn1")
        self.navBtn1.setCheckable(True)

        self.header_hl.addWidget(self.navBtn1)

        self.navBtn2 = QPushButton(self.header)
        self.navBtn2.setObjectName(u"navBtn2")
        self.navBtn2.setCheckable(True)

        self.header_hl.addWidget(self.navBtn2)

        self.navBtn3 = QPushButton(self.header)
        self.navBtn3.setObjectName(u"navBtn3")
        self.navBtn3.setCheckable(True)

        self.header_hl.addWidget(self.navBtn3)

        self.navBtn4 = QPushButton(self.header)
        self.navBtn4.setObjectName(u"navBtn4")
        self.navBtn4.setCheckable(True)

        self.header_hl.addWidget(self.navBtn4)

        self.navBtn5 = QPushButton(self.header)
        self.navBtn5.setObjectName(u"navBtn5")
        self.navBtn5.setCheckable(True)

        self.header_hl.addWidget(self.navBtn5)

        self.navBtn6 = QPushButton(self.header)
        self.navBtn6.setObjectName(u"navBtn6")
        self.navBtn6.setCheckable(True)

        self.header_hl.addWidget(self.navBtn6)

        self.spacer_1 = QSpacerItem(20, 40, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.header_hl.addItem(self.spacer_1)

        self.clock = QLabel(self.header)
        self.clock.setObjectName(u"clock")

        self.header_hl.addWidget(self.clock)


        self.root.addWidget(self.header)

        self.stack = QStackedWidget(self.centralwidget)
        self.stack.setObjectName(u"stack")
        self.pageOverview = QWidget()
        self.pageOverview.setObjectName(u"pageOverview")
        self.pageOverview_vl = QVBoxLayout(self.pageOverview)
        self.pageOverview_vl.setSpacing(6)
        self.pageOverview_vl.setObjectName(u"pageOverview_vl")
        self.pageOverview_vl.setContentsMargins(12, 10, 12, 10)
        self.pageOverview_title = QLabel(self.pageOverview)
        self.pageOverview_title.setObjectName(u"pageOverview_title")
        self.pageOverview_title.setAlignment(Qt.AlignHCenter|Qt.AlignVCenter)

        self.pageOverview_vl.addWidget(self.pageOverview_title)

        self.ov_body = QHBoxLayout()
        self.ov_body.setSpacing(12)
        self.ov_body.setObjectName(u"ov_body")
        self.ovLeft = QGroupBox(self.pageOverview)
        self.ovLeft.setObjectName(u"ovLeft")
        self.ovLeft.setMinimumWidth(250)
        self.ovLeft.setMaximumWidth(250)
        self.ovLeft_gl = QGridLayout(self.ovLeft)
        self.ovLeft_gl.setSpacing(6)
        self.ovLeft_gl.setObjectName(u"ovLeft_gl")
        self.ovLeft_gl.setContentsMargins(9, 9, 9, 9)
        self.lbl_ov_power = QLabel(self.ovLeft)
        self.lbl_ov_power.setObjectName(u"lbl_ov_power")

        self.ovLeft_gl.addWidget(self.lbl_ov_power, 0, 0, 1, 3)

        self.ov_power = QLabel(self.ovLeft)
        self.ov_power.setObjectName(u"ov_power")

        self.ovLeft_gl.addWidget(self.ov_power, 1, 0, 1, 3)

        self.lbl_PCS开关机设置 = QLabel(self.ovLeft)
        self.lbl_PCS开关机设置.setObjectName(u"lbl_PCS\u5f00\u5173\u673a\u8bbe\u7f6e")

        self.ovLeft_gl.addWidget(self.lbl_PCS开关机设置, 2, 0, 1, 2)

        self.ov_pcs_sw = QPushButton(self.ovLeft)
        self.ov_pcs_sw.setObjectName(u"ov_pcs_sw")
        self.ov_pcs_sw.setCheckable(True)

        self.ovLeft_gl.addWidget(self.ov_pcs_sw, 2, 2, 1, 1)

        self.ov_pcs_txt = QLabel(self.ovLeft)
        self.ov_pcs_txt.setObjectName(u"ov_pcs_txt")

        self.ovLeft_gl.addWidget(self.ov_pcs_txt, 2, 3, 1, 1)

        self.lbl_电网侧断路器 = QLabel(self.ovLeft)
        self.lbl_电网侧断路器.setObjectName(u"lbl_\u7535\u7f51\u4fa7\u65ad\u8def\u5668")

        self.ovLeft_gl.addWidget(self.lbl_电网侧断路器, 3, 0, 1, 2)

        self.ov_brk_sw = QPushButton(self.ovLeft)
        self.ov_brk_sw.setObjectName(u"ov_brk_sw")
        self.ov_brk_sw.setCheckable(True)

        self.ovLeft_gl.addWidget(self.ov_brk_sw, 3, 2, 1, 1)

        self.ov_brk_txt = QLabel(self.ovLeft)
        self.ov_brk_txt.setObjectName(u"ov_brk_txt")

        self.ovLeft_gl.addWidget(self.ov_brk_txt, 3, 3, 1, 1)

        self.lbl_充放电功能投退 = QLabel(self.ovLeft)
        self.lbl_充放电功能投退.setObjectName(u"lbl_\u5145\u653e\u7535\u529f\u80fd\u6295\u9000")

        self.ovLeft_gl.addWidget(self.lbl_充放电功能投退, 4, 0, 1, 2)

        self.ov_en_sw = QPushButton(self.ovLeft)
        self.ov_en_sw.setObjectName(u"ov_en_sw")
        self.ov_en_sw.setCheckable(True)

        self.ovLeft_gl.addWidget(self.ov_en_sw, 4, 2, 1, 1)

        self.ov_en_txt = QLabel(self.ovLeft)
        self.ov_en_txt.setObjectName(u"ov_en_txt")

        self.ovLeft_gl.addWidget(self.ov_en_txt, 4, 3, 1, 1)

        self.lbl_ov_mode = QLabel(self.ovLeft)
        self.lbl_ov_mode.setObjectName(u"lbl_ov_mode")

        self.ovLeft_gl.addWidget(self.lbl_ov_mode, 5, 0, 1, 2)

        self.ov_auto = QPushButton(self.ovLeft)
        self.ov_auto.setObjectName(u"ov_auto")
        self.ov_auto.setCheckable(True)
        self.ov_auto.setChecked(True)

        self.ovLeft_gl.addWidget(self.ov_auto, 5, 2, 1, 1)

        self.ov_manual = QPushButton(self.ovLeft)
        self.ov_manual.setObjectName(u"ov_manual")
        self.ov_manual.setCheckable(True)

        self.ovLeft_gl.addWidget(self.ov_manual, 5, 3, 1, 1)

        self.ov_btn_start = QPushButton(self.ovLeft)
        self.ov_btn_start.setObjectName(u"ov_btn_start")

        self.ovLeft_gl.addWidget(self.ov_btn_start, 6, 0, 1, 2)

        self.ov_btn_stop = QPushButton(self.ovLeft)
        self.ov_btn_stop.setObjectName(u"ov_btn_stop")

        self.ovLeft_gl.addWidget(self.ov_btn_stop, 6, 2, 1, 2)

        self.ov_btn_reset = QPushButton(self.ovLeft)
        self.ov_btn_reset.setObjectName(u"ov_btn_reset")

        self.ovLeft_gl.addWidget(self.ov_btn_reset, 7, 0, 1, 4)

        self.lbl_ov_alarm = QLabel(self.ovLeft)
        self.lbl_ov_alarm.setObjectName(u"lbl_ov_alarm")

        self.ovLeft_gl.addWidget(self.lbl_ov_alarm, 8, 0, 1, 4)

        self.ov_ledrow = QHBoxLayout()
        self.ov_ledrow.setObjectName(u"ov_ledrow")
        self.led_run = Led(self.ovLeft)
        self.led_run.setObjectName(u"led_run")
        self.led_run.setMinimumWidth(70)
        self.led_run.setMaximumWidth(70)
        self.led_run.setMinimumHeight(22)
        self.led_run.setMaximumHeight(22)

        self.ov_ledrow.addWidget(self.led_run)

        self.led_charge = Led(self.ovLeft)
        self.led_charge.setObjectName(u"led_charge")
        self.led_charge.setMinimumWidth(70)
        self.led_charge.setMaximumWidth(70)
        self.led_charge.setMinimumHeight(22)
        self.led_charge.setMaximumHeight(22)

        self.ov_ledrow.addWidget(self.led_charge)

        self.led_discharge = Led(self.ovLeft)
        self.led_discharge.setObjectName(u"led_discharge")
        self.led_discharge.setMinimumWidth(70)
        self.led_discharge.setMaximumWidth(70)
        self.led_discharge.setMinimumHeight(22)
        self.led_discharge.setMaximumHeight(22)

        self.ov_ledrow.addWidget(self.led_discharge)

        self.led_fault = Led(self.ovLeft)
        self.led_fault.setObjectName(u"led_fault")
        self.led_fault.setMinimumWidth(70)
        self.led_fault.setMaximumWidth(70)
        self.led_fault.setMinimumHeight(22)
        self.led_fault.setMaximumHeight(22)

        self.ov_ledrow.addWidget(self.led_fault)


        self.ovLeft_gl.addLayout(self.ov_ledrow, 9, 0, 1, 4)


        self.ov_body.addWidget(self.ovLeft)

        self.ovRight = QGroupBox(self.pageOverview)
        self.ovRight.setObjectName(u"ovRight")
        sizePolicy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        sizePolicy.setHorizontalStretch(0)
        sizePolicy.setVerticalStretch(0)
        sizePolicy.setHeightForWidth(self.ovRight.sizePolicy().hasHeightForWidth())
        self.ovRight.setSizePolicy(sizePolicy)
        self.ovRight_gl = QGridLayout(self.ovRight)
        self.ovRight_gl.setSpacing(5)
        self.ovRight_gl.setObjectName(u"ovRight_gl")
        self.ovRight_gl.setContentsMargins(9, 9, 9, 9)
        self.wiring_diagram = WiringDiagram(self.ovRight)
        self.wiring_diagram.setObjectName(u"wiring_diagram")
        sizePolicy.setHeightForWidth(self.wiring_diagram.sizePolicy().hasHeightForWidth())
        self.wiring_diagram.setSizePolicy(sizePolicy)

        self.ovRight_gl.addWidget(self.wiring_diagram, 0, 0, 1, 6)

        self.cell_led_pcs = QFrame(self.ovRight)
        self.cell_led_pcs.setObjectName(u"cell_led_pcs")
        self.hl_led_pcs = QHBoxLayout(self.cell_led_pcs)
        self.hl_led_pcs.setSpacing(4)
        self.hl_led_pcs.setObjectName(u"hl_led_pcs")
        self.hl_led_pcs.setContentsMargins(0, 0, 0, 0)
        self.lbl_led_pcs = QLabel(self.cell_led_pcs)
        self.lbl_led_pcs.setObjectName(u"lbl_led_pcs")

        self.hl_led_pcs.addWidget(self.lbl_led_pcs)

        self.led_pcs = Led(self.cell_led_pcs)
        self.led_pcs.setObjectName(u"led_pcs")
        self.led_pcs.setMinimumWidth(22)
        self.led_pcs.setMaximumWidth(22)
        self.led_pcs.setMinimumHeight(22)
        self.led_pcs.setMaximumHeight(22)

        self.hl_led_pcs.addWidget(self.led_pcs)

        self.spacer_2 = QSpacerItem(20, 40, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.hl_led_pcs.addItem(self.spacer_2)


        self.ovRight_gl.addWidget(self.cell_led_pcs, 2, 0, 1, 1)

        self.cell_led_bms = QFrame(self.ovRight)
        self.cell_led_bms.setObjectName(u"cell_led_bms")
        self.hl_led_bms = QHBoxLayout(self.cell_led_bms)
        self.hl_led_bms.setSpacing(4)
        self.hl_led_bms.setObjectName(u"hl_led_bms")
        self.hl_led_bms.setContentsMargins(0, 0, 0, 0)
        self.lbl_led_bms = QLabel(self.cell_led_bms)
        self.lbl_led_bms.setObjectName(u"lbl_led_bms")

        self.hl_led_bms.addWidget(self.lbl_led_bms)

        self.led_bms = Led(self.cell_led_bms)
        self.led_bms.setObjectName(u"led_bms")
        self.led_bms.setMinimumWidth(22)
        self.led_bms.setMaximumWidth(22)
        self.led_bms.setMinimumHeight(22)
        self.led_bms.setMaximumHeight(22)

        self.hl_led_bms.addWidget(self.led_bms)

        self.spacer_3 = QSpacerItem(20, 40, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.hl_led_bms.addItem(self.spacer_3)


        self.ovRight_gl.addWidget(self.cell_led_bms, 2, 1, 1, 1)

        self.cell_led_cms = QFrame(self.ovRight)
        self.cell_led_cms.setObjectName(u"cell_led_cms")
        self.hl_led_cms = QHBoxLayout(self.cell_led_cms)
        self.hl_led_cms.setSpacing(4)
        self.hl_led_cms.setObjectName(u"hl_led_cms")
        self.hl_led_cms.setContentsMargins(0, 0, 0, 0)
        self.lbl_led_cms = QLabel(self.cell_led_cms)
        self.lbl_led_cms.setObjectName(u"lbl_led_cms")

        self.hl_led_cms.addWidget(self.lbl_led_cms)

        self.led_cms = Led(self.cell_led_cms)
        self.led_cms.setObjectName(u"led_cms")
        self.led_cms.setMinimumWidth(22)
        self.led_cms.setMaximumWidth(22)
        self.led_cms.setMinimumHeight(22)
        self.led_cms.setMaximumHeight(22)

        self.hl_led_cms.addWidget(self.led_cms)

        self.spacer_4 = QSpacerItem(20, 40, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.hl_led_cms.addItem(self.spacer_4)


        self.ovRight_gl.addWidget(self.cell_led_cms, 2, 2, 1, 1)

        self.cell_led_io = QFrame(self.ovRight)
        self.cell_led_io.setObjectName(u"cell_led_io")
        self.hl_led_io = QHBoxLayout(self.cell_led_io)
        self.hl_led_io.setSpacing(4)
        self.hl_led_io.setObjectName(u"hl_led_io")
        self.hl_led_io.setContentsMargins(0, 0, 0, 0)
        self.lbl_led_io = QLabel(self.cell_led_io)
        self.lbl_led_io.setObjectName(u"lbl_led_io")

        self.hl_led_io.addWidget(self.lbl_led_io)

        self.led_io = Led(self.cell_led_io)
        self.led_io.setObjectName(u"led_io")
        self.led_io.setMinimumWidth(22)
        self.led_io.setMaximumWidth(22)
        self.led_io.setMinimumHeight(22)
        self.led_io.setMaximumHeight(22)

        self.hl_led_io.addWidget(self.led_io)

        self.spacer_5 = QSpacerItem(20, 40, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.hl_led_io.addItem(self.spacer_5)


        self.ovRight_gl.addWidget(self.cell_led_io, 3, 0, 1, 1)

        self.cell_led_cool = QFrame(self.ovRight)
        self.cell_led_cool.setObjectName(u"cell_led_cool")
        self.hl_led_cool = QHBoxLayout(self.cell_led_cool)
        self.hl_led_cool.setSpacing(4)
        self.hl_led_cool.setObjectName(u"hl_led_cool")
        self.hl_led_cool.setContentsMargins(0, 0, 0, 0)
        self.lbl_led_cool = QLabel(self.cell_led_cool)
        self.lbl_led_cool.setObjectName(u"lbl_led_cool")

        self.hl_led_cool.addWidget(self.lbl_led_cool)

        self.led_cool = Led(self.cell_led_cool)
        self.led_cool.setObjectName(u"led_cool")
        self.led_cool.setMinimumWidth(22)
        self.led_cool.setMaximumWidth(22)
        self.led_cool.setMinimumHeight(22)
        self.led_cool.setMaximumHeight(22)

        self.hl_led_cool.addWidget(self.led_cool)

        self.spacer_6 = QSpacerItem(20, 40, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.hl_led_cool.addItem(self.spacer_6)


        self.ovRight_gl.addWidget(self.cell_led_cool, 3, 1, 1, 1)

        self.cell_led_fire = QFrame(self.ovRight)
        self.cell_led_fire.setObjectName(u"cell_led_fire")
        self.hl_led_fire = QHBoxLayout(self.cell_led_fire)
        self.hl_led_fire.setSpacing(4)
        self.hl_led_fire.setObjectName(u"hl_led_fire")
        self.hl_led_fire.setContentsMargins(0, 0, 0, 0)
        self.lbl_led_fire = QLabel(self.cell_led_fire)
        self.lbl_led_fire.setObjectName(u"lbl_led_fire")

        self.hl_led_fire.addWidget(self.lbl_led_fire)

        self.led_fire = Led(self.cell_led_fire)
        self.led_fire.setObjectName(u"led_fire")
        self.led_fire.setMinimumWidth(22)
        self.led_fire.setMaximumWidth(22)
        self.led_fire.setMinimumHeight(22)
        self.led_fire.setMaximumHeight(22)

        self.hl_led_fire.addWidget(self.led_fire)

        self.spacer_7 = QSpacerItem(20, 40, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.hl_led_fire.addItem(self.spacer_7)


        self.ovRight_gl.addWidget(self.cell_led_fire, 3, 2, 1, 1)

        self.trend_chart = DualTrendChart(self.ovRight)
        self.trend_chart.setObjectName(u"trend_chart")
        sizePolicy.setHeightForWidth(self.trend_chart.sizePolicy().hasHeightForWidth())
        self.trend_chart.setSizePolicy(sizePolicy)

        self.ovRight_gl.addWidget(self.trend_chart, 4, 0, 1, 6)


        self.ov_body.addWidget(self.ovRight)


        self.pageOverview_vl.addLayout(self.ov_body)

        self.stack.addWidget(self.pageOverview)
        self.pagePCS = QWidget()
        self.pagePCS.setObjectName(u"pagePCS")
        self.pagePCS_vl = QVBoxLayout(self.pagePCS)
        self.pagePCS_vl.setSpacing(6)
        self.pagePCS_vl.setObjectName(u"pagePCS_vl")
        self.pagePCS_vl.setContentsMargins(12, 10, 12, 10)
        self.pagePCS_title = QLabel(self.pagePCS)
        self.pagePCS_title.setObjectName(u"pagePCS_title")
        self.pagePCS_title.setAlignment(Qt.AlignHCenter|Qt.AlignVCenter)

        self.pagePCS_vl.addWidget(self.pagePCS_title)

        self.pcs_h = QHBoxLayout()
        self.pcs_h.setSpacing(10)
        self.pcs_h.setObjectName(u"pcs_h")
        self.pcsRun = QGroupBox(self.pagePCS)
        self.pcsRun.setObjectName(u"pcsRun")
        self.pcsRun_vl = QVBoxLayout(self.pcsRun)
        self.pcsRun_vl.setObjectName(u"pcsRun_vl")
        self.pcsRun_vl.setContentsMargins(4, 4, 4, 4)
        self.pcs_table = QTableWidget(self.pcsRun)
        if (self.pcs_table.columnCount() < 3):
            self.pcs_table.setColumnCount(3)
        __qtablewidgetitem = QTableWidgetItem()
        self.pcs_table.setHorizontalHeaderItem(0, __qtablewidgetitem)
        __qtablewidgetitem1 = QTableWidgetItem()
        self.pcs_table.setHorizontalHeaderItem(1, __qtablewidgetitem1)
        __qtablewidgetitem2 = QTableWidgetItem()
        self.pcs_table.setHorizontalHeaderItem(2, __qtablewidgetitem2)
        if (self.pcs_table.rowCount() < 9):
            self.pcs_table.setRowCount(9)
        self.pcs_table.setObjectName(u"pcs_table")
        self.pcs_table.setAlternatingRowColors(True)
        self.pcs_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.pcs_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.pcs_table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.pcs_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sizePolicy.setHeightForWidth(self.pcs_table.sizePolicy().hasHeightForWidth())
        self.pcs_table.setSizePolicy(sizePolicy)
        self.pcs_table.horizontalHeader().setDefaultSectionSize(200)
        self.pcs_table.verticalHeader().setVisible(False)
        self.pcs_table.verticalHeader().setDefaultSectionSize(22)

        self.pcsRun_vl.addWidget(self.pcs_table)


        self.pcs_h.addWidget(self.pcsRun)

        self.pcsFault = QGroupBox(self.pagePCS)
        self.pcsFault.setObjectName(u"pcsFault")
        self.pcsFault_vl = QVBoxLayout(self.pcsFault)
        self.pcsFault_vl.setObjectName(u"pcsFault_vl")
        self.pcsFault_vl.setContentsMargins(4, 4, 4, 4)
        self.pcs_fault = QTableWidget(self.pcsFault)
        if (self.pcs_fault.columnCount() < 4):
            self.pcs_fault.setColumnCount(4)
        __qtablewidgetitem3 = QTableWidgetItem()
        self.pcs_fault.setHorizontalHeaderItem(0, __qtablewidgetitem3)
        __qtablewidgetitem4 = QTableWidgetItem()
        self.pcs_fault.setHorizontalHeaderItem(1, __qtablewidgetitem4)
        __qtablewidgetitem5 = QTableWidgetItem()
        self.pcs_fault.setHorizontalHeaderItem(2, __qtablewidgetitem5)
        __qtablewidgetitem6 = QTableWidgetItem()
        self.pcs_fault.setHorizontalHeaderItem(3, __qtablewidgetitem6)
        if (self.pcs_fault.rowCount() < 12):
            self.pcs_fault.setRowCount(12)
        self.pcs_fault.setObjectName(u"pcs_fault")
        self.pcs_fault.setAlternatingRowColors(True)
        self.pcs_fault.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.pcs_fault.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.pcs_fault.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.pcs_fault.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sizePolicy.setHeightForWidth(self.pcs_fault.sizePolicy().hasHeightForWidth())
        self.pcs_fault.setSizePolicy(sizePolicy)
        self.pcs_fault.horizontalHeader().setDefaultSectionSize(180)
        self.pcs_fault.verticalHeader().setVisible(False)
        self.pcs_fault.verticalHeader().setDefaultSectionSize(22)

        self.pcsFault_vl.addWidget(self.pcs_fault)


        self.pcs_h.addWidget(self.pcsFault)


        self.pagePCS_vl.addLayout(self.pcs_h)

        self.pcs_bottom = QHBoxLayout()
        self.pcs_bottom.setObjectName(u"pcs_bottom")
        self.pcsSet = QGroupBox(self.pagePCS)
        self.pcsSet.setObjectName(u"pcsSet")
        self.pcsSet_hl = QHBoxLayout(self.pcsSet)
        self.pcsSet_hl.setObjectName(u"pcsSet_hl")
        self.pcs_btn_run = QPushButton(self.pcsSet)
        self.pcs_btn_run.setObjectName(u"pcs_btn_run")

        self.pcsSet_hl.addWidget(self.pcs_btn_run)

        self.pcs_btn_reset = QPushButton(self.pcsSet)
        self.pcs_btn_reset.setObjectName(u"pcs_btn_reset")

        self.pcsSet_hl.addWidget(self.pcs_btn_reset)

        self.led_pcs_run = Led(self.pcsSet)
        self.led_pcs_run.setObjectName(u"led_pcs_run")
        self.led_pcs_run.setMinimumWidth(70)
        self.led_pcs_run.setMaximumWidth(70)
        self.led_pcs_run.setMinimumHeight(22)
        self.led_pcs_run.setMaximumHeight(22)

        self.pcsSet_hl.addWidget(self.led_pcs_run)


        self.pcs_bottom.addWidget(self.pcsSet)

        self.pcsRunSet = QGroupBox(self.pagePCS)
        self.pcsRunSet.setObjectName(u"pcsRunSet")
        self.pcsRunSet_hl = QHBoxLayout(self.pcsRunSet)
        self.pcsRunSet_hl.setObjectName(u"pcsRunSet_hl")
        self.lbl_pcs_set = QLabel(self.pcsRunSet)
        self.lbl_pcs_set.setObjectName(u"lbl_pcs_set")

        self.pcsRunSet_hl.addWidget(self.lbl_pcs_set)

        self.pcs_set = QDoubleSpinBox(self.pcsRunSet)
        self.pcs_set.setObjectName(u"pcs_set")
        self.pcs_set.setDecimals(2)
        self.pcs_set.setMinimum(-100.000000000000000)
        self.pcs_set.setMaximum(100.000000000000000)
        self.pcs_set.setValue(0.000000000000000)

        self.pcsRunSet_hl.addWidget(self.pcs_set)

        self.lbl_pcs_hint = QLabel(self.pcsRunSet)
        self.lbl_pcs_hint.setObjectName(u"lbl_pcs_hint")

        self.pcsRunSet_hl.addWidget(self.lbl_pcs_hint)


        self.pcs_bottom.addWidget(self.pcsRunSet)


        self.pagePCS_vl.addLayout(self.pcs_bottom)

        self.stack.addWidget(self.pagePCS)
        self.pageBMS = QWidget()
        self.pageBMS.setObjectName(u"pageBMS")
        self.pageBMS_vl = QVBoxLayout(self.pageBMS)
        self.pageBMS_vl.setSpacing(6)
        self.pageBMS_vl.setObjectName(u"pageBMS_vl")
        self.pageBMS_vl.setContentsMargins(12, 10, 12, 10)
        self.pageBMS_title = QLabel(self.pageBMS)
        self.pageBMS_title.setObjectName(u"pageBMS_title")
        self.pageBMS_title.setAlignment(Qt.AlignHCenter|Qt.AlignVCenter)

        self.pageBMS_vl.addWidget(self.pageBMS_title)

        self.bms_h = QHBoxLayout()
        self.bms_h.setSpacing(10)
        self.bms_h.setObjectName(u"bms_h")
        self.bmsRun = QGroupBox(self.pageBMS)
        self.bmsRun.setObjectName(u"bmsRun")
        self.bmsRun_vl = QVBoxLayout(self.bmsRun)
        self.bmsRun_vl.setObjectName(u"bmsRun_vl")
        self.bmsRun_vl.setContentsMargins(4, 4, 4, 4)
        self.bms_table = QTableWidget(self.bmsRun)
        if (self.bms_table.columnCount() < 3):
            self.bms_table.setColumnCount(3)
        __qtablewidgetitem7 = QTableWidgetItem()
        self.bms_table.setHorizontalHeaderItem(0, __qtablewidgetitem7)
        __qtablewidgetitem8 = QTableWidgetItem()
        self.bms_table.setHorizontalHeaderItem(1, __qtablewidgetitem8)
        __qtablewidgetitem9 = QTableWidgetItem()
        self.bms_table.setHorizontalHeaderItem(2, __qtablewidgetitem9)
        if (self.bms_table.rowCount() < 12):
            self.bms_table.setRowCount(12)
        self.bms_table.setObjectName(u"bms_table")
        self.bms_table.setAlternatingRowColors(True)
        self.bms_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.bms_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.bms_table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.bms_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sizePolicy.setHeightForWidth(self.bms_table.sizePolicy().hasHeightForWidth())
        self.bms_table.setSizePolicy(sizePolicy)
        self.bms_table.horizontalHeader().setDefaultSectionSize(190)
        self.bms_table.verticalHeader().setVisible(False)
        self.bms_table.verticalHeader().setDefaultSectionSize(22)

        self.bmsRun_vl.addWidget(self.bms_table)


        self.bms_h.addWidget(self.bmsRun)

        self.bmsState = QGroupBox(self.pageBMS)
        self.bmsState.setObjectName(u"bmsState")
        self.bmsState_vl = QVBoxLayout(self.bmsState)
        self.bmsState_vl.setObjectName(u"bmsState_vl")
        self.bmsState_vl.setContentsMargins(4, 4, 4, 4)
        self.bms_state = QTableWidget(self.bmsState)
        if (self.bms_state.columnCount() < 2):
            self.bms_state.setColumnCount(2)
        __qtablewidgetitem10 = QTableWidgetItem()
        self.bms_state.setHorizontalHeaderItem(0, __qtablewidgetitem10)
        __qtablewidgetitem11 = QTableWidgetItem()
        self.bms_state.setHorizontalHeaderItem(1, __qtablewidgetitem11)
        if (self.bms_state.rowCount() < 9):
            self.bms_state.setRowCount(9)
        self.bms_state.setObjectName(u"bms_state")
        self.bms_state.setAlternatingRowColors(True)
        self.bms_state.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.bms_state.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.bms_state.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.bms_state.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sizePolicy.setHeightForWidth(self.bms_state.sizePolicy().hasHeightForWidth())
        self.bms_state.setSizePolicy(sizePolicy)
        self.bms_state.horizontalHeader().setDefaultSectionSize(140)
        self.bms_state.verticalHeader().setVisible(False)
        self.bms_state.verticalHeader().setDefaultSectionSize(22)

        self.bmsState_vl.addWidget(self.bms_state)


        self.bms_h.addWidget(self.bmsState)

        self.bmsFault = QGroupBox(self.pageBMS)
        self.bmsFault.setObjectName(u"bmsFault")
        self.bmsFault_vl = QVBoxLayout(self.bmsFault)
        self.bmsFault_vl.setObjectName(u"bmsFault_vl")
        self.bmsFault_vl.setContentsMargins(4, 4, 4, 4)
        self.bms_fault = QTableWidget(self.bmsFault)
        if (self.bms_fault.columnCount() < 4):
            self.bms_fault.setColumnCount(4)
        __qtablewidgetitem12 = QTableWidgetItem()
        self.bms_fault.setHorizontalHeaderItem(0, __qtablewidgetitem12)
        __qtablewidgetitem13 = QTableWidgetItem()
        self.bms_fault.setHorizontalHeaderItem(1, __qtablewidgetitem13)
        __qtablewidgetitem14 = QTableWidgetItem()
        self.bms_fault.setHorizontalHeaderItem(2, __qtablewidgetitem14)
        __qtablewidgetitem15 = QTableWidgetItem()
        self.bms_fault.setHorizontalHeaderItem(3, __qtablewidgetitem15)
        if (self.bms_fault.rowCount() < 12):
            self.bms_fault.setRowCount(12)
        self.bms_fault.setObjectName(u"bms_fault")
        self.bms_fault.setAlternatingRowColors(True)
        self.bms_fault.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.bms_fault.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.bms_fault.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.bms_fault.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sizePolicy.setHeightForWidth(self.bms_fault.sizePolicy().hasHeightForWidth())
        self.bms_fault.setSizePolicy(sizePolicy)
        self.bms_fault.horizontalHeader().setDefaultSectionSize(160)
        self.bms_fault.verticalHeader().setVisible(False)
        self.bms_fault.verticalHeader().setDefaultSectionSize(22)

        self.bmsFault_vl.addWidget(self.bms_fault)


        self.bms_h.addWidget(self.bmsFault)


        self.pageBMS_vl.addLayout(self.bms_h)

        self.bms_bottom = QHBoxLayout()
        self.bms_bottom.setObjectName(u"bms_bottom")
        self.bmsBatState = QGroupBox(self.pageBMS)
        self.bmsBatState.setObjectName(u"bmsBatState")
        self.bmsBatState_hl = QHBoxLayout(self.bmsBatState)
        self.bmsBatState_hl.setObjectName(u"bmsBatState_hl")
        self.lbl_bms_state = QLabel(self.bmsBatState)
        self.lbl_bms_state.setObjectName(u"lbl_bms_state")

        self.bmsBatState_hl.addWidget(self.lbl_bms_state)

        self.bms_state_txt = QLabel(self.bmsBatState)
        self.bms_state_txt.setObjectName(u"bms_state_txt")

        self.bmsBatState_hl.addWidget(self.bms_state_txt)


        self.bms_bottom.addWidget(self.bmsBatState)

        self.g_bms_soc = QGroupBox(self.pageBMS)
        self.g_bms_soc.setObjectName(u"g_bms_soc")
        self.bms_soc_hl = QHBoxLayout(self.g_bms_soc)
        self.bms_soc_hl.setObjectName(u"bms_soc_hl")
        self.bms_soc = QProgressBar(self.g_bms_soc)
        self.bms_soc.setObjectName(u"bms_soc")
        self.bms_soc.setMinimum(0)
        self.bms_soc.setMaximum(100)
        self.bms_soc.setValue(0)

        self.bms_soc_hl.addWidget(self.bms_soc)


        self.bms_bottom.addWidget(self.g_bms_soc)

        self.g_bms_soh = QGroupBox(self.pageBMS)
        self.g_bms_soh.setObjectName(u"g_bms_soh")
        self.bms_soh_hl = QHBoxLayout(self.g_bms_soh)
        self.bms_soh_hl.setObjectName(u"bms_soh_hl")
        self.bms_soh = QProgressBar(self.g_bms_soh)
        self.bms_soh.setObjectName(u"bms_soh")
        self.bms_soh.setMinimum(0)
        self.bms_soh.setMaximum(100)
        self.bms_soh.setValue(98)

        self.bms_soh_hl.addWidget(self.bms_soh)


        self.bms_bottom.addWidget(self.g_bms_soh)


        self.pageBMS_vl.addLayout(self.bms_bottom)

        self.stack.addWidget(self.pageBMS)
        self.pageCMS = QWidget()
        self.pageCMS.setObjectName(u"pageCMS")
        self.pageCMS_vl = QVBoxLayout(self.pageCMS)
        self.pageCMS_vl.setSpacing(6)
        self.pageCMS_vl.setObjectName(u"pageCMS_vl")
        self.pageCMS_vl.setContentsMargins(12, 10, 12, 10)
        self.pageCMS_title = QLabel(self.pageCMS)
        self.pageCMS_title.setObjectName(u"pageCMS_title")
        self.pageCMS_title.setAlignment(Qt.AlignHCenter|Qt.AlignVCenter)

        self.pageCMS_vl.addWidget(self.pageCMS_title)

        self.cms_h = QHBoxLayout()
        self.cms_h.setSpacing(10)
        self.cms_h.setObjectName(u"cms_h")
        self.cms_left = QHBoxLayout()
        self.cms_left.setSpacing(10)
        self.cms_left.setObjectName(u"cms_left")
        self.cmsData1 = QGroupBox(self.pageCMS)
        self.cmsData1.setObjectName(u"cmsData1")
        self.cmsData1_vl = QVBoxLayout(self.cmsData1)
        self.cmsData1_vl.setObjectName(u"cmsData1_vl")
        self.cmsData1_vl.setContentsMargins(4, 4, 4, 4)
        self.cms_data1 = QTableWidget(self.cmsData1)
        if (self.cms_data1.columnCount() < 3):
            self.cms_data1.setColumnCount(3)
        __qtablewidgetitem16 = QTableWidgetItem()
        self.cms_data1.setHorizontalHeaderItem(0, __qtablewidgetitem16)
        __qtablewidgetitem17 = QTableWidgetItem()
        self.cms_data1.setHorizontalHeaderItem(1, __qtablewidgetitem17)
        __qtablewidgetitem18 = QTableWidgetItem()
        self.cms_data1.setHorizontalHeaderItem(2, __qtablewidgetitem18)
        if (self.cms_data1.rowCount() < 10):
            self.cms_data1.setRowCount(10)
        self.cms_data1.setObjectName(u"cms_data1")
        self.cms_data1.setAlternatingRowColors(True)
        self.cms_data1.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.cms_data1.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.cms_data1.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.cms_data1.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sizePolicy.setHeightForWidth(self.cms_data1.sizePolicy().hasHeightForWidth())
        self.cms_data1.setSizePolicy(sizePolicy)
        self.cms_data1.horizontalHeader().setDefaultSectionSize(170)
        self.cms_data1.verticalHeader().setVisible(False)
        self.cms_data1.verticalHeader().setDefaultSectionSize(22)

        self.cmsData1_vl.addWidget(self.cms_data1)


        self.cms_left.addWidget(self.cmsData1)

        self.cmsData2 = QGroupBox(self.pageCMS)
        self.cmsData2.setObjectName(u"cmsData2")
        self.cmsData2_vl = QVBoxLayout(self.cmsData2)
        self.cmsData2_vl.setObjectName(u"cmsData2_vl")
        self.cmsData2_vl.setContentsMargins(4, 4, 4, 4)
        self.cms_data2 = QTableWidget(self.cmsData2)
        if (self.cms_data2.columnCount() < 3):
            self.cms_data2.setColumnCount(3)
        __qtablewidgetitem19 = QTableWidgetItem()
        self.cms_data2.setHorizontalHeaderItem(0, __qtablewidgetitem19)
        __qtablewidgetitem20 = QTableWidgetItem()
        self.cms_data2.setHorizontalHeaderItem(1, __qtablewidgetitem20)
        __qtablewidgetitem21 = QTableWidgetItem()
        self.cms_data2.setHorizontalHeaderItem(2, __qtablewidgetitem21)
        if (self.cms_data2.rowCount() < 10):
            self.cms_data2.setRowCount(10)
        self.cms_data2.setObjectName(u"cms_data2")
        self.cms_data2.setAlternatingRowColors(True)
        self.cms_data2.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.cms_data2.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.cms_data2.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.cms_data2.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sizePolicy.setHeightForWidth(self.cms_data2.sizePolicy().hasHeightForWidth())
        self.cms_data2.setSizePolicy(sizePolicy)
        self.cms_data2.horizontalHeader().setDefaultSectionSize(170)
        self.cms_data2.verticalHeader().setVisible(False)
        self.cms_data2.verticalHeader().setDefaultSectionSize(22)

        self.cmsData2_vl.addWidget(self.cms_data2)


        self.cms_left.addWidget(self.cmsData2)


        self.cms_h.addLayout(self.cms_left)

        self.cms_mid = QVBoxLayout()
        self.cms_mid.setSpacing(6)
        self.cms_mid.setObjectName(u"cms_mid")
        self.cmsStateBox = QGroupBox(self.pageCMS)
        self.cmsStateBox.setObjectName(u"cmsStateBox")
        self.cmsStateBox_hl = QHBoxLayout(self.cmsStateBox)
        self.cmsStateBox_hl.setObjectName(u"cmsStateBox_hl")
        self.cms_state = QLabel(self.cmsStateBox)
        self.cms_state.setObjectName(u"cms_state")

        self.cmsStateBox_hl.addWidget(self.cms_state)


        self.cms_mid.addWidget(self.cmsStateBox)

        self.cms_fault = QLabel(self.pageCMS)
        self.cms_fault.setObjectName(u"cms_fault")

        self.cms_mid.addWidget(self.cms_fault)

        self.cmsProtocol = QGroupBox(self.pageCMS)
        self.cmsProtocol.setObjectName(u"cmsProtocol")
        self.cmsProtocol_vl = QVBoxLayout(self.cmsProtocol)
        self.cmsProtocol_vl.setObjectName(u"cmsProtocol_vl")
        self.cmsProtocol_vl.setContentsMargins(4, 4, 4, 4)
        self.cms_protocol_text = QLabel(self.cmsProtocol)
        self.cms_protocol_text.setObjectName(u"cms_protocol_text")
        self.cms_protocol_text.setWordWrap(True)

        self.cmsProtocol_vl.addWidget(self.cms_protocol_text)


        self.cms_mid.addWidget(self.cmsProtocol)

        self.cms_comm = QLabel(self.pageCMS)
        self.cms_comm.setObjectName(u"cms_comm")

        self.cms_mid.addWidget(self.cms_comm)


        self.cms_h.addLayout(self.cms_mid)


        self.pageCMS_vl.addLayout(self.cms_h)

        self.cms_bottom = QHBoxLayout()
        self.cms_bottom.setSpacing(10)
        self.cms_bottom.setObjectName(u"cms_bottom")
        self.cmsWarnBox = QGroupBox(self.pageCMS)
        self.cmsWarnBox.setObjectName(u"cmsWarnBox")
        self.cmsWarn_vl = QVBoxLayout(self.cmsWarnBox)
        self.cmsWarn_vl.setObjectName(u"cmsWarn_vl")
        self.cmsWarn_vl.setContentsMargins(4, 4, 4, 4)
        self.cms_warn = QTableWidget(self.cmsWarnBox)
        if (self.cms_warn.columnCount() < 6):
            self.cms_warn.setColumnCount(6)
        __qtablewidgetitem22 = QTableWidgetItem()
        self.cms_warn.setHorizontalHeaderItem(0, __qtablewidgetitem22)
        __qtablewidgetitem23 = QTableWidgetItem()
        self.cms_warn.setHorizontalHeaderItem(1, __qtablewidgetitem23)
        __qtablewidgetitem24 = QTableWidgetItem()
        self.cms_warn.setHorizontalHeaderItem(2, __qtablewidgetitem24)
        __qtablewidgetitem25 = QTableWidgetItem()
        self.cms_warn.setHorizontalHeaderItem(3, __qtablewidgetitem25)
        __qtablewidgetitem26 = QTableWidgetItem()
        self.cms_warn.setHorizontalHeaderItem(4, __qtablewidgetitem26)
        __qtablewidgetitem27 = QTableWidgetItem()
        self.cms_warn.setHorizontalHeaderItem(5, __qtablewidgetitem27)
        if (self.cms_warn.rowCount() < 8):
            self.cms_warn.setRowCount(8)
        self.cms_warn.setObjectName(u"cms_warn")
        self.cms_warn.setAlternatingRowColors(True)
        self.cms_warn.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.cms_warn.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.cms_warn.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.cms_warn.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sizePolicy.setHeightForWidth(self.cms_warn.sizePolicy().hasHeightForWidth())
        self.cms_warn.setSizePolicy(sizePolicy)
        self.cms_warn.horizontalHeader().setDefaultSectionSize(42)
        self.cms_warn.verticalHeader().setVisible(False)
        self.cms_warn.verticalHeader().setDefaultSectionSize(22)

        self.cmsWarn_vl.addWidget(self.cms_warn)


        self.cms_bottom.addWidget(self.cmsWarnBox)

        self.cmsAlarmBox = QGroupBox(self.pageCMS)
        self.cmsAlarmBox.setObjectName(u"cmsAlarmBox")
        self.cmsAlarm_vl = QVBoxLayout(self.cmsAlarmBox)
        self.cmsAlarm_vl.setObjectName(u"cmsAlarm_vl")
        self.cmsAlarm_vl.setContentsMargins(4, 4, 4, 4)
        self.cms_alarm = QTableWidget(self.cmsAlarmBox)
        if (self.cms_alarm.columnCount() < 6):
            self.cms_alarm.setColumnCount(6)
        __qtablewidgetitem28 = QTableWidgetItem()
        self.cms_alarm.setHorizontalHeaderItem(0, __qtablewidgetitem28)
        __qtablewidgetitem29 = QTableWidgetItem()
        self.cms_alarm.setHorizontalHeaderItem(1, __qtablewidgetitem29)
        __qtablewidgetitem30 = QTableWidgetItem()
        self.cms_alarm.setHorizontalHeaderItem(2, __qtablewidgetitem30)
        __qtablewidgetitem31 = QTableWidgetItem()
        self.cms_alarm.setHorizontalHeaderItem(3, __qtablewidgetitem31)
        __qtablewidgetitem32 = QTableWidgetItem()
        self.cms_alarm.setHorizontalHeaderItem(4, __qtablewidgetitem32)
        __qtablewidgetitem33 = QTableWidgetItem()
        self.cms_alarm.setHorizontalHeaderItem(5, __qtablewidgetitem33)
        if (self.cms_alarm.rowCount() < 8):
            self.cms_alarm.setRowCount(8)
        self.cms_alarm.setObjectName(u"cms_alarm")
        self.cms_alarm.setAlternatingRowColors(True)
        self.cms_alarm.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.cms_alarm.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.cms_alarm.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.cms_alarm.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sizePolicy.setHeightForWidth(self.cms_alarm.sizePolicy().hasHeightForWidth())
        self.cms_alarm.setSizePolicy(sizePolicy)
        self.cms_alarm.horizontalHeader().setDefaultSectionSize(42)
        self.cms_alarm.verticalHeader().setVisible(False)
        self.cms_alarm.verticalHeader().setDefaultSectionSize(22)

        self.cmsAlarm_vl.addWidget(self.cms_alarm)


        self.cms_bottom.addWidget(self.cmsAlarmBox)


        self.pageCMS_vl.addLayout(self.cms_bottom)

        self.cms_ctrl = QHBoxLayout()
        self.cms_ctrl.setObjectName(u"cms_ctrl")
        self.cms_sim = QCheckBox(self.pageCMS)
        self.cms_sim.setObjectName(u"cms_sim")
        self.cms_sim.setChecked(True)

        self.cms_ctrl.addWidget(self.cms_sim)

        self.lbl_cms_port = QLabel(self.pageCMS)
        self.lbl_cms_port.setObjectName(u"lbl_cms_port")

        self.cms_ctrl.addWidget(self.lbl_cms_port)

        self.cms_port = QLineEdit(self.pageCMS)
        self.cms_port.setObjectName(u"cms_port")
        self.cms_port.setMinimumWidth(90)
        self.cms_port.setMaximumWidth(90)
        self.cms_port.setEnabled(False)

        self.cms_ctrl.addWidget(self.cms_port)

        self.cms_baud = QLabel(self.pageCMS)
        self.cms_baud.setObjectName(u"cms_baud")

        self.cms_ctrl.addWidget(self.cms_baud)

        self.cms_btn = QPushButton(self.pageCMS)
        self.cms_btn.setObjectName(u"cms_btn")
        self.cms_btn.setEnabled(False)

        self.cms_ctrl.addWidget(self.cms_btn)

        self.cms_config_btn = QPushButton(self.pageCMS)
        self.cms_config_btn.setObjectName(u"cms_config_btn")

        self.cms_ctrl.addWidget(self.cms_config_btn)

        self.cms_stat = QLabel(self.pageCMS)
        self.cms_stat.setObjectName(u"cms_stat")

        self.cms_ctrl.addWidget(self.cms_stat)

        self.spacer_8 = QSpacerItem(20, 40, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        self.cms_ctrl.addItem(self.spacer_8)


        self.pageCMS_vl.addLayout(self.cms_ctrl)

        self.stack.addWidget(self.pageCMS)
        self.pageCooling = QWidget()
        self.pageCooling.setObjectName(u"pageCooling")
        self.pageCooling_vl = QVBoxLayout(self.pageCooling)
        self.pageCooling_vl.setSpacing(6)
        self.pageCooling_vl.setObjectName(u"pageCooling_vl")
        self.pageCooling_vl.setContentsMargins(12, 10, 12, 10)
        self.pageCooling_title = QLabel(self.pageCooling)
        self.pageCooling_title.setObjectName(u"pageCooling_title")
        self.pageCooling_title.setAlignment(Qt.AlignHCenter|Qt.AlignVCenter)

        self.pageCooling_vl.addWidget(self.pageCooling_title)

        self.cool_h = QHBoxLayout()
        self.cool_h.setSpacing(10)
        self.cool_h.setObjectName(u"cool_h")
        self.cool_left = QVBoxLayout()
        self.cool_left.setObjectName(u"cool_left")
        self.cool_alarm_level = QLabel(self.pageCooling)
        self.cool_alarm_level.setObjectName(u"cool_alarm_level")

        self.cool_left.addWidget(self.cool_alarm_level)

        self.coolFire = QGroupBox(self.pageCooling)
        self.coolFire.setObjectName(u"coolFire")
        self.coolFire_vl = QVBoxLayout(self.coolFire)
        self.coolFire_vl.setObjectName(u"coolFire_vl")
        self.coolFire_vl.setContentsMargins(4, 4, 4, 4)
        self.cool_fire = QTableWidget(self.coolFire)
        if (self.cool_fire.columnCount() < 2):
            self.cool_fire.setColumnCount(2)
        __qtablewidgetitem34 = QTableWidgetItem()
        self.cool_fire.setHorizontalHeaderItem(0, __qtablewidgetitem34)
        __qtablewidgetitem35 = QTableWidgetItem()
        self.cool_fire.setHorizontalHeaderItem(1, __qtablewidgetitem35)
        if (self.cool_fire.rowCount() < 12):
            self.cool_fire.setRowCount(12)
        self.cool_fire.setObjectName(u"cool_fire")
        self.cool_fire.setAlternatingRowColors(True)
        self.cool_fire.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.cool_fire.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.cool_fire.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.cool_fire.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sizePolicy.setHeightForWidth(self.cool_fire.sizePolicy().hasHeightForWidth())
        self.cool_fire.setSizePolicy(sizePolicy)
        self.cool_fire.horizontalHeader().setDefaultSectionSize(170)
        self.cool_fire.verticalHeader().setVisible(False)
        self.cool_fire.verticalHeader().setDefaultSectionSize(22)

        self.coolFire_vl.addWidget(self.cool_fire)


        self.cool_left.addWidget(self.coolFire)


        self.cool_h.addLayout(self.cool_left)

        self.coolRun = QGroupBox(self.pageCooling)
        self.coolRun.setObjectName(u"coolRun")
        self.coolRun_vl = QVBoxLayout(self.coolRun)
        self.coolRun_vl.setObjectName(u"coolRun_vl")
        self.coolRun_vl.setContentsMargins(4, 4, 4, 4)
        self.cool_run = QTableWidget(self.coolRun)
        if (self.cool_run.columnCount() < 3):
            self.cool_run.setColumnCount(3)
        __qtablewidgetitem36 = QTableWidgetItem()
        self.cool_run.setHorizontalHeaderItem(0, __qtablewidgetitem36)
        __qtablewidgetitem37 = QTableWidgetItem()
        self.cool_run.setHorizontalHeaderItem(1, __qtablewidgetitem37)
        __qtablewidgetitem38 = QTableWidgetItem()
        self.cool_run.setHorizontalHeaderItem(2, __qtablewidgetitem38)
        if (self.cool_run.rowCount() < 13):
            self.cool_run.setRowCount(13)
        self.cool_run.setObjectName(u"cool_run")
        self.cool_run.setAlternatingRowColors(True)
        self.cool_run.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.cool_run.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.cool_run.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.cool_run.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sizePolicy.setHeightForWidth(self.cool_run.sizePolicy().hasHeightForWidth())
        self.cool_run.setSizePolicy(sizePolicy)
        self.cool_run.horizontalHeader().setDefaultSectionSize(170)
        self.cool_run.verticalHeader().setVisible(False)
        self.cool_run.verticalHeader().setDefaultSectionSize(22)

        self.coolRun_vl.addWidget(self.cool_run)


        self.cool_h.addWidget(self.coolRun)

        self.cool_right = QVBoxLayout()
        self.cool_right.setObjectName(u"cool_right")
        self.coolSet = QGroupBox(self.pageCooling)
        self.coolSet.setObjectName(u"coolSet")
        self.coolSet_vl = QVBoxLayout(self.coolSet)
        self.coolSet_vl.setObjectName(u"coolSet_vl")
        self.coolSet_vl.setContentsMargins(4, 4, 4, 4)
        self.cool_set = QTableWidget(self.coolSet)
        if (self.cool_set.columnCount() < 2):
            self.cool_set.setColumnCount(2)
        __qtablewidgetitem39 = QTableWidgetItem()
        self.cool_set.setHorizontalHeaderItem(0, __qtablewidgetitem39)
        __qtablewidgetitem40 = QTableWidgetItem()
        self.cool_set.setHorizontalHeaderItem(1, __qtablewidgetitem40)
        if (self.cool_set.rowCount() < 5):
            self.cool_set.setRowCount(5)
        self.cool_set.setObjectName(u"cool_set")
        self.cool_set.setAlternatingRowColors(True)
        self.cool_set.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.cool_set.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.cool_set.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.cool_set.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sizePolicy.setHeightForWidth(self.cool_set.sizePolicy().hasHeightForWidth())
        self.cool_set.setSizePolicy(sizePolicy)
        self.cool_set.horizontalHeader().setDefaultSectionSize(140)
        self.cool_set.verticalHeader().setVisible(False)
        self.cool_set.verticalHeader().setDefaultSectionSize(22)

        self.coolSet_vl.addWidget(self.cool_set)


        self.cool_right.addWidget(self.coolSet)

        self.coolAlarm = QGroupBox(self.pageCooling)
        self.coolAlarm.setObjectName(u"coolAlarm")
        self.coolAlarm_vl = QVBoxLayout(self.coolAlarm)
        self.coolAlarm_vl.setObjectName(u"coolAlarm_vl")
        self.coolAlarm_vl.setContentsMargins(4, 4, 4, 4)
        self.cool_alarm = QTableWidget(self.coolAlarm)
        if (self.cool_alarm.columnCount() < 2):
            self.cool_alarm.setColumnCount(2)
        __qtablewidgetitem41 = QTableWidgetItem()
        self.cool_alarm.setHorizontalHeaderItem(0, __qtablewidgetitem41)
        __qtablewidgetitem42 = QTableWidgetItem()
        self.cool_alarm.setHorizontalHeaderItem(1, __qtablewidgetitem42)
        if (self.cool_alarm.rowCount() < 16):
            self.cool_alarm.setRowCount(16)
        self.cool_alarm.setObjectName(u"cool_alarm")
        self.cool_alarm.setAlternatingRowColors(True)
        self.cool_alarm.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.cool_alarm.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.cool_alarm.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.cool_alarm.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sizePolicy.setHeightForWidth(self.cool_alarm.sizePolicy().hasHeightForWidth())
        self.cool_alarm.setSizePolicy(sizePolicy)
        self.cool_alarm.horizontalHeader().setDefaultSectionSize(170)
        self.cool_alarm.verticalHeader().setVisible(False)
        self.cool_alarm.verticalHeader().setDefaultSectionSize(22)

        self.coolAlarm_vl.addWidget(self.cool_alarm)


        self.cool_right.addWidget(self.coolAlarm)


        self.cool_h.addLayout(self.cool_right)


        self.pageCooling_vl.addLayout(self.cool_h)

        self.stack.addWidget(self.pageCooling)
        self.pageIO = QWidget()
        self.pageIO.setObjectName(u"pageIO")
        self.pageIO_vl = QVBoxLayout(self.pageIO)
        self.pageIO_vl.setSpacing(6)
        self.pageIO_vl.setObjectName(u"pageIO_vl")
        self.pageIO_vl.setContentsMargins(12, 10, 12, 10)
        self.pageIO_title = QLabel(self.pageIO)
        self.pageIO_title.setObjectName(u"pageIO_title")
        self.pageIO_title.setAlignment(Qt.AlignHCenter|Qt.AlignVCenter)

        self.pageIO_vl.addWidget(self.pageIO_title)

        self.io_h = QHBoxLayout()
        self.io_h.setSpacing(10)
        self.io_h.setObjectName(u"io_h")
        self.g_io_comm = QGroupBox(self.pageIO)
        self.g_io_comm.setObjectName(u"g_io_comm")
        self.io_comm_vl = QVBoxLayout(self.g_io_comm)
        self.io_comm_vl.setObjectName(u"io_comm_vl")
        self.io_comm_vl.setContentsMargins(4, 4, 4, 4)
        self.io_comm = QTableWidget(self.g_io_comm)
        if (self.io_comm.columnCount() < 2):
            self.io_comm.setColumnCount(2)
        __qtablewidgetitem43 = QTableWidgetItem()
        self.io_comm.setHorizontalHeaderItem(0, __qtablewidgetitem43)
        __qtablewidgetitem44 = QTableWidgetItem()
        self.io_comm.setHorizontalHeaderItem(1, __qtablewidgetitem44)
        if (self.io_comm.rowCount() < 9):
            self.io_comm.setRowCount(9)
        self.io_comm.setObjectName(u"io_comm")
        self.io_comm.setAlternatingRowColors(True)
        self.io_comm.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.io_comm.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.io_comm.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.io_comm.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sizePolicy.setHeightForWidth(self.io_comm.sizePolicy().hasHeightForWidth())
        self.io_comm.setSizePolicy(sizePolicy)
        self.io_comm.horizontalHeader().setDefaultSectionSize(220)
        self.io_comm.verticalHeader().setVisible(False)
        self.io_comm.verticalHeader().setDefaultSectionSize(22)

        self.io_comm_vl.addWidget(self.io_comm)


        self.io_h.addWidget(self.g_io_comm)

        self.g_io_di = QGroupBox(self.pageIO)
        self.g_io_di.setObjectName(u"g_io_di")
        self.io_di_vl = QVBoxLayout(self.g_io_di)
        self.io_di_vl.setObjectName(u"io_di_vl")
        self.io_di_vl.setContentsMargins(4, 4, 4, 4)
        self.io_di = QTableWidget(self.g_io_di)
        if (self.io_di.columnCount() < 2):
            self.io_di.setColumnCount(2)
        __qtablewidgetitem45 = QTableWidgetItem()
        self.io_di.setHorizontalHeaderItem(0, __qtablewidgetitem45)
        __qtablewidgetitem46 = QTableWidgetItem()
        self.io_di.setHorizontalHeaderItem(1, __qtablewidgetitem46)
        if (self.io_di.rowCount() < 8):
            self.io_di.setRowCount(8)
        self.io_di.setObjectName(u"io_di")
        self.io_di.setAlternatingRowColors(True)
        self.io_di.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.io_di.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.io_di.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.io_di.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sizePolicy.setHeightForWidth(self.io_di.sizePolicy().hasHeightForWidth())
        self.io_di.setSizePolicy(sizePolicy)
        self.io_di.horizontalHeader().setDefaultSectionSize(240)
        self.io_di.verticalHeader().setVisible(False)
        self.io_di.verticalHeader().setDefaultSectionSize(22)

        self.io_di_vl.addWidget(self.io_di)


        self.io_h.addWidget(self.g_io_di)

        self.g_io_do = QGroupBox(self.pageIO)
        self.g_io_do.setObjectName(u"g_io_do")
        self.io_do_vl = QVBoxLayout(self.g_io_do)
        self.io_do_vl.setObjectName(u"io_do_vl")
        self.io_do_vl.setContentsMargins(4, 4, 4, 4)
        self.io_do = QTableWidget(self.g_io_do)
        if (self.io_do.columnCount() < 2):
            self.io_do.setColumnCount(2)
        __qtablewidgetitem47 = QTableWidgetItem()
        self.io_do.setHorizontalHeaderItem(0, __qtablewidgetitem47)
        __qtablewidgetitem48 = QTableWidgetItem()
        self.io_do.setHorizontalHeaderItem(1, __qtablewidgetitem48)
        if (self.io_do.rowCount() < 8):
            self.io_do.setRowCount(8)
        self.io_do.setObjectName(u"io_do")
        self.io_do.setAlternatingRowColors(True)
        self.io_do.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.io_do.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.io_do.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.io_do.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sizePolicy.setHeightForWidth(self.io_do.sizePolicy().hasHeightForWidth())
        self.io_do.setSizePolicy(sizePolicy)
        self.io_do.horizontalHeader().setDefaultSectionSize(250)
        self.io_do.verticalHeader().setVisible(False)
        self.io_do.verticalHeader().setDefaultSectionSize(22)

        self.io_do_vl.addWidget(self.io_do)


        self.io_h.addWidget(self.g_io_do)


        self.pageIO_vl.addLayout(self.io_h)

        self.ioFaultBox = QGroupBox(self.pageIO)
        self.ioFaultBox.setObjectName(u"ioFaultBox")
        self.ioFault_hl = QHBoxLayout(self.ioFaultBox)
        self.ioFault_hl.setObjectName(u"ioFault_hl")
        self.io_fault = QCheckBox(self.ioFaultBox)
        self.io_fault.setObjectName(u"io_fault")

        self.ioFault_hl.addWidget(self.io_fault)


        self.pageIO_vl.addWidget(self.ioFaultBox)

        self.stack.addWidget(self.pageIO)
        self.pageStrategy = QWidget()
        self.pageStrategy.setObjectName(u"pageStrategy")
        self.pageStrategy_vl = QVBoxLayout(self.pageStrategy)
        self.pageStrategy_vl.setSpacing(6)
        self.pageStrategy_vl.setObjectName(u"pageStrategy_vl")
        self.pageStrategy_vl.setContentsMargins(12, 10, 12, 10)
        self.pageStrategy_title = QLabel(self.pageStrategy)
        self.pageStrategy_title.setObjectName(u"pageStrategy_title")
        self.pageStrategy_title.setAlignment(Qt.AlignHCenter|Qt.AlignVCenter)

        self.pageStrategy_vl.addWidget(self.pageStrategy_title)

        self.stStrategyBox = QGroupBox(self.pageStrategy)
        self.stStrategyBox.setObjectName(u"stStrategyBox")
        self.stStrategy_hl = QHBoxLayout(self.stStrategyBox)
        self.stStrategy_hl.setObjectName(u"stStrategy_hl")
        self.st_strategy_freq = QRadioButton(self.stStrategyBox)
        self.st_strategy_freq.setObjectName(u"st_strategy_freq")
        self.st_strategy_freq.setChecked(True)

        self.stStrategy_hl.addWidget(self.st_strategy_freq)

        self.st_strategy_plan = QRadioButton(self.stStrategyBox)
        self.st_strategy_plan.setObjectName(u"st_strategy_plan")

        self.stStrategy_hl.addWidget(self.st_strategy_plan)

        self.st_strategy_hint = QLabel(self.stStrategyBox)
        self.st_strategy_hint.setObjectName(u"st_strategy_hint")

        self.stStrategy_hl.addWidget(self.st_strategy_hint)


        self.pageStrategy_vl.addWidget(self.stStrategyBox)

        self.stPlanBox = QGroupBox(self.pageStrategy)
        self.stPlanBox.setObjectName(u"stPlanBox")
        self.stPlan_vl = QVBoxLayout(self.stPlanBox)
        self.stPlan_vl.setObjectName(u"stPlan_vl")
        self.stPlan_vl.setContentsMargins(4, 4, 4, 4)
        self.st_plan = QTableWidget(self.stPlanBox)
        if (self.st_plan.columnCount() < 6):
            self.st_plan.setColumnCount(6)
        __qtablewidgetitem49 = QTableWidgetItem()
        self.st_plan.setHorizontalHeaderItem(0, __qtablewidgetitem49)
        __qtablewidgetitem50 = QTableWidgetItem()
        self.st_plan.setHorizontalHeaderItem(1, __qtablewidgetitem50)
        __qtablewidgetitem51 = QTableWidgetItem()
        self.st_plan.setHorizontalHeaderItem(2, __qtablewidgetitem51)
        __qtablewidgetitem52 = QTableWidgetItem()
        self.st_plan.setHorizontalHeaderItem(3, __qtablewidgetitem52)
        __qtablewidgetitem53 = QTableWidgetItem()
        self.st_plan.setHorizontalHeaderItem(4, __qtablewidgetitem53)
        __qtablewidgetitem54 = QTableWidgetItem()
        self.st_plan.setHorizontalHeaderItem(5, __qtablewidgetitem54)
        if (self.st_plan.rowCount() < 8):
            self.st_plan.setRowCount(8)
        self.st_plan.setObjectName(u"st_plan")
        self.st_plan.setAlternatingRowColors(True)
        self.st_plan.setEditTriggers(QAbstractItemView.DoubleClicked)
        self.st_plan.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.st_plan.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.st_plan.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sizePolicy.setHeightForWidth(self.st_plan.sizePolicy().hasHeightForWidth())
        self.st_plan.setSizePolicy(sizePolicy)
        self.st_plan.horizontalHeader().setDefaultSectionSize(170)
        self.st_plan.verticalHeader().setVisible(False)
        self.st_plan.verticalHeader().setDefaultSectionSize(22)

        self.stPlan_vl.addWidget(self.st_plan)


        self.pageStrategy_vl.addWidget(self.stPlanBox)

        self.st_bottom = QHBoxLayout()
        self.st_bottom.setSpacing(10)
        self.st_bottom.setObjectName(u"st_bottom")
        self.stParams = QGroupBox(self.pageStrategy)
        self.stParams.setObjectName(u"stParams")
        self.stParams_gl = QGridLayout(self.stParams)
        self.stParams_gl.setSpacing(6)
        self.stParams_gl.setObjectName(u"stParams_gl")
        self.stParams_gl.setContentsMargins(9, 9, 9, 9)
        self.lbl_st_soc_max = QLabel(self.stParams)
        self.lbl_st_soc_max.setObjectName(u"lbl_st_soc_max")

        self.stParams_gl.addWidget(self.lbl_st_soc_max, 0, 0, 1, 1)

        self.st_soc_max = QDoubleSpinBox(self.stParams)
        self.st_soc_max.setObjectName(u"st_soc_max")
        self.st_soc_max.setDecimals(1)
        self.st_soc_max.setMinimum(50.000000000000000)
        self.st_soc_max.setMaximum(100.000000000000000)
        self.st_soc_max.setValue(95.000000000000000)

        self.stParams_gl.addWidget(self.st_soc_max, 0, 1, 1, 1)

        self.lbl_st_soc_min = QLabel(self.stParams)
        self.lbl_st_soc_min.setObjectName(u"lbl_st_soc_min")

        self.stParams_gl.addWidget(self.lbl_st_soc_min, 1, 0, 1, 1)

        self.st_soc_min = QDoubleSpinBox(self.stParams)
        self.st_soc_min.setObjectName(u"st_soc_min")
        self.st_soc_min.setDecimals(1)
        self.st_soc_min.setMinimum(0.000000000000000)
        self.st_soc_min.setMaximum(50.000000000000000)
        self.st_soc_min.setValue(10.000000000000000)

        self.stParams_gl.addWidget(self.st_soc_min, 1, 1, 1, 1)

        self.lbl_st_pmax = QLabel(self.stParams)
        self.lbl_st_pmax.setObjectName(u"lbl_st_pmax")

        self.stParams_gl.addWidget(self.lbl_st_pmax, 2, 0, 1, 1)

        self.st_pmax = QDoubleSpinBox(self.stParams)
        self.st_pmax.setObjectName(u"st_pmax")
        self.st_pmax.setDecimals(1)
        self.st_pmax.setMinimum(10.000000000000000)
        self.st_pmax.setMaximum(500.000000000000000)
        self.st_pmax.setValue(100.000000000000000)

        self.stParams_gl.addWidget(self.st_pmax, 2, 1, 1, 1)

        self.lbl_st_dead = QLabel(self.stParams)
        self.lbl_st_dead.setObjectName(u"lbl_st_dead")

        self.stParams_gl.addWidget(self.lbl_st_dead, 3, 0, 1, 1)

        self.st_dead = QDoubleSpinBox(self.stParams)
        self.st_dead.setObjectName(u"st_dead")
        self.st_dead.setDecimals(3)
        self.st_dead.setMinimum(0.010000000000000)
        self.st_dead.setMaximum(0.500000000000000)
        self.st_dead.setValue(0.050000000000000)

        self.stParams_gl.addWidget(self.st_dead, 3, 1, 1, 1)

        self.lbl_st_droop = QLabel(self.stParams)
        self.lbl_st_droop.setObjectName(u"lbl_st_droop")

        self.stParams_gl.addWidget(self.lbl_st_droop, 4, 0, 1, 1)

        self.st_droop = QDoubleSpinBox(self.stParams)
        self.st_droop.setObjectName(u"st_droop")
        self.st_droop.setDecimals(1)
        self.st_droop.setMinimum(10.000000000000000)
        self.st_droop.setMaximum(2000.000000000000000)
        self.st_droop.setValue(250.000000000000000)

        self.stParams_gl.addWidget(self.st_droop, 4, 1, 1, 1)

        self.st_btn_edit = QPushButton(self.stParams)
        self.st_btn_edit.setObjectName(u"st_btn_edit")

        self.stParams_gl.addWidget(self.st_btn_edit, 5, 0, 1, 1)

        self.st_btn_save = QPushButton(self.stParams)
        self.st_btn_save.setObjectName(u"st_btn_save")

        self.stParams_gl.addWidget(self.st_btn_save, 5, 1, 1, 1)


        self.st_bottom.addWidget(self.stParams)

        self.stSource = QGroupBox(self.pageStrategy)
        self.stSource.setObjectName(u"stSource")
        self.stSource_gl = QGridLayout(self.stSource)
        self.stSource_gl.setSpacing(6)
        self.stSource_gl.setObjectName(u"stSource_gl")
        self.stSource_gl.setContentsMargins(9, 9, 9, 9)
        self.st_sim = QCheckBox(self.stSource)
        self.st_sim.setObjectName(u"st_sim")
        self.st_sim.setChecked(True)

        self.stSource_gl.addWidget(self.st_sim, 0, 0, 1, 1)

        self.st_sweep = QCheckBox(self.stSource)
        self.st_sweep.setObjectName(u"st_sweep")
        self.st_sweep.setChecked(True)

        self.stSource_gl.addWidget(self.st_sweep, 0, 1, 1, 1)

        self.st_csv = QCheckBox(self.stSource)
        self.st_csv.setObjectName(u"st_csv")

        self.stSource_gl.addWidget(self.st_csv, 0, 2, 1, 1)

        self.lbl_st_sim = QLabel(self.stSource)
        self.lbl_st_sim.setObjectName(u"lbl_st_sim")

        self.stSource_gl.addWidget(self.lbl_st_sim, 1, 0, 1, 3)

        self.st_sim_slider = QSlider(self.stSource)
        self.st_sim_slider.setObjectName(u"st_sim_slider")
        self.st_sim_slider.setOrientation(Qt.Horizontal)
        self.st_sim_slider.setMinimum(4800)
        self.st_sim_slider.setMaximum(5200)
        self.st_sim_slider.setValue(5000)

        self.stSource_gl.addWidget(self.st_sim_slider, 2, 0, 1, 3)

        self.st_sim_val = QLabel(self.stSource)
        self.st_sim_val.setObjectName(u"st_sim_val")

        self.stSource_gl.addWidget(self.st_sim_val, 3, 0, 1, 1)

        self.st_btn_clear = QPushButton(self.stSource)
        self.st_btn_clear.setObjectName(u"st_btn_clear")

        self.stSource_gl.addWidget(self.st_btn_clear, 3, 1, 1, 1)

        self.lbl_st_strategy = QLabel(self.stSource)
        self.lbl_st_strategy.setObjectName(u"lbl_st_strategy")

        self.stSource_gl.addWidget(self.lbl_st_strategy, 4, 0, 1, 3)


        self.st_bottom.addWidget(self.stSource)


        self.pageStrategy_vl.addLayout(self.st_bottom)

        self.log = QTextEdit(self.pageStrategy)
        self.log.setObjectName(u"log")
        self.log.setReadOnly(True)

        self.pageStrategy_vl.addWidget(self.log)

        self.stack.addWidget(self.pageStrategy)

        self.root.addWidget(self.stack)

        self.footer = QFrame(self.centralwidget)
        self.footer.setObjectName(u"footer")
        self.footer.setMinimumHeight(34)
        self.footer.setMaximumHeight(34)
        self.footer_hl = QHBoxLayout(self.footer)
        self.footer_hl.setObjectName(u"footer_hl")
        self.footer_hl.setContentsMargins(16, 0, 12, 0)
        self.status = QLabel(self.footer)
        self.status.setObjectName(u"status")

        self.footer_hl.addWidget(self.status)


        self.root.addWidget(self.footer)

        MainWindow.setCentralWidget(self.centralwidget)

        self.retranslateUi(MainWindow)

        QMetaObject.connectSlotsByName(MainWindow)
    # setupUi

    def retranslateUi(self, MainWindow):
        MainWindow.setWindowTitle(QCoreApplication.translate("MainWindow", u"\u50a8\u80fd\u67dcEMS  \u2014  \u53f0\u533a\u50a8\u80fd\u9891\u7387\u54cd\u5e94\u7cfb\u7edf", None))
        self.header.setStyleSheet(QCoreApplication.translate("MainWindow", u"QFrame#header{background:#0a2860;border-bottom:2px solid #2d6bb0;}", None))
        self.title.setText(QCoreApplication.translate("MainWindow", u"\u50a8\u80fd\u67dcEMS", None))
        self.subtitle.setText(QCoreApplication.translate("MainWindow", u"\u53f0\u533a\u50a8\u80fd \u00b7 \u9891\u7387\u54cd\u5e94\u578b", None))
        self.navBtn0.setText(QCoreApplication.translate("MainWindow", u"\u603b\u89c8", None))
#if QT_CONFIG(shortcut)
        self.navBtn0.setShortcut(QCoreApplication.translate("MainWindow", u"Ctrl+1", None))
#endif // QT_CONFIG(shortcut)
        self.navBtn1.setText(QCoreApplication.translate("MainWindow", u"PCS", None))
#if QT_CONFIG(shortcut)
        self.navBtn1.setShortcut(QCoreApplication.translate("MainWindow", u"Ctrl+2", None))
#endif // QT_CONFIG(shortcut)
        self.navBtn2.setText(QCoreApplication.translate("MainWindow", u"BMS", None))
#if QT_CONFIG(shortcut)
        self.navBtn2.setShortcut(QCoreApplication.translate("MainWindow", u"Ctrl+3", None))
#endif // QT_CONFIG(shortcut)
        self.navBtn3.setText(QCoreApplication.translate("MainWindow", u"CMS", None))
#if QT_CONFIG(shortcut)
        self.navBtn3.setShortcut(QCoreApplication.translate("MainWindow", u"Ctrl+4", None))
#endif // QT_CONFIG(shortcut)
        self.navBtn4.setText(QCoreApplication.translate("MainWindow", u"\u6db2\u51b7\u6d88\u9632", None))
#if QT_CONFIG(shortcut)
        self.navBtn4.setShortcut(QCoreApplication.translate("MainWindow", u"Ctrl+5", None))
#endif // QT_CONFIG(shortcut)
        self.navBtn5.setText(QCoreApplication.translate("MainWindow", u"\u901a\u8baf/IO\u72b6\u6001", None))
#if QT_CONFIG(shortcut)
        self.navBtn5.setShortcut(QCoreApplication.translate("MainWindow", u"Ctrl+6", None))
#endif // QT_CONFIG(shortcut)
        self.navBtn6.setText(QCoreApplication.translate("MainWindow", u"\u5145\u653e\u7535\u7b56\u7565", None))
#if QT_CONFIG(shortcut)
        self.navBtn6.setShortcut(QCoreApplication.translate("MainWindow", u"Ctrl+7", None))
#endif // QT_CONFIG(shortcut)
        self.clock.setText("")
        self.pageOverview_title.setText(QCoreApplication.translate("MainWindow", u"\u603b\u89c8  /  \u7cfb\u7edf\u4e3b\u63a5\u7ebf\u56fe", None))
        self.ovLeft.setTitle(QCoreApplication.translate("MainWindow", u"\u50a8\u80fd\u72b6\u6001", None))
        self.lbl_ov_power.setText(QCoreApplication.translate("MainWindow", u"\u5145\u653e\u7535\u529f\u7387\u8bbe\u7f6e", None))
        self.ov_power.setText(QCoreApplication.translate("MainWindow", u"0.00 kW", None))
        self.lbl_PCS开关机设置.setText(QCoreApplication.translate("MainWindow", u"PCS\u5f00\u5173\u673a\u8bbe\u7f6e", None))
        self.ov_pcs_sw.setText(QCoreApplication.translate("MainWindow", u"\u8fd0\u884c", None))
        self.ov_pcs_txt.setText(QCoreApplication.translate("MainWindow", u"OFF", None))
        self.lbl_电网侧断路器.setText(QCoreApplication.translate("MainWindow", u"\u7535\u7f51\u4fa7\u65ad\u8def\u5668", None))
        self.ov_brk_sw.setText(QCoreApplication.translate("MainWindow", u"\u5408\u95f8", None))
        self.ov_brk_txt.setText(QCoreApplication.translate("MainWindow", u"OFF", None))
        self.lbl_充放电功能投退.setText(QCoreApplication.translate("MainWindow", u"\u5145\u653e\u7535\u529f\u80fd\u6295\u9000", None))
        self.ov_en_sw.setText(QCoreApplication.translate("MainWindow", u"\u6295\u5165", None))
        self.ov_en_txt.setText(QCoreApplication.translate("MainWindow", u"OFF", None))
        self.lbl_ov_mode.setText(QCoreApplication.translate("MainWindow", u"\u63a7\u5236\u6a21\u5f0f", None))
        self.ov_auto.setText(QCoreApplication.translate("MainWindow", u"\u81ea\u52a8", None))
        self.ov_manual.setText(QCoreApplication.translate("MainWindow", u"\u624b\u52a8", None))
        self.ov_btn_start.setText(QCoreApplication.translate("MainWindow", u"\u542f\u52a8", None))
        self.ov_btn_stop.setText(QCoreApplication.translate("MainWindow", u"\u505c\u673a", None))
        self.ov_btn_reset.setText(QCoreApplication.translate("MainWindow", u"SOC=50%", None))
        self.lbl_ov_alarm.setText(QCoreApplication.translate("MainWindow", u"\u7cfb\u7edf\u6545\u969c\u544a\u8b66\u4fe1\u53f7", None))
        self.led_run.setProperty(u"ledText", QCoreApplication.translate("MainWindow", u"\u8fd0\u884c", None))
        self.led_run.setProperty(u"ledColor", QCoreApplication.translate("MainWindow", u"#46eb82", None))
        self.led_charge.setProperty(u"ledText", QCoreApplication.translate("MainWindow", u"\u5145\u7535", None))
        self.led_charge.setProperty(u"ledColor", QCoreApplication.translate("MainWindow", u"#78dcff", None))
        self.led_discharge.setProperty(u"ledText", QCoreApplication.translate("MainWindow", u"\u653e\u7535", None))
        self.led_discharge.setProperty(u"ledColor", QCoreApplication.translate("MainWindow", u"#ffe65a", None))
        self.led_fault.setProperty(u"ledText", QCoreApplication.translate("MainWindow", u"\u6545\u969c", None))
        self.led_fault.setProperty(u"ledColor", QCoreApplication.translate("MainWindow", u"#ff5f5f", None))
        self.ovRight.setTitle(QCoreApplication.translate("MainWindow", u"\u7cfb\u7edf\u4e3b\u63a5\u7ebf\u56fe", None))
        self.lbl_led_pcs.setText(QCoreApplication.translate("MainWindow", u"PCS\u901a\u4fe1", None))
        self.led_pcs.setProperty(u"ledText", "")
        self.led_pcs.setProperty(u"ledColor", QCoreApplication.translate("MainWindow", u"#46eb82", None))
        self.lbl_led_bms.setText(QCoreApplication.translate("MainWindow", u"BMS\u901a\u4fe1", None))
        self.led_bms.setProperty(u"ledText", "")
        self.led_bms.setProperty(u"ledColor", QCoreApplication.translate("MainWindow", u"#46eb82", None))
        self.lbl_led_cms.setText(QCoreApplication.translate("MainWindow", u"CMS\u901a\u4fe1", None))
        self.led_cms.setProperty(u"ledText", "")
        self.led_cms.setProperty(u"ledColor", QCoreApplication.translate("MainWindow", u"#46eb82", None))
        self.lbl_led_io.setText(QCoreApplication.translate("MainWindow", u"IO\u901a\u4fe1", None))
        self.led_io.setProperty(u"ledText", "")
        self.led_io.setProperty(u"ledColor", QCoreApplication.translate("MainWindow", u"#46eb82", None))
        self.lbl_led_cool.setText(QCoreApplication.translate("MainWindow", u"\u6db2\u51b7\u901a\u4fe1", None))
        self.led_cool.setProperty(u"ledText", "")
        self.led_cool.setProperty(u"ledColor", QCoreApplication.translate("MainWindow", u"#46eb82", None))
        self.lbl_led_fire.setText(QCoreApplication.translate("MainWindow", u"\u6d88\u9632\u901a\u4fe1", None))
        self.led_fire.setProperty(u"ledText", "")
        self.led_fire.setProperty(u"ledColor", QCoreApplication.translate("MainWindow", u"#46eb82", None))
        self.pagePCS_title.setText(QCoreApplication.translate("MainWindow", u"PCS  /  \u8bbe\u5907\u4fe1\u606f", None))
        self.pcsRun.setTitle(QCoreApplication.translate("MainWindow", u"\u8fd0\u884c\u6570\u636e", None))
        ___qtablewidgetitem = self.pcs_table.horizontalHeaderItem(0)
        ___qtablewidgetitem.setText(QCoreApplication.translate("MainWindow", u"\u9879\u76ee", None))
        ___qtablewidgetitem1 = self.pcs_table.horizontalHeaderItem(1)
        ___qtablewidgetitem1.setText(QCoreApplication.translate("MainWindow", u"\u6570\u503c", None))
        ___qtablewidgetitem2 = self.pcs_table.horizontalHeaderItem(2)
        ___qtablewidgetitem2.setText(QCoreApplication.translate("MainWindow", u"\u5355\u4f4d", None))
        self.pcsFault.setTitle(QCoreApplication.translate("MainWindow", u"\u6545\u969c\u4fe1\u606f", None))
        ___qtablewidgetitem3 = self.pcs_fault.horizontalHeaderItem(0)
        ___qtablewidgetitem3.setText(QCoreApplication.translate("MainWindow", u"\u6545\u969c\u4fe1\u606f", None))
        ___qtablewidgetitem4 = self.pcs_fault.horizontalHeaderItem(1)
        ___qtablewidgetitem4.setText(QCoreApplication.translate("MainWindow", u"\u72b6\u6001", None))
        ___qtablewidgetitem5 = self.pcs_fault.horizontalHeaderItem(2)
        ___qtablewidgetitem5.setText(QCoreApplication.translate("MainWindow", u"\u6545\u969c\u4fe1\u606f", None))
        ___qtablewidgetitem6 = self.pcs_fault.horizontalHeaderItem(3)
        ___qtablewidgetitem6.setText(QCoreApplication.translate("MainWindow", u"\u72b6\u6001", None))
        self.pcsSet.setTitle(QCoreApplication.translate("MainWindow", u"\u72b6\u6001\u8bbe\u5b9a", None))
        self.pcs_btn_run.setText(QCoreApplication.translate("MainWindow", u"PCS\u5f00\u5173\u673a\u6307\u4ee4", None))
        self.pcs_btn_reset.setText(QCoreApplication.translate("MainWindow", u"PCS\u6545\u969c\u590d\u4f4d\u6307\u4ee4", None))
        self.led_pcs_run.setProperty(u"ledText", QCoreApplication.translate("MainWindow", u"PCS\u8fd0\u884c", None))
        self.led_pcs_run.setProperty(u"ledColor", QCoreApplication.translate("MainWindow", u"#46eb82", None))
        self.pcsRunSet.setTitle(QCoreApplication.translate("MainWindow", u"\u8fd0\u884c\u8bbe\u5b9a", None))
        self.lbl_pcs_set.setText(QCoreApplication.translate("MainWindow", u"\u6709\u529f\u529f\u7387\u8bbe\u7f6e (kW)", None))
        self.lbl_pcs_hint.setText(QCoreApplication.translate("MainWindow", u"\u6b63\u503c\u653e\u7535 / \u8d1f\u503c\u5145\u7535\uff1b\u4fee\u6539\u540e\u81ea\u52a8\u5207\u6362\u624b\u52a8\u6a21\u5f0f", None))
        self.pageBMS_title.setText(QCoreApplication.translate("MainWindow", u"BMS  /  \u7535\u6c60\u7ba1\u7406\u7cfb\u7edf", None))
        self.bmsRun.setTitle(QCoreApplication.translate("MainWindow", u"\u8fd0\u884c\u6570\u636e", None))
        ___qtablewidgetitem7 = self.bms_table.horizontalHeaderItem(0)
        ___qtablewidgetitem7.setText(QCoreApplication.translate("MainWindow", u"\u9879\u76ee", None))
        ___qtablewidgetitem8 = self.bms_table.horizontalHeaderItem(1)
        ___qtablewidgetitem8.setText(QCoreApplication.translate("MainWindow", u"\u6570\u503c", None))
        ___qtablewidgetitem9 = self.bms_table.horizontalHeaderItem(2)
        ___qtablewidgetitem9.setText(QCoreApplication.translate("MainWindow", u"\u5355\u4f4d", None))
        self.bmsState.setTitle(QCoreApplication.translate("MainWindow", u"\u8fd0\u884c\u72b6\u6001", None))
        ___qtablewidgetitem10 = self.bms_state.horizontalHeaderItem(0)
        ___qtablewidgetitem10.setText(QCoreApplication.translate("MainWindow", u"\u8fd0\u884c\u72b6\u6001", None))
        ___qtablewidgetitem11 = self.bms_state.horizontalHeaderItem(1)
        ___qtablewidgetitem11.setText(QCoreApplication.translate("MainWindow", u"\u4fe1\u53f7", None))
        self.bmsFault.setTitle(QCoreApplication.translate("MainWindow", u"\u7535\u6c60\u6545\u969c", None))
        ___qtablewidgetitem12 = self.bms_fault.horizontalHeaderItem(0)
        ___qtablewidgetitem12.setText(QCoreApplication.translate("MainWindow", u"\u7535\u6c60\u6545\u969c", None))
        ___qtablewidgetitem13 = self.bms_fault.horizontalHeaderItem(1)
        ___qtablewidgetitem13.setText(QCoreApplication.translate("MainWindow", u"\u8f7b\u5ea6", None))
        ___qtablewidgetitem14 = self.bms_fault.horizontalHeaderItem(2)
        ___qtablewidgetitem14.setText(QCoreApplication.translate("MainWindow", u"\u4e2d\u5ea6", None))
        ___qtablewidgetitem15 = self.bms_fault.horizontalHeaderItem(3)
        ___qtablewidgetitem15.setText(QCoreApplication.translate("MainWindow", u"\u91cd\u5ea6", None))
        self.bmsBatState.setTitle(QCoreApplication.translate("MainWindow", u"\u7535\u6c60\u72b6\u6001", None))
        self.lbl_bms_state.setText(QCoreApplication.translate("MainWindow", u"\u5145\u653e\u7535\u72b6\u6001", None))
        self.bms_state_txt.setText(QCoreApplication.translate("MainWindow", u"\u5f85\u673a", None))
        self.g_bms_soc.setTitle(QCoreApplication.translate("MainWindow", u"SOC (%)", None))
        self.g_bms_soh.setTitle(QCoreApplication.translate("MainWindow", u"SOH (%)", None))
        self.pageCMS_title.setText(QCoreApplication.translate("MainWindow", u"CMS  /  \u7535\u5bb9\u7ba1\u7406\u7cfb\u7edf\uff08Modbus RTU \u91c7\u96c6\uff09", None))
        self.cmsData1.setTitle(QCoreApplication.translate("MainWindow", u"CMS \u7535\u6c60\u5806\u6570\u636e \u2460  (0xA669~0xA672)", None))
        ___qtablewidgetitem16 = self.cms_data1.horizontalHeaderItem(0)
        ___qtablewidgetitem16.setText(QCoreApplication.translate("MainWindow", u"\u6570\u636e\u540d\u79f0", None))
        ___qtablewidgetitem17 = self.cms_data1.horizontalHeaderItem(1)
        ___qtablewidgetitem17.setText(QCoreApplication.translate("MainWindow", u"\u6570\u503c", None))
        ___qtablewidgetitem18 = self.cms_data1.horizontalHeaderItem(2)
        ___qtablewidgetitem18.setText(QCoreApplication.translate("MainWindow", u"\u5355\u4f4d", None))
        self.cmsData2.setTitle(QCoreApplication.translate("MainWindow", u"CMS \u7535\u6c60\u5806\u6570\u636e \u2461  (0xA673~0xA67C)", None))
        ___qtablewidgetitem19 = self.cms_data2.horizontalHeaderItem(0)
        ___qtablewidgetitem19.setText(QCoreApplication.translate("MainWindow", u"\u6570\u636e\u540d\u79f0", None))
        ___qtablewidgetitem20 = self.cms_data2.horizontalHeaderItem(1)
        ___qtablewidgetitem20.setText(QCoreApplication.translate("MainWindow", u"\u6570\u503c", None))
        ___qtablewidgetitem21 = self.cms_data2.horizontalHeaderItem(2)
        ___qtablewidgetitem21.setText(QCoreApplication.translate("MainWindow", u"\u5355\u4f4d", None))
        self.cmsStateBox.setTitle(QCoreApplication.translate("MainWindow", u"\u7cfb\u7edf\u8fd0\u884c\u72b6\u6001", None))
        self.cms_state.setText(QCoreApplication.translate("MainWindow", u"\u521d\u59cb\u5316", None))
        self.cms_fault.setText(QCoreApplication.translate("MainWindow", u"\u6545\u969c\u4ee3\u7801: 0  \u65e0\u6545\u969c", None))
        self.cmsProtocol.setTitle(QCoreApplication.translate("MainWindow", u"Modbus RTU \u89c4\u7ea6", None))
        self.cms_protocol_text.setText(QCoreApplication.translate("MainWindow", u"\u901a\u4fe1\u89c4\u7ea6\uff08485\u901a\u4fe1\u7248\u672c_CMS\uff09\n"
"\u4ece\u7ad9\u53f7 1  \u529f\u80fd\u7801 03H\n"
"115200 / 8 / N / 1\n"
"\u8d77\u59cb 0xA669  \u6570\u91cf 0x14\n"
"\u5b57\u8282\u5e8f \u9ad8\u5b57\u8282\u5728\u524d\n"
"CRC16 \u4f4e\u5b57\u8282\u5728\u524d\n"
"\u8bf7\u6c42\u5e27 01 03 A6 69 00 14 B7 51\n"
"\u5168\u90e8\u5bc4\u5b58\u5668\u53ea\u8bfb\uff08\u65e0 10H \u5199\uff09", None))
        self.cms_comm.setText(QCoreApplication.translate("MainWindow", u"\u6570\u636e\u6e90: \u6a21\u62df", None))
        self.cmsWarnBox.setTitle(QCoreApplication.translate("MainWindow", u"\u9884\u8b66\u72b6\u6001\u5b57 0xA67A\uff081=\u9884\u8b66\uff09", None))
        ___qtablewidgetitem22 = self.cms_warn.horizontalHeaderItem(0)
        ___qtablewidgetitem22.setText(QCoreApplication.translate("MainWindow", u"BIT", None))
        ___qtablewidgetitem23 = self.cms_warn.horizontalHeaderItem(1)
        ___qtablewidgetitem23.setText(QCoreApplication.translate("MainWindow", u"\u9884\u8b66\u5b9a\u4e49", None))
        ___qtablewidgetitem24 = self.cms_warn.horizontalHeaderItem(2)
        ___qtablewidgetitem24.setText(QCoreApplication.translate("MainWindow", u"\u72b6\u6001", None))
        ___qtablewidgetitem25 = self.cms_warn.horizontalHeaderItem(3)
        ___qtablewidgetitem25.setText(QCoreApplication.translate("MainWindow", u"BIT", None))
        ___qtablewidgetitem26 = self.cms_warn.horizontalHeaderItem(4)
        ___qtablewidgetitem26.setText(QCoreApplication.translate("MainWindow", u"\u9884\u8b66\u5b9a\u4e49", None))
        ___qtablewidgetitem27 = self.cms_warn.horizontalHeaderItem(5)
        ___qtablewidgetitem27.setText(QCoreApplication.translate("MainWindow", u"\u72b6\u6001", None))
        self.cmsAlarmBox.setTitle(QCoreApplication.translate("MainWindow", u"\u62a5\u8b66\u72b6\u6001\u5b57 0xA67B\uff081=\u62a5\u8b66\uff09", None))
        ___qtablewidgetitem28 = self.cms_alarm.horizontalHeaderItem(0)
        ___qtablewidgetitem28.setText(QCoreApplication.translate("MainWindow", u"BIT", None))
        ___qtablewidgetitem29 = self.cms_alarm.horizontalHeaderItem(1)
        ___qtablewidgetitem29.setText(QCoreApplication.translate("MainWindow", u"\u62a5\u8b66\u5b9a\u4e49", None))
        ___qtablewidgetitem30 = self.cms_alarm.horizontalHeaderItem(2)
        ___qtablewidgetitem30.setText(QCoreApplication.translate("MainWindow", u"\u72b6\u6001", None))
        ___qtablewidgetitem31 = self.cms_alarm.horizontalHeaderItem(3)
        ___qtablewidgetitem31.setText(QCoreApplication.translate("MainWindow", u"BIT", None))
        ___qtablewidgetitem32 = self.cms_alarm.horizontalHeaderItem(4)
        ___qtablewidgetitem32.setText(QCoreApplication.translate("MainWindow", u"\u62a5\u8b66\u5b9a\u4e49", None))
        ___qtablewidgetitem33 = self.cms_alarm.horizontalHeaderItem(5)
        ___qtablewidgetitem33.setText(QCoreApplication.translate("MainWindow", u"\u72b6\u6001", None))
        self.cms_sim.setText(QCoreApplication.translate("MainWindow", u"\u6a21\u62df\u6570\u636e\u6e90", None))
        self.lbl_cms_port.setText(QCoreApplication.translate("MainWindow", u"\u4e32\u53e3:", None))
        self.cms_port.setText(QCoreApplication.translate("MainWindow", u"COM3", None))
        self.cms_baud.setText(QCoreApplication.translate("MainWindow", u"115200 8N1", None))
        self.cms_btn.setText(QCoreApplication.translate("MainWindow", u"\u5f00\u59cb\u91c7\u96c6", None))
        self.cms_config_btn.setText(QCoreApplication.translate("MainWindow", u"\u4e32\u53e3\u914d\u7f6e", None))
#if QT_CONFIG(tooltip)
        self.cms_config_btn.setToolTip(QCoreApplication.translate("MainWindow", u"\u6253\u5f00 CMS \u4e32\u53e3\u914d\u7f6e\u7a97\u53e3", None))
#endif // QT_CONFIG(tooltip)
        self.cms_stat.setText(QCoreApplication.translate("MainWindow", u"\u91c7\u96c6: \u6210\u529f 0 / \u5931\u8d25 0", None))
        self.pageCooling_title.setText(QCoreApplication.translate("MainWindow", u"\u6db2\u51b7\u6d88\u9632  /  \u6db2\u51b7\u673a\u7ec4\u4e0e\u6d88\u9632\u7cfb\u7edf", None))
        self.cool_alarm_level.setText(QCoreApplication.translate("MainWindow", u"\u62a5\u8b66\u7b49\u7ea7  0", None))
        self.coolFire.setTitle(QCoreApplication.translate("MainWindow", u"\u6d88\u9632\u7cfb\u7edf", None))
        ___qtablewidgetitem34 = self.cool_fire.horizontalHeaderItem(0)
        ___qtablewidgetitem34.setText(QCoreApplication.translate("MainWindow", u"\u9879\u76ee", None))
        ___qtablewidgetitem35 = self.cool_fire.horizontalHeaderItem(1)
        ___qtablewidgetitem35.setText(QCoreApplication.translate("MainWindow", u"\u6570\u503c", None))
        self.coolRun.setTitle(QCoreApplication.translate("MainWindow", u"\u8fd0\u884c\u6570\u636e", None))
        ___qtablewidgetitem36 = self.cool_run.horizontalHeaderItem(0)
        ___qtablewidgetitem36.setText(QCoreApplication.translate("MainWindow", u"\u8fd0\u884c\u6570\u636e", None))
        ___qtablewidgetitem37 = self.cool_run.horizontalHeaderItem(1)
        ___qtablewidgetitem37.setText(QCoreApplication.translate("MainWindow", u"\u6570\u503c", None))
        ___qtablewidgetitem38 = self.cool_run.horizontalHeaderItem(2)
        ___qtablewidgetitem38.setText(QCoreApplication.translate("MainWindow", u"\u5355\u4f4d", None))
        self.coolSet.setTitle(QCoreApplication.translate("MainWindow", u"\u8fd0\u884c\u8bbe\u5b9a", None))
        ___qtablewidgetitem39 = self.cool_set.horizontalHeaderItem(0)
        ___qtablewidgetitem39.setText(QCoreApplication.translate("MainWindow", u"\u8fd0\u884c\u8bbe\u5b9a", None))
        ___qtablewidgetitem40 = self.cool_set.horizontalHeaderItem(1)
        ___qtablewidgetitem40.setText(QCoreApplication.translate("MainWindow", u"\u6570\u503c", None))
        self.coolAlarm.setTitle(QCoreApplication.translate("MainWindow", u"\u544a\u8b66\u4fe1\u606f", None))
        ___qtablewidgetitem41 = self.cool_alarm.horizontalHeaderItem(0)
        ___qtablewidgetitem41.setText(QCoreApplication.translate("MainWindow", u"\u544a\u8b66\u4fe1\u606f", None))
        ___qtablewidgetitem42 = self.cool_alarm.horizontalHeaderItem(1)
        ___qtablewidgetitem42.setText(QCoreApplication.translate("MainWindow", u"\u6570\u503c", None))
        self.pageIO_title.setText(QCoreApplication.translate("MainWindow", u"\u901a\u8baf / IO\u72b6\u6001", None))
        self.g_io_comm.setTitle(QCoreApplication.translate("MainWindow", u"\u8bbe\u5907\u901a\u8baf\u72b6\u6001", None))
        ___qtablewidgetitem43 = self.io_comm.horizontalHeaderItem(0)
        ___qtablewidgetitem43.setText(QCoreApplication.translate("MainWindow", u"\u8bbe\u5907\u901a\u8baf\u72b6\u6001", None))
        ___qtablewidgetitem44 = self.io_comm.horizontalHeaderItem(1)
        ___qtablewidgetitem44.setText(QCoreApplication.translate("MainWindow", u"\u4fe1\u53f7", None))
        self.g_io_di.setTitle(QCoreApplication.translate("MainWindow", u"DI\u4fe1\u53f7\u72b6\u6001", None))
        ___qtablewidgetitem45 = self.io_di.horizontalHeaderItem(0)
        ___qtablewidgetitem45.setText(QCoreApplication.translate("MainWindow", u"DI\u4fe1\u53f7\u72b6\u6001", None))
        ___qtablewidgetitem46 = self.io_di.horizontalHeaderItem(1)
        ___qtablewidgetitem46.setText(QCoreApplication.translate("MainWindow", u"\u72b6\u6001", None))
        self.g_io_do.setTitle(QCoreApplication.translate("MainWindow", u"DO\u52a8\u4f5c\u72b6\u6001", None))
        ___qtablewidgetitem47 = self.io_do.horizontalHeaderItem(0)
        ___qtablewidgetitem47.setText(QCoreApplication.translate("MainWindow", u"DO\u52a8\u4f5c\u72b6\u6001", None))
        ___qtablewidgetitem48 = self.io_do.horizontalHeaderItem(1)
        ___qtablewidgetitem48.setText(QCoreApplication.translate("MainWindow", u"\u72b6\u6001", None))
        self.ioFaultBox.setTitle(QCoreApplication.translate("MainWindow", u"\u6545\u969c\u6ce8\u5165", None))
        self.io_fault.setText(QCoreApplication.translate("MainWindow", u"\u6a21\u62df\u901a\u4fe1\u6545\u969c\uff08\u6ce8\u5165\u540e\u7cfb\u7edf\u4fdd\u62a4\u505c\u673a\uff09", None))
        self.pageStrategy_title.setText(QCoreApplication.translate("MainWindow", u"\u5145\u653e\u7535\u7b56\u7565  /  \u7b56\u7565\u9009\u62e9\u4e0e\u8ba1\u5212\u529f\u7387\u66f2\u7ebf", None))
        self.stStrategyBox.setTitle(QCoreApplication.translate("MainWindow", u"\u63a7\u5236\u7b56\u7565\u9009\u62e9", None))
        self.st_strategy_freq.setText(QCoreApplication.translate("MainWindow", u"\u6839\u636e\u9891\u7387\u5145\u653e\u7535\uff08f>50Hz \u5145\u7535 / f<50Hz \u653e\u7535\uff09", None))
        self.st_strategy_plan.setText(QCoreApplication.translate("MainWindow", u"\u8ba1\u5212\u5145\u653e\u7535\uff08\u6309\u4e0b\u65b9 24 \u5c0f\u65f6\u529f\u7387\u66f2\u7ebf\u8fd0\u884c\uff09", None))
        self.st_strategy_hint.setText(QCoreApplication.translate("MainWindow", u"\u5f53\u524d\u7b56\u7565\uff1a\u9891\u7387\u54cd\u5e94", None))
        self.stPlanBox.setTitle(QCoreApplication.translate("MainWindow", u"\u5145\u653e\u7535\u8ba1\u5212\u529f\u7387\u66f2\u7ebf\u8bbe\u7f6e", None))
        ___qtablewidgetitem49 = self.st_plan.horizontalHeaderItem(0)
        ___qtablewidgetitem49.setText(QCoreApplication.translate("MainWindow", u"\u65f6\u95f4", None))
        ___qtablewidgetitem50 = self.st_plan.horizontalHeaderItem(1)
        ___qtablewidgetitem50.setText(QCoreApplication.translate("MainWindow", u"\u503c (kW)", None))
        ___qtablewidgetitem51 = self.st_plan.horizontalHeaderItem(2)
        ___qtablewidgetitem51.setText(QCoreApplication.translate("MainWindow", u"\u65f6\u95f4", None))
        ___qtablewidgetitem52 = self.st_plan.horizontalHeaderItem(3)
        ___qtablewidgetitem52.setText(QCoreApplication.translate("MainWindow", u"\u503c (kW)", None))
        ___qtablewidgetitem53 = self.st_plan.horizontalHeaderItem(4)
        ___qtablewidgetitem53.setText(QCoreApplication.translate("MainWindow", u"\u65f6\u95f4", None))
        ___qtablewidgetitem54 = self.st_plan.horizontalHeaderItem(5)
        ___qtablewidgetitem54.setText(QCoreApplication.translate("MainWindow", u"\u503c (kW)", None))
        self.stParams.setTitle(QCoreApplication.translate("MainWindow", u"SOC \u4e0e\u9891\u7387\u54cd\u5e94\u53c2\u6570", None))
        self.lbl_st_soc_max.setText(QCoreApplication.translate("MainWindow", u"SOC\u4e0a\u9650 (%)", None))
        self.lbl_st_soc_min.setText(QCoreApplication.translate("MainWindow", u"SOC\u4e0b\u9650 (%)", None))
        self.lbl_st_pmax.setText(QCoreApplication.translate("MainWindow", u"\u6700\u5927\u529f\u7387 (kW)", None))
        self.lbl_st_dead.setText(QCoreApplication.translate("MainWindow", u"\u6b7b\u533a (Hz)", None))
        self.lbl_st_droop.setText(QCoreApplication.translate("MainWindow", u"\u4e0b\u5782 (kW/Hz)", None))
        self.st_btn_edit.setText(QCoreApplication.translate("MainWindow", u"\u53c2\u6570\u4fee\u6539", None))
        self.st_btn_save.setText(QCoreApplication.translate("MainWindow", u"\u53c2\u6570\u4fdd\u5b58", None))
        self.stSource.setTitle(QCoreApplication.translate("MainWindow", u"\u9891\u7387\u6e90\u4e0e\u8fd0\u884c\u63a7\u5236", None))
        self.st_sim.setText(QCoreApplication.translate("MainWindow", u"\u6a21\u62df\u9891\u7387\u6e90", None))
        self.st_sweep.setText(QCoreApplication.translate("MainWindow", u"\u81ea\u52a8\u626b\u9891\u6f14\u793a", None))
        self.st_csv.setText(QCoreApplication.translate("MainWindow", u"\u8bb0\u5f55 CSV", None))
        self.lbl_st_sim.setText(QCoreApplication.translate("MainWindow", u"\u6a21\u62df\u9891\u7387 (Hz)", None))
        self.st_sim_val.setText(QCoreApplication.translate("MainWindow", u"50.000 Hz", None))
        self.st_btn_clear.setText(QCoreApplication.translate("MainWindow", u"\u6e05\u7a7a\u65e5\u5fd7", None))
        self.lbl_st_strategy.setText(QCoreApplication.translate("MainWindow", u"\u7b56\u7565\uff1af > 50Hz \u5145\u7535 | f < 50Hz \u653e\u7535 | \u6b7b\u533a \u00b10.05Hz", None))
        self.footer.setStyleSheet(QCoreApplication.translate("MainWindow", u"QFrame#footer{background:#082252;border-top:1px solid #2d6bb0;}", None))
        self.status.setText(QCoreApplication.translate("MainWindow", u"\u7cfb\u7edf\u5c31\u7eea", None))
    # retranslateUi


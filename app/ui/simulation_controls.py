"""总览、PCS、通讯和策略页共用的仿真控件。"""
from PySide6.QtCore import QObject, QSignalBlocker, QTimer

from ..core.ems_core import MODE_AUTO, MODE_MANUAL, ST_FAULT
from ..simulation_commands import SimulationCommands


SWITCHES = (
    ("ov_pcs_sw", "km", "PCS 接触器 KM"),
    ("ov_brk_sw", "qf", "电网侧断路器 QF"),
    ("ov_en_sw", "qs", "电池侧隔离开关 QS"),
)


class SimulationControls(QObject):
    def __init__(self, parent: QObject, widgets: dict, commands: SimulationCommands):
        super().__init__(parent)
        self.w = widgets
        self.commands = commands
        self.session = commands.session
        self.core = commands.core
        self._slider_start_hz = self.core.sim_hz
        self._last_logged_manual_kw = self.core.manual_set_kw
        self._manual_log_timer = QTimer(self)
        self._manual_log_timer.setSingleShot(True)
        self._manual_log_timer.setInterval(600)
        self._manual_log_timer.timeout.connect(self.flush_pending)

        # 先同步初始状态，再绑定点击信号，启动时不产生操作记录。
        self._sync_mode()
        self.w["pcs_set"].setValue(self.core.manual_set_kw)
        self.w["st_sim_slider"].setValue(round(self.core.sim_hz * 100))
        self.w["io_fault"].setChecked(self.core.comm_fault)
        self._bind_events()

    def _bind_events(self):
        for key, _, name in SWITCHES:
            self.w[key].setChecked(True)
            self.w[key].clicked.connect(
                lambda checked, k=key, n=name: self._request_switch(k, n, checked))
        self.w["ov_auto"].clicked.connect(lambda: self._set_mode(MODE_AUTO))
        self.w["ov_manual"].clicked.connect(lambda: self._set_mode(MODE_MANUAL))
        # 跟一次启动流程，可以在 set_running 和 EmsCore.step 各打一个断点。
        # 前者在点击时命中，后者每个周期都会命中。
        self.w["ov_btn_start"].clicked.connect(lambda: self.commands.set_running(True))
        self.w["ov_btn_stop"].clicked.connect(lambda: self.commands.set_running(False))
        self.w["ov_btn_reset"].clicked.connect(self.commands.reset_soc)
        self.w["pcs_btn_run"].clicked.connect(self.commands.toggle_running)
        self.w["pcs_btn_reset"].clicked.connect(self.clear_fault)
        self.w["pcs_set"].valueChanged.connect(self._on_manual_power)
        self.w["io_fault"].stateChanged.connect(self._on_comm_fault)
        self.w["st_sweep"].stateChanged.connect(self._on_sweep)
        slider = self.w["st_sim_slider"]
        slider.valueChanged.connect(self._on_sim_slider)
        slider.sliderPressed.connect(self._on_sim_slider_pressed)
        slider.sliderReleased.connect(self._on_sim_slider_released)

    def apply_permissions(self) -> None:
        editable = self.session.can_control()
        for key, _, _ in SWITCHES:
            self.w[key].setEnabled(editable)
        for key in ("ov_auto", "ov_manual", "ov_btn_start", "ov_btn_stop", "ov_btn_reset",
                    "pcs_btn_run", "pcs_btn_reset", "pcs_set", "io_fault"):
            self.w[key].setEnabled(editable)
        self.sync_frequency_source()

    def _request_switch(self, key, name, checked):
        if not self.commands.request_switch(name, checked):
            self.w[key].setChecked(not checked)

    def switch_states(self):
        # 按钮记录用户的选择，接线图显示联锁后的结果。发生故障时，即便按钮选中，图上也会分闸。
        run = self.core.run and self.core.state != ST_FAULT
        return {(row, kind): bool(run and self.w[key].isChecked())
                for row in range(3) for key, kind, _ in SWITCHES}

    def _sync_mode(self):
        self.w["ov_auto"].setChecked(self.core.mode == MODE_AUTO)
        self.w["ov_manual"].setChecked(self.core.mode == MODE_MANUAL)

    def _set_mode(self, mode):
        self.commands.set_mode(mode)
        self._sync_mode()

    def _on_manual_power(self, value):
        if self.commands.set_manual_power(value):
            # 连调 10、11、12 kW 时，每个值立即生效。每动一下就重新等 600 ms，停手后只记一次变化。
            self._manual_log_timer.start()
        else:
            with QSignalBlocker(self.w["pcs_set"]):
                self.w["pcs_set"].setValue(self.core.manual_set_kw)
        self._sync_mode()

    def clear_fault(self):
        if self.commands.clear_fault():
            with QSignalBlocker(self.w["io_fault"]):
                self.w["io_fault"].setChecked(False)

    def _on_comm_fault(self, state):
        self.commands.set_comm_fault(bool(state))
        with QSignalBlocker(self.w["io_fault"]):
            self.w["io_fault"].setChecked(self.core.comm_fault)

    def _on_sweep(self, state):
        self.commands.set_sweep(bool(state))
        self.sync_frequency_source()

    def _on_sim_slider(self, value):
        self.commands.set_frequency(value / 100.0)
        self.sync_frequency_source()

    def sync_frequency_source(self) -> None:
        simulated = self.core.source_sim
        self.w["st_source"].setText("频率源：模拟" if simulated else "频率源：50 Hz 占位")
        editable = simulated and self.session.can_control()
        with QSignalBlocker(self.w["st_sweep"]):
            self.w["st_sweep"].setChecked(simulated and self.core.auto_sweep)
        self.w["st_sweep"].setEnabled(editable)
        self.w["st_sim_slider"].setEnabled(editable)

    def _on_sim_slider_pressed(self):
        """保存拖动开始时的频率，供释放滑块时生成一条变化记录。"""
        self._slider_start_hz = self.core.sim_hz

    def _on_sim_slider_released(self):
        """仅在频率发生实际变化时记录拖动前后的值。"""
        if not self.session.can_control():
            return
        new_hz = self.core.sim_hz
        if abs(new_hz - self._slider_start_hz) > 1e-4:
            self.session.log(
                "充放电策略", "手动调整模拟频率", "模拟频率",
                f"{self._slider_start_hz:.2f} Hz -> {new_hz:.2f} Hz",
            )
            self._slider_start_hz = new_hz

    def flush_pending(self):
        """将一段连续调节合并为从上次记录值到最新值的一次操作。"""
        self._manual_log_timer.stop()
        cur = self.core.manual_set_kw
        if abs(cur - self._last_logged_manual_kw) > 1e-6:
            old = self._last_logged_manual_kw
            self._last_logged_manual_kw = cur
            self.session.log("PCS", "手动功率设定", "手动设定值", f"{old:.1f} kW -> {cur:.1f} kW")

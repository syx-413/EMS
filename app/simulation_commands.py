"""本地 EMS 仿真操作。只修改 EmsCore，不访问 Qt 控件或写设备寄存器。"""
from .core.ems_core import MODE_MANUAL, MODE_NAME
from .operator_session import OperatorSession
from .storage.db import LEVEL_INFO


class SimulationCommands:
    def __init__(self, session: OperatorSession):
        self.session = session
        self.core = session.core

    def set_running(self, value, module="总览"):
        """修改本地仿真的启停请求，下一周期由控制核心执行并重新计算功率。"""
        act = "启动系统" if value else "停机系统"
        if not self.session.require_control(module, act, "EMS主控"):
            return
        prev = "运行" if self.core.run else "停机"
        # 点击“启动”只改变运行请求。下一次 EmsCore.step 才会结合模式、故障和 SOC 决定出力。
        # 所以启动成功且功率为零也可能正常，例如频率仍在死区内。
        self.core.run = value
        self.core.log("系统启动" if value else "系统停机，功率回零")
        self.session.log(module, act, "EMS主控", f"状态：{prev} -> {'运行' if value else '停机'}")

    def toggle_running(self):
        """从模拟 PCS 页切换同一个 EMS 仿真开关，审计记录保留操作来源。"""
        self.set_running(not self.core.run, module="PCS")

    def reset_soc(self):
        """将仿真电池复位至 50% SOC，并记录原值。不会改写设备寄存器。"""
        if not self.session.require_control("总览", "复位SOC", "电池组"):
            return
        old_soc = self.core.soc_pct
        self.core.set_soc(50.0)
        self.session.log("总览", "复位SOC", "电池组", f"SOC：{old_soc:.1f}% -> 50.0%")

    def clear_fault(self) -> bool:
        """仅取消模拟通信故障注入。实际设备告警由新的有效响应判断是否恢复。"""
        if not self.session.require_control("PCS", "故障复位", "PCS/通信故障"):
            return False
        had_fault = self.core.comm_fault or (self.core.alarm != 0)
        self.core.comm_fault = False
        self.core.log("已复位 EMS 模拟通信故障")
        self.session.log("PCS", "故障复位", "系统故障", "清除故障状态" if had_fault else "无激活故障，执行复位")
        return True

    def set_mode(self, mode: int) -> None:
        if self.session.require_control("总览", "切换控制模式", MODE_NAME[mode]):
            self._change_mode(mode, "总览")

    def _change_mode(self, mode: int, module: str) -> None:
        prev = self.core.mode
        self.core.mode = mode
        self.core.log("切换至" + MODE_NAME[mode] + "模式")
        self.session.log(module, "切换控制模式", "控制模式", f"{MODE_NAME[prev]} -> {MODE_NAME[mode]}")

    def set_manual_power(self, value: float) -> bool:
        """手动设定和切换模式共用一次授权。连续调整的审计记录由界面定时合并。"""
        if not self.session.require_control("PCS", "手动功率设定", "手动设定值"):
            return False
        self.core.manual_set_kw = value
        # 操作员刚输入的功率要在下一拍生效，否则自动策略会继续按频率或计划给出请求。
        if self.core.mode != MODE_MANUAL:
            self._change_mode(MODE_MANUAL, "PCS")
        return True

    def set_comm_fault(self, on: bool) -> None:
        """只注入仿真故障，不向串口设备发送指令。"""
        if not self.session.require_control("通讯IO", "通信故障注入", "通信故障"):
            return
        self.core.comm_fault = on
        self.core.log(
            "注入通信故障：系统保护停机" if on else "通信故障解除",
            level=LEVEL_INFO,
            source="EMS",
        )
        self.session.log("通讯IO", "通信故障注入" if on else "解除通信故障", "模拟故障", "系统保护停机" if on else "恢复正常")

    def set_sweep(self, on: bool) -> None:
        """切换模拟扫频演示，界面开关与核心状态保持一致。"""
        if not self.core.source_sim or not self.session.require_control("充放电策略", "切换自动扫频", "自动扫频"):
            return
        self.core.auto_sweep = on
        self.core.log("自动扫频演示开启" if on else "自动扫频演示关闭")
        self.session.log("充放电策略", "自动扫频演示", "扫频开关", "开启" if on else "关闭")

    def set_frequency(self, hz: float) -> None:
        if self.core.source_sim and self.session.can_control():
            self.core.sim_hz = hz
            self.core.auto_sweep = False

    def request_switch(self, name: str, on: bool) -> bool:
        """接线图开关只影响显示。实际开关位由运行状态和故障联锁决定。"""
        if not self.session.require_control("总览", "开关投退", name):
            return False
        operation = "合闸投入" if on else "分闸退出"
        self.core.log(name + operation)
        self.session.log("总览", "开关投退", name, operation)
        return True

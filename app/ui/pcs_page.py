"""PCS 本地仿真页面。串口测量值由 PcsMonitor 渲染。"""
from protocols.pcs_modbus import REGISTERS_BY_ADDRESS
from ..core.ems_core import EmsCore, ST_CHARGE, ST_DISCHARGE
from .table_cells import set_cell


def refresh_simulated_pcs(table, led, view, slave_id: int, c: EmsCore, volt: float) -> None:
    # 模拟页按三相均分、功率因数为 1 估算电流幅值。充放电方向由有功功率的符号表示。
    current = abs(c.power_kw) * 1000.0 / (3.0 * volt)
    values = [volt, volt, volt, current, current, current, c.power_kw, 0.0, c.freq_hz]
    if view.original.isVisible() or view.isVisible():
        registers = {}
        for address, value in zip((1, 2, 3, 4, 5, 6, 7, 8, 10), values):
            # 点表读取时会乘倍率，这里先反推原始字。例如 230.0 V、倍率 0.1，对应寄存器值 2300。
            word = round(value / REGISTERS_BY_ADDRESS[address].scale)
            if -32768 <= word <= 32767:
                registers["3x", address] = word
        if slave_id in view.stations:
            registers.update({(a, i, slave_id): v for (a, i), v in registers.items()})
        view.display(registers, "本地仿真")
    units = ["V", "V", "V", "A", "A", "A", "kW", "kVar", "Hz"]
    names = ["输出A相电压", "输出B相电压", "输出C相电压", "输出A相电流", "输出B相电流",
            "输出C相电流", "输出总有功功率", "输出总无功功率", "电网频率",]
    for row, (name, value, unit) in enumerate(zip(names, values, units)):
        set_cell(table, row, 0, name)
        set_cell(table, row, 1, f"{value:.3f}" if row == 8 else f"{value:.2f}")
        set_cell(table, row, 2, unit)
    led.set_on(c.state in (ST_CHARGE, ST_DISCHARGE))
    led.setToolTip("")

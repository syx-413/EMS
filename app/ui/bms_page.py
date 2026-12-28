"""BMS 模拟测量表和点表共享一次计算的读数。"""
import struct

from ..communications.bms_config import BmsConfig
from ..core.ems_core import EmsCore, STATE_NAME
from ..core.point_table import BMS_FIELDS
from .table_cells import set_cell


def refresh_bms(w, c: EmsCore, view, config: BmsConfig, simulate: bool, display_channel) -> None:
    if simulate:
        # BMS 页由本地仿真推算。电压、电流和温度为示例值，SOH 和绝缘电阻为固定占位值。
        bv = 600.0 + 2.0 * c.soc_pct
        bc = c.power_kw * 1000.0 / bv
        vals = [bv,bc,25.0+abs(c.power_kw)*0.03,c.soc_pct,98.0,9999.0,
                3.30+c.soc_pct*0.004,25.0,c.soc_pct,1.8,0.012,c.power_kw]
        if view.original.isVisible() or view.isVisible():
            # 同一组 12 个浮点数，原表直接显示，点表按 24 个 16 位寄存器读取。
            # 这里把数据换成点表能读的格式，整个过程都在内存里。
            words = struct.unpack(">24H", struct.pack(">12f", *vals))
            display_channel(view, config, words, "本地仿真")
        for i, ((n, u), v) in enumerate(zip(BMS_FIELDS, vals)):
            set_cell(w["bms_table"], i, 0, n)
            set_cell(w["bms_table"], i, 1, f"{v:.3f}" if i in (6,10) else f"{v:.2f}")
            set_cell(w["bms_table"], i, 2, u)
        w["bms_soc"].setValue(int(c.soc_pct))
        w["bms_state_txt"].setText(STATE_NAME[c.state])

    elif view.stack.isVisible():
        view.display({}, "模拟已关闭，未接入采集")

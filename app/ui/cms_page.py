"""CMS 测量、状态字和告警表显示。"""
from protocols.cms_modbus import POINTS, REG_START as CMS_START, WARN_BITS, ALARM_BITS
from ..communications.cms_config import CmsConfig
from ..communications.device_state import CmsState
from .table_cells import set_cell, set_indicator
from .theme import current_theme


_CMS_WARN_TEXT = ("过压", "欠压", "过流", "过压", "欠压", "压差大", "绝缘低", "空调故障",
                  "有烟雾", "过温", "传感器故障", "接触器异常", "传感器故障")
_CMS_ALARM_TEXT = ("过压", "欠压", "过流", "过压", "欠压", "压差大", "绝缘低", "过温",
                   "有烟雾", "切除", "已断开", "已使能")


def refresh_cms(w, config: CmsConfig, state: CmsState, sources) -> None:
    """刷新 CMS 测量、状态字和统计。无有效数据时显示未知，避免把断线误判为正常。"""
    import time as _time
    # 两张表各容纳 10 个点。有效帧与无数据分支必须沿用同一套行号映射。
    d = state.data
    if d is not None:
        for i, (name, unit, signed, dec) in enumerate(POINTS):
            val = d.value(i)
            if i == 0:
                text = d.run_state
            elif i == 1:
                text = f"{val} ({d.fault_text})" if val else "0"
            elif i in (17, 18):
                text = f"0x{val:04X}"
            else:
                text = f"{val}"
            t = w["cms_data1"] if i < 10 else w["cms_data2"]
            r = i if i < 10 else i - 10
            set_cell(t, r, 0, name)
            set_cell(t, r, 1, text)
            set_cell(t, r, 2, unit)
        w["cms_state"].setText(d.run_state)
        w["cms_state"].setStyleSheet(
            f"color:{current_theme().green if d.normal else (current_theme().red if d.run_state == '故障' else current_theme().yellow)};"
            f"font-size:24px;font-weight:bold")
        w["cms_state"].setToolTip(f"故障代码: {d.fault_code}  {d.fault_text}")
        wb, ab = d.warn_bits, d.alarm_bits
        # 左侧三列显示 BIT0～7，右侧三列显示 BIT8～15。预警字与报警字各用自己的名称表。
        for row in range(8):
            for column, bit in ((0, row), (3, row + 8)):
                w_on = bool(wb & (1 << bit))
                a_on = bool(ab & (1 << bit))
                set_cell(w["cms_warn"], row, column, f"BIT{bit}")
                set_cell(w["cms_warn"], row, column + 1, WARN_BITS[bit])
                warning = _CMS_WARN_TEXT[bit] if bit < len(_CMS_WARN_TEXT) else "已置位"
                set_indicator(w["cms_warn"], row, column + 2, w_on, warning if w_on else "正常")
                set_cell(w["cms_alarm"], row, column, f"BIT{bit}")
                set_cell(w["cms_alarm"], row, column + 1, ALARM_BITS[bit])
                alarm = _CMS_ALARM_TEXT[bit] if bit < len(_CMS_ALARM_TEXT) else "已置位"
                inactive = "投入" if bit == 9 else "正常"
                set_indicator(w["cms_alarm"], row, column + 2, a_on, alarm if a_on else inactive)
                if bit == 9:
                    w["cms_alarm"].item(row, column + 2).setToolTip(
                        "隔离开关断开报警已触发" if a_on else "断开报警未触发，未独立确认合位")
        detail = (
            f"数据源: {'模拟' if d.source == 'simulate' else '真实串口 ' + config.port}"
            f"   {_time.strftime('%H:%M:%S', _time.localtime(d.timestamp))}"
            f"   {state.stats}"
        )
    else:
        # 等待首帧、主动停采和实际通信中断都没有读数，只有最后一种情况需显示故障色。
        is_collecting = config.collecting
        failed = is_collecting and bool(state.error)
        state_text = "通信中断" if failed else ("等待响应" if is_collecting else "采集已停止")
        w["cms_state"].setToolTip("")
        w["cms_state"].setText(state_text)
        w["cms_state"].setStyleSheet(
            f"color:{current_theme().red if failed else current_theme().muted};font-size:24px;font-weight:bold"
        )
        mode = "模拟数据" if config.simulate else f"真实串口 {config.port}"
        reason = state.error or (
            "请启动采集" if not is_collecting else "等待设备响应"
        )
        detail = f"{mode} | {reason} | {state.stats}"
        for i, (name, unit, _signed, _decimals) in enumerate(POINTS):
            table = w["cms_data1"] if i < 10 else w["cms_data2"]
            row = i if i < 10 else i - 10
            set_cell(table, row, 0, name)
            set_cell(table, row, 1, "—", current_theme().muted)
            set_cell(table, row, 2, unit)
        for row in range(8):
            for column, bit in ((0, row), (3, row + 8)):
                set_cell(w["cms_warn"], row, column, f"BIT{bit}")
                set_cell(w["cms_warn"], row, column + 1, WARN_BITS[bit])
                set_indicator(w["cms_warn"], row, column + 2, None, "未知")
                set_cell(w["cms_alarm"], row, column, f"BIT{bit}")
                set_cell(w["cms_alarm"], row, column + 1, ALARM_BITS[bit])
                set_indicator(w["cms_alarm"], row, column + 2, None, "未知")
    # 自定义位名称只影响显示，预警和报警仍由协议掩码决定。
    # 最后再套用用户编辑的位名称和文案。改名只影响这张表，故障判定仍看原始位。
    for offset, key in ((17, "cms_warn"), (18, "cms_alarm")):
        source = sources.get(("4x", CMS_START + offset))
        if not source or not source[0].bits:
            continue
        table = w[key]
        for bit, name, low, high, _ in source[1]:
            row, col = bit % 8, 3 * (bit // 8)
            set_cell(table, row, col + 1, name)
            if d is not None:
                active = bool(d.raw[offset] & (1 << bit))
                label = high if active else low
                item = table.item(row, col + 2)
                if label and label != str(int(active)):
                    item.setText(label)
                item.setToolTip(item.text())
    w["cms_stat"].setToolTip(detail)
    w["cms_stat"].setText(f"采集: {state.stats}")

"""同步通讯页、顶栏与设置页的设备状态。"""
from ..communications.cms_config import CmsConfig
from ..communications.device_state import CmsState, PcsState
from ..communications.pcs_config import PcsConfig
from .table_cells import set_cell
from .theme import current_theme


def init_io(w) -> None:
    comm = ["PCS通讯状态","BMS通讯状态","液冷通讯状态","DIO通讯状态",
            "消防通讯状态","除湿机通讯状态","水浸通讯状态","烟感通讯状态",
            "电网电表通讯状态", "CMS通讯状态"]
    w["io_comm"].setRowCount(len(comm))
    for row, name in enumerate(comm):
        set_cell(w["io_comm"], row, 0, name)
        set_cell(w["io_comm"], row, 1, "未接入", current_theme().muted)
    for key in ("io", "cool", "fire"):
        light = w[f"led_{key}"]
        light.set_on(False)
        light.setToolTip(light.getLedText() + " · 未接入")


def refresh_io(w, settings, pcs_config: PcsConfig, pcs: PcsState,
               cms_config: CmsConfig, cms: CmsState) -> None:
    theme = current_theme()
    for row, key, config, state in ((0, "pcs", pcs_config, pcs), (1, "bms", None, None),
                                    (9, "cms", cms_config, cms)):
        online = bool(config and config.collecting and state.data and not state.error)
        if config is None:
            label, color = "未接入", theme.muted
        elif not config.collecting:
            label, color = "停采", theme.muted
        elif online:
            label, color = "在线", theme.green
        elif state.error:
            label, color = "中断", theme.red
        else:
            label, color = "等待", theme.muted
        tip = f"{key.upper()}通信 · {label}"
        if config:
            tip += f"\n{config.port} · {state.error or state.stats}"
        for light in (w[f"led_{key}"], settings.comm_lights[key]):
            light.set_on(online)
            light.setToolTip(tip)
        settings.comm_labels[key].setText(label)
        set_cell(w["io_comm"], row, 1, label, color)
        w["io_comm"].item(row, 1).setToolTip(tip)

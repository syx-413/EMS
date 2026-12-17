"""控制模式、运行状态与告警位，供各层共享。"""

MODE_AUTO = 0
MODE_MANUAL = 1

STRATEGY_FREQ = 0
STRATEGY_PLAN = 1

ST_STOP = 0
ST_STANDBY = 1
ST_CHARGE = 2
ST_DISCHARGE = 3
ST_FAULT = 4

# 每个独立告警占用一个二进制位。新增告警时同步维护 ALARM_NAME 和相应显示逻辑。
ALARM_OVER_FREQ = 0x0001
ALARM_UNDER_FREQ = 0x0002
ALARM_SOC_HIGH = 0x0004
ALARM_SOC_LOW = 0x0008
ALARM_COMM_FAULT = 0x0010
ALARM_PWR_LIMIT = 0x0020
ALARM_INVALID_INPUT = 0x0040

STATE_NAME = {
    ST_STOP: "停机",
    ST_STANDBY: "待机",
    ST_CHARGE: "充电",
    ST_DISCHARGE: "放电",
    ST_FAULT: "故障",
}
MODE_NAME = {MODE_AUTO: "自动", MODE_MANUAL: "手动"}
STRATEGY_NAME = {STRATEGY_FREQ: "频率响应", STRATEGY_PLAN: "计划充放电"}

ALARM_NAME = [
    (ALARM_OVER_FREQ, "过频"),
    (ALARM_UNDER_FREQ, "低频"),
    (ALARM_SOC_HIGH, "SOC高"),
    (ALARM_SOC_LOW, "SOC低"),
    (ALARM_COMM_FAULT, "通信故障"),
    (ALARM_PWR_LIMIT, "功率限幅"),
    (ALARM_INVALID_INPUT, "输入数据无效"),
]


def alarm_text(mask: int) -> str:
    """按 ALARM_NAME 中的顺序展开告警掩码，多个告警可同时存在。"""
    if mask == 0:
        return "告警：无"
    return "告警：" + " ".join(name for bit, name in ALARM_NAME if mask & bit)

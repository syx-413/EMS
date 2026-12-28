"""频率响应。只累计连续同向、超过死区的采样。"""


def frequency_request(deviation: float, deadband: float, droop: float,
                      required: int, count: int, previous: int) -> tuple[float, int, int]:
    """返回请求功率、连续次数和偏差方向。高频充电为负，低频放电为正。"""
    if abs(deviation) <= deadband:
        return 0.0, 0, 0
    direction = 1 if deviation > 0 else -1
    # 假设需要连续 3 次越过死区。“偏高、偏高、偏低”只算 1 次偏低，不能触发第 3 次确认。
    count = count + 1 if direction == previous else 1
    power = 0.0
    if count >= required:
        # 偏高 0.12 Hz、死区 0.05 Hz 时，只有多出的 0.07 Hz 参与计算。负号表示吸收功率。
        power = -direction * (abs(deviation) - deadband) * droop
    return power, count, direction

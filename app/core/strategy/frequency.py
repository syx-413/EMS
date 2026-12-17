"""频率响应。只累计连续同向、超过死区的采样。"""


def frequency_request(deviation: float, deadband: float, droop: float,
                      required: int, count: int, previous: int) -> tuple[float, int, int]:
    """返回请求功率、连续次数和偏差方向。高频充电为负，低频放电为正。"""
    if abs(deviation) <= deadband:
        return 0.0, 0, 0
    direction = 1 if deviation > 0 else -1
    count = count + 1 if direction == previous else 1
    power = 0.0
    if count >= required:
        power = -direction * (abs(deviation) - deadband) * droop
    return power, count, direction

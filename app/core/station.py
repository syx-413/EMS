"""每个设备通道独立寻址。旧的二元键始终跟随该通道的默认从站。"""

PointKey = tuple[str, int] | tuple[str, int, int]


def valid_station(value):
    return type(value) is int and 1 <= value <= 247


def saved_station(text):
    """损坏的站号交由配置校验停采，避免静默改发给 1 号站。"""
    text = text.strip()
    return int(text) if text.isdecimal() and len(text) <= 3 else 0


def point_key(area, address, slave_id=None) -> PointKey:
    # 例如 ("3x", 1) 跟随当前默认站，("3x", 1, 3) 始终指向 3 号站。
    return (area, address) if slave_id is None else (area, address, slave_id)


def point_label(key: PointKey):
    prefix = f"从站 {key[2]} · " if len(key) == 3 else ""
    return f"{prefix}{key[0]} / {key[1]}"

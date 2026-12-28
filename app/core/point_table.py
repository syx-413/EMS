"""设备显示点表。只解析现有寄存器快照，不改变串口轮询范围。"""
from __future__ import annotations

import csv
from dataclasses import dataclass
import io
import math
from pathlib import Path
import re
import struct
import unicodedata

from .station import PointKey, point_key, valid_station
from protocols.cms_modbus import ALARM_BITS, POINTS, REG_START, WARN_BITS
from protocols.pcs_modbus import BIT_NAMES, PCS_CONTROLS, PCS_REGISTERS

HEADERS = ("地址", "定义", "数据类型", "单位", "字长", "HMI描述", "倍率")
FORMATS = {"int16": "h", "uint16": "H", "int32": "i", "uint32": "I", "float32": "f",
           "int64": "q", "uint64": "Q", "float64": "d"}
ALIASES = {"short": "int16", "int": "int16", "uint": "uint16", "word": "uint16",
           "dword": "uint32", "float": "float32", "real": "float32", "double": "float64"}
LIMIT = 1000
# 仅供本地 BMS 仿真使用，与原测量表的行顺序一致。
BMS_FIELDS = (
    ("簇组电压", "V"), ("簇组电流", "A"), ("簇组模块温度", "℃"), ("簇组SOC", "%"),
    ("簇组SOH", "%"), ("簇组绝缘电阻", "KΩ"), ("簇平均单体电压", "V"), ("簇平均单体温度", "℃"),
    ("簇组SOE", "%"), ("单体温度极差值", "℃"), ("单体电压极差值", "V"), ("簇实时充放电功率", "kW"),
)


PCS_BIT_WORDS = {r.address for r in PCS_REGISTERS if r.bitfield}
CMS_BIT_WORDS = {REG_START + 17: WARN_BITS, REG_START + 18: ALARM_BITS}


@dataclass(frozen=True)
class Point:
    address: int
    name: str
    kind: str
    unit: str
    words: int
    area: str
    scale: float = 1
    source: str = "手动"
    visible: bool = True
    # None 跟随协议，空列表关闭解析。每项为位号、名称、零值文字、一值文字、是否显示。
    bits: list[list] | None = None

    # 仅点表展开区使用。每行可另选寄存器和位号，None 表示跟随本行。
    bit_sources: list[list | None] | None = None
    slave_id: int | None = None

    def preview_source(self, bit):
        source = self.bit_sources[bit] if self.bit_sources else None
        if source is None:
            return self.key, bit
        return tuple(source[:-1]), source[-1]

    def bit_rows(self, device: str) -> list[list]:
        if self.bits is not None:
            return self.bits
        if self.words != 1 or self.scale != 1:
            return []
        if device == "PCS" and self.area == "3x" and self.address in PCS_BIT_WORDS:
            names = BIT_NAMES.get(self.address, {})
        elif device == "CMS" and self.area == "4x" and self.address in CMS_BIT_WORDS:
            names = dict(enumerate(CMS_BIT_WORDS[self.address]))
        elif self.unit == "按位解析":
            names = {}
        else:
            return []
        return [[i, names.get(i, "预留" if names else "未定义"), "0", "1", True] for i in range(16)]

    def raw_word(self, registers):
        value = registers.get(self.key)
        return None if value is None else value & 0xFFFF

    @property
    def key(self):
        return point_key(self.area, self.address, self.slave_id)

    def fields(self):
        return [str(self.address), self.name, self.kind, self.unit, str(self.words), self.area, str(self.scale)]

    def read(self, registers: dict[PointKey, int]) -> str:
        try:
            # 一个 32 位浮点数占两个相邻寄存器。缺了后半个字就显示“—”，
            # 补零可能拼出一个看似合理、实际并未采到的数。
            raw = b"".join((registers[point_key(self.area, self.address + i, self.slave_id)] & 65535).to_bytes(2, "big")
                           for i in range(self.words))
        except KeyError:
            return "—"
        value, = struct.unpack(">" + FORMATS[self.kind], raw)
        if self.scale != 1:
            value *= self.scale
        if not math.isfinite(value):
            return "无效值"
        return str(value) if isinstance(value, int) else f"{value:.9g}"


def defaults(device: str) -> list[Point]:
    if device == "PCS":
        return [Point(r.address, r.name, "uint16" if r.bitfield else r.data_type,
                      r.unit, 1, r.hmi, r.scale, "内置") for r in PCS_REGISTERS + PCS_CONTROLS]
    if device == "CMS":
        return [Point(REG_START + i, name, "int16" if signed else "uint16", unit, 1, "4x",
                      10 ** -dec, "内置") for i, (name, unit, signed, dec) in enumerate(POINTS)]
    if device == "BMS":
        return [Point(i * 2 + 1, name, "float32", unit, 2, "3x", 1, "内置")
                for i, (name, unit) in enumerate(BMS_FIELDS)]
    raise ValueError("未知设备")


def parse_point(fields: list[str], source: str, visible: bool = True, bits=None, bit_sources=None, slave_id=None) -> Point:
    if slave_id is not None and not valid_station(slave_id):
        raise ValueError("从站地址必须是 1–247 的整数，留空跟随设备")
    address, name, kind, unit, words, area, scale = [v.strip() for v in fields]
    if not re.fullmatch(r"(?:[0-9]{1,6}|0[xX][0-9a-fA-F]{1,4})", address):
        raise ValueError("地址应为十进制整数或 0x 开头的十六进制数")
    number = int(address, 16 if address.lower().startswith("0x") else 10)
    if not name or len(name) > 128 or len(unit) > 32:
        raise ValueError("定义须为 1–128 个字符，单位最多 32 个字符")
    kind = kind.lower().removesuffix("_t")
    kind = ALIASES.get(kind, kind)
    if kind not in FORMATS:
        raise ValueError("数据类型支持 " + "、".join(FORMATS))
    size = struct.calcsize(">" + FORMATS[kind]) // 2
    if words != str(size):
        raise ValueError(f"{kind} 的字长应为 {size} 个寄存器")
    if number + size > 65536:
        raise ValueError("寄存器地址超出 0–65535")
    area = area.lower().replace("×", "x")
    if area not in ("3x", "4x"):
        raise ValueError("HMI描述须为 3x 或 4x")
    try:
        factor = float((scale or "1").lower().lstrip("x×"))
    except ValueError:
        raise ValueError("倍率须为数字") from None
    if not math.isfinite(factor) or factor == 0:
        raise ValueError("倍率须为非零有限数字")
    if bits is not None:
        if not isinstance(bits, list) or len(bits) not in (0, 16):
            raise ValueError("位配置应包含 16 位")
        for i, row in enumerate(bits):
            if (not isinstance(row, list) or len(row) != 5 or type(row[0]) is not int or row[0] != i
                    or not all(isinstance(v, str) and 1 <= len(v.strip()) <= 32 for v in row[1:4])
                    or not isinstance(row[4], bool)):
                raise ValueError(f"BIT{i} 的名称和状态文字须为 1–32 个字符")
        if bits and not any(row[4] for row in bits):
            raise ValueError("请至少选择一个显示位或关闭位解析")
    if (bits or (bits is None and unit == "按位解析")) and (size != 1 or factor != 1):
        raise ValueError("按位解析需要 16 位整数且倍率为 1")
    if bit_sources is not None:
        if not bits or not isinstance(bit_sources, list) or len(bit_sources) != 16:
            raise ValueError("预览来源需要完整的 16 位配置")
        for i, binding in enumerate(bit_sources):
            if binding is None:
                continue
            if (not isinstance(binding, list) or len(binding) not in (3, 4) or binding[0] not in ("3x", "4x")
                    or type(binding[1]) is not int or not 0 <= binding[1] <= 65535
                    or type(binding[2]) is not int or not 0 <= binding[2] < 16):
                raise ValueError(f"BIT{i} 的预览来源无效")
    return Point(number, name, kind, unit, size, area, factor, source, visible, bits, bit_sources, slave_id)


def validate(points: list[Point]):
    if not 1 <= len(points) <= LIMIT:
        raise ValueError(f"点表须包含 1–{LIMIT} 条记录")
    seen = set()
    for i, point in enumerate(points, 1):
        if point.key in seen:
            raise ValueError(f"第 {i} 项地址重复：{point.area} / {point.address}")
        seen.add(point.key)
    words = {p.key for p in points if p.words == 1}
    for point in points:
        for bit, binding in enumerate(point.bit_sources or []):
            if binding and point.preview_source(bit)[0] not in words:
                raise ValueError(f"{point.name} BIT{bit} 的预览来源 {binding[0]}/{binding[1]} 缺失或不是单寄存器")
    if not any(p.visible for p in points):
        raise ValueError("请至少勾选一个显示项")


def _heading(value: str) -> str:
    name = re.sub(r"\s+", "", unicodedata.normalize("NFKC", value)).upper()
    return re.sub(r"\(.*?\)$", "", name)


def parse_station(text):
    text = text.strip()
    if not text:
        return None
    if not text.isdecimal() or len(text) > 3 or not valid_station(int(text)):
        raise ValueError("从站地址须为 1–247 的整数，留空跟随设备")
    return int(text)


def import_csv(path: Path) -> list[Point]:
    if path.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("CSV 文件不能超过 2 MB")
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("gb18030")
    if "\0" in text:
        raise ValueError("请使用 UTF-8 或 GBK 编码的 CSV 文件")
    first = next((line for line in text.splitlines() if "地址" in line and "定义" in line), "")
    delimiter = max(",;\t，", key=first.count)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    columns = {}
    result = []
    for row in reader:
        if not any(cell.strip() for cell in row):
            continue
        names = [_heading(cell) for cell in row]
        if "地址" in names and "定义" in names:
            columns = {key: names.index(key) for key in HEADERS if key in names}
            for alias in ("从站地址", "从站", "站号", "SLAVEID", "SLAVE_ID"):
                if alias in names:
                    columns["从站地址"] = names.index(alias)
                    break
            missing = [key for key in HEADERS[:6] if key not in columns]
            if missing:
                raise ValueError("缺少列：" + "、".join(missing))
            if "备注" in names:
                columns["备注"] = len(names) - 1 - names[::-1].index("备注")
            continue
        if not columns:
            continue
        if "备注" in columns and len(names) > columns["地址"] and names[columns["地址"]] and all(
            not row[i].strip() for i in columns.values() if i != columns["地址"] and i < len(row)
        ):
            # 厂家模板中只预留编号的空行。
            continue

        def get(key):
            pos = columns.get(key, len(row))
            return row[pos].strip() if pos < len(row) else ""
        fields = [get(key) for key in HEADERS]
        # 厂家 PCS 点表把倍率写在数据类型列，实际类型在第二个备注列。
        if get("备注").lower() in FORMATS and (not fields[2] or fields[2].lower().startswith(("x", "×"))):
            fields[6] = fields[6] or fields[2]
            fields[2] = "uint16" if fields[3] == "按位解析" else get("备注")
        try:
            result.append(parse_point(fields, "CSV", slave_id=parse_station(get("从站地址"))))
        except ValueError as exc:
            raise ValueError(f"CSV 第 {reader.line_num} 行：{exc}") from exc
        if len(result) > LIMIT:
            raise ValueError(f"点表最多 {LIMIT} 项")
    if not columns:
        raise ValueError("未找到表头，请使用：" + "、".join(HEADERS[:6]))
    validate(result)
    return result

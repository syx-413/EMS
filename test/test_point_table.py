"""点表文件、校验和寄存器解码。"""
from pathlib import Path
import tempfile
import unittest

from app.core.point_table import defaults, import_csv, parse_point


class PointTableTests(unittest.TestCase):
    def load(self, text, encoding="utf-8-sig"):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "points.csv"
            path.write_text(text, encoding=encoding)
            return import_csv(path)

    def test_six_column_csv(self):
        text = ('地址,定义(),数据类型,单位,字长,HMI描述(3x/4x)\n'
                '0xA669,"电压,A",int16,V,1,4X\n42601,电流,uint16,A,1,3x')
        for encoding in ("utf-8-sig", "gbk"):
            a, b = self.load(text, encoding)
            self.assertEqual(a.name, "电压,A")
            self.assertEqual(a.read({("4x", 42601): 65535}), "-1")
            self.assertEqual(b.read({("3x", 42601): 65535}), "65535")
            self.assertEqual(a.read({("3x", 42601): 123}), "—")

    def test_combined_words_and_scaling(self):
        point = parse_point(["1", "频率", "float", "Hz", "2", "3x", "x0.5"], "手动")
        self.assertEqual(point.read({("3x", 1): 0x42c8, ("3x", 2): 0}), "50")
        self.assertEqual(point.read({("3x", 1): 0x42c8}), "—")

    def test_point_bit_definitions(self):
        points = self.load("地址,定义,数据类型,单位,字长,倍率,HMI描述\n"
                           "20,系统故障字L,int16,按位解析,1,x1,3x\n15,IO,int16,按位解析,1,x1,3x")
        self.assertEqual(points[0].bit_rows("PCS")[15][1], "分主接触器故障")
        self.assertEqual(points[1].bit_rows("PCS")[0][1], "未定义")
        self.assertEqual(points[0].bit_rows("BMS")[15][1], "未定义")
        self.assertEqual(defaults("CMS")[17].bit_rows("CMS")[0][1], "电容系统过压预警")
        self.assertEqual(defaults("CMS")[18].bit_rows("CMS")[11][1], "急停开关使能")
        self.assertEqual(sum(bool(p.bit_rows("PCS")) for p in defaults("PCS")), 32)
        with self.assertRaises(ValueError):
            parse_point(["1", "状态", "float32", "按位解析", "2", "3x", "1"], "手动")

    def test_reject_bad_csv(self):
        header = "地址,定义,数据类型,单位,字长,HMI描述\n"
        for line in ("1,,int16,V,1,3x", "65535,V,int32,V,2,3x", "0,V,int32,V,1,3x",
                     "0,V,int16,V,1,5x", "1,V,int16,V,1,3x\n1,W,int16,W,1,3x"):
            with self.assertRaises(ValueError):
                self.load(header + line)

    def test_manufacturer_csv(self):
        text = ("通信配置,Modbus RTU\n功能区,地址,备注,定义,数据类型,单位,字长,备注,读/写,HMI描述\n"
                "主控,1,主控,A相电压,x0.1,V,1,int16,只读,3x\n")
        self.assertEqual(self.load(text)[0].read({("3x", 1): 2300}), "230")

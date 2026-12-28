"""仿真采样文件。重复启动追加到同一文件，仿真时间按进程计时。"""
import csv
from pathlib import Path
from typing import TextIO

from ..core.ems_core import EmsCore, STATE_NAME


class SampleCsv:
    def __init__(self):
        self.file: TextIO | None = None
        self._writer = None

    def start(self, path: Path) -> None:
        if self.file is not None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        stream = path.open("a", newline="", encoding="utf-8-sig")
        try:
            writer = csv.writer(stream)
            # 上午开过记录，下午再勾选时文件已有表头。再写一次，读表软件会把列名当成一条采样。
            if stream.tell() == 0:
                writer.writerow(["time_s", "freq_hz", "power_kw", "soc_pct", "state", "alarm"])
                stream.flush()
        except (OSError, csv.Error):
            stream.close()
            raise
        self.file = stream
        self._writer = writer

    def record(self, core: EmsCore) -> None:
        if self.file is None or self._writer is None:
            return
        self._writer.writerow([f"{core.runtime_sec:.3f}", f"{core.freq_hz:.4f}",
                               f"{core.power_kw:.2f}", f"{core.soc_pct:.2f}",
                               STATE_NAME[core.state], core.alarm])
        # 每到第 50、100、150…个仿真周期就刷新缓冲区。按默认步长，两次刷新相隔 5 秒仿真时间。
        if core.tick % 50 == 0:
            self.file.flush()

    def stop(self) -> None:
        stream, self.file = self.file, None
        self._writer = None
        if stream is not None:
            stream.close()

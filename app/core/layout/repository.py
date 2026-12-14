"""沿用 points.* 键，一次提交所有选中设备的布局。"""
from .schema import DeviceLayoutConfig, WorkspaceLayout, VERSION


class LayoutRepository:
    def __init__(self, db):
        self.db = db
        self.errors = {}

    def load(self, devices):
        configs = {}
        self.errors.clear()
        for device in devices:
            prefix = f"points.{device}"
            try:
                configs[device] = DeviceLayoutConfig.decode(
                    self.db.get_setting(prefix + ".layout"),
                    self.db.get_setting(prefix + ".dashboard"))
            except (ValueError, TypeError, AttributeError) as exc:
                self.errors[device] = str(exc)
                configs[device] = DeviceLayoutConfig()
        return WorkspaceLayout(configs)

    def save(self, workspace: WorkspaceLayout):
        if workspace.version != VERSION:
            raise ValueError("不支持的布局版本")
        settings = {}
        for device, config in workspace.devices.items():
            if device in self.errors:
                raise ValueError(f"{device} 原布局无法读取，已保护原配置：{self.errors[device]}")
            layout, dashboard = config.encode()
            settings[f"points.{device}.layout"] = layout
            settings[f"points.{device}.dashboard"] = dashboard
        self.db.set_settings(settings)

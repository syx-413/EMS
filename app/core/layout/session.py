"""全局编辑会话。历史按设备隔离，已提交的快照只读，视图使用独立副本。"""
from collections import deque
from copy import deepcopy

from .schema import DeviceLayoutConfig, WorkspaceLayout


class EditSession:
    def __init__(self, workspace: WorkspaceLayout):
        self._editing = False
        self._current = deepcopy(workspace.devices)
        self._saved = self._current.copy()
        self._undo = {d: deque(maxlen=30) for d in self._current}
        self._redo = {d: deque(maxlen=30) for d in self._current}

    @property
    def editing(self):
        return self._editing

    def begin(self):
        self._editing = True

    def snapshot(self, device):
        return deepcopy(self._current[device])

    def dirty(self, device):
        return self._current[device] != self._saved[device]

    @property
    def pending(self):
        return [d for d in self._current if self.dirty(d)]

    def history(self, device):
        return bool(self._undo[device]), bool(self._redo[device])

    def apply(self, device, config: DeviceLayoutConfig):
        if not self.editing or config == self._current[device]:
            return
        config.validate()
        self._undo[device].append(self._current[device])
        self._redo[device].clear()
        self._current[device] = deepcopy(config)

    def reset_device(self, device):
        self.apply(device, DeviceLayoutConfig())

    def set_row_binding(self, device, key, tile):
        config = self.snapshot(device)
        if tile is None:
            config.row_bindings.pop(key, None)
        else:
            config.row_bindings[key] = tile
        self.apply(device, config)

    def set_status(self, device, key, status):
        config = self.snapshot(device)
        if status is None:
            config.statuses.pop(key, None)
        else:
            config.statuses[key] = status
        self.apply(device, config)

    def add_widget(self, device, tile):
        config = self.snapshot(device)
        config.widgets.append(tile)
        self.apply(device, config)

    def set_panel_rect(self, device, key, rect):
        config = self.snapshot(device)
        config.panels[key] = rect
        self.apply(device, config)

    def set_locked(self, device, ids, locked):
        config = self.snapshot(device)
        for tile in config.widgets:
            if tile.widget_id in ids:
                tile.locked = locked
        self.apply(device, config)

    def align(self, device, ids, mode):
        """按选区外接矩形对齐。尺寸不变，居中时取整到布局坐标。"""
        config = self.snapshot(device)
        items = [t for t in config.widgets if t.widget_id in ids]
        if len(items) < 2 or any(t.locked for t in items):
            return
        left, top = min(t.x for t in items), min(t.y for t in items)
        right = max(t.x + t.width for t in items)
        bottom = max(t.y + t.height for t in items)
        for tile in items:
            if mode == "left":
                tile.x = left
            elif mode == "right":
                tile.x = right - tile.width
            elif mode == "top":
                tile.y = top
            elif mode == "bottom":
                tile.y = bottom - tile.height
            elif mode == "center_x":
                tile.x = (left + right - tile.width) // 2
            elif mode == "center_y":
                tile.y = (top + bottom - tile.height) // 2
            else:
                raise ValueError(mode)
        self.apply(device, config)

    def remove_widgets(self, device, ids):
        config = self.snapshot(device)
        if any(t.locked and t.widget_id in ids for t in config.widgets):
            return
        config.widgets = [t for t in config.widgets if t.widget_id not in ids]
        self.apply(device, config)

    def _locate(self, device, uid):
        config = self.snapshot(device)
        for i, widget in enumerate(config.widgets):
            if widget.widget_id == uid:
                return config, i
        raise KeyError(uid)

    def update_widget(self, device, tile):
        config, index = self._locate(device, tile.widget_id)
        if config.widgets[index].locked:
            return
        config.widgets[index] = tile
        self.apply(device, config)

    def remove_widget(self, device, uid):
        self.remove_widgets(device, {uid})

    def reorder_widget(self, device, uid, *, front):
        config, index = self._locate(device, uid)
        widgets = config.widgets
        if widgets[index].locked:
            return
        widgets.insert(len(widgets) if front else 0, widgets.pop(index))
        self.apply(device, config)

    # 撤销和重做共用这一步，只是两个栈交换角色。刚挪完 PCS 的表格，
    # 再切到 BMS 按撤销，只会取 BMS 自己的上一版。
    def _step(self, device, source, target):
        if self.editing and source[device]:
            target[device].append(self._current[device])
            self._current[device] = source[device].pop()

    def undo(self, device):
        self._step(device, self._undo, self._redo)

    def redo(self, device):
        self._step(device, self._redo, self._undo)

    def discard(self, device):
        self._current[device] = self._saved[device]
        self._undo[device].clear()
        self._redo[device].clear()

    def commit(self, devices, save):
        batch = {d: self._current[d] for d in devices if self.dirty(d)}
        if self.editing and batch:
            # 先写库再更新“已保存”版本。写库抛错时，草稿仍是待保存状态，用户还能重试。
            save(WorkspaceLayout(deepcopy(batch)))
            self._saved.update(batch)

    def finish(self):
        self._editing = False
        for device in self._current:
            self.discard(device)

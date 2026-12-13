# 变更记录

## 2026-12-13 — PCS 监测、仿真控制与日志修复

### 功能

- 增加 PCS 连接测试。启用采集后，PCS 页只读显示 66 个输入寄存器，可查询主控和四个 ACDC 单元的状态位及故障位。
- 24 小时计划按小时分组显示，支持小数、无效输入回退以及与控制参数一并保存。重启后恢复已保存的计划和参数。
- 区分模拟、在线、等待、中断和停采状态。断开或重新配置后清空旧读数，端口不存在、权限不足或被占用时显示对应提示。

### 修复

- 修复停机后残余功率导致的 SOC 越界、收紧功率上限后输出滞后和正负频偏交替被误计为连续偏差的问题。
- 修复串口切换时旧响应覆盖新数据、半帧阻塞退出及 CMS 与 PCS 同时占用同一串口的问题。
- 按设备、端口、寄存器和位号跟踪告警。恢复和确认分别处理，新告警插入时保留原选中项，同一帧的多条变化只刷新一次告警表。
- 修复退出丢失待写日志、实时日志达到容量后停止更新、导出超过十万条时被截断，以及重复启用 CSV 记录覆盖旧文件的问题。
- 修复注销后取消验证返回原账号、串口配置权限不一致、导出审计记错账号及反复切换主题时的崩溃。

### 验证

- 在两个 Linux Python 环境各通过 69 项测试。运行 `python -m unittest discover -v` 可复现。
- Designer 导出增加独立的 `pcs_monitor.ui`。深蓝工业与浅色明亮主题各验证 26 个表单。
- 使用临时数据库、虚拟串口和模拟报文，尚未连接现场设备。故障字 L/H 按表中顺序解读，含义不明确的两组 IO 位保留原始值。

## 2026-12-06 — 导出当前完整 UI

### 新增

- 增加 `tools/export_current_ui.py`，从运行时组装的界面导出 Qt Designer 文件。
- `ui/exported` 包含完整八页主界面、独立页面、日志标签页、串口配置、告警中心与通知、登录与用户管理相关弹窗，共 25 个 `.ui` 文件。
- 导出当前主题样式、控件与表格内容，自绘接线图、趋势图和指示灯附带 PNG 静态预览；提供文件索引和主题参数。

### 验证

- 25 个文件均通过 Qt Designer 的表单构建器加载、控件与图片完整性检查。
- 25 个文件均可经 `pyside6-uic` 生成 Python，生成代码语法和界面实例化通过。
- 导出使用临时数据库和模拟数据；原始应用界面文件及运行数据保持不变。

## 2026-12-06 — 简约青绿主题与主题菜单精简

### 新增

- 新增「简约青绿」主题，参考 `assets/EMS 能源管理系统.html` 的浅色留白、细灰边框与青绿色点缀。
- 增加简约主题样式标志，调整标题、按钮、表头和导航的视觉层次，应用于现有 EMS 布局。
- 在 `assets` 中导出总览与串口配置预览 PNG，使用临时数据库和模拟数据生成。

### 修改

- 内置菜单保留「深蓝工业」「深海磨砂」「冰川磨砂」，加上新增的「简约青绿」。
- 原「暗夜极黑」「深绿能源」「浅色明亮」退出内置菜单，旧主题配置回退为深蓝工业。
- 整数输入框 `QSpinBox` 使用与其他输入控件一致的主题配色。

### 验证

- 18 个 Python 文件语法解析通过。
- 四个主题菜单切换、单选状态、SQLite 主题保存及旧配置回退通过。
- 串口配置与告警通知配色、通知详情、EMS/CMS 持续刷新和退出清理通过。
- 两张预览图成功导出并检查显示效果。

## 2026-12-06 — CMS 串口配置界面精简

### 修改

- 移除配置弹窗右侧的协议约定与运行环境区域，删除对应显示代码与路径参数，改为单栏布局。
- 可用串口改为「串口 / 设备说明」两列表格，每个串口一行，较长说明通过悬停查看。
- 真实数据源模式下点击或键盘选择列表行即可同步串口输入框，手动输入也会同步列表选中状态。
- 保留串口刷新、模拟切换、参数校验、连接测试、配置保存和权限控制；弹窗默认尺寸缩小到 720 × 620。

### 验证

- 18 个 Python 文件语法解析通过。
- 离屏验证通过：单栏布局、五个串口逐行显示、完整说明、鼠标与键盘选取、手动输入、刷新和无设备状态。
- SQLite 保存/读取、后台采集配置同步、模拟连接测试、只读权限、重新打开恢复配置、监控刷新及退出清理通过。

## 2026-12-06 — 告警通知卡片

### 新增

- `app/alarm_notifications.py`：主界面右下角告警通知卡片，最多堆叠 3 条，相同告警合并并显示次数。
- 通知淡入、8 秒后自动收起、悬停暂停、点击查看对应告警记录；随窗口大小调整位置。

### 修改

- 新告警通过通知提示，告警处理中心改为点击详情或底部按钮按需打开。
- 告警处理中心增加通知请求与记录变化信号，确认时移除对应通知，恢复时更新通知状态和颜色。
- 通知收起不确认告警、不删除历史记录；关闭通知开关继续保存告警和更新未确认计数。
- 隐藏或最小化主窗口时清理通知，通知不自动抢焦点；主题切换同步更新通知配色。
- 更新使用说明和界面构建脚本的语法检查列表。

### 验证

- 18 个 Python 文件语法解析通过。
- 离屏集成验证通过：通知展示、焦点保留、EMS/CMS 持续刷新、重复合并、堆叠与窗口调整。
- 点击详情定位记录、通知关闭不确认、自动收起、悬停暂停、通知开关、恢复状态和主题切换通过。
- 只读权限、确认同步、隐藏窗口清理、SQLite 日志保存及后台线程退出通过。

## 2026-12-06 — CMS 串口配置弹窗

### 修改

- 原第 9 页配置面板移入非模态 `CmsSettingsDialog`，监控页面保留 8 页。
- 顶部「串口配置」、CMS 页新增按钮及 `Ctrl+9` 打开同一个窗口，保持当前监控页面选中状态。
- 重复打开保留当前编辑内容，关闭不保存，重新打开加载已保存配置；回车不隐式触发操作按钮。
- 保留串口枚举、手动输入、参数校验、SQLite 持久化、后台连接测试和管理员配置权限。
- CMS 页串口与波特率显示同步使用实际配置，主题切换、退出登录和关闭系统同时处理弹窗。
- 更新 Qt Designer 布局和生成工具，使用 `pyside6-uic` 重新生成界面代码。

### 验证

- 17 个 Python 文件语法解析通过。
- 离屏集成验证通过：两处按钮和快捷键、单窗口复用、关闭不保存、重新打开恢复配置。
- 配置校验、SQLite 保存/读取、后台线程应用参数、CMS 页同步、模拟连接测试通过。
- 弹窗打开时 EMS 与 CMS 继续刷新，主题切换、角色权限、告警日志导航及退出清理通过。

## 2026-12-06 — CMS 配置页与串口连接测试

### 新增

- 新增 `app/cms_config.py`：CMS 配置数据类、SQLite 读写、参数校验和串口枚举。
- 新增 `app/settings_page.py`：第 9 页「系统配置」，支持串口选择/刷新、波特率、超时、轮询周期、模拟/真实数据源、采集启停、测试连接和运行环境信息。
- 新增 CMS 后台一次性连接测试：`CmsPollingThread.probe()` 在工作线程中使用临时客户端测试，不阻塞 UI，也不修改正在运行的配置。
- 新增配置项持久化：`cms.port`、`cms.baudrate`、`cms.timeout_s`、`cms.interval_ms`、`cms.simulate`、`cms.collecting`。

### 修改

- CMS 页面与系统配置页共用同一个 `CmsConfig`，任一页面修改都会同步保存到 SQLite。
- `CmsPollingThread` 改为接收完整配置对象，支持运行时更新波特率、超时和轮询周期。
- 顶部导航扩展为 9 页：`Ctrl+8` 日志管理，`Ctrl+9` 系统配置。
- 已安装 `pyserial 3.5`，并写入 `requirements.txt`。
- `requirements.txt` 按当前 `.venv` 重新导出，包含 pyserial 与 PySide6 运行时包。

### 验证

- Basedpyright 1.40.2：0 errors，0 warnings，0 notes。
- `python -m compileall -q main.py app protocols tools`：通过。
- 离屏配置页测试：第 9 页导航、配置保存/读取、后台线程应用新轮询周期均通过。
- 连接测试：模拟数据源成功；不存在的 COM99 正确返回失败信息；测试不影响当前运行配置。

## 2026-12-06 — PySide6 工程化补全

### 新增

- 新增 `pyproject.toml`：声明项目元数据、`PySide6` 运行时依赖、`pyserial` 硬件可选依赖、`basedpyright` 开发依赖和 `ems-hmi` 图形入口。
- 新增 `.gitignore`：忽略虚拟环境、Python 缓存、SQLite/CSV 运行数据、导出日志和打包产物。
- 新增 `app/cms_worker.py`：CMS Modbus RTU 采集改由后台 `QThread` 周期执行，通过不可变 `CmsPollResult` 快照向界面线程发送数据。
- `protocols/cms_modbus.py` 增加只读 `ok_count` / `fail_count` 属性，避免界面读取私有计数。

### 修改

- `app/hmi.py`：100 ms UI 定时器不再执行串口读取；CMS 配置通过线程安全命令队列下发，退出时等待采集线程结束。
- CMS 告警/预警边沿检测移动到主线程的采集结果处理函数中，避免工作线程直接操作界面或日志弹窗。
- 采集按钮默认状态与初始采集状态保持一致，启动后显示「停止采集」。
- `requirements.txt` 按当前 `.venv` 的 `pip freeze` 导出精确版本，包含 PySide6 及其实际安装的 Qt 子模块。
- `README.md` 补充标准安装方式、后台采集线程说明和新增文件结构。

### 验证

- Basedpyright 1.40.2：0 errors，0 warnings，0 notes。
- `python -m compileall -q main.py app protocols tools`：通过。
- `python -m py_compile app/hmi.py app/cms_worker.py protocols/cms_modbus.py`：通过。
- `QT_QPA_PLATFORM=offscreen` 冒烟测试：窗口创建、CMS 模拟数据刷新、关闭窗口、后台线程退出均通过。

## 2026-12-06 — Basedpyright / PySide6 静态检查适配

### 背景

Zed 已将 Python 默认语言服务器切换为 Basedpyright。Basedpyright 对 PySide6 的动态类型和旧式枚举别名检查较严格，因此 Problems 面板出现大量提示。本次调整只处理静态检查兼容性，不改变业务逻辑和界面布局。

### 新增

- 新增 `pyrightconfig.json`：
  - `typeCheckingMode` 使用 `basic`，避免 PySide6 动态 API 产生过多噪音。
  - Python 版本设为 `3.13`。
  - 排除自动生成的 `app/ui_ems_hmi.py` 和 `__pycache__`。
- `protocols/cms_modbus.py` 中的 `pyserial` 保持可选依赖；未安装时继续使用模拟数据源。

### 修改

- 将手写代码中的旧式 Qt 枚举改为 PySide6 新式枚举路径，涉及：
  - `app/alarm_popup.py`
  - `app/auth_ui.py`
  - `app/hmi.py`
  - `app/hmi_widgets.py`
  - `app/log_page.py`
  - `app/theme.py`
- 典型替换：
  - `Qt.AlignLeft` → `Qt.AlignmentFlag.AlignLeft`
  - `QHeaderView.Stretch` → `QHeaderView.ResizeMode.Stretch`
  - `QLineEdit.Password` → `QLineEdit.EchoMode.Password`
  - `QMessageBox.Yes` → `QMessageBox.StandardButton.Yes`
- `app/hmi.py`：`QApplication.instance()` 使用 `isinstance(..., QApplication)` 收窄类型。
- `app/hmi_widgets.py`：修正 `drawEllipse` 的整数坐标；`size` 参数声明为 `float`，支持 8.5 等小数字号。
- `app/auth_ui.py`：密码显隐切换过滤空控件；确认密码为空时先断言再聚焦。
- `app/db.py`：数据库连接在初始化后按非空连接处理；关闭逻辑使用 `_closed` 防重入；`lastrowid` 做空值兜底。
- `protocols/cms_modbus.py`：串口打开成功后断言连接非空；可选 `pyserial` 导入做单行类型检查忽略。

### 未修改

- `app/ui_ems_hmi.py` 是 `pyside6-uic` 自动生成文件，未手改。
- `ui/ems_hmi.ui` 和界面布局未改动。
- 控制策略、数据库结构、串口协议和业务流程未改动。
- `requirements.txt` 未改动；真实串口采集仍需按 README 安装 `pyserial`。

### 验证

- Basedpyright：0 errors，0 warnings，分析 13 个文件。
- `python -m compileall`：通过。
- `import app.hmi, app.db, protocols.cms_modbus`：通过。

### 使用提示

- Zed 顶部的 Basedpyright 提示是升级通知，点击 **Dismiss** 即可。
- 修改 `ui/ems_hmi.ui` 后使用 `build_ui.bat` / `build_ui.sh` 重新生成界面代码，不要直接编辑 `app/ui_ems_hmi.py`。
- 接真实 CMS 串口前执行 `.\.venv\Scripts\pip.exe install pyserial`。

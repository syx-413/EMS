# 台区储能 EMS 监控系统（Python + Qt）

本项目使用 Python 3、PySide6 和 PyQtGraph 实现储能柜监控界面，包含九个页面，支持系统配置、告警处理和日志管理。主界面参考 4850 储能柜 HMI，基础布局由 Qt Designer 维护。

总览的运行趋势使用 PyQtGraph 绘制，上方是频率，下方是有功功率。两图共用固定位置的时间刻度，按本地时间显示时分秒（24 小时制），右端为最新采样时刻。默认显示最近 24 秒，可在「系统配置 → 运行趋势」设置 5–600 秒。每 100 ms 采样一次，保留本次启动后最近 20 分钟的数据，未采集的区间留空。滚轮或拖动可平移时间轴，滚轮每格移动显示时长的 10%，向上回看、向下返回。回看时后台继续采样，点击「恢复实时」可回到最新数据。在「系统配置 → 运行趋势」勾选「锁定图表操作」并保存后，图表保持实时跟随，禁用滚轮、拖动与暂停。

**运行范围**　EMS 功率、SOC、接线图、BMS、液冷和控制操作均为本地仿真。CMS 和 PCS 可分别通过 Modbus RTU 读取设备数据。监控界面只发起读取，不会向设备下发启停、故障复位或功率指令。

[查看 PCS 只读监测页截图](assets/pcs_monitor_preview.png)（1366 × 768，虚拟串口示例数据）

## 核心控制策略

「充放电策略」页支持两种自动策略。

1. **根据频率充放电（频率响应，默认）**
   - 电网频率 f > 50 Hz → 充电（吸收有功，功率为负）
   - 电网频率 f < 50 Hz → 放电（支撑有功，功率为正）
   - 死区 ±0.05 Hz，滤波后连续 3 个周期在死区同一侧才确认动作
   - P-f 下垂系数 250 kW/Hz
   - 默认开启 ±0.35 Hz、24 秒周期自动扫频演示，无需硬件即可观察完整充放电循环
2. **计划充放电（计划曲线）**
   - 按 24 小时计划功率曲线自动运行：负值充电、正值放电
   - 双击计划表中的功率值即可修改对应时段，允许小数，按本机时间高亮当前小时
   - 默认在 00–07 时以 -50 kW 充电，其余时段按表中设定值运行

默认电池容量为 200 kWh，最大功率为 100 kW，爬坡率为 50 kW/s。SOC 达到 10% 时禁止继续放电，达到 95% 时禁止继续充电。停机或模拟通信故障时，下一个仿真周期将功率归零。手动模式优先于自动策略，仍受 SOC 和功率限制。

策略页的参数和计划编辑后立即用于仿真。24 小时功率图中，蓝柱向下表示充电，绿柱向上表示放电。单击时段选中对应表格项，双击可编辑功率，悬停可查看具体数值。选中时间或功率单元格，点击「保存所选时段」可单独保存该小时的功率。两种保存方式都会弹窗供核对，取消保存不撤销本次运行中的修改。点击「保存参数与计划」并确认后，将 SOC 上下限、最大功率、频率死区、下垂系数及 24 小时计划写入 SQLite 的 `strategy.parameters`。下次启动按整组校验并恢复，开停机状态和手动设定仍使用启动默认值。策略切换立即生效，点击「保存策略」并确认后，下次启动恢复所选策略，未保存时默认使用频率响应。空白、无穷大和 NaN 等无效功率输入会保留原值。

## 文件结构

```text
EMS/
├─ main.py                      # 程序入口
├─ run.sh / run.bat             # Linux / Windows 启动
├─ build_ui.sh / build_ui.bat   # 重新生成界面并做语法检查
├─ pyproject.toml               # 包、依赖、开发工具与入口
├─ requirements.txt             # 固定版本依赖
├─ app/
│  ├─ ui/                       # HMI、PCS 监测、账号、日志、设置与主题
│  │  └─ ui_ems_hmi.py          # pyside6-uic 自动生成
│  ├─ core/ems_core.py          # 频率响应与计划充放电仿真
│  ├─ communications/           # CMS / PCS 配置、连接测试、轮询线程
│  ├─ alarms/                   # 告警处理中心与通知卡片
│  └─ storage/db.py             # SQLite、用户认证、系统和操作日志
├─ protocols/                   # Modbus RTU、CMS 和 PCS 寄存器解析
├─ docs/                        # CMS 通信确认文档、PCS 协议表
├─ ui/ems_hmi.ui                # Qt Designer 基础布局
├─ ui/exported/                 # 已导出的设计快照
├─ assets/                      # 图片、字体与预览
├─ data/                        # 运行时数据库 ems.db 和采样文件 ems_data.csv
├─ test/                        # 自动化回归测试及 CMS 模拟器配置
└─ tools/                       # 布局生成与运行时界面导出
```

## 运行

### Windows

```bash
cd EMS
python main.py
```

或双击 `run.bat`。

> Windows 版 `.venv` 会自动被 `run.bat` 使用；其他机器请先执行 `pip install -r requirements.txt`。
> 顶部导航支持快捷键 `Ctrl+1` ~ `Ctrl+8` 快速切换页面，`Ctrl+9` 进入系统配置页。

也可以使用标准项目安装方式（推荐开发环境）：

```bash
python -m pip install -e ".[dev,hardware]"
ems-hmi
```

真实串口采集使用 `python -m pip install -e ".[hardware]"`。

### Linux

Linux 不能复用 Windows 的 `.venv`，请新建虚拟环境：

```bash
cd EMS
python3 -m venv .venv-linux
source .venv-linux/bin/activate
python -m pip install -U pip
pip install -r requirements.txt
./run.sh
```

Debian/Ubuntu 若缺少 Qt 图形库，可先安装：

```bash
sudo apt install python3-venv libgl1 libegl1 libxkbcommon-x11-0 libxcb-cursor0
```

有桌面环境时 `./run.sh` 会直接打开窗口；无桌面的服务器可用离屏模式验证启动：

```bash
QT_QPA_PLATFORM=offscreen python main.py
```

Linux 下使用 CMS 或 PCS 串口需要 pyserial 和串口访问权限。以下命令适用于使用 dialout 组的系统：

```bash
pip install pyserial
sudo usermod -aG dialout "$USER"
```

重新登录后使用 `/dev/ttyUSB0` 等串口：

```bash
python -m protocols.cms_modbus --real --port /dev/ttyUSB0 --once
```

## 用 Qt Designer 可视化修改界面

`ui/ems_hmi.ui` 定义了主窗口和七个基础页面。日志页、系统配置页、PCS 只读监测和各类弹窗在运行时由 Python 创建。

1. **打开设计器**
   ```bash
   .\.venv\Scripts\pyside6-designer.exe ui\ems_hmi.ui
   ```

   Linux 下使用 `.venv-linux/bin/pyside6-designer ui/ems_hmi.ui`（若环境已安装 Designer）。

2. **拖拽修改**任意控件的位置、大小、文字、颜色（顶栏、7 个页面、表格、指示灯、趋势图都在里面）。
   - 自定义控件 `Led`（状态灯）和 `DualTrendChart`（双段趋势图）显示为占位框，但文字/颜色属性可在右侧属性面板的 `ledText` / `ledColor` 中编辑。
   - **保持控件的 objectName 不变**（如 `pcs_table`、`trend_chart`、`navBtn0`），否则数据绑定会失效。
3. **重新生成界面类**：Windows 双击 `build_ui.bat`，Linux 运行 `./build_ui.sh`；也可手动执行 `pyside6-uic ui/ems_hmi.ui -o app/ui/ui_ems_hmi.py`。
4. **运行**：Windows 使用 `run.bat`，Linux 使用 `./run.sh`。

> 静态数据（故障名称表、计划功率时段等）在 `app/ui/hmi.py` 的 `_init_tables()` 中填充，数据刷新在 `_refresh()` 中，与布局分离。若某控件在 .ui 中新增，需要相应地在 `_bind_events()` / `_refresh()` 里加绑定才会更新数据。

### 导出当前完整界面

执行 `tools/export_current_ui.py` 可以把运行时组装的主界面、九个页面、日志标签页、告警界面和账号弹窗导出到 `ui/exported`。完整文件为 `ems_hmi_full.ui`，全部文件见[导出索引](ui/exported/README.md)。

```powershell
.\.venv\Scripts\python.exe tools\export_current_ui.py
.\.venv\Scripts\pyside6-designer.exe ui\exported\ems_hmi_full.ui
```

导出工具默认使用已保存的主题，也可指定 `--theme dark_blue` 或 `--theme light`。加上 `--output 目录` 可保留现有快照。当前工具会导出并验证 25 个表单，其中 `pcs_monitor.ui` 单独展示串口只读监测页。导出使用临时数据库，自绘控件在快照里显示为 PNG。

应用启动时加载 `app/ui/ui_ems_hmi.py`，导出的快照不参与运行。

## 界面页面

| 快捷键 | 页面 | 主要内容 |
| --- | --- | --- |
| Ctrl+1 | 总览 | 仿真接线图、开关状态、电网监测、频率与功率趋势 |
| Ctrl+2 | PCS | 默认显示模拟功率控制，启用串口后显示主控与四个 ACDC 单元的只读数据 |
| Ctrl+3 | BMS | 仿真簇组数据、运行状态、故障矩阵和 SOC |
| Ctrl+4 | CMS | 20 个寄存器、状态、故障码、逐位预警与报警、采集启停 |
| Ctrl+5 | 液冷消防 | 消防报警及液冷运行数据 |
| Ctrl+6 | 通讯/IO 状态 | 设备通信、DI/DO 状态、模拟通信故障注入 |
| Ctrl+7 | 充放电策略 | 策略参数、24 小时计划、扫频、实时日志和 CSV 采样 |
| Ctrl+8 | 日志管理 | 系统及操作日志的筛选、分页、导出和清理 |
| Ctrl+9 | 系统配置 | 串口配置、用户管理、模拟数据、主题配置、运行趋势 |

`F11` 切换全屏。进入系统配置后监控继续刷新。

## 系统配置

[查看 1366 × 768 配置页截图](assets/settings_preview.png)。通过顶部「系统配置」或 `Ctrl+9` 进入。配置页内部切换分区会保留输入，离开配置页再进入时重新加载生效值。

- **串口配置**　管理员可独立测试和保存 CMS、PCS 参数。点击右侧可用串口即可填入当前设备，也可手动输入。BMS 目前只保存端口、波特率、超时和轮询周期，协议尚未接入，不占用串口。
- **用户管理**　可查看当前账号与角色、修改密码、切换用户。管理员可在下方查看账号列表、角色和启用状态，点击「用户管理」新增、修改或删除账号及重置密码。
- **模拟数据**　CMS 与 PCS 各自保存，使用串口页同一份表单。CMS 的采集开关独立于数据源。PCS 选择模拟并保存会停采，取消模拟并保存会启动串口只读采集。管理员可开关 BMS 模拟显示，关闭后无实测读数。管理员和操作员可以切换模拟频率源，关闭后使用 50 Hz 占位值。后两项立即保存，重启后恢复。总览和控制始终为本地仿真。
- **主题配置**　选择已注册的主题后点击「应用主题」。重启后沿用。

## 用户登录与日志

首次启动会创建 `data/ems.db` 和以下初始账号。请在部署前在「系统配置 → 用户管理」修改初始密码。密码使用 PBKDF2-HMAC-SHA256 加盐存储。

| 用户名 | 初始密码 | 权限 |
| --- | --- | --- |
| `admin` | `admin123` | 操作员权限、串口配置与测试、用户管理、日志清理 |
| `operator` | `123456` | 仿真控制与参数修改、CMS 采集启停、告警确认、采样记录、日志查询和导出 |
| `viewer` | `123456` | 只读监控、日志查询和导出 |

- 管理员可在「系统配置」修改串口参数和设备数据源。CMS 监测页保留采集启停，只使用已保存的配置。
- 顶栏账号菜单保留全屏、退出登录和退出系统。改密和切换用户在「系统配置 → 用户管理」中操作。退出登录后须重新验证身份，非管理员关闭应用需管理员授权。
- 系统和操作日志由后台线程批量写入 SQLite。退出时等待已启动的导出完成并处理队列中的日志。日志页按当前筛选条件导出全部匹配记录，写入成功后再替换目标文件。
- 策略页的 CSV 采样会追加到 `data/ems_data.csv`，重复启用保留历史记录。第一列为本次运行的仿真秒数。

## 界面主题与告警

「系统配置 → 主题配置」可切换「深蓝工业」或「浅色明亮」。主题选择保存在 SQLite 中，旧配置引用不可用主题时回退至深蓝工业。

新告警在右下角显示，最多保留 5 张通知卡片。相同告警会合并，悬停可暂停 8 秒倒计时。点击卡片查看详情，或通过底部按钮进入告警中心。告警中心保留最近 200 条记录，历史日志可在 `Ctrl+8` 中查询。

关闭通知、确认告警和故障恢复互相独立。通信中断、停采或切换数据源时，原设备的故障要等同一端口再次返回有效帧后才能判定恢复。告警中心的「模拟故障复位」仅清除 EMS 仿真的通信故障注入。

## 串口联调

管理员按 `Ctrl+9`，在对应标签页设置端口、超时和轮询间隔，先点击「测试连接」。测试只读一次，不保存参数。CMS 与 PCS 的真实采集需要不同的串口。CMS 使用模拟源时不会占用串口。

Linux 虚拟串口的 `/dev/pts/N` 路径可能在重建后变化。若端口不存在，请在虚拟串口工具中核对新的端点，将与模拟器配对的另一端路径填入 EMS，测试成功后保存。

### CMS

依据 `docs/EMS_CMS通信协议确认事项 .docx`，CMS 使用从站 1、功能码 **03H**，从 `0xA669` 读取 20 个保持寄存器。默认串口为 115200 / 8N1，请求帧为 `01 03 A6 69 00 14 B7 51`。响应为 45 字节，寄存器高字节在前，CRC16 低字节在前。

默认开启模拟采集。联调时取消「使用模拟数据源」，选择串口，勾选「启用 CMS 通信采集」，再点击「保存 CMS 配置」。CMS 页显示设备返回的运行状态、故障码和告警位。也可脱离界面单次测试。

```bash
python -m protocols.cms_modbus --once
python -m protocols.cms_modbus --real --port COM3 --once
```

### PCS

依据 `docs/PCS通信协议.xlsx`，PCS 使用从站 1、8N1、功能码 **04H**。波特率默认 9600，可按设备实际设置调整。表地址 1–66 对应 Modbus 偏移量 0–65。勾选「启用 PCS 通信采集」并点击「保存 PCS 配置」，再用 `Ctrl+2` 查看数据。点击「断开连接」会保留端口配置并返回模拟页。

- 主控和四个 ACDC 单元的测量值按寄存器倍率换算。悬停查看原始值，选中状态字或故障字查看置位说明。
- 主控故障字 L/H 按表中顺序对应故障字 1/2。故障由表地址和位号共同标识，同名的不同故障位可分别恢复。预留位仅提示，未当作已定义的故障。
- 表内两组 IO 位定义都标为 ACDC1，无法确定其对应关系。表地址 15、27 仅显示原始值和位号，待设备方确认后再标注具体含义。
- 切换或断开时会清空旧读数。现场使用前需核对设备地址基准、倍率和故障位映射。`app/core/ems_core.py` 中的 `read_hardware_frequency()` 仍为 50 Hz 占位值，串口监测数据不参与功率控制。

## 验证

在项目根目录的虚拟环境中运行以下命令。首次安装开发及串口依赖后，可直接重复运行测试。

```bash
python -m pip install -e ".[dev,hardware]"
python -m unittest discover -v
python -m compileall -q main.py app protocols test tools
basedpyright
```

界面测试使用 Qt 离屏平台和临时数据库。支持 `os.openpty` 且安装了 pyserial 的系统还会测试实际串口收发路径，包括半帧、超时、切换配置和停止轮询。测试不需要连接现场设备。

查看 [2026-12-13 迭代说明与串口联调指南](README-2026-12-13.md) 或 [完整变更记录](CHANGELOG.md)。

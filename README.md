# 台区储能 EMS 监控系统（Python + Qt）

基于 **Python 3 + PySide6（Qt for Python）** 的台区储能能量管理系统。界面参考 4850 储能柜 HMI 的 7 张实际界面重做，并扩展日志管理页与串口配置弹窗：深蓝工业屏、顶部八页导航、表格化运行数据、状态指示灯。项目使用 `ui/*.ui` + `pyside6-uic` 的标准 Qt 工作流，并提供 `pyproject.toml` 工程元数据。

## 核心控制策略

在「充放电策略」页可随时切换两种策略：

1. **根据频率充放电（频率响应，默认）**
   - 电网频率 f > 50 Hz → 充电（吸收有功，功率为负）
   - 电网频率 f < 50 Hz → 放电（支撑有功，功率为正）
   - 死区 ±0.05 Hz，偏差持续 3 个周期才确认动作
   - P-f 下垂系数 250 kW/Hz
   - 默认开启 ±0.35 Hz、24 秒周期自动扫频演示，无需硬件即可观察完整充放电循环
2. **计划充放电（计划曲线）**
   - 按 24 小时计划功率曲线自动运行：负值充电、正值放电
   - 在策略页下方表格中双击「值 (kW)」列即可修改各时段功率，当前时段会高亮显示
   - 内置典型峰谷曲线：00–07 时 -50 kW 充电，12/17–20 时放电，其余时段按设定值

两种策略共用的限制与保护：
- 最大功率 100 kW，爬坡率 50 kW/s
- 电池 200 kWh；SOC < 10% 禁止放电，SOC > 95% 禁止充电
- 过频 / 低频 / SOC 越限 / 通信故障 / 功率限幅告警与事件日志
- 「总览」页手动模式始终优先，可覆盖当前策略直接设定功率

## 文件结构

```text
EMS/
├─ main.py                 # 程序入口
├─ run.bat                 # Windows 启动脚本
├─ build_ui.bat            # Windows 重新生成界面代码
├─ run.sh                  # Linux 启动脚本
├─ build_ui.sh             # Linux 重新生成界面代码
├─ pyproject.toml          # 工程元数据、依赖与入口
├─ requirements.txt        # 固定版本安装入口
├─ .gitignore              # 虚拟环境、运行数据等忽略规则
├─ pyrightconfig.json      # Basedpyright 类型检查配置
├─ README.md
├─ CHANGELOG.md            # 变更记录
├─ app/                    # 应用源码
│  ├─ __init__.py
│  ├─ hmi.py               # 界面逻辑
│  ├─ hmi_widgets.py       # 自定义控件
│  ├─ ems_core.py          # 控制核心
│  ├─ db.py                # SQLite 异步日志与用户认证存储
│  ├─ auth_ui.py           # 登录 / 修改密码 / 用户管理弹窗
│  ├─ log_page.py          # 日志管理页（操作日志 + 系统/告警日志）
│  ├─ alarm_popup.py       # 告警处理中心、确认状态与通知事件
│  ├─ alarm_notifications.py # 右下角告警通知卡片与堆叠管理
│  ├─ cms_config.py        # CMS 通信配置模型、持久化与串口枚举
│  ├─ cms_worker.py        # CMS 后台采集线程（串口不阻塞 UI）
│  ├─ settings_page.py     # 串口配置面板与弹窗（串口、轮询、连接测试）
│  └─ ui_ems_hmi.py        # pyside6-uic 自动生成，勿手改
├─ ui/                     # Qt Designer 布局
│  └─ ems_hmi.ui
├─ assets/                 # 图片等静态资源
│  ├─ wiring_fixed.png
│  ├─ EMS 能源管理系统.html # 简约风格参考
│  ├─ theme_minimal_teal_overview.png # 简约青绿总览预览
│  └─ theme_minimal_teal_settings.png # 简约青绿串口配置预览
├─ data/                   # 运行数据与 SQLite 数据库
│  ├─ ems.db               # SQLite 数据库（用户、系统日志、操作日志，首次启动自动创建）
│  └─ ems_data.csv
├─ protocols/              # 外部通信代码
│  ├─ __init__.py
│  └─ cms_modbus.py       # CMS Modbus RTU 采集
├─ docs/                   # 协议文档
│  └─ PCS通信协议.xlsx
└─ tools/                  # 开发辅助脚本
   └─ generate_ui.py
```

## 运行

### Windows

```bash
cd EMS
python main.py
```

或双击 `run.bat`。

> Windows 版 `.venv` 会自动被 `run.bat` 使用；其他机器请先执行 `pip install -r requirements.txt`。
> 顶部导航支持快捷键 `Ctrl+1` ~ `Ctrl+8` 快速切换页面，`Ctrl+9` 打开串口配置窗口。

也可以使用标准项目安装方式（推荐开发环境）：

```bash
python -m pip install -e ".[dev]"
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
chmod +x run.sh build_ui.sh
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

真实 CMS 串口采集还需要：

```bash
pip install pyserial
sudo usermod -aG dialout "$USER"
```

重新登录后使用 `/dev/ttyUSB0` 等串口：

```bash
python -m protocols.cms_modbus --real --port /dev/ttyUSB0 --once
```

## 用 Qt Designer 可视化修改界面

界面布局全部在 `ui/ems_hmi.ui` 中定义，可用 Qt Designer 打开并拖拽编辑：

1. **打开设计器**
   ```bash
   .\.venv\Scripts\pyside6-designer.exe ui\ems_hmi.ui
   ```

   Linux 下使用 `.venv-linux/bin/pyside6-designer ui/ems_hmi.ui`（若环境已安装 Designer）。

2. **拖拽修改**任意控件的位置、大小、文字、颜色（顶栏、7 个页面、表格、指示灯、趋势图都在里面）。
   - 自定义控件 `Led`（状态灯）和 `DualTrendChart`（双段趋势图）显示为占位框，但文字/颜色属性可在右侧属性面板的 `ledText` / `ledColor` 中编辑。
   - **保持控件的 objectName 不变**（如 `pcs_table`、`trend_chart`、`navBtn0`），否则数据绑定会失效。
3. **重新生成界面类**：Windows 双击 `build_ui.bat`，Linux 运行 `./build_ui.sh`；也可手动执行 `pyside6-uic ui/ems_hmi.ui -o app/ui_ems_hmi.py`。
4. **运行**：Windows 使用 `run.bat`，Linux 使用 `./run.sh`。

> 静态数据（故障名称表、计划功率时段等）在 `app/hmi.py` 的 `_init_tables()` 中填充，数据刷新在 `_refresh()` 中，与布局分离。若某控件在 .ui 中新增，需要相应地在 `_bind_events()` / `_refresh()` 里加绑定才会更新数据。

## 界面页面

1. **总览** — 储能状态、系统主接线图（布局左右对称居中、顶部独立标题带，图内文字不重叠；参照原理图配色：纯深蓝底无网格、亮红线路与母线、青蓝边框深蓝填充的设备框、浅蓝文字、绿色/红色指示灯；两路 250kW/269.5kWh 锂电池簇经 DC/DC+双 PCS、一路 100kW 超容经 PCS，汇入 0.4kV/600kW 母线；三个储能框用标准电气图标表示（锂电为长短极板交替的电池组符号带正负极，超容为两极板+电解液虚线的超级电容符号带正负极），框内显示各单元 SOC 百分比及本单元直流电压 Udc / 直流电流 Idc / 温度 T（三组各自独立）；每条支路从左到右依次为隔离开关 QS / 接触器 KM / 断路器 QF，均在对应符号下方带独立位号铭牌（1QS、1KM、1QF … 3QS、3KM、3QF）显示合分状态，由总览页三个开关按钮分别投退，系统停机时联锁全分闸；DC/DC 框不显示运行状态灯，PCS 变流器方块带运行/故障指示灯，1QF/2QF/3QF 右侧分别显示锂电1/锂电2/超容 AC/DC 模块各自的三相电流/直流电压（1 位小数）/温度；右侧仅保留一个「电网进线监测」数据框，显示三相电压/电流、电网频率、有功与无功功率、运行状态（原「电池/变流器」框已删除，其数据已移入左侧各储能框）、频率/功率合并趋势图（上下双段，共享 HH:MM:SS 时间轴）
2. **PCS** — 三相电压电流、功率、频率、故障矩阵、手动功率设定
3. **BMS** — 簇组数据、运行状态、电池故障矩阵、SOC/SOH
4. **CMS** — 电容管理系统：20 个 Modbus 寄存器数据、运行状态、故障代码表、预警/报警状态字 16 位定义、采集源与串口配置
5. **液冷消防** — 消防报警、液冷运行数据、运行设定、告警信息
6. **通讯/IO状态** — 设备通讯、DI/DO 状态、通信故障注入
7. **充放电策略** — 策略选择（频率响应 / 计划充放电）、24 小时可编辑计划功率曲线、SOC/下垂参数、频率源与扫频、日志
8. **日志管理**（`Ctrl+8`）— 操作审计日志与 SQLite 系统/告警日志分页查询、按时间/用户/模块/级别/结果/关键词筛选、后台异步导出 CSV、管理员清空日志

**串口配置弹窗**（`Ctrl+9`）— 点击顶部或 CMS 页的「串口配置」打开，采用单栏布局，支持 CMS 串口选择与刷新、波特率、超时、轮询周期、模拟/真实数据源、采集启停、连接测试和配置持久化。可用串口按「串口 / 设备说明」分列显示，每个设备一行；真实数据源模式下可点击列表行选择串口，较长说明可悬停查看。窗口打开时监控继续刷新，重复点击复用同一个窗口；关闭不保存修改，重新打开恢复已保存配置。管理员可以修改配置，其他角色只读查看。

## 用户登录与 SQLite 异步日志

- **启动登录与权限分级**：启动程序后需验证身份，密码采用 PBKDF2-HMAC-SHA256 加盐存储于 `data/ems.db`。首次运行自动初始化 3 个默认账号：
  - `admin` / `admin123`（管理员：设备控制 + 参数修改 + 用户管理 + 日志清理）
  - `operator` / `123456`（操作员：设备控制 + 参数修改 + 日志查询与导出）
  - `viewer` / `123456`（值班员：只读监控 + 日志查询与导出，控制类控件自动禁用）
- **顶栏账号菜单**：支持修改个人密码、切换用户、退出登录；管理员可打开「用户管理」新增/编辑/禁用/删除账号或重置密码。
- **SQLite 异步批量存储**：系统日志、告警边沿变化与全部操作审计日志通过后台写入线程 + 内存队列合并事务异步写入 `data/ems.db`（WAL 模式），不阻塞 100ms 实时界面刷新；查询/导出/退出前自动刷盘确保数据实时一致且零丢失。CSV 导出亦在后台线程执行。

## 界面主题

顶部主题菜单保留「深蓝工业」「深海磨砂」「冰川磨砂」，并新增「简约青绿」。新主题参考 `assets/EMS 能源管理系统.html` 的浅色留白、细线边框与青绿色点缀，应用于现有 EMS 页面、接线图、趋势图、串口配置和告警界面。

重启程序后选择「简约青绿」即可使用，主题选择会保存到 SQLite。原有「暗夜极黑」「深绿能源」「浅色明亮」不再出现在内置主题菜单；旧配置引用这些主题时回退为深蓝工业。

预览图：[总览](assets/theme_minimal_teal_overview.png)、[串口配置](assets/theme_minimal_teal_settings.png)。预览使用模拟数据生成。

## 告警通知

- 新告警、错误和警告在主界面右下角显示通知卡片：告警/错误为红色，警告为黄色，已恢复为绿色。
- 通知最多堆叠 3 条，相同告警合并显示连续次数；默认 8 秒后自动收起，鼠标悬停暂停倒计时。
- 点击通知卡片或「查看详情」打开告警处理中心，并选中对应记录；也可点击底部未确认告警按钮进入。
- 自动收起或点击通知右上角关闭，仅移除通知，告警记录和未确认计数继续保留。
- 告警处理中心支持确认、故障复位、查看历史日志；取消勾选「新告警显示通知」可暂停通知，告警仍会记录到 SQLite。
- 通知不会自动激活告警处理窗口，也不会打断当前输入或 100 ms 监控刷新；退出登录、最小化或隐藏主窗口时收起当前通知。

## CMS Modbus RTU 采集

依据 `485通信版本_CMS.xlsx` 协议（合容新能源 CMS）：

- 从站号 1，功能码 **03H**（全部寄存器只读，无 10H 写功能）
- 起始地址 **0xA669**，连续 **20 个寄存器**（0xA669~0xA67C）
- 串口 **115200 / 8 数据位 / N 无校验 / 1 停止位**（RS485）
- 寄存器高字节在前；CRC16 低字节在前
- 唯一有效请求帧：`01 03 A6 69 00 14 B7 51`
- 数据内容：系统状态、故障代码、电量/电压/电流、最高/最低温度、单体电压、压差、充放电限制、预警/报警状态字、绝缘阻值

程序默认使用**模拟数据源**（跟随 EMS 的 SOC 与功率变化）。`requirements.txt` 已包含 `pyserial==3.5`；若在独立环境中部署真实串口采集，也可单独安装：

```bash
pip install pyserial          # 真实串口采集需要
```

使用管理员账号点击顶部或 CMS 页的「串口配置」（快捷键 `Ctrl+9`），取消勾选「使用模拟数据源」后选择串口（可刷新检测到的 COM 口，也可手动输入），设置波特率/超时/轮询周期，点击「测试连接」确认设备响应，再点击「保存并应用」。配置会写入 SQLite 并立即下发给后台采集线程，CMS 页同步显示新的串口与波特率。也可以继续在 CMS 页面快速切换数据源和启停采集。串口轮询运行在独立 `QThread` 中；弹窗打开或设备无响应时，不会阻塞 100 ms 的主界面刷新。

也可脱离界面单独测试采集程序：

```bash
python -m protocols.cms_modbus --once                 # 模拟模式采集一次
python -m protocols.cms_modbus --real --port COM3 --once   # 真实串口采集一次
python -m protocols.cms_modbus --real --port COM3 --interval 1.0  # 连续采集
```

> 协议状态机：通信连续正常 3s 后 CMS 自动闭合主回路转「正常」；通信中断持续 10s 会断开主回路返回「就绪」。采集页面据此同步状态。

## 接入真实硬件

`app/ems_core.py` 中的 `read_hardware_frequency()` 目前返回 50 Hz 占位值。接入真实装置时，将该函数替换为 DAQmx / 串口 / 以太网 / Modbus 的频率采集代码，然后在「充放电策略」页取消勾选「模拟频率源」即可。CMS 采集按上一节配置。

## 最近变更

2026-12-06 完成 Basedpyright / PySide6 静态检查适配与工程化补全，完整记录见 [CHANGELOG.md](CHANGELOG.md)。

- 新告警改为右下角通知卡片，支持堆叠、重复合并、自动收起、悬停暂停和点击查看详情。
- 串口配置改为独立弹窗，顶部、CMS 页和 `Ctrl+9` 均可打开；八个监控页面保留独立导航。
- 新增 `pyrightconfig.json`，使用 `basic` 检查级别并排除自动生成的 UI 文件。
- 新增 `pyproject.toml`，统一依赖、开发工具、图形入口和包发现配置。
- 新增 `.gitignore`，避免提交 `.venv`、`__pycache__`、SQLite/CSV 运行数据和导出日志。
- CMS 串口采集移入 `app/cms_worker.py` 后台线程，通过信号向主线程提交快照。
- 新增 `app/cms_config.py` 与 `app/settings_page.py`，配置页支持串口枚举、参数校验、SQLite 持久化和后台连接测试。
- 已安装并导出 `pyserial==3.5`，真实串口采集可直接使用。
- 手写代码统一使用 PySide6 新式枚举路径，旧的 Qt 兼容别名不再触发类型错误。
- 修正数据库连接、可选控件、浮点字号等类型收窄问题。
- `app/ui_ems_hmi.py` 仍由 `pyside6-uic` 生成，不手改。
- 验证结果：Basedpyright 0 错误 / 0 警告，Python 编译和模块导入通过。

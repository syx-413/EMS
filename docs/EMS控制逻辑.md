# EMS 运行控制设计

这份文档记录目标行为。当前程序仍使用本地仿真，设备写入尚未启用。见 [EMS 写入点表](EMS写入点表.xlsx)。

## 控制边界

| 操作 | EMS 的职责 | 判断依据 |
|---|---|---|
| 系统启动 | 协调整体启动，分别记录系统请求和 PCS 启动请求 | 设备状态和启动许可，不能仅凭按钮状态判定运行 |
| PCS 开机 | 独立请求，由 PCS 接收 | PCS 运行反馈，不自动投入策略 |
| 断路器分合 | 请求发给 PCS，具体时序待确认 | 分合位置反馈与联锁状态 |
| 充放电退出 | 撤销功率调度，保留独立待机状态 | 收到待机反馈后显示待机 |
| 系统停机 | 退出调度并跟踪停机结果 | 收到停机反馈后显示停机 |
| 故障恢复 | 保持禁止自动重启，等待人工重新启动 | 原因消除且必要复位完成后，重新检查启动许可 |

## 系统运行状态

```mermaid
stateDiagram-v2
    [*] --> Verify
    state "核实设备状态" as Verify
    state "已停机" as Off
    state "启动中" as Starting
    state "待机" as Ready
    state "功率调度中" as Active
    state "退出调度中" as Leaving
    state "停机中" as Stopping
    state "故障闭锁" as Locked
    state "等待人工启动" as Hold
    Verify --> Off : 确认停机且无闭锁
    Verify --> Locked : 存在闭锁
    Off --> Starting : 人工启动且许可满足
    Starting --> Ready : 设备就绪并确认待机
    Ready --> Active : 充放电投入且许可满足
    Active --> Leaving : 充放电退出
    Leaving --> Ready : 确认待机
    Ready --> Stopping : 系统停机
    Active --> Stopping : 系统停机
    Leaving --> Stopping : 系统停机
    Starting --> Stopping : 取消启动并请求停机
    Stopping --> Off : 确认停机
    Starting --> Locked : 启动失败
    Ready --> Locked : 闭锁故障
    Active --> Locked : 闭锁故障
    Locked --> Hold : 故障消除且必要复位完成
    Hold --> Starting : 人工重新启动且许可满足
```

图中表示 EMS 调度状态。实际充电、放电和待机由设备反馈单独显示。任一阶段反馈失效时，实际状态标为未知，保留已有闭锁，恢复通信后重新核实。软件启动时发现 PCS 已运行的接管规则待确认。

## 功率决策

```mermaid
flowchart TD
    A{系统允许调度且充放电已投入} -->|否| B[阻止新的策略和手动功率请求]
    A -->|是| C{控制模式}
    C -->|手动| D[手动功率]
    C -->|自动| E{已选策略}
    E --> F[频率响应]
    E --> G[分时计划]
    D --> H[统一检查数据有效性、联锁、方向许可和功率限制]
    F --> H
    G --> H
    H -->|允许| I[形成受限目标，交给 PCS 指令管理]
    H -->|禁止| J[记录原因并交由保护逻辑处理]
```

手动模式只改变功率来源。保存策略、确认告警、恢复通信、复位故障均不触发自动启动。调度退出时需要跟踪已有功率指令的执行结果，不能仅停止发送后续请求便认定已待机。

## PCS 接口待确认

- 断路器分合由 PCS 在启停过程中内部执行，还是由 EMS 单独请求。若两种方式均支持，需明确控制权和互锁条件。
- 启停、待机、功率给定、复位和分合闸的站号、寄存器、命令编码、反馈点及超时处理。
- 通信中断时 PCS 对已有功率给定的处理，以及重连后如何核实设备状态。

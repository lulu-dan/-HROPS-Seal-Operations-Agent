# 系统架构

## 目标与边界

HROPS Seal Operations Agent 是一个本地单体应用，用于处理通用 HROPS 员工服务用印工单的 Agent 编排。系统不执行最终审批、不判断真实请求是否合法；所有业务规则、SLA、样例和人员均为虚构。

架构目标：

- 数据库而非聊天历史是工单真实状态来源；
- Agent 只能通过白名单 Tool 使用系统能力；
- Tool 调用 Service，Service 调用 Repository；
- 状态机、完整性、SLA、优先级和风险由确定性代码负责；
- Streamlit 页面不复制核心业务规则；
- 没有 LLM API Key 时核心系统仍可运行。

## 总体架构

```mermaid
flowchart TB
    subgraph Presentation[表现层]
        UI[Streamlit\n10 个业务页面]
    end

    subgraph AgentLayer[Agent 层]
        AG[SealOperationsAgent]
        TR[ToolRegistry\n11 个白名单 Tools]
        MP[Mock / Deterministic Router]
        LP[OpenAI-compatible Provider]
    end

    subgraph Application[应用与领域服务]
        TS[TicketService]
        CS[CompletenessService]
        SS[SLAService]
        PS[PriorityService]
        RS[RiskService]
        SM[StateMachine]
        ST[StatisticsService]
        DP[DailyPlanService]
    end

    subgraph Persistence[持久化层]
        RP[Repositories]
        DB[(SQLite)]
    end

    UI --> AG
    UI --> TS
    AG --> TR
    AG -. 可选 .-> LP
    AG -. 降级 .-> MP
    TR --> TS
    TR --> RS
    TR --> ST
    TR --> DP
    TS --> CS
    TS --> SS
    TS --> RS
    TS --> PS
    TS --> SM
    TS --> RP
    ST --> RP
    SM --> RP
    RP --> DB
```

## 分层职责

### Presentation

`app.py` 使用 Streamlit 导航组织 10 个页面。页面负责输入、展示和会话状态；结构化录入、状态更新和分析结果都委托给下层。Agent Chat 展示 Intent、Tool Selection、Observation 与 Final Answer。

### Agent

`SealOperationsAgent` 负责：

- 理解用户自然语言；
- 提取 ticket_id、类型、负责人、日期和目标状态等实体；
- 选择一个或多个 Tool；
- 读取 Tool Observation；
- 组织最终回答。

它不直接导入 Repository，也不编写 SQL。在线 LLM 没有留下 Tool Observation 时，数据库型问题会回退到安全的确定性路由。

### Tool Registry

`agent/tool_registry.py` 是 Agent 的能力白名单。每个 Tool 包含名称、描述、Pydantic 参数模型、处理函数和读写标记。当前共 11 个 Tool，其中 `update_ticket_status` 是显式状态写操作，`calculate_ticket_priority` 会更新派生字段。

### Services

- `TicketService`：创建、查询、重算派生状态和状态更新的应用入口；
- `CompletenessService`：基础字段与五类用印的差异字段检查；
- `SLAService`：虚构 SLA 时长、截止时间和状态；
- `PriorityService`：配置驱动的可解释评分；
- `RiskService`：SLA、截止、信息、负责人、停滞和阻塞风险；
- `StateMachine`：唯一状态流转规则来源；
- `StatisticsService`：Dashboard、每日总结和负责人工作量；
- `DailyPlanService`：确定性工作顺序。

### Repositories

Repository 封装 SQLAlchemy 查询与写入。`TicketRepository` 支持类型、状态、优先级、申请人、负责人、完整性、SLA 和日期筛选；`StatusHistoryRepository` 记录状态轨迹。

### SQLite

`SealTicket` 保存工单当前状态，`TicketStatusHistory` 保存 1:N 状态历史。SQLite 是当前本地单机部署的技术选型，不代表生产数据库选型。

## 领域模型 V1.1

```mermaid
erDiagram
    SEAL_TICKET ||--o{ TICKET_STATUS_HISTORY : has
    SEAL_TICKET {
        string ticket_id PK
        string ticket_type
        string applicant
        string business_reason
        string attachment
        string certificate_type
        string change_description
        string assigned_to
        datetime deadline
        float sla_hours
        datetime sla_deadline
        string sla_status
        string status
        string priority
        float priority_score
        string completeness_status
        json missing_fields
        string risk_level
        datetime last_updated_at
    }
    TICKET_STATUS_HISTORY {
        int id PK
        string ticket_id FK
        string old_status
        string new_status
        datetime changed_at
        string note
    }
```

五类业务枚举是 `SEAL_CONTRACT`、`SEAL_CERTIFICATE`、`SEAL_CHANGE`、`SEAL_AGREEMENT` 和 `SEAL_OTHER`。

## 读取数据流

```mermaid
sequenceDiagram
    participant U as User
    participant A as Agent
    participant T as Tool
    participant S as Service
    participant R as Repository
    participant D as SQLite

    U->>A: 哪些工单还没有负责人？
    A->>T: get_assignee_workload(unassigned_only=true)
    T->>S: 获取未分配开放工单
    S->>R: get_open_by_assignee
    R->>D: SELECT
    D-->>R: rows
    R-->>S: SealTicket 列表
    S-->>T: 结构化工作量结果
    T-->>A: Observation
    A-->>U: 基于 Observation 回答
```

## 写入数据流

```mermaid
sequenceDiagram
    participant U as User
    participant A as Agent
    participant T as update_ticket_status
    participant S as TicketService
    participant M as StateMachine
    participant R as Repository
    participant D as SQLite

    U->>A: 把 TICKET-003 标记为处理中
    A->>T: ticket_id + IN_PROGRESS
    T->>S: update_ticket_status
    S->>M: validate_transition
    alt 合法
        M->>R: 更新工单 + 新增历史
        R->>D: COMMIT
        D-->>A: success Observation
        A-->>U: 确认真实更新
    else 非法
        M-->>A: InvalidStatusTransition
        A-->>U: 如实报告失败
    end
```

## 依赖方向

允许：

```text
UI → Agent / Services
Agent → ToolRegistry
Tool → Services
Services → Repositories / Domain Rules
Repositories → SQLAlchemy Models
```

禁止：

```text
Agent → SQLAlchemy Session
UI → 任意状态字段直写
Repository → Agent
LLM → 业务规则真值
```

## 事务与一致性

状态更新由 `TicketService` 组织，状态机验证、当前状态修改与历史记录处于同一数据库会话。失败会回滚；Tool 只有收到成功结果后才能向 Agent 返回成功 Observation。当前使用 `version` 字段进行单工单乐观锁校验，创建流程支持 `idempotency_key`；这可以拦截当前单机范围内的重复提交和过期写入，但不替代分布式幂等服务或高并发数据库设计。

运营快照按单张工单使用小事务刷新。`TicketIntegrityService` 发现业务截止早于提交时间、SLA 截止早于提交时间、开放工单带完成时间等跨字段矛盾时，会把工单标记为 `QUARANTINED` 并写入 `DataQualityIssue`。异常工单默认不进入 Agent 查询、风险和工作计划；字段修复后，下次快照会恢复为 `VALID` 并关闭数据质量问题。

## 时间与 SLA

项目使用 `APP_TIMEZONE` 定义业务时区，SQLite 中保存本地无时区时间。`deadline` 与 `sla_deadline` 分离：前者是业务截止，后者是虚构服务时效。查询和规则执行时重新计算动态 SLA / 风险，避免长期使用过期标签。

默认虚构 SLA：合同 48 小时、证明 24 小时、变更 36 小时、协议 48 小时、其他 72 小时；6 小时内为 `WARNING`，超过为 `BREACHED`。

## 安全边界

- Tool 白名单，不执行任意 SQL 或任意函数；
- Pydantic 参数校验并拒绝额外字段；
- 明确用户指令才允许状态写操作；
- 单次请求最多一次状态更新；
- 状态机拦截非法跳转；
- LLM 总结失败后不重放已执行 Tool；
- API Key 只通过环境变量读取。

这些是当前应用边界内的基础防线，不替代生产 RBAC、审批确认、不可篡改审计、Prompt Injection 防护和数据治理。

## 架构取舍

当前不使用多 Agent、LangGraph、消息队列、缓存或微服务，因为用例是一个协调角色对有限 Tools 的同步编排。简单结构使调用链和错误边界更清楚。若未来出现长流程恢复、并行审批、异步通知或高并发，再按具体需求引入相应基础设施。

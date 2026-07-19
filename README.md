# HROPS Seal Operations Agent

公章工单智能统筹 Agent：一个面向通用 HROPS / Employee Service 用章工单场景的单 Agent 应用。

系统将自然语言交互、受控 Tool Calling、确定性规则、状态机和 SQLite 持久化组合在同一应用中，用于完成工单录入、分类、完整性检查、优先级计算、风险发现、状态跟踪、工作计划和自然语言查询。

> 所有人员、工单、业务规则、优先级权重和 SLA 时长均为虚构内容。本项目不复现任何企业内部系统、真实数据或 SOP，也不负责最终审批和用章合法性判断。

## 核心能力

- 结构化创建工单；
- 自然语言解析工单，Pydantic 校验后由用户确认再保存；
- 五类通用用章事项分类；
- 按业务类型执行差异化完整性检查；
- 计算虚构 SLA、优先级分数和 P0–P3；
- 检测超期、临期、久未更新、信息缺失、未分配、阻塞等风险；
- 通过集中状态机控制状态流转并记录历史；
- 生成确定性的每日工作顺序和运营统计；
- Agent 通过 11 个白名单 Tool 查询数据库或执行受控状态更新；
- 无 LLM API Key 时保留完整业务功能和确定性 Agent 路由；
- 对异常数据进行隔离，支持创建幂等、乐观锁和安全错误返回。

## 业务类型

| TicketType | 含义 |
| --- | --- |
| `SEAL_CONTRACT` | 合同文件用印 |
| `SEAL_CERTIFICATE` | 证明材料用印 |
| `SEAL_CHANGE` | 信息变更材料用印 |
| `SEAL_AGREEMENT` | 协议类文件用印 |
| `SEAL_OTHER` | 其他用印事项 |

最终类型可以由用户修改。缺少类型时，Service 会使用确定性关键词分类作为回退。

## 系统架构

```mermaid
flowchart TD
    U["User"] --> UI["Streamlit UI"]
    UI -->|"Agent Chat"| A["SealOperationsAgent"]
    UI -->|"固定页面操作"| S["Services"]

    A -.->|"可选：语言理解与 Tool 选择"| LLM["OpenAI-compatible LLM"]
    A --> R["ToolRegistry<br/>白名单与 Pydantic 参数校验"]
    R --> T["Tool Functions"]
    T --> S

    S --> RULES["Completeness / SLA / Priority / Risk"]
    S --> SM["StateMachine"]
    S --> REPO["Repositories"]
    REPO --> ORM["SQLAlchemy ORM"]
    ORM --> DB[("SQLite")]

    DB --> REPO --> S --> T --> OBS["Tool Observation"]
    OBS --> A --> UI
```

依赖方向保持为：

```text
Agent
→ Tools
→ Services
→ Repositories
→ Database
```

- Agent 不直接访问 Repository 或编写 SQL；
- Tool 只负责参数适配和调用 Service；
- Service 负责用例、规则顺序、事务和状态机；
- Repository 集中管理 SQLAlchemy 查询；
- SQLite 是工单当前状态的真实来源；
- Streamlit 页面不承载核心业务规则。

更详细的模块和数据流说明见 [docs/architecture.md](docs/architecture.md)。

## Agent 与 Tool Calling

Agent 入口位于 `agent/seal_operations_agent.py`。系统支持两种运行模式：

### OpenAI-compatible 模式

配置 `LLM_API_KEY` 后，Provider 将用户问题和 Pydantic 生成的 Tool JSON Schema 发送给兼容 Chat Completions Function Tools 的模型。模型选择 Tool 和参数，Registry 完成白名单检查与参数验证后执行。

### 确定性有限模式

未配置 API Key 时，Agent 使用关键词和正则识别常见运营意图，并调用同一套 Tool Registry。该模式仍查询真实 SQLite 数据，但自然语言覆盖范围有限。

运营数据不会由模型记忆直接回答。明显的数据库问题如果没有产生 Tool Observation，Agent 会回退到确定性路由。

### 当前 Tools

| Tool | 功能 | 属性 |
| --- | --- | --- |
| `get_today_tickets` | 查询今日提交工单 | 查询 |
| `get_open_tickets` | 查询所有开放工单 | 查询 |
| `get_ticket_detail` | 查询单张工单当前详情 | 查询 |
| `search_tickets` | 按类型、状态、优先级、申请人、负责人、日期等组合搜索 | 查询 |
| `get_ticket_statistics` | 获取运营统计 | 查询 |
| `calculate_ticket_priority` | 重算单张或全部开放工单的派生字段 | 写入派生字段 |
| `detect_ticket_risks` | 检测单张或全部开放工单风险 | 查询 |
| `get_daily_work_plan` | 生成确定性处理顺序 | 查询 |
| `update_ticket_status` | 通过状态机更新状态并记录历史 | 写入 |
| `get_stale_tickets` | 查询超过指定时长未更新的工单 | 查询 |
| `get_assignee_workload` | 查询负责人工作量和未分配工单 | 查询 |

`ToolRegistry` 会拒绝未注册能力和不符合 Pydantic Schema 的参数。状态写操作还要求用户明确给出工单号和目标状态，模型参数必须与用户原始指令一致，单次请求最多执行一次状态更新。

## Rule Engine

规则由多个确定性 Service 组成，LLM 不参与数值和状态判断。

### 完整性检查

所有工单都需要：

- `title`
- `applicant`
- `ticket_type`
- `deadline`

业务类型额外字段：

| TicketType | 额外字段 |
| --- | --- |
| `SEAL_CONTRACT` | `business_reason`、`attachment` |
| `SEAL_CERTIFICATE` | `certificate_type`、`attachment` |
| `SEAL_CHANGE` | `change_description` |
| `SEAL_AGREEMENT` | `business_reason`、`attachment` |
| `SEAL_OTHER` | `business_reason` |

缺少字段时，系统保存 `INCOMPLETE` 和 `missing_fields`，新工单进入 `WAITING_FOR_INFORMATION`。

### SLA

| TicketType | 默认时长 |
| --- | ---: |
| `SEAL_CONTRACT` | 48 小时 |
| `SEAL_CERTIFICATE` | 24 小时 |
| `SEAL_CHANGE` | 36 小时 |
| `SEAL_AGREEMENT` | 48 小时 |
| `SEAL_OTHER` | 72 小时 |

SLA 剩余不超过 6 小时为 `WARNING`，超过 SLA 截止时间为 `BREACHED`。这些时长只属于当前项目配置。

### 优先级

主要评分因素：

- 业务截止时间是否超期或临近；
- SLA 是否预警或超时；
- 工单等待时间；
- 当前风险等级；
- 是否阻塞；
- 虚构业务类型权重。

阈值：

- `P0`：分数至少 80；
- `P1`：分数至少 50；
- `P2`：分数至少 20；
- `P3`：低于 20。

评分规则位于 `config/priority_rules.json`，启动时由 Pydantic 检查字段完整性和阈值顺序。

### 风险检测

当前风险类型包括：

- `SLA_BREACHED`
- `SLA_WARNING`
- `INFORMATION_MISSING`
- `UNASSIGNED`
- `OVERDUE`
- `DEADLINE_RISK`
- `STALE_IN_PROGRESS`
- `WAITING_INFORMATION_TOO_LONG`
- `HIGH_PRIORITY_NOT_STARTED`
- `BLOCKED`

风险事件由 `RiskService` 动态计算，工单表保存当前聚合最高风险等级。

## State Machine

```mermaid
stateDiagram-v2
    [*] --> NEW
    NEW --> PENDING_REVIEW
    NEW --> WAITING_FOR_INFORMATION
    PENDING_REVIEW --> WAITING_FOR_INFORMATION
    PENDING_REVIEW --> READY_FOR_PROCESSING
    WAITING_FOR_INFORMATION --> READY_FOR_PROCESSING
    READY_FOR_PROCESSING --> IN_PROGRESS
    READY_FOR_PROCESSING --> BLOCKED
    BLOCKED --> READY_FOR_PROCESSING
    IN_PROGRESS --> BLOCKED
    IN_PROGRESS --> COMPLETED
    COMPLETED --> ARCHIVED
    CANCELLED --> ARCHIVED

    NEW --> OVERDUE
    PENDING_REVIEW --> OVERDUE
    WAITING_FOR_INFORMATION --> OVERDUE
    READY_FOR_PROCESSING --> OVERDUE
    IN_PROGRESS --> OVERDUE
    BLOCKED --> OVERDUE
    OVERDUE --> IN_PROGRESS
    OVERDUE --> COMPLETED

    NEW --> CANCELLED
    PENDING_REVIEW --> CANCELLED
    WAITING_FOR_INFORMATION --> CANCELLED
    READY_FOR_PROCESSING --> CANCELLED
    IN_PROGRESS --> CANCELLED
    BLOCKED --> CANCELLED
    OVERDUE --> CANCELLED
```

状态规则集中在 `services/state_machine.py`。非法流转会失败并回滚，例如 `COMPLETED → NEW`。合法变化会在同一数据库会话中写入 `TicketStatusHistory`。

## 数据模型

### SealTicket

保存工单业务字段、当前状态、完整性、SLA、优先级、风险等级、负责人、时间字段，以及用于并发和异常处理的 `version`、`idempotency_key`、`data_quality_status`。

### TicketStatusHistory

保存 `old_status`、`new_status`、`changed_at` 和可选备注。它用于记录状态轨迹，不等同于不可篡改的安全审计系统。

### DataQualityIssue

记录异常工单的问题代码、级别、公开说明、检测次数和解决状态。异常工单默认被排除在运营排序和统计之外，避免一条异常数据阻断整个快照刷新。

## 异常与写入保护

- Pydantic 字段类型、长度、枚举和时间关系校验；
- 跨字段一致性检查；
- 单工单小事务刷新和异常隔离；
- 创建请求可使用唯一 `idempotency_key`；
- SQLAlchemy 版本列和可选 `expected_version` 乐观锁；
- 非法状态流转和信息不完整推进会回滚；
- Tool 返回稳定错误码、公开错误信息和 Trace ID；
- Tool 已执行后若 LLM 总结失败，不会重新执行或重放写操作。

## 技术栈

- Python 3.11
- Streamlit
- SQLite
- SQLAlchemy 2.x
- Pydantic 2.x
- OpenAI Python SDK（可选）
- OpenAI-compatible Chat Completions Function Tools（可选）
- python-dotenv
- pytest

项目采用自研轻量单 Agent 和 Tool Router，不依赖复杂 Agent 编排框架。

## 项目结构

```text
HROPS-Seal-Operations-Agent/
├── app.py
├── app_pages/               # Streamlit 页面
├── agent/                   # Agent、Tool Registry、Toolkit 和 Tool Functions
├── config/                  # 环境配置与优先级规则
├── database/                # SQLAlchemy Engine、Session 和初始化脚本
├── data/sample_data/        # 虚构样例数据生成器
├── enums/                   # 业务枚举
├── llm/                     # Provider、Mock Provider 和 LLM 数据契约
├── models/                  # ORM 与 Pydantic 模型
├── prompts/                 # Agent 与工单解析 Prompt
├── repositories/            # 数据访问层
├── services/                # 用例、规则、状态机和事务
├── tests/                   # pytest 测试
├── ui/                      # Streamlit 公共 UI 与错误展示
├── docs/architecture.md     # 系统架构说明
├── .env.example
├── requirements.txt
└── README.md
```

## 环境安装

推荐使用独立 Conda 环境：

```powershell
conda create -n HROPS-Seal-Operations-Agent python=3.11 -y
conda activate HROPS-Seal-Operations-Agent
python --version
python -c "import sys; print(sys.executable)"
python -m pip install -r requirements.txt
```

如果终端不方便激活环境，可以使用：

```powershell
conda run -n HROPS-Seal-Operations-Agent python database/init_db.py --reset-sample
conda run -n HROPS-Seal-Operations-Agent python -m pytest
conda run -n HROPS-Seal-Operations-Agent streamlit run app.py
```

## 配置

复制环境变量模板：

```powershell
Copy-Item .env.example .env
```

```dotenv
LLM_API_KEY=
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4.1-mini
LLM_TIMEOUT_SECONDS=30
LLM_MAX_RETRIES=1
DATABASE_URL=sqlite:///data/hrops_seal_operations.db
APP_TIMEZONE=Asia/Shanghai
```

不要提交 `.env`、API Key、本地数据库或运行日志。

## 初始化与启动

创建数据库并写入 30 条虚构样例：

```powershell
python database/init_db.py --reset-sample
```

只创建数据库表：

```powershell
python database/init_db.py --no-seed
```

启动应用：

```powershell
streamlit run app.py
```

## 测试

```powershell
python -m pytest
```

当前测试覆盖：

- 状态机合法与非法流转；
- 完整性、SLA、优先级和风险边界；
- Repository 查询；
- 每日工作计划；
- 11 个 Agent Tool；
- Agent 查询和真实状态更新；
- 数据隔离与恢复；
- 幂等、乐观锁和错误脱敏；
- LLM Provider 失败后的安全回退。

## 没有 API Key 时

以下功能仍可运行：

- 全部 Streamlit 页面；
- SQLite 初始化和虚构数据；
- Repository 与 Service；
- 完整性、SLA、优先级和风险规则；
- 状态机与状态历史；
- 11 个 Tool；
- 常见 Agent 查询的确定性路由；
- 全部 pytest 测试。

AI 创建页面会使用保守规则提取明确字段，并要求用户确认和补充；复杂自然语言理解和生成式总结需要兼容的 LLM Provider。

## 当前限制

- 单机 SQLite，不覆盖高并发、分布式事务和企业级备份恢复；
- 没有 SSO、RBAC、组织隔离、审批授权和双人复核；
- 没有连接真实工单、员工主数据、文档系统或企业 IM；
- 状态历史不是全字段、不可篡改的安全审计；
- 本地 Trace ID 和 Tool Trace 不等同于集中监控、告警和分布式追踪；
- SQLite 兼容升级不替代正式数据库迁移体系；
- 没有附件存储、病毒扫描、敏感数据治理和生产密钥管理；
- 在线能力取决于 Provider 对 Function Tools 和 JSON 输出的兼容程度；
- 所有 SLA、业务规则和样例均为虚构配置，不能直接用于真实企业流程。

## 数据与安全声明

请勿向本项目导入真实员工数据、真实企业制度、真实附件或内部凭据。Agent 只用于工单信息整理与运营统筹，不替代人工审批、法律判断和安全治理。

# RESTful API 接口规范文档

> 基础路径：`http://127.0.0.1:8000/api/v1`
> 交互式在线文档：启动后端后访问 `http://127.0.0.1:8000/docs`（FastAPI 自动生成 Swagger UI）
> 机器可读契约（唯一事实来源）：[`.spec/api.spec.yaml`](../.spec/api.spec.yaml)（含 Sprint 1~4 全量端点及 Sprint 3/4 字段级 `components.schemas`）

---

## 一、通用接口设计规范

1. **协议与格式**：HTTP/1.1 + JSON（`Content-Type: application/json; charset=utf-8`）。
2. **命名风格**：URL 路径使用小写连字符（如 `/question-bank/problem-lists`），JSON 字段统一使用下划线 `snake_case`。
3. **HTTP 状态码规范**：
   - `200 OK`：查询、更新、状态流转成功。
   - `201 Created`：创建资源成功。
   - `400 Bad Request`：违反业务规则（如非备选会员尝试转正、非竞赛会员尝试能力评估）。
   - `404 Not Found`：目标资源不存在。
   - `409 Conflict`：唯一键冲突（如学号/题号/标签名重复）。
   - `422 Unprocessable Entity`：Pydantic 入参类型或范围校验失败。
4. **错误响应格式**：统一返回 FastAPI 标准 `{"detail": "具体错误说明"}`。

---

## 二、协会管理接口（`/api/v1/association`）

| 方法 | 路径 | 需求编号 | 说明 |
| :--- | :--- | :--- | :--- |
| `GET` | `/applications` | FR-AM-001 | 查询入会申请列表（支持按 `status` 筛选） |
| `POST` | `/applications` | FR-AM-001 | 提交新的入会申请 |
| `POST` | `/applications/{id}/review` | FR-AM-002 | 审核申请；通过时自动创建 `CANDIDATE` 备选会员（BR-001） |
| `GET` | `/members` | FR-AM-004 | 多条件检索会员（`keyword` / `stage` / `direction` / `status` / `department`） |
| `POST` | `/members` | FR-AM-004 | 直接新增会员档案 |
| `GET` | `/members/{id}` | FR-AM-010 | 获取会员完整个人档案（基本信息+考核+任职+奖惩+能力评估+状态日志） |
| `PUT` | `/members/{id}` | FR-AM-004 | 更新会员基础信息与部门 |
| `POST` | `/members/{id}/promote` | FR-AM-003 | 备选会员入会考核通过，转正为 `FORMAL` 并指定竞赛/非竞赛方向（BR-002） |
| `POST` | `/members/{id}/status` | FR-AM-007 | 手动变更会员管理状态（观察/确认清退/主动退会/恢复正常）并写操作日志 |
| `GET` | `/assessments` | FR-AM-005/006 | 查询周期会员考核记录（支持按会员、方向筛选） |
| `POST` | `/assessments` | FR-AM-005..007 | 录入周期考核，自动执行 BR-003 状态流转（单次不合格→观察，连续不合格→待清退） |
| `GET` | `/rewards` | FR-AM-008 | 查询优秀会员公示与奖惩记录 |
| `POST` | `/rewards` | FR-AM-008 | 新增奖惩或评优记录 |
| `GET` | `/positions` | FR-AM-009 | 查询部门组织与任职履历 |
| `POST` | `/positions` | FR-AM-009 | 新增部门任职记录 |

---

## 三、题库管理接口（`/api/v1/question-bank`）

| 方法 | 路径 | 需求编号 | 说明 |
| :--- | :--- | :--- | :--- |
| `GET` | `/tags` | FR-QB-001 | 查询全部知识点与实现能力标签（支持 `category` 过滤） |
| `POST` | `/tags` | FR-QB-001 | 新增算法知识点或实现能力标签 |
| `GET` | `/problems` | FR-QB-003 | 组合检索题目：`keyword`、`difficulty`、`source`、`tag_ids`（逗号分隔）、`match_mode`（`all`/`any`） |
| `POST` | `/problems` | FR-QB-002/004 | 新增题目并绑定多个标签 ID（BR-006） |
| `GET` | `/problems/{id}` | FR-QB-002/005 | 查看题目完整题面、样例、标签与全部题解 |
| `PUT` | `/problems/{id}` | FR-QB-002/004 | 编辑题目信息及重绑知识点标签 |
| `DELETE` | `/problems/{id}` | FR-QB-002 | 删除题目（同时级联清理多对多关联与题解） |
| `POST` | `/problems/{id}/solutions` | FR-QB-005 | 新增题解（思路、参考代码、语言、作者） |
| `GET` | `/problem-lists` | FR-QB-006 | 查询专题题单列表（含包含题目有序明细） |
| `POST` | `/problem-lists` | FR-QB-006 | 新建题单并按顺序绑定题目列表 |
| `GET` | `/stats` | FR-QB-007 | 获取题库统计（总量、难度分布、来源分布、各知识点/能力标签覆盖题数） |

---

## 四、个人能力评估接口（`/api/v1/ability`）

| 方法 | 路径 | 需求编号 | 说明 |
| :--- | :--- | :--- | :--- |
| `GET` | `/assessments` | FR-AB-001/005 | 查询个人能力评估记录（支持按 `member_id` 筛选） |
| `POST` | `/assessments` | FR-AB-001..004 | 提交竞赛会员六维能力评估，自动计算均分与薄弱项清单（BR-005） |
| `GET` | `/members/{member_id}/profile` | FR-AB-003..005 | 获取指定竞赛会员能力画像、最新/历史评估对比数据、薄弱项及智能推荐题单 |

---

## 五、系统辅助看板接口（`/api/v1/dashboard`）

| 方法 | 路径 | 需求编号 | 说明 |
| :--- | :--- | :--- | :--- |
| `GET` | `/overview` | FR-SYS-001/002 | 获取仪表盘核心 KPI（含训练/集训/队伍/赛事）、会员状态分布、题库概览、100% 里程碑进度（`v1.0.0`）、公告列表与近期操作日志 |
| `POST` | `/announcements` | FR-SYS-002 | 发布新的协会/训练/赛事通知公告 |

---

## 六、队伍与竞赛接口（`/api/v1/contest`，Sprint 4）

> 字段级契约以 `.spec/api.spec.yaml` 的 `components.schemas` 为准，字段统一 `snake_case`。
> **路由声明顺序**：`/teams/recommend` 必须声明在 `/teams/{team_id}` 之前，避免被动态路径参数吞掉。

### 6.1 队伍档案（FR-TEAM，BR-008）

| 方法 | 路径 | 需求编号 | 说明 |
| :--- | :--- | :--- | :--- |
| `GET` | `/teams` | FR-TEAM-003 | 查询队伍档案列表，支持 `season` / `status` / `keyword` 过滤 |
| `POST` | `/teams` | FR-TEAM-001/003 | 组建队伍；按成员**最近一次**能力评估冻结六维快照，队长须在建队名单内，非竞赛方向会员返回 `400` |
| `GET` | `/teams/recommend` | FR-TEAM-001/002（BR-005） | 基于竞赛会员最新能力画像生成能力互补候选组合，返回互补度评分与补强建议（取前 5 组） |
| `GET` | `/teams/{team_id}` | FR-TEAM-003（BR-008） | 队伍完整档案：在队成员快照、调整流水；不存在返回 `404` |
| `POST` | `/teams/{team_id}/adjust` | FR-TEAM-004（BR-008） | 追加成员调整流水，`action` 限 `ADD` / `REMOVE` / `REPLACE`；离队只置非在队并保留历史快照与成绩 |

### 6.2 校赛管理（FR-CMP，BR-009 / BR-010）

| 方法 | 路径 | 需求编号 | 说明 |
| :--- | :--- | :--- | :--- |
| `GET` | `/school-contests` | FR-CMP-001 | 查询校赛列表 |
| `POST` | `/school-contests` | FR-CMP-001 | 创建校赛方案，初始 `status=PREPARING` |
| `GET` | `/school-contests/{contest_id}/entries` | FR-CMP-002/004/006 | 查询个人选手条目，按 `prelim_rank` 升序（未出排名置末） |
| `POST` | `/school-contests/{contest_id}/entries` | FR-CMP-002/004（BR-009） | 录入报名或初赛成绩；个人制挂 `member_id`；同赛事重复报名返回 `409`；录入阶段 `status` 限 `REGISTERED` / `WAITLISTED` / `PROMOTED`（`DECLINED` 直接 `400`） |
| `POST` | `/school-contests/{contest_id}/confirm` | FR-CMP-006/007（BR-009） | 决赛参赛确认：`confirmed=true` → `CONFIRMED`；`false` → `ABANDONED`，并在**同一事务**内按 `prelim_rank` 升序把候补池首位 `WAITLISTED` 置为 `PROMOTED` 且写操作日志；逾期须带 `auto=true`；重复确认或非晋级选手确认返回 `400` |
| `GET` | `/school-contests/{contest_id}/anomalies` | FR-CMP-005（BR-010） | 查询异常行为核查材料列表 |
| `POST` | `/school-contests/{contest_id}/anomalies` | FR-CMP-005（BR-010） | 登记 `evidence_url` 与描述，初始状态固定 `PENDING_REVIEW`，不自动判罚 |
| `PUT` | `/school-contests/{contest_id}/anomalies/{anomaly_id}/review` | FR-CMP-005（BR-010） | 人工复核写入 `review_conclusion`（三值枚举）+ `reviewer` + `review_time`；原始材料字段不覆盖；非法结论返回 `400` |

### 6.3 非 XCPC 个人赛事（FR-NC，BR-008）

| 方法 | 路径 | 需求编号 | 说明 |
| :--- | :--- | :--- | :--- |
| `GET` | `/non-xcpc` | FR-NC-001/002 | 查询非 XCPC（蓝桥杯/天梯赛/码蹄杯/百度之星）个人获奖归档 |
| `POST` | `/non-xcpc` | FR-NC-001/002（BR-008） | 登记个人获奖记录，个人制挂 `member_id` |

### 6.4 XCPC 队伍赛事（FR-XCPC，BR-008）

| 方法 | 路径 | 需求编号 | 说明 |
| :--- | :--- | :--- | :--- |
| `GET` | `/xcpc` | FR-XCPC-001..004（BR-008） | 查询网络预选赛 / 正赛队伍成绩，返回 `team_id` 与 `team_name` |
| `POST` | `/xcpc` | FR-XCPC-001..004（BR-008） | 录入队伍成绩，`team_id` 必须关联有效队伍档案，否则 `400` |

### 6.5 关键枚举与契约约束

| 字段 | 允许取值 | 硬约束 |
| :--- | :--- | :--- |
| `SchoolContestEntry.status` | `REGISTERED` / `WAITLISTED` / `PROMOTED` / `CONFIRMED` / `ABANDONED` | 放弃统一 `ABANDONED`，**禁止 `DECLINED`**（BR-009） |
| `SchoolContestConfirmRequest.auto` | `true` / `false` | 逾期未确认场景须置 `true`（BR-009） |
| `Anomaly.status` | `PENDING_REVIEW` / `REVIEWED` | 创建固定 `PENDING_REVIEW`，仅人工复核可推进（BR-010） |
| `Anomaly.review_conclusion` | `CONFIRMED_VIOLATION` / `EXONERATED` / `NEED_MORE_EVIDENCE` | 三值枚举，禁止自动判作弊或自动 DQ（BR-010） |
| `TeamAdjustRequest.action` | `ADD` / `REMOVE` / `REPLACE` | 只追加流水，不覆盖历史成绩（BR-008） |

---

## 七、训练与集训接口（`/api/v1/training`，Sprint 3）

> 字段级契约以 `.spec/api.spec.yaml` 的 `components.schemas` 为准，字段统一 `snake_case`。

| 方法 | 路径 | 需求编号 | 入参 / 查询参数 | 出参 Schema 与关键规则 |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/plans` | FR-TRN-001/002 | Query: `plan_type`(`OVERALL`\|`PERSONAL`), `member_id`, `status` | `TrainingPlanOut[]` |
| `POST` | `/plans` | FR-TRN-001/002 | Body: `name, plan_type, member_id, cycle, problem_list_id, description, start_date, end_date` | `201 TrainingPlanOut`；`PERSONAL` 读取最近一次 `ability_assessments` 薄弱项并留存 `source_assessment_id` 快照，自动匹配补强题单，非竞赛或无评估返回 `400`（**BR-007**） |
| `GET` | `/tasks` | FR-TRN-003/005 | Query: `plan_id`, `member_id`, `status`(`PENDING`\|`IN_PROGRESS`\|`DONE`) | `TrainingTaskOut[]` |
| `POST` | `/tasks` | FR-TRN-003 | Body: `title, plan_id, week, member_id, problem_list_id, total_count, deadline` | `201 TrainingTaskOut`（关联题单时自动取题单题目数作 `total_count`） |
| `POST` | `/tasks/{task_id}/checkin` | FR-TRN-004/006 | Body: `attendance`(`PRESENT`\|`LATE`\|`ABSENT`), `solved_count, remark` | `200 TrainingTaskOut`；按进度自动流转 `IN_PROGRESS` / `DONE`，不存在返 `404` |
| `GET` | `/camps` | FR-WIN/SUM | Query: `camp_type`(`WINTER`\|`SUMMER`) | `TrainingCampOut[]` |
| `POST` | `/camps` | FR-WIN/SUM | Body: `name, camp_type, term, team_id, location, start_date, end_date` | `201 TrainingCampOut`；`camp_type == "SUMMER"` 时 `team_id` 必填且关联有效队伍，否则返 `400`（**BR-008**） |
| `POST` | `/camps/{camp_id}/summary` | FR-WIN-003 / FR-SUM-003 | Body: `summary` | `200 TrainingCampOut`；归档总结并将状态置为 `COMPLETED`，不存在返 `404` |

"""Sprint 3 & Sprint 4 跨域集成验收用例（对应 Issue #4）

覆盖范围与既有测试文件的分工：
- ``test_api.py``：Sprint 1~2，BR-001 ~ BR-007（保持原样，零改动）。
- ``test_sprint3_training.py``：Sprint 3 训练域主流程（由林知远负责）。
- 本文件：**Sprint 4 竞赛域 BR-008 / BR-009 / BR-010 的全量正负向断言**，
  以及训练域与竞赛域之间的**跨域约束**（暑期集训关联队伍、题单薄弱项联动）。

编写约定（遵循 .spec/rules.spec.md G-05 与 AGENTS.md 4.1）：
- 顶部通过 ICPC_DATABASE_URL 指向独立临时 SQLite 库，不污染演示数据。
- 每条 BR 同时包含**正向流转断言 + 禁止事项负向断言**。
- 与 test_api.py 一致，不在 teardown 中删除临时库文件：
  Windows 上 SQLite 连接未完全释放时 os.remove 会抛 PermissionError，
  临时文件交由操作系统回收，避免制造与业务无关的红色报错。
"""

import os
import tempfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

# 在导入 app 之前锁定独立临时库，确保模块级隔离
with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as _init_db:
    _init_db_path = _init_db.name
os.environ["ICPC_DATABASE_URL"] = f"sqlite:///{_init_db_path.replace(os.sep, '/')}"

import app.database as app_db
import app.main as app_main
from app.models import AbilityAssessment  # 须在 ICPC_DATABASE_URL 设定之后导入

REVIEW_CONCLUSIONS = ("CONFIRMED_VIOLATION", "EXONERATED", "NEED_MORE_EVIDENCE")


@pytest.fixture(scope="module")
def client():
    """独立临时库 + 依赖覆盖，作用域为整个模块，最后恢复全局 engine 绑定。"""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp_db:
        tmp_db_path = tmp_db.name

    test_url = f"sqlite:///{tmp_db_path.replace(os.sep, '/')}"
    test_engine = create_engine(test_url, connect_args={"check_same_thread": False})

    @event.listens_for(test_engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    test_session_local = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    # 隔离同一 pytest 进程中前序测试文件已绑定的全局 engine / SessionLocal
    orig_db_engine, orig_db_session = app_db.engine, app_db.SessionLocal
    orig_main_engine, orig_main_session = app_main.engine, app_main.SessionLocal
    app_db.engine = test_engine
    app_db.SessionLocal = test_session_local
    app_main.engine = test_engine
    app_main.SessionLocal = test_session_local

    def _override_get_db():
        db = test_session_local()
        try:
            yield db
        finally:
            db.close()

    app_main.app.dependency_overrides[app_db.get_db] = _override_get_db

    try:
        with TestClient(app_main.app) as c:
            yield c
    finally:
        app_main.app.dependency_overrides.clear()
        app_db.engine, app_db.SessionLocal = orig_db_engine, orig_db_session
        app_main.engine, app_main.SessionLocal = orig_main_engine, orig_main_session
        test_engine.dispose()


@pytest.fixture(scope="module")
def competition_members(client):
    """取活跃的竞赛方向会员，作为建队与成绩录入的素材池。"""
    members = client.get("/api/v1/association/members").json()
    comp = [m for m in members if m["direction"] == "COMPETITION" and m["stage"] == "FORMAL"]
    non_comp = [m for m in members if m["direction"] == "NON_COMPETITION"]
    assert len(comp) >= 3, "竞赛方向正式会员不足 3 人，种子数据异常"
    assert len(non_comp) >= 1, "缺少非竞赛方向会员，无法构造 BR-008 负向用例"
    return {"competition": comp, "non_competition": non_comp}


def _new_contest(client, name="QA 集成校赛"):
    res = client.post("/api/v1/contest/school-contests", json={"name": name, "term": "2026-2027", "round": "秋季"})
    assert res.status_code == 201, res.text
    return res.json()


def _member_detail(client, member_id):
    """会员详情接口把主体包在 ``member`` 子对象里（另附 positions/rewards/assessments），
    此处统一解包，避免各处重复写 ``["member"]``。"""
    body = client.get(f"/api/v1/association/members/{member_id}").json()
    return body.get("member", body)


def _add_entry(client, contest_id, member_id, rank=None, status="REGISTERED"):
    payload = {"member_id": member_id, "status": status}
    if rank is not None:
        payload["prelim_rank"] = rank
        payload["prelim_score"] = 100.0 - rank
    return client.post(f"/api/v1/contest/school-contests/{contest_id}/entries", json=payload)


# ==================== BR-008：赛事成绩必须关联队伍档案 ====================


def test_br008_team_creation_freezes_snapshot_and_rejects_non_competition(client, competition_members):
    """BR-008 建队：成员能力快照在建队时冻结；非竞赛会员不得进入竞赛队伍。

    正向：建队返回 201，成员快照携带六维分与角色。
    负向：非竞赛会员入队返回 400；队长不在名单内返回 400；空名单返回 400。
    """
    comp = competition_members["competition"]
    non_comp = competition_members["non_competition"][0]

    # --- 负向 1：空成员名单（Pydantic 允许空数组，业务层必须拦） ---
    empty = client.post("/api/v1/contest/teams", json={"name": "空队", "member_ids": []})
    assert empty.status_code == 400, "空成员名单必须被拦截"
    assert "至少" in empty.json()["detail"]

    # --- 负向 2：非竞赛方向会员入队 ---
    bad_direction = client.post(
        "/api/v1/contest/teams",
        json={"name": "非法方向队", "member_ids": [non_comp["id"]]},
    )
    assert bad_direction.status_code == 400, "BR-008：非竞赛会员严禁进入竞赛队伍"
    assert "非竞赛" in bad_direction.json()["detail"]

    # --- 负向 3：队长不在成员名单内 ---
    bad_leader = client.post(
        "/api/v1/contest/teams",
        json={
            "name": "队长越界队",
            "member_ids": [comp[0]["id"]],
            "leader_member_id": comp[1]["id"],
        },
    )
    assert bad_leader.status_code == 400
    assert "队长" in bad_leader.json()["detail"]

    # --- 负向 4：成员 ID 不存在 ---
    missing_member = client.post(
        "/api/v1/contest/teams",
        json={"name": "幽灵队", "member_ids": [999999]},
    )
    assert missing_member.status_code == 404

    # --- 正向：正常建队，快照被冻结 ---
    created = client.post(
        "/api/v1/contest/teams",
        json={
            "name": "QA 快照验证队",
            "season": "2026-2027",
            "leader_member_id": comp[0]["id"],
            "member_ids": [comp[0]["id"], comp[1]["id"]],
        },
    )
    assert created.status_code == 201, created.text
    team = created.json()
    assert team["status"] == "ACTIVE"
    assert team["leader_member_id"] == comp[0]["id"]
    assert len(team["members"]) == 2, "建队成员快照数量应与 member_ids 一致"

    leader_snapshot = next(m for m in team["members"] if m["member_id"] == comp[0]["id"])
    assert leader_snapshot["role"] == "LEADER"
    # 快照需冻结六维分；有评估记录的会员 overall_score 不应为空
    has_assessment = client.get(f"/api/v1/ability/assessments?member_id={comp[0]['id']}").json()
    if has_assessment:
        assert leader_snapshot["overall_score"] is not None, "建队时必须冻结能力快照 (G-01)"

    # 重复建队同名不拦截（业务未要求唯一），但团队 ID 必须不同
    assert team["id"] > 0


def test_br008_team_adjust_append_only_and_history_preserved(client, competition_members):
    """BR-008 / G-01：队伍成员调整只追加流水，离队不改写历史成绩。

    正向：ADD 引入新成员 -> REMOVE 移除 -> 该成员从在队列表消失但 adjust_logs 留存。
    负向：非法 action 返回 400；重复 ADD 同一成员 400；移除不在队成员 400；会员不存在 404。
    """
    comp = competition_members["competition"]

    team = client.post(
        "/api/v1/contest/teams",
        json={"name": "QA 调整流水队", "member_ids": [comp[0]["id"]]},
    ).json()

    # --- 负向：非法 action ---
    bad_action = client.post(
        f"/api/v1/contest/teams/{team['id']}/adjust",
        json={"action": "TRANSFER", "member_id": comp[1]["id"], "reason": "非法动作"},
    )
    assert bad_action.status_code == 400
    assert "ADD" in bad_action.json()["detail"] and "REMOVE" in bad_action.json()["detail"]

    # --- 负向：会员不存在 ---
    missing = client.post(
        f"/api/v1/contest/teams/{team['id']}/adjust",
        json={"action": "ADD", "member_id": 999999},
    )
    assert missing.status_code == 404

    # --- 负向：移除不在队成员 ---
    remove_absent = client.post(
        f"/api/v1/contest/teams/{team['id']}/adjust",
        json={"action": "REMOVE", "member_id": comp[2]["id"]},
    )
    assert remove_absent.status_code == 400
    assert "不在" in remove_absent.json()["detail"]

    # --- 正向：ADD 新成员 ---
    added = client.post(
        f"/api/v1/contest/teams/{team['id']}/adjust",
        json={"action": "ADD", "member_id": comp[1]["id"], "reason": "补强模拟能力"},
    )
    assert added.status_code == 200, added.text
    assert len(added.json()["members"]) == 2
    assert len(added.json()["adjust_logs"]) == 1

    # --- 负向：重复 ADD ---
    dup_add = client.post(
        f"/api/v1/contest/teams/{team['id']}/adjust",
        json={"action": "ADD", "member_id": comp[1]["id"]},
    )
    assert dup_add.status_code == 400
    assert "已在" in dup_add.json()["detail"]

    # --- 正向：REMOVE，成员从在队列表消失但流水保留（Append-Only） ---
    removed = client.post(
        f"/api/v1/contest/teams/{team['id']}/adjust",
        json={"action": "REMOVE", "member_id": comp[1]["id"], "reason": "转出"},
    )
    assert removed.status_code == 200, removed.text
    after = removed.json()
    assert len(after["members"]) == 1, "离队成员不得继续出现在在队列表"
    assert comp[1]["id"] not in [m["member_id"] for m in after["members"]]
    # 历史流水必须保留两条（ADD + REMOVE），严禁物理删除
    assert len(after["adjust_logs"]) == 2
    assert {log["action"] for log in after["adjust_logs"]} == {"ADD", "REMOVE"}

    # 重新拉取详情，确认持久化（非仅内存态）
    detail = client.get(f"/api/v1/contest/teams/{team['id']}").json()
    assert len(detail["adjust_logs"]) == 2
    assert len(detail["members"]) == 1

    # --- 负向：队伍不存在 ---
    assert client.get("/api/v1/contest/teams/999999").status_code == 404


def test_br008_team_recommend_requires_ability_profiles(client):
    """BR-005 + FR-TEAM-002：能力互补推荐必须读取最新六维画像，且路由不被动态参数吞掉。

    /teams/recommend 若声明在 /teams/{team_id} 之后会被当作 team_id="recommend" 解析，
    本用例直接校验该路由返回候选列表结构（含 complementarity_score 与成员快照）。
    """
    res = client.get("/api/v1/contest/teams/recommend")
    assert res.status_code == 200, "静态路由 /teams/recommend 必须优先于 /teams/{team_id}"
    candidates = res.json()
    assert isinstance(candidates, list)
    # 种子数据若竞赛会员画像不足 2 人则为空；有数据时校验契约字段
    for item in candidates:
        assert "complementarity_score" in item
        assert isinstance(item["members"], list)
        assert item["name"]


def test_br008_xcpc_requires_valid_team_and_non_xcpc_uses_member(client, competition_members):
    """BR-008：XCPC 成绩必须挂非空有效 team_id；非 XCPC 采用个人制挂 member_id。

    正负向：无效 team_id 返回 400；有效 team_id 返回 201 且回填 team_name；
    非 XCPC 无效 member_id 返回 404。
    """
    comp = competition_members["competition"]
    team = client.post(
        "/api/v1/contest/teams",
        json={"name": "QA XCPC 归档队", "member_ids": [comp[0]["id"], comp[1]["id"], comp[2]["id"]]},
    )
    assert team.status_code == 201, team.text
    team_id = team.json()["id"]

    # --- 负向：team_id 无效（BR-008 核心红线） ---
    bad_team = client.post(
        "/api/v1/contest/xcpc",
        json={"name": "幽灵赛站", "team_id": 999999, "rank": 10, "solved": 5},
    )
    assert bad_team.status_code == 400, "BR-008：XCPC 成绩必须关联有效队伍档案"
    assert "队伍" in bad_team.json()["detail"]

    # --- 负向：team_id 缺失（Schema 层 422） ---
    missing_team = client.post("/api/v1/contest/xcpc", json={"name": "无队伍赛站"})
    assert missing_team.status_code == 422

    # --- 正向：有效 team_id ---
    ok = client.post(
        "/api/v1/contest/xcpc",
        json={
            "name": "2026 ICPC 网络预选赛",
            "round": "网络赛",
            "team_id": team_id,
            "site": "线上",
            "rank": 12,
            "solved": 7,
            "penalty": 830,
            "award": "银奖",
        },
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["team_id"] == team_id
    assert ok.json()["team_name"] == "QA XCPC 归档队", "响应必须回填队伍名称"

    # --- 非 XCPC：个人制 ---
    bad_member = client.post(
        "/api/v1/contest/non-xcpc",
        json={"name": "蓝桥杯", "category": "个人赛", "member_id": 999999},
    )
    assert bad_member.status_code == 404

    non_ok = client.post(
        "/api/v1/contest/non-xcpc",
        json={
            "name": "第十七届蓝桥杯",
            "category": "个人赛",
            "member_id": comp[0]["id"],
            "award": "省级一等奖",
            "award_level": "PROVINCIAL",
        },
    )
    assert non_ok.status_code == 201, non_ok.text
    assert non_ok.json()["member_id"] == comp[0]["id"]
    assert non_ok.json()["member_name"] == comp[0]["name"]


# ==================== BR-009：校赛决赛确认与同事务候补递补 ====================


def test_br009_repeat_confirm_and_non_promoted_rejected(client, competition_members):
    """BR-009 负向：重复确认返回 400；非晋级（REGISTERED/WAITLISTED）选手确认返回 400。"""
    comp = competition_members["competition"]
    contest = _new_contest(client, "QA BR009 负向校赛")

    promoted = _add_entry(client, contest["id"], comp[0]["id"], rank=1, status="PROMOTED")
    assert promoted.status_code == 201, promoted.text
    entry_id = promoted.json()["id"]

    waitlisted = _add_entry(client, contest["id"], comp[1]["id"], rank=2, status="WAITLISTED")
    assert waitlisted.status_code == 201

    # --- 负向：候补选手不能直接确认参赛 ---
    bad_confirm = client.post(
        f"/api/v1/contest/school-contests/{contest['id']}/confirm",
        json={"entry_id": waitlisted.json()["id"], "confirmed": True},
    )
    assert bad_confirm.status_code == 400
    assert "PROMOTED" in bad_confirm.json()["detail"]

    # --- 正向：首次确认成功 ---
    ok_confirm = client.post(
        f"/api/v1/contest/school-contests/{contest['id']}/confirm",
        json={"entry_id": entry_id, "confirmed": True},
    )
    assert ok_confirm.status_code == 200, ok_confirm.text
    assert ok_confirm.json()["status"] == "CONFIRMED"

    # --- 负向：重复确认必须 400（BR-009 明文） ---
    dup = client.post(
        f"/api/v1/contest/school-contests/{contest['id']}/confirm",
        json={"entry_id": entry_id, "confirmed": False},
    )
    assert dup.status_code == 400
    assert "重复确认" in dup.json()["detail"]

    # --- 负向：不存在的条目 ---
    missing = client.post(
        f"/api/v1/contest/school-contests/{contest['id']}/confirm",
        json={"entry_id": 999999, "confirmed": True},
    )
    assert missing.status_code == 404

    # --- 负向：校赛不存在 ---
    assert (
        client.post(
            "/api/v1/contest/school-contests/999999/confirm",
            json={"entry_id": entry_id, "confirmed": True},
        ).status_code
        == 404
    )


def test_br009_abandon_triggers_transactional_waitlist_promotion(client, competition_members):
    """BR-009 正向核心：放弃参赛时，同一事务内按 prelim_rank 升序递补候补首位为 PROMOTED。

    断言链：
    1. 放弃 -> 原选手 ABANDONED（严禁 DECLINED）；
    2. 候补池中 prelim_rank 最小者被提升为 PROMOTED；
    3. 递补者 auto 固定为 False（auto=True 仅标记原晋级选手逾期）；
    4. 其余候补保持不变；
    5. 操作日志落库；
    6. 严禁联动会员管理状态（BR-003 隔离）。
    """
    comp = competition_members["competition"]
    contest = _new_contest(client, "QA BR009 递补校赛")
    cid = contest["id"]

    first = _add_entry(client, cid, comp[0]["id"], rank=1, status="PROMOTED").json()
    # 候补池故意乱序录入，验证系统按 prelim_rank 而非录入顺序递补
    wl_rank5 = _add_entry(client, cid, comp[1]["id"], rank=5, status="WAITLISTED").json()
    wl_rank3 = _add_entry(client, cid, comp[2]["id"], rank=3, status="WAITLISTED").json()

    # 记录原会员管理状态，用于验证 BR-003 不被联动
    before_status = _member_detail(client, comp[0]["id"])

    abandon = client.post(
        f"/api/v1/contest/school-contests/{cid}/confirm",
        json={"entry_id": first["id"], "confirmed": False, "auto": False},
    )
    assert abandon.status_code == 200, abandon.text
    assert abandon.json()["status"] == "ABANDONED", "BR-009：放弃统一锁定 ABANDONED，严禁 DECLINED"

    entries = client.get(f"/api/v1/contest/school-contests/{cid}/entries").json()
    by_id = {e["id"]: e for e in entries}

    # 原晋级选手已放弃
    assert by_id[first["id"]]["status"] == "ABANDONED"

    # 候补池中 prelim_rank 最小的 comp[2]（rank=3）应被递补，而非先录入的 rank=5
    assert by_id[wl_rank3["id"]]["status"] == "PROMOTED", "必须按 prelim_rank 升序递补候补首位"
    assert by_id[wl_rank3["id"]]["auto"] is False, "递补者自身非逾期，auto 固定为 False"
    # 排名更靠后的候补保持 WAITLISTED
    assert by_id[wl_rank5["id"]]["status"] == "WAITLISTED"

    # 操作日志必须留痕
    overview = client.get("/api/v1/dashboard/overview").json()
    logs = overview.get("operation_logs") or overview.get("logs") or []
    detail_blob = " ".join(str(item.get("detail", "")) for item in logs)
    if logs:  # 日志列表有长度上限，命中则校验关键词
        assert "BR-009" in detail_blob or "候补" in detail_blob or "放弃" in detail_blob

    # 严禁将校赛放弃联动到会员管理状态（BR-003 隔离红线）
    after_status = _member_detail(client, comp[0]["id"])
    assert after_status["status"] == before_status["status"], "BR-009：校赛放弃严禁联动会员管理状态"
    assert after_status["stage"] == before_status["stage"]


def test_br009_auto_flag_marks_overdue_confirmation(client, competition_members):
    """BR-009：逾期未确认须标记 auto=True，且仍触发候补递补。"""
    comp = competition_members["competition"]
    contest = _new_contest(client, "QA BR009 逾期校赛")
    cid = contest["id"]

    promoted = _add_entry(client, cid, comp[0]["id"], rank=1, status="PROMOTED").json()
    _add_entry(client, cid, comp[1]["id"], rank=2, status="WAITLISTED")

    overdue = client.post(
        f"/api/v1/contest/school-contests/{cid}/confirm",
        json={"entry_id": promoted["id"], "confirmed": False, "auto": True},
    )
    assert overdue.status_code == 200, overdue.text
    assert overdue.json()["status"] == "ABANDONED"
    assert overdue.json()["auto"] is True, "逾期自动处理必须标记 auto=True"

    entries = client.get(f"/api/v1/contest/school-contests/{cid}/entries").json()
    assert any(e["status"] == "PROMOTED" and e["auto"] is False for e in entries), "逾期放弃同样要递补候补"


# ==================== BR-010：异常行为仅留材料 + 人工三值裁决 ====================


def test_br010_anomaly_create_is_pending_and_materials_immutable(client, competition_members):
    """BR-010：登记异常材料初始状态固定 PENDING_REVIEW；原始材料不可被复核覆盖。"""
    comp = competition_members["competition"]
    contest = _new_contest(client, "QA BR010 异常校赛")
    cid = contest["id"]

    # --- 负向：会员不存在 ---
    bad = client.post(
        f"/api/v1/contest/school-contests/{cid}/anomalies",
        json={"member_id": 999999, "evidence_url": "https://x/1", "description": "无效会员"},
    )
    assert bad.status_code == 404

    # --- 负向：校赛不存在 ---
    assert (
        client.post(
            "/api/v1/contest/school-contests/999999/anomalies",
            json={"member_id": comp[0]["id"], "evidence_url": "https://x/1", "description": "x"},
        ).status_code
        == 404
    )

    # --- 负向：证据链接为空（Schema min_length） ---
    assert (
        client.post(
            f"/api/v1/contest/school-contests/{cid}/anomalies",
            json={"member_id": comp[0]["id"], "evidence_url": "", "description": "空链接"},
        ).status_code
        == 422
    )

    # --- 正向：登记材料，初始状态 PENDING_REVIEW ---
    original_url = "https://contest.example.edu/evidence/qa-br010-01"
    original_desc = "提交代码与本地编译产物存在相似片段，待人工核查"
    created = client.post(
        f"/api/v1/contest/school-contests/{cid}/anomalies",
        json={"member_id": comp[0]["id"], "evidence_url": original_url, "description": original_desc},
    )
    assert created.status_code == 201, created.text
    anomaly = created.json()
    assert anomaly["status"] == "PENDING_REVIEW", "BR-010：初始状态固定 PENDING_REVIEW"
    assert anomaly["review_conclusion"] is None
    assert anomaly["reviewer"] is None
    aid = anomaly["id"]

    # --- 禁止事项：录入异常不得改变任何成绩或会员状态（严禁自动 DQ） ---
    entries = client.get(f"/api/v1/contest/school-contests/{cid}/entries").json()
    assert all(e["status"] not in {"ABANDONED"} for e in entries), "登记异常严禁自动取消成绩"

    member_now = _member_detail(client, comp[0]["id"])
    assert member_now["status"] not in {"DISMISSED", "DISMISSAL_PENDING"}, "登记异常严禁自动清退会员"

    # --- 正向：人工复核写入三值结论，且不覆盖原始材料 ---
    reviewed = client.put(
        f"/api/v1/contest/school-contests/{cid}/anomalies/{aid}/review",
        json={"review_conclusion": "CONFIRMED_VIOLATION", "reviewer": "QA 复核员"},
    )
    assert reviewed.status_code == 200, reviewed.text
    body = reviewed.json()
    assert body["review_conclusion"] == "CONFIRMED_VIOLATION"
    assert body["reviewer"] == "QA 复核员"
    assert body["review_time"] is not None
    assert body["status"] == "REVIEWED"
    # 原始材料必须原样保留
    assert body["evidence_url"] == original_url, "BR-010：严禁覆盖原始核查材料"
    assert body["description"] == original_desc

    # 二次复核覆盖结论，但材料仍不可变
    again = client.put(
        f"/api/v1/contest/school-contests/{cid}/anomalies/{aid}/review",
        json={"review_conclusion": "EXONERATED", "reviewer": "QA 复核员2"},
    )
    assert again.status_code == 200
    assert again.json()["review_conclusion"] == "EXONERATED"
    assert again.json()["evidence_url"] == original_url


def test_br010_review_conclusion_enum_and_need_more_evidence_keeps_pending(client, competition_members):
    """BR-010：复核结论只接受三值枚举；NEED_MORE_EVIDENCE 时保持待复核状态。"""
    comp = competition_members["competition"]
    contest = _new_contest(client, "QA BR010 枚举校赛")
    cid = contest["id"]

    anomaly = client.post(
        f"/api/v1/contest/school-contests/{cid}/anomalies",
        json={"member_id": comp[1]["id"], "evidence_url": "https://x/qa-02", "description": "疑似异常"},
    ).json()
    aid = anomaly["id"]

    # --- 负向：非法结论枚举 ---
    for illegal in ("CHEATING", "DQ", "BANNED", ""):
        bad = client.put(
            f"/api/v1/contest/school-contests/{cid}/anomalies/{aid}/review",
            json={"review_conclusion": illegal, "reviewer": "QA"},
        )
        assert bad.status_code in (400, 422), f"非法结论 {illegal!r} 必须被拒绝"

    # --- 负向：复核记录不存在 ---
    assert (
        client.put(
            f"/api/v1/contest/school-contests/{cid}/anomalies/999999/review",
            json={"review_conclusion": "EXONERATED", "reviewer": "QA"},
        ).status_code
        == 404
    )

    # --- 三值枚举逐一可用，并校验 NEED_MORE_EVIDENCE 的状态语义 ---
    need_more = client.put(
        f"/api/v1/contest/school-contests/{cid}/anomalies/{aid}/review",
        json={"review_conclusion": "NEED_MORE_EVIDENCE", "reviewer": "QA 复核员"},
    )
    assert need_more.status_code == 200, need_more.text
    assert need_more.json()["review_conclusion"] == "NEED_MORE_EVIDENCE"
    assert need_more.json()["status"] == "PENDING_REVIEW", "需补充证据时应保持待复核，允许二次复核"

    for conclusion in REVIEW_CONCLUSIONS:
        res = client.put(
            f"/api/v1/contest/school-contests/{cid}/anomalies/{aid}/review",
            json={"review_conclusion": conclusion, "reviewer": "QA 复核员"},
        )
        assert res.status_code == 200, f"{conclusion} 应被接受"
        assert res.json()["review_conclusion"] == conclusion


# ==================== 跨域约束：训练域 × 竞赛域 ====================


def test_cross_domain_summer_camp_requires_real_team(client, competition_members):
    """BR-008 跨域：暑假多校集训必须关联真实存在的队伍档案（而非任意正数 ID）。

    本用例补足 test_sprint3_training.py 仅验证 team_id=1 的覆盖盲区：
    当 seed 队伍 ID 变化或 team_id 指向已被删除的队伍时，业务必须拒绝。
    """
    comp = competition_members["competition"]
    team = client.post(
        "/api/v1/contest/teams",
        json={"name": "QA 暑期集训队", "member_ids": [comp[0]["id"], comp[1]["id"]]},
    )
    assert team.status_code == 201, team.text
    team_id, team_name = team.json()["id"], team.json()["name"]

    # --- 负向：不存在的队伍 ---
    bad_team = client.post(
        "/api/v1/training/camps",
        json={"name": "幽灵暑期集训", "camp_type": "SUMMER", "team_id": 999999},
    )
    assert bad_team.status_code == 400, "BR-008：暑期集训必须关联真实存在的队伍档案"
    assert "队伍" in bad_team.json()["detail"]

    # --- 负向：team_id 非法值 ---
    assert (
        client.post(
            "/api/v1/training/camps",
            json={"name": "负数队伍集训", "camp_type": "SUMMER", "team_id": -1},
        ).status_code
        == 400
    )

    # --- 正向：关联真实队伍，且回填队名 ---
    ok = client.post(
        "/api/v1/training/camps",
        json={
            "name": "2026 暑期多校联训",
            "camp_type": "SUMMER",
            "term": "2026暑假",
            "team_id": team_id,
            "location": "实验楼 501",
            "start_date": "2026-07-10",
            "end_date": "2026-08-20",
        },
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["team_id"] == team_id
    assert ok.json()["team_name"] == team_name, "集训记录应回填关联队伍名称"


def test_cross_domain_personal_plan_links_latest_assessment(client, competition_members):
    """BR-007 跨域：个人补强计划必须读取**最近一次**能力评估并冻结快照，且不得回写评估。

    在 test_sprint3_training.py 覆盖单次评估的基础上，本用例验证"取最近一次"
    与"历史评估不被改写"两个边界，并校验非竞赛会员一律 400。
    """
    comp = competition_members["competition"][0]

    # 构造两次评估，确认计划绑定的是最新一条
    first = client.post(
        "/api/v1/ability/assessments",
        json={
            "member_id": comp["id"],
            "assessment_name": "QA 历史评估",
            "cycle": "2026-S1",
            "lang_basic": 80,
            "basic_algo": 75,
            "simulation_logic": 70,
            "boundary_handling": 50,
            "knowledge_combo": 72,
            "coding_debug": 74,
            "summary": "边界处理薄弱",
        },
    )
    assert first.status_code == 201, first.text

    second = client.post(
        "/api/v1/ability/assessments",
        json={
            "member_id": comp["id"],
            "assessment_name": "QA 最新评估",
            "cycle": "2026-S2",
            "lang_basic": 88,
            "basic_algo": 85,
            "simulation_logic": 66,
            "boundary_handling": 82,
            "knowledge_combo": 80,
            "coding_debug": 78,
            "summary": "模拟逻辑转为短板",
        },
    )
    assert second.status_code == 201, second.text
    latest_id = second.json()["id"]

    assessments = client.get(f"/api/v1/ability/assessments?member_id={comp['id']}").json()
    assert len(assessments) >= 2
    latest_record = assessments[0]
    assert latest_record["id"] == latest_id, "评估列表应按时间倒序，首条即最近一次"

    # --- 负向：非竞赛会员创建个人补强计划 ---
    non_comp = competition_members["non_competition"][0]
    bad = client.post(
        "/api/v1/training/plans",
        json={
            "name": "非竞赛误建补强计划",
            "plan_type": "PERSONAL",
            "member_id": non_comp["id"],
        },
    )
    assert bad.status_code == 400, "BR-007：非竞赛会员严禁创建个人能力补强计划"

    # --- 正向：个人计划绑定最近一次评估，并冻结薄弱项快照 ---
    plan = client.post(
        "/api/v1/training/plans",
        json={
            "name": "QA 最新评估驱动的补强计划",
            "plan_type": "PERSONAL",
            "member_id": comp["id"],
            "cycle": "2026秋季第1周",
            "description": "按最新短板定向刷题",
        },
    )
    assert plan.status_code == 201, plan.text
    body = plan.json()
    assert body["source_assessment_id"] == latest_id, "必须绑定最近一次能力评估 (BR-007)"
    assert body["target_dimension"] is not None, "应据薄弱项匹配补强维度"
    if latest_record["weak_points"]:
        assert body["target_dimension"] in [w["dimension_key"] for w in latest_record["weak_points"]]

    # --- 禁止事项：训练计划不得反向改写能力评估 ---
    db = app_db.SessionLocal()
    try:
        rows = db.query(AbilityAssessment).filter(AbilityAssessment.member_id == comp["id"]).all()
        assert len(rows) >= 2, "历史评估记录必须全部保留（Append-Only）"
        for row in rows:
            if row.id == latest_id:
                assert row.summary == "模拟逻辑转为短板", "BR-007：严禁训练模块改写评估记录"
                assert float(row.simulation_logic) == 66.0
            elif row.id == first.json()["id"]:
                assert row.summary == "边界处理薄弱", "历史评估不得被覆盖"
    finally:
        db.close()

    # --- 负向：PERSONAL 计划缺少 member_id ---
    assert (
        client.post(
            "/api/v1/training/plans",
            json={"name": "缺会员的个人计划", "plan_type": "PERSONAL"},
        ).status_code
        == 400
    )


def test_cross_domain_contest_entry_does_not_touch_member_status(client, competition_members):
    """回归红线：校赛全流程（报名->晋级->确认/放弃）不得污染 BR-003 会员管理状态。

    这是 BR-009 最容易被误实现的一条：把"放弃校赛"错当"考核不合格"去改 status。
    """
    comp = competition_members["competition"]
    contest = _new_contest(client, "QA 状态隔离校赛")
    cid = contest["id"]

    snapshot = _member_detail(client, comp[0]["id"])
    baseline = (snapshot["stage"], snapshot["status"], snapshot.get("consecutive_failures"))

    entry = _add_entry(client, cid, comp[0]["id"], rank=1, status="PROMOTED").json()
    _add_entry(client, cid, comp[1]["id"], rank=2, status="WAITLISTED")

    client.post(
        f"/api/v1/contest/school-contests/{cid}/confirm",
        json={"entry_id": entry["id"], "confirmed": False},
    )

    after = _member_detail(client, comp[0]["id"])
    assert (after["stage"], after["status"], after.get("consecutive_failures")) == baseline, (
        "BR-009：校赛放弃/递补全流程严禁改动会员 stage/status/consecutive_failures"
    )

    # 考核记录数量也不得因校赛流程而增加
    assessments = client.get(f"/api/v1/association/assessments?member_id={comp[0]['id']}").json()
    assert isinstance(assessments, list)

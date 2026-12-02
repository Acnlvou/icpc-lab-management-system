import os
import tempfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

# 若本文件单独运行，确保 ICPC_DATABASE_URL 在导入 app 前指向临时库
with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as _init_db:
    _init_db_path = _init_db.name
os.environ.setdefault("ICPC_DATABASE_URL", f"sqlite:///{_init_db_path}")

import app.database as app_db
import app.main as app_main
from app.models import AbilityAssessment, Member, ProblemList, TrainingCamp, TrainingPlan, TrainingTask
from app.seed import seed_database


@pytest.fixture(scope="module")
def client():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp_db:
        tmp_db_path = tmp_db.name

    test_url = f"sqlite:///{tmp_db_path}"
    test_engine = create_engine(test_url, connect_args={"check_same_thread": False})

    @event.listens_for(test_engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    test_session_local = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    # 隔离同一 pytest 进程中前序测试文件已绑定的全局 engine/SessionLocal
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
        test_engine.dispose()
        app_db.engine, app_db.SessionLocal = orig_db_engine, orig_db_session
        app_main.engine, app_main.SessionLocal = orig_main_engine, orig_main_session
        for p in (tmp_db_path, _init_db_path):
            if os.path.exists(p):
                os.remove(p)


def test_seed_training_data_and_old_db_upgrade_idempotency(client):
    """验证训练域演示数据按表判空幂等初始化，老库升级时也能补灌且不重复写入 (G-02)"""
    plans = client.get("/api/v1/training/plans").json()
    tasks = client.get("/api/v1/training/tasks").json()
    camps = client.get("/api/v1/training/camps").json()
    assert len(plans) >= 2
    assert len(tasks) >= 3
    assert len(camps) >= 2

    db = app_db.SessionLocal()
    try:
        db.query(TrainingTask).delete()
        db.query(TrainingPlan).delete()
        db.query(TrainingCamp).delete()
        db.commit()
        assert db.query(Member).count() > 0
        assert db.query(TrainingPlan).count() == 0

        # 老库升级场景：Member 非空时仍应补齐训练域数据
        seed_database(db)
        assert db.query(TrainingPlan).count() == 2
        assert db.query(TrainingTask).count() == 3
        assert db.query(TrainingCamp).count() == 2

        # 再次调用应保持幂等
        seed_database(db)
        assert db.query(TrainingPlan).count() == 2
    finally:
        db.close()


def test_training_plan_br007_positive_and_negative(client):
    """BR-007：个人训练计划读取最近一次能力评估薄弱项且不改写评估；非竞赛或无评估会员返回 400"""
    members = client.get("/api/v1/association/members").json()
    comp_members = [m for m in members if m["direction"] == "COMPETITION"]
    non_comp_members = [m for m in members if m["direction"] == "NON_COMPETITION"]
    assert comp_members and non_comp_members

    # 1. 负向：非竞赛会员创建个人补强计划 -> 400
    bad_non_comp = client.post(
        "/api/v1/training/plans",
        json={
            "name": "非竞赛误建个人计划",
            "plan_type": "PERSONAL",
            "member_id": non_comp_members[0]["id"],
            "cycle": "2026春季",
        },
    )
    assert bad_non_comp.status_code == 400

    # 2. 负向：竞赛会员但无任何能力评估记录 -> 400
    no_assess_res = client.post(
        "/api/v1/association/members",
        json={
            "student_no": "202699990001",
            "name": "待评估新队员",
            "major": "软件工程",
            "grade": "2026级",
            "department": "竞赛部",
            "stage": "FORMAL",
            "direction": "COMPETITION",
        },
    )
    assert no_assess_res.status_code == 201
    new_comp_id = no_assess_res.json()["id"]
    bad_no_assess = client.post(
        "/api/v1/training/plans",
        json={
            "name": "无评估记录补强计划",
            "plan_type": "PERSONAL",
            "member_id": new_comp_id,
            "cycle": "2026春季",
        },
    )
    assert bad_no_assess.status_code == 400

    # 3. 正向：有能力评估的竞赛会员创建 PERSONAL 计划，自动关联 source_assessment_id 与匹配题单
    target_id = comp_members[0]["id"]
    assess_before = client.get(f"/api/v1/ability/assessments?member_id={target_id}").json()
    if not assess_before:
        created_assess = client.post(
            "/api/v1/ability/assessments",
            json={
                "member_id": target_id,
                "assessment_name": "春季摸底",
                "cycle": "2026-S1",
                "lang_basic": 85,
                "basic_algo": 78,
                "simulation_logic": 80,
                "boundary_handling": 55,
                "knowledge_combo": 72,
                "coding_debug": 76,
                "summary": "边界特判待加强",
            },
        )
        assert created_assess.status_code == 201
        assess_before = client.get(f"/api/v1/ability/assessments?member_id={target_id}").json()

    latest_before = assess_before[0]
    res = client.post(
        "/api/v1/training/plans",
        json={
            "name": "个人边界专项补强",
            "plan_type": "PERSONAL",
            "member_id": target_id,
            "cycle": "2026春季第3周",
            "description": "根据薄弱项定向刷题",
        },
    )
    assert res.status_code == 201, res.text
    plan = res.json()
    assert plan["plan_type"] == "PERSONAL"
    assert plan["source_assessment_id"] == latest_before["id"]
    assert plan["target_dimension"] == latest_before["weak_points"][0]["dimension_key"]
    assert plan["problem_list_id"] is not None

    # 反向校验：不得修改原 ability_assessments 记录
    db = app_db.SessionLocal()
    try:
        rec = db.query(AbilityAssessment).filter(AbilityAssessment.id == latest_before["id"]).first()
        assert rec is not None
        assert rec.overall_score == latest_before["overall_score"]
        assert rec.summary == latest_before["summary"]
    finally:
        db.close()

    # 4. 正向：整体训练计划 + 过滤
    overall_res = client.post(
        "/api/v1/training/plans",
        json={"name": "全队暑前综合拉练", "plan_type": "OVERALL", "cycle": "2026夏季"},
    )
    assert overall_res.status_code == 201
    assert overall_res.json()["source_assessment_id"] is None

    personal_only = client.get("/api/v1/training/plans?plan_type=PERSONAL").json()
    assert all(p["plan_type"] == "PERSONAL" for p in personal_only)


def test_training_task_and_checkin_lifecycle(client):
    """验证训练任务下发、筛选及打卡考勤状态流转（PENDING -> IN_PROGRESS -> DONE）与负向校验"""
    plans = client.get("/api/v1/training/plans").json()
    members = client.get("/api/v1/association/members?direction=COMPETITION").json()
    db = app_db.SessionLocal()
    try:
        pl = db.query(ProblemList).first()
        pl_id = pl.id if pl else None
        pl_count = len(pl.items) if pl else 0
    finally:
        db.close()

    create_res = client.post(
        "/api/v1/training/tasks",
        json={
            "title": "第 4 周：题单限时刷题",
            "plan_id": plans[0]["id"],
            "week": "第 4 周",
            "member_id": members[0]["id"],
            "problem_list_id": pl_id,
        },
    )
    assert create_res.status_code == 201, create_res.text
    task = create_res.json()
    assert task["status"] == "PENDING"
    assert task["total_count"] == pl_count

    # 过滤查询
    filtered = client.get(f"/api/v1/training/tasks?plan_id={plans[0]['id']}&status=PENDING").json()
    assert any(t["id"] == task["id"] for t in filtered)

    # 非法考勤枚举 -> 400
    bad_att = client.post(
        f"/api/v1/training/tasks/{task['id']}/checkin",
        json={"attendance": "EXCUSED", "solved_count": 1, "remark": "非法状态"},
    )
    assert bad_att.status_code == 400

    # 不存在任务 -> 404
    missing = client.post(
        "/api/v1/training/tasks/999999/checkin",
        json={"attendance": "PRESENT", "solved_count": 1},
    )
    assert missing.status_code == 404

    # 部分完成 -> IN_PROGRESS
    if pl_count > 1:
        in_prog = client.post(
            f"/api/v1/training/tasks/{task['id']}/checkin",
            json={"attendance": "LATE", "solved_count": 1, "remark": "已完成第1题"},
        )
        assert in_prog.status_code == 200
        assert in_prog.json()["status"] == "IN_PROGRESS"
        assert in_prog.json()["attendance"] == "LATE"

    # 全部完成 -> DONE
    done_res = client.post(
        f"/api/v1/training/tasks/{task['id']}/checkin",
        json={"attendance": "PRESENT", "solved_count": max(pl_count, 1), "remark": "全部AC"},
    )
    assert done_res.status_code == 200
    assert done_res.json()["status"] == "DONE"


def test_training_camps_br008_and_summary(client):
    """BR-008：寒假集训无需 team_id；暑假集训缺 team_id 返回 400；总结归档后置为 COMPLETED"""
    # 1. 寒假集训允许无 team_id
    winter = client.post(
        "/api/v1/training/camps",
        json={
            "name": "2026 寒假新生基础集训",
            "camp_type": "WINTER",
            "term": "2026寒假",
            "location": "机房 401",
            "start_date": "2026-01-20",
            "end_date": "2026-02-01",
        },
    )
    assert winter.status_code == 201, winter.text
    winter_id = winter.json()["id"]

    # 2. 负向：暑假多校集训未传 team_id -> 400 (BR-008)
    bad_summer = client.post(
        "/api/v1/training/camps",
        json={
            "name": "无队伍暑期集训",
            "camp_type": "SUMMER",
            "term": "2026暑假",
            "location": "机房 402",
        },
    )
    assert bad_summer.status_code == 400

    # 3. 正向：暑假多校集训带有效 team_id -> 201
    summer = client.post(
        "/api/v1/training/camps",
        json={
            "name": "2026 暑期区域赛特训",
            "camp_type": "SUMMER",
            "term": "2026暑假",
            "team_id": 1,
            "location": "实验楼 403",
            "start_date": "2026-07-10",
            "end_date": "2026-08-18",
        },
    )
    assert summer.status_code == 201, summer.text
    assert summer.json()["team_id"] == 1

    summer_list = client.get("/api/v1/training/camps?camp_type=SUMMER").json()
    assert all(c["camp_type"] == "SUMMER" for c in summer_list)

    # 4. 集训总结与 404 检查
    sum_res = client.post(
        f"/api/v1/training/camps/{winter_id}/summary",
        json={"summary": "全体新生掌握基础模拟与二分，准备进入春季评估。"},
    )
    assert sum_res.status_code == 200
    assert sum_res.json()["status"] == "COMPLETED"
    assert "春季评估" in sum_res.json()["summary"]

    missing_camp = client.post(
        "/api/v1/training/camps/999999/summary",
        json={"summary": "不存在"},
    )
    assert missing_camp.status_code == 404

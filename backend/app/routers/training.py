import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi import status as http_status
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    AbilityAssessment,
    Member,
    OperationLog,
    ProblemList,
    TrainingCamp,
    TrainingPlan,
    TrainingTask,
)
from app.schemas import (
    TrainingCampCreate,
    TrainingCampOut,
    TrainingCampSummary,
    TrainingPlanCreate,
    TrainingPlanOut,
    TrainingTaskCheckin,
    TrainingTaskCreate,
    TrainingTaskOut,
)

router = APIRouter(prefix="/api/v1/training", tags=["训练与集训管理 (FR-TRN/FR-WIN/FR-SUM, BR-007/008)"])

PLAN_TYPES = {"OVERALL", "PERSONAL"}
ATTENDANCE_TYPES = {"PRESENT", "LATE", "ABSENT"}
CAMP_TYPES = {"WINTER", "SUMMER"}


def _plan_out(plan: TrainingPlan) -> TrainingPlanOut:
    return TrainingPlanOut(
        id=plan.id,
        name=plan.name,
        plan_type=plan.plan_type,
        member_id=plan.member_id,
        member_name=plan.member.name if plan.member is not None else None,
        cycle=plan.cycle,
        source_assessment_id=plan.source_assessment_id,
        problem_list_id=plan.problem_list_id,
        problem_list_title=plan.problem_list.title if plan.problem_list is not None else None,
        target_dimension=plan.target_dimension,
        status=plan.status,
        description=plan.description,
        start_date=plan.start_date,
        end_date=plan.end_date,
    )


def _task_out(task: TrainingTask) -> TrainingTaskOut:
    return TrainingTaskOut(
        id=task.id,
        plan_id=task.plan_id,
        plan_name=task.plan.name if task.plan is not None else None,
        title=task.title,
        week=task.week,
        problem_list_id=task.problem_list_id,
        problem_list_title=task.problem_list.title if task.problem_list is not None else None,
        member_id=task.member_id,
        member_name=task.member.name if task.member is not None else None,
        status=task.status,
        attendance=task.attendance,
        solved_count=task.solved_count,
        total_count=task.total_count,
        deadline=task.deadline,
        remark=task.remark,
    )


def _resolve_team_name(db: Session, team_id: Optional[int], fallback: Optional[str]) -> Optional[str]:
    """在 #2 teams 表合入前/后均能安全解析队名，避免跨模块硬依赖。"""
    if team_id is None:
        return fallback
    bind = db.get_bind()
    if bind is not None and inspect(bind).has_table("teams"):
        row = db.execute(text("SELECT name FROM teams WHERE id = :tid"), {"tid": team_id}).first()
        if row is not None:
            return str(row[0])
    return fallback or f"队伍 #{team_id}"


def _camp_out(db: Session, camp: TrainingCamp) -> TrainingCampOut:
    return TrainingCampOut(
        id=camp.id,
        name=camp.name,
        camp_type=camp.camp_type,
        term=camp.term,
        team_id=camp.team_id,
        team_name=_resolve_team_name(db, camp.team_id, camp.team_name),
        location=camp.location,
        start_date=camp.start_date,
        end_date=camp.end_date,
        status=camp.status,
        summary=camp.summary,
    )


# ==================== FR-TRN-001/002 训练计划（BR-007） ====================


@router.get("/plans", response_model=list[TrainingPlanOut])
def list_training_plans(
    plan_type: Optional[str] = None,
    member_id: Optional[int] = None,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """FR-TRN-001/002：查询整体训练计划与个人补强计划"""
    query = db.query(TrainingPlan)
    if plan_type:
        query = query.filter(TrainingPlan.plan_type == plan_type)
    if member_id is not None:
        query = query.filter(TrainingPlan.member_id == member_id)
    if status:
        query = query.filter(TrainingPlan.status == status)
    rows = query.order_by(TrainingPlan.id.desc()).all()
    return [_plan_out(row) for row in rows]


@router.post("/plans", response_model=TrainingPlanOut, status_code=http_status.HTTP_201_CREATED)
def create_training_plan(payload: TrainingPlanCreate, db: Session = Depends(get_db)):
    """FR-TRN-001/002, BR-007：创建训练计划；个人计划读取最近一次能力评估薄弱项并留存快照"""
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="计划名称不能为空")
    if payload.plan_type not in PLAN_TYPES:
        raise HTTPException(status_code=400, detail="plan_type 仅支持 OVERALL | PERSONAL")

    problem_list: Optional[ProblemList] = None
    if payload.problem_list_id is not None:
        problem_list = db.query(ProblemList).filter(ProblemList.id == payload.problem_list_id).first()
        if problem_list is None:
            raise HTTPException(status_code=404, detail="关联题单不存在")

    member_id: Optional[int] = payload.member_id
    source_assessment_id: Optional[int] = None
    weak_snapshot_json = "[]"
    target_dimension: Optional[str] = problem_list.target_dimension if problem_list else None

    if payload.plan_type == "PERSONAL":
        if member_id is None:
            raise HTTPException(status_code=400, detail="个人补强训练计划必须指定竞赛会员 member_id (BR-007)")

        member = db.query(Member).filter(Member.id == member_id).first()
        if member is None:
            raise HTTPException(status_code=404, detail="会员不存在")
        if member.direction != "COMPETITION":
            raise HTTPException(
                status_code=400,
                detail="BR-007: 个人能力补强训练计划仅面向竞赛方向会员（非竞赛会员禁止创建）",
            )

        latest = (
            db.query(AbilityAssessment)
            .filter(AbilityAssessment.member_id == member.id)
            .order_by(AbilityAssessment.created_at.desc(), AbilityAssessment.id.desc())
            .first()
        )
        if latest is None:
            raise HTTPException(
                status_code=400,
                detail="BR-007: 该竞赛会员尚无个人能力评估记录，请先完成能力评估再创建个人补强计划",
            )

        source_assessment_id = latest.id
        weak_snapshot_json = latest.weak_points_json or "[]"
        weak_list = json.loads(weak_snapshot_json)
        weak_keys = [item.get("dimension_key", "") for item in weak_list if item.get("dimension_key")]
        if weak_keys:
            target_dimension = weak_keys[0]
            if problem_list is None:
                # 优先按薄弱维度顺位匹配题库补强题单
                matched = db.query(ProblemList).filter(ProblemList.target_dimension.in_(weak_keys)).all()
                by_dim = {pl.target_dimension: pl for pl in matched}
                for key in weak_keys:
                    if key in by_dim:
                        problem_list = by_dim[key]
                        break
    elif member_id is not None:
        member = db.query(Member).filter(Member.id == member_id).first()
        if member is None:
            raise HTTPException(status_code=404, detail="会员不存在")

    plan = TrainingPlan(
        name=name,
        plan_type=payload.plan_type,
        member_id=member_id,
        cycle=(payload.cycle or "").strip() or None,
        source_assessment_id=source_assessment_id,
        weak_points_snapshot_json=weak_snapshot_json,
        problem_list_id=problem_list.id if problem_list is not None else None,
        target_dimension=target_dimension,
        status="ACTIVE",
        description=(payload.description or "").strip(),
        start_date=payload.start_date,
        end_date=payload.end_date,
    )
    db.add(plan)
    db.add(
        OperationLog(
            module="训练管理",
            action="创建训练计划",
            target=name,
            detail=(
                f"类型:{payload.plan_type}"
                + (f" 关联能力评估#{source_assessment_id} (BR-007)" if source_assessment_id else "")
            ),
            operator="训练负责人",
        )
    )
    db.commit()
    db.refresh(plan)
    return _plan_out(plan)


# ==================== FR-TRN-003~006 周任务与打卡考勤 ====================


@router.get("/tasks", response_model=list[TrainingTaskOut])
def list_training_tasks(
    plan_id: Optional[int] = None,
    member_id: Optional[int] = None,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """FR-TRN-003/005：查询训练任务与考勤补题进度"""
    query = db.query(TrainingTask)
    if plan_id is not None:
        query = query.filter(TrainingTask.plan_id == plan_id)
    if member_id is not None:
        query = query.filter(TrainingTask.member_id == member_id)
    if status:
        query = query.filter(TrainingTask.status == status)
    rows = query.order_by(TrainingTask.id.desc()).all()
    return [_task_out(row) for row in rows]


@router.post("/tasks", response_model=TrainingTaskOut, status_code=http_status.HTTP_201_CREATED)
def create_training_task(payload: TrainingTaskCreate, db: Session = Depends(get_db)):
    """FR-TRN-003：下发训练任务并关联专题题单"""
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="任务标题不能为空")

    if payload.plan_id is not None:
        plan = db.query(TrainingPlan).filter(TrainingPlan.id == payload.plan_id).first()
        if plan is None:
            raise HTTPException(status_code=404, detail="所属训练计划不存在")

    if payload.member_id is not None:
        member = db.query(Member).filter(Member.id == payload.member_id).first()
        if member is None:
            raise HTTPException(status_code=404, detail="指派会员不存在")

    problem_list: Optional[ProblemList] = None
    if payload.problem_list_id is not None:
        problem_list = db.query(ProblemList).filter(ProblemList.id == payload.problem_list_id).first()
        if problem_list is None:
            raise HTTPException(status_code=404, detail="关联题单不存在")

    total_count = payload.total_count
    if total_count is None:
        total_count = len(problem_list.items) if problem_list is not None else 0

    task = TrainingTask(
        plan_id=payload.plan_id,
        title=title,
        week=(payload.week or "").strip() or None,
        problem_list_id=payload.problem_list_id,
        member_id=payload.member_id,
        status="PENDING",
        attendance=None,
        solved_count=0,
        total_count=total_count,
        deadline=payload.deadline,
        remark="",
    )
    db.add(task)
    db.add(
        OperationLog(
            module="训练管理",
            action="下发训练任务",
            target=title,
            detail=f"题单:{problem_list.title if problem_list else '未关联'} 总题数:{total_count}",
            operator="训练负责人",
        )
    )
    db.commit()
    db.refresh(task)
    return _task_out(task)


@router.post("/tasks/{task_id}/checkin", response_model=TrainingTaskOut)
def checkin_training_task(task_id: int, payload: TrainingTaskCheckin, db: Session = Depends(get_db)):
    """FR-TRN-004/006：提交训练打卡、考勤状态与补题数量"""
    task = db.query(TrainingTask).filter(TrainingTask.id == task_id).first()
    if task is None:
        raise HTTPException(status_code=404, detail="训练任务不存在")
    if payload.attendance not in ATTENDANCE_TYPES:
        raise HTTPException(status_code=400, detail="attendance 仅支持 PRESENT | LATE | ABSENT")

    task.attendance = payload.attendance
    task.solved_count = payload.solved_count
    if payload.remark is not None:
        task.remark = payload.remark.strip()

    if (task.total_count > 0 and task.solved_count >= task.total_count) or (
        task.total_count == 0 and task.solved_count > 0
    ):
        task.status = "DONE"
    else:
        task.status = "IN_PROGRESS"

    db.add(
        OperationLog(
            module="训练管理",
            action="训练任务打卡",
            target=task.title,
            detail=f"考勤:{task.attendance} 补题:{task.solved_count}/{task.total_count} 状态:{task.status}",
            operator="参训会员",
        )
    )
    db.commit()
    db.refresh(task)
    return _task_out(task)


# ==================== FR-WIN / FR-SUM 寒暑假集训（BR-008） ====================


@router.get("/camps", response_model=list[TrainingCampOut])
def list_training_camps(camp_type: Optional[str] = None, db: Session = Depends(get_db)):
    """FR-WIN/FR-SUM：查询寒假与暑假多校集训列表"""
    query = db.query(TrainingCamp)
    if camp_type:
        query = query.filter(TrainingCamp.camp_type == camp_type)
    rows = query.order_by(TrainingCamp.id.desc()).all()
    return [_camp_out(db, row) for row in rows]


@router.post("/camps", response_model=TrainingCampOut, status_code=http_status.HTTP_201_CREATED)
def create_training_camp(payload: TrainingCampCreate, db: Session = Depends(get_db)):
    """FR-WIN/FR-SUM, BR-008：创建寒/暑假集训；暑期集训必须关联非空 team_id"""
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="集训名称不能为空")
    if payload.camp_type not in CAMP_TYPES:
        raise HTTPException(status_code=400, detail="camp_type 仅支持 WINTER | SUMMER")

    resolved_team_name: Optional[str] = None
    if payload.camp_type == "SUMMER" and (payload.team_id is None or payload.team_id <= 0):
        raise HTTPException(
            status_code=400,
            detail="BR-008: 暑假多校集训必须通过非空 team_id 关联正式队伍档案",
        )

    if payload.team_id is not None:
        if payload.team_id <= 0:
            raise HTTPException(status_code=400, detail="team_id 必须为正整数")
        bind = db.get_bind()
        if bind is not None and inspect(bind).has_table("teams"):
            row = db.execute(text("SELECT name FROM teams WHERE id = :tid"), {"tid": payload.team_id}).first()
            if row is None:
                raise HTTPException(status_code=400, detail="BR-008: 关联的队伍档案不存在")
            resolved_team_name = str(row[0])
        else:
            resolved_team_name = f"队伍 #{payload.team_id}"

    camp = TrainingCamp(
        name=name,
        camp_type=payload.camp_type,
        term=(payload.term or "").strip() or None,
        team_id=payload.team_id,
        team_name=resolved_team_name,
        location=(payload.location or "").strip() or None,
        start_date=payload.start_date,
        end_date=payload.end_date,
        status="ACTIVE",
        summary=None,
    )
    db.add(camp)
    db.add(
        OperationLog(
            module="集训管理",
            action="创建集训计划",
            target=name,
            detail=f"类型:{payload.camp_type}" + (f" 关联队伍:{resolved_team_name}" if resolved_team_name else ""),
            operator="训练负责人",
        )
    )
    db.commit()
    db.refresh(camp)
    return _camp_out(db, camp)


@router.post("/camps/{camp_id}/summary", response_model=TrainingCampOut)
def summarize_training_camp(camp_id: int, payload: TrainingCampSummary, db: Session = Depends(get_db)):
    """FR-WIN-003 / FR-SUM-003：记录集训阶段总结与复盘"""
    camp = db.query(TrainingCamp).filter(TrainingCamp.id == camp_id).first()
    if camp is None:
        raise HTTPException(status_code=404, detail="集训记录不存在")

    summary = payload.summary.strip()
    if not summary:
        raise HTTPException(status_code=400, detail="集训总结不能为空")

    camp.summary = summary
    camp.status = "COMPLETED"
    db.add(
        OperationLog(
            module="集训管理",
            action="保存集训总结",
            target=camp.name,
            detail="已归档阶段复盘总结，衔接下一轮能力评估",
            operator="训练负责人",
        )
    )
    db.commit()
    db.refresh(camp)
    return _camp_out(db, camp)

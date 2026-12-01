import json
from datetime import datetime, timezone
from itertools import combinations
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi import status as http_status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    AbilityAssessment,
    Anomaly,
    Member,
    NonXcpcResult,
    OperationLog,
    SchoolContest,
    SchoolContestEntry,
    Team,
    TeamAdjustLog,
    TeamMember,
    XcpcResult,
)
from app.schemas import (
    AnomalyCreate,
    AnomalyOut,
    AnomalyReviewRequest,
    NonXcpcResultCreate,
    NonXcpcResultOut,
    SchoolContestConfirmRequest,
    SchoolContestCreate,
    SchoolContestEntryCreate,
    SchoolContestOut,
    TeamAdjustLogOut,
    TeamAdjustRequest,
    TeamCreate,
    TeamMemberSnapshot,
    TeamOut,
    TeamRecommendCandidate,
    XcpcResultCreate,
    XcpcResultOut,
)
from app.schemas import (
    SchoolContestEntry as SchoolContestEntryOut,
)

router = APIRouter(prefix="/api/v1/contest", tags=["队伍与竞赛管理 (FR-TEAM/FR-CMP/FR-NC/FR-XCPC, BR-008~010)"])

# 六维能力字段（与 ability 模块保持一致，用于队伍成员能力快照）
DIMENSION_KEYS = [
    "lang_basic",
    "basic_algo",
    "simulation_logic",
    "boundary_handling",
    "knowledge_combo",
    "coding_debug",
]

DIMENSION_LABELS = {
    "lang_basic": "编程语言基础",
    "basic_algo": "基础算法",
    "simulation_logic": "模拟与逻辑实现",
    "boundary_handling": "边界处理",
    "knowledge_combo": "知识点组合应用",
    "coding_debug": "代码实现与调试",
}

ENTRY_STATUS = {"REGISTERED", "WAITLISTED", "PROMOTED", "CONFIRMED", "ABANDONED"}
ADJUST_ACTIONS = {"ADD", "REMOVE", "REPLACE"}
REVIEW_CONCLUSIONS = {"CONFIRMED_VIOLATION", "EXONERATED", "NEED_MORE_EVIDENCE"}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _latest_assessment(db: Session, member_id: int) -> Optional[AbilityAssessment]:
    return (
        db.query(AbilityAssessment)
        .filter(AbilityAssessment.member_id == member_id)
        .order_by(AbilityAssessment.created_at.desc(), AbilityAssessment.id.desc())
        .first()
    )


def _weak_labels(rec: Optional[AbilityAssessment]) -> list:
    if rec is None:
        return []
    raw = json.loads(rec.weak_points_json or "[]")
    return [item.get("dimension_label", "") for item in raw if item.get("dimension_label")]


def _snapshot_out(row: TeamMember) -> TeamMemberSnapshot:
    return TeamMemberSnapshot(
        member_id=row.member_id,
        name=row.name,
        student_no=row.student_no,
        role=row.role,
        overall_score=row.overall_score,
        lang_basic=row.lang_basic,
        basic_algo=row.basic_algo,
        simulation_logic=row.simulation_logic,
        boundary_handling=row.boundary_handling,
        knowledge_combo=row.knowledge_combo,
        coding_debug=row.coding_debug,
        weak_points=json.loads(row.weak_points_json or "[]"),
    )


def _log_out(row: TeamAdjustLog) -> TeamAdjustLogOut:
    return TeamAdjustLogOut(
        id=row.id,
        team_id=row.team_id,
        action=row.action,
        member_id=row.member_id,
        member_name=row.member_name,
        reason=row.reason,
        created_at=row.created_at,
    )


def _team_out(team: Team) -> TeamOut:
    return TeamOut(
        id=team.id,
        name=team.name,
        season=team.season,
        status=team.status,
        leader_member_id=team.leader_member_id,
        # 只展示在队成员，离队历史通过 adjust_logs 追溯（G-01 Append-Only）
        members=[_snapshot_out(row) for row in team.members if row.is_active],
        adjust_logs=[_log_out(row) for row in team.adjust_logs],
    )


def _entry_out(row: SchoolContestEntry) -> SchoolContestEntryOut:
    return SchoolContestEntryOut(
        id=row.id,
        contest_id=row.contest_id,
        member_id=row.member_id,
        member_name=row.member_name,
        student_no=row.student_no,
        prelim_rank=row.prelim_rank,
        prelim_score=row.prelim_score,
        status=row.status,
        auto=row.auto,
        confirm_time=row.confirm_time,
    )


def _anomaly_out(row: Anomaly) -> AnomalyOut:
    return AnomalyOut(
        id=row.id,
        contest_id=row.contest_id,
        member_id=row.member_id,
        member_name=row.member_name,
        evidence_url=row.evidence_url,
        description=row.description,
        status=row.status,
        review_conclusion=row.review_conclusion,
        reviewer=row.reviewer,
        review_time=row.review_time,
    )


def _non_xcpc_out(row: NonXcpcResult) -> NonXcpcResultOut:
    return NonXcpcResultOut(
        id=row.id,
        name=row.name,
        category=row.category,
        member_id=row.member_id,
        member_name=row.member_name,
        award=row.award,
        award_level=row.award_level,
    )


def _xcpc_out(row: XcpcResult) -> XcpcResultOut:
    return XcpcResultOut(
        id=row.id,
        name=row.name,
        round=row.round,
        team_id=row.team_id,
        team_name=row.team.name if row.team is not None else "",
        rank=row.rank,
        solved=row.solved,
        penalty=row.penalty,
        site=row.site,
        award=row.award,
    )


def _create_member_snapshot(db: Session, team: Team, member: Member, role: str) -> TeamMember:
    """建队/入队时冻结成员能力快照，后续能力变化不改写历史（G-01）"""
    latest = _latest_assessment(db, member.id)
    row = TeamMember(
        team_id=team.id,
        member_id=member.id,
        name=member.name,
        student_no=member.student_no,
        role=role,
        weak_points_json="[]",
    )
    if latest is not None:
        row.overall_score = latest.overall_score
        for key in DIMENSION_KEYS:
            setattr(row, key, getattr(latest, key))
        row.weak_points_json = json.dumps(_weak_labels(latest), ensure_ascii=False)
    db.add(row)
    return row


def _get_team(db: Session, team_id: int) -> Team:
    team = db.query(Team).filter(Team.id == team_id).first()
    if team is None:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail="队伍不存在")
    return team


# ==================== FR-TEAM 队伍档案 ====================


@router.get("/teams", response_model=list[TeamOut])
def list_teams(
    season: Optional[str] = None,
    status: Optional[str] = None,
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """FR-TEAM-003：按赛季/状态/关键词查询队伍档案"""
    query = db.query(Team)
    if season:
        query = query.filter(Team.season == season)
    if status:
        query = query.filter(Team.status == status)
    if keyword:
        query = query.filter(Team.name.contains(keyword))
    rows = query.order_by(Team.id.desc()).all()
    return [_team_out(team) for team in rows]


@router.post("/teams", response_model=TeamOut, status_code=http_status.HTTP_201_CREATED)
def create_team(payload: TeamCreate, db: Session = Depends(get_db)):
    """FR-TEAM-001/003：组建正式队伍并留存成员入队能力快照"""
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=http_status.HTTP_400_BAD_REQUEST, detail="队伍名称不能为空")

    member_ids = list(dict.fromkeys(payload.member_ids))
    if not member_ids:
        raise HTTPException(status_code=http_status.HTTP_400_BAD_REQUEST, detail="建队至少需要 1 名成员")

    if payload.leader_member_id is not None and payload.leader_member_id not in member_ids:
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail="队长必须选自本次建队的成员名单",
        )

    members = db.query(Member).filter(Member.id.in_(member_ids)).all()
    if len(members) != len(member_ids):
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail="存在无效的会员 ID")

    for member in members:
        if member.direction != "COMPETITION":
            raise HTTPException(
                status_code=http_status.HTTP_400_BAD_REQUEST,
                detail=f"{member.name} 为非竞赛方向会员，不能进入竞赛队伍",
            )

    team = Team(
        name=name,
        season=payload.season,
        status="ACTIVE",
        leader_member_id=payload.leader_member_id,
    )
    db.add(team)
    db.flush()

    ordered = {member.id: member for member in members}
    for member_id in member_ids:
        member = ordered[member_id]
        role = "LEADER" if member_id == payload.leader_member_id else "MEMBER"
        _create_member_snapshot(db, team, member, role)

    db.add(
        OperationLog(
            module="竞赛管理",
            action="组建队伍",
            target=name,
            detail=f"建队成员 {len(member_ids)} 人，已冻结成员能力快照（FR-TEAM-001）",
            operator="赛事组织人员",
        )
    )
    db.commit()
    db.refresh(team)
    return _team_out(team)


@router.get("/teams/recommend", response_model=list[TeamRecommendCandidate])
def recommend_teams(db: Session = Depends(get_db)):
    """BR-005/FR-TEAM-001/002：基于竞赛会员最新六维能力画像生成能力互补候选组合。

    注意：本路由必须声明在 /teams/{team_id} 之前，否则会被动态路径参数吞掉。
    """
    members = db.query(Member).filter(Member.direction == "COMPETITION").all()

    profiles = []
    for member in members:
        latest = _latest_assessment(db, member.id)
        if latest is None:
            continue
        profiles.append((member, latest))

    if len(profiles) < 2:
        return []

    # 候选池按综合分取前 12 人，避免组合爆炸（C(12,3) = 220）
    profiles.sort(key=lambda item: item[1].overall_score, reverse=True)
    pool = profiles[:12]
    size = 3 if len(pool) >= 3 else 2

    candidates = []
    for group in combinations(pool, size):
        best_per_dim = {}
        for key in DIMENSION_KEYS:
            best_per_dim[key] = max(getattr(rec, key) for _m, rec in group)
        coverage = sum(best_per_dim.values()) / len(DIMENSION_KEYS)

        # 能力互补度：成员各自最强维度的分散程度
        top_keys = []
        for _m, rec in group:
            top_keys.append(max(DIMENSION_KEYS, key=lambda k: getattr(rec, k)))
        diversity = len(set(top_keys)) / len(group)

        score = round(coverage * 0.8 + diversity * 20, 1)

        members_snapshot = []
        for member, rec in group:
            members_snapshot.append(
                TeamMemberSnapshot(
                    member_id=member.id,
                    name=member.name,
                    student_no=member.student_no,
                    role=None,
                    overall_score=rec.overall_score,
                    lang_basic=rec.lang_basic,
                    basic_algo=rec.basic_algo,
                    simulation_logic=rec.simulation_logic,
                    boundary_handling=rec.boundary_handling,
                    knowledge_combo=rec.knowledge_combo,
                    coding_debug=rec.coding_debug,
                    weak_points=_weak_labels(rec),
                )
            )

        group_weak = [
            DIMENSION_LABELS[key] for key in DIMENSION_KEYS if best_per_dim[key] < 70
        ]
        if group_weak:
            suggestion = (
                f"组合内六维最高分已聚合成 {round(coverage, 1)} 分，但「{'、'.join(group_weak)}」"
                "整体仍低于 70 分，建议围绕该项安排专项补强题单。"
            )
        else:
            suggestion = f"三项能力维度覆盖均衡（互补度 {round(diversity * 100, 1)}%），可直接作为区域赛主力候选。"

        candidates.append(
            TeamRecommendCandidate(
                id=None,
                name="+".join(member.name for member, _rec in group),
                complementarity_score=score,
                members=members_snapshot,
                suggestion=suggestion,
            )
        )

    candidates.sort(key=lambda item: item.complementarity_score, reverse=True)
    return candidates[:5]


@router.get("/teams/{team_id}", response_model=TeamOut)
def get_team(team_id: int, db: Session = Depends(get_db)):
    """FR-TEAM-003/BR-008：队伍完整档案（成员快照时间线、调整记录、XCPC 历史成绩）"""
    return _team_out(_get_team(db, team_id))


@router.post("/teams/{team_id}/adjust", response_model=TeamOut)
def adjust_team(team_id: int, payload: TeamAdjustRequest, db: Session = Depends(get_db)):
    """FR-TEAM-004/BR-008：追加队伍成员调整记录，保留历史不改写过往成绩。

    REPLACE 表示该成员被替换离队，替补成员随后通过 ADD 引入，历史快照与成绩不做覆盖。
    """
    team = _get_team(db, team_id)

    action = payload.action
    if action not in ADJUST_ACTIONS:
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail="action 仅支持 ADD | REMOVE | REPLACE",
        )

    member = db.query(Member).filter(Member.id == payload.member_id).first()
    if member is None:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail="会员不存在")

    current = (
        db.query(TeamMember)
        .filter(
            TeamMember.team_id == team.id,
            TeamMember.member_id == member.id,
            TeamMember.is_active.is_(True),
        )
        .first()
    )

    if action == "ADD":
        if current is not None:
            raise HTTPException(status_code=http_status.HTTP_400_BAD_REQUEST, detail="该成员已在当前队伍中")
        if member.direction != "COMPETITION":
            raise HTTPException(
                status_code=http_status.HTTP_400_BAD_REQUEST,
                detail=f"{member.name} 为非竞赛方向会员，不能进入竞赛队伍",
            )
        _create_member_snapshot(db, team, member, "MEMBER")
        detail = f"成员 {member.name} 入队，已追加能力快照"
    else:
        if current is None:
            raise HTTPException(status_code=http_status.HTTP_400_BAD_REQUEST, detail="该成员不在当前队伍中")
        current.is_active = False
        detail = f"成员 {member.name} 离队（{action}），历史成绩与快照保留"

    db.add(
        TeamAdjustLog(
            team_id=team.id,
            action=action,
            member_id=member.id,
            member_name=member.name,
            reason=payload.reason or "",
        )
    )
    db.add(
        OperationLog(
            module="竞赛管理",
            action=f"队伍成员{action}",
            target=f"{team.name}/{member.name}",
            detail=detail,
            operator="赛事组织人员",
        )
    )
    db.commit()
    db.refresh(team)
    return _team_out(team)


# ==================== FR-CMP 校赛管理 ====================


@router.get("/school-contests", response_model=list[SchoolContestOut])
def list_school_contests(db: Session = Depends(get_db)):
    """FR-CMP-001：查询校赛列表"""
    rows = db.query(SchoolContest).order_by(SchoolContest.id.desc()).all()
    return [
        SchoolContestOut(
            id=row.id,
            name=row.name,
            term=row.term,
            round=row.round,
            status=row.status,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.post("/school-contests", response_model=SchoolContestOut, status_code=http_status.HTTP_201_CREATED)
def create_school_contest(payload: SchoolContestCreate, db: Session = Depends(get_db)):
    """FR-CMP-001：创建校赛方案"""
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=http_status.HTTP_400_BAD_REQUEST, detail="校赛名称不能为空")

    contest = SchoolContest(name=name, term=payload.term, round=payload.round, status="PREPARING")
    db.add(contest)
    db.add(
        OperationLog(
            module="竞赛管理",
            action="创建校赛",
            target=name,
            detail=f"赛程：{payload.term or '未填写'} / {payload.round or '未填写'}",
            operator="赛事组织人员",
        )
    )
    db.commit()
    db.refresh(contest)
    return SchoolContestOut(
        id=contest.id,
        name=contest.name,
        term=contest.term,
        round=contest.round,
        status=contest.status,
        created_at=contest.created_at,
    )


def _get_contest(db: Session, contest_id: int) -> SchoolContest:
    contest = db.query(SchoolContest).filter(SchoolContest.id == contest_id).first()
    if contest is None:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail="校赛不存在")
    return contest


@router.get("/school-contests/{contest_id}/entries", response_model=list[SchoolContestEntryOut])
def list_contest_entries(contest_id: int, db: Session = Depends(get_db)):
    """FR-CMP-002/004/006：查询该校赛个人选手报名与晋级/候补状态"""
    _get_contest(db, contest_id)
    rows = (
        db.query(SchoolContestEntry)
        .filter(SchoolContestEntry.contest_id == contest_id)
        # 初赛排名升序，未出排名的排最后
        .order_by(SchoolContestEntry.prelim_rank.is_(None), SchoolContestEntry.prelim_rank, SchoolContestEntry.id)
        .all()
    )
    return [_entry_out(row) for row in rows]


@router.post(
    "/school-contests/{contest_id}/entries",
    response_model=SchoolContestEntryOut,
    status_code=http_status.HTTP_201_CREATED,
)
def create_contest_entry(contest_id: int, payload: SchoolContestEntryCreate, db: Session = Depends(get_db)):
    """FR-CMP-002/004/BR-009：录入校赛个人选手报名或初赛成绩排名（个人制 member_id）"""
    contest = _get_contest(db, contest_id)

    if payload.status not in {"REGISTERED", "WAITLISTED", "PROMOTED"}:
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail="录入阶段 status 仅支持 REGISTERED | WAITLISTED | PROMOTED",
        )

    member = db.query(Member).filter(Member.id == payload.member_id).first()
    if member is None:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail="会员不存在")

    duplicate = (
        db.query(SchoolContestEntry)
        .filter(
            SchoolContestEntry.contest_id == contest.id,
            SchoolContestEntry.member_id == member.id,
        )
        .first()
    )
    if duplicate is not None:
        raise HTTPException(status_code=http_status.HTTP_409_CONFLICT, detail="该选手已在本校赛报名")

    entry = SchoolContestEntry(
        contest_id=contest.id,
        member_id=member.id,
        member_name=member.name,
        student_no=member.student_no,
        prelim_rank=payload.prelim_rank,
        prelim_score=payload.prelim_score,
        status=payload.status,
        auto=False,
    )
    db.add(entry)

    if payload.prelim_rank is not None:
        contest.status = "PRELIM_RANKED"

    db.add(
        OperationLog(
            module="竞赛管理",
            action="录入校赛选手",
            target=f"{contest.name}/{member.name}",
            detail=(
                f"状态:{payload.status} 初赛排名:{payload.prelim_rank if payload.prelim_rank is not None else '未出'}"
                f" 初赛得分:{payload.prelim_score if payload.prelim_score is not None else '未出'}"
            ),
            operator="赛事组织人员",
        )
    )
    db.commit()
    db.refresh(entry)
    return _entry_out(entry)


@router.post("/school-contests/{contest_id}/confirm", response_model=SchoolContestEntryOut)
def confirm_contest_entry(
    contest_id: int, payload: SchoolContestConfirmRequest, db: Session = Depends(get_db)
):
    """FR-CMP-006/007 + BR-009：晋级选手决赛确认；放弃（ABANDONED）或逾期（auto=True）时
    在同一事务内按 prelim_rank 升序从候补池自动递补首位为 PROMOTED 并写操作日志。"""
    contest = _get_contest(db, contest_id)

    entry = (
        db.query(SchoolContestEntry)
        .filter(SchoolContestEntry.id == payload.entry_id, SchoolContestEntry.contest_id == contest.id)
        .first()
    )
    if entry is None:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail="校赛选手条目不存在")

    if entry.status in {"CONFIRMED", "ABANDONED"}:
        raise HTTPException(status_code=http_status.HTTP_400_BAD_REQUEST, detail="该选手已完成确认，禁止重复确认（BR-009）")
    if entry.status != "PROMOTED":
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail="仅已晋级（PROMOTED）选手可执行决赛参赛确认",
        )

    entry.confirm_time = _now()
    entry.auto = payload.auto

    if payload.confirmed:
        entry.status = "CONFIRMED"
        log_detail = f"选手确认参赛（auto={payload.auto}）"
    else:
        # BR-009 统一锁定 ABANDONED，严禁 DECLINED
        entry.status = "ABANDONED"
        log_detail = f"选手放弃参赛，状态锁定 ABANDONED 并触发候补递补（auto={payload.auto}）"

        waitlisted = (
            db.query(SchoolContestEntry)
            .filter(
                SchoolContestEntry.contest_id == contest.id,
                SchoolContestEntry.status == "WAITLISTED",
            )
            .order_by(SchoolContestEntry.prelim_rank.is_(None), SchoolContestEntry.prelim_rank, SchoolContestEntry.id)
            .first()
        )
        if waitlisted is not None:
            waitlisted.status = "PROMOTED"
            # 递补上来的候补选手本身并非逾期未确认，auto 固定为 False;
            # auto=True 仅标记原晋级选手的逾期自动处理（BR-009）
            waitlisted.auto = False
            db.add(
                OperationLog(
                    module="竞赛管理",
                    action="校赛候补递补",
                    target=f"{contest.name}/{waitlisted.member_name}",
                    detail=(
                        f"原晋级选手 {entry.member_name} 放弃参赛，候补池首位 "
                        f"{waitlisted.member_name}（初赛排名 {waitlisted.prelim_rank}）自动递补为 PROMOTED（BR-009）"
                    ),
                    operator="系统事务",
                )
            )

    db.add(
        OperationLog(
            module="竞赛管理",
            action="校赛决赛确认",
            target=f"{contest.name}/{entry.member_name}",
            detail=log_detail,
            operator="赛事组织人员",
        )
    )

    # 全部晋级名额处理完毕后收口赛程状态
    pending = (
        db.query(SchoolContestEntry)
        .filter(SchoolContestEntry.contest_id == contest.id, SchoolContestEntry.status == "PROMOTED")
        .count()
    )
    if pending == 0:
        contest.status = "FINAL_CONFIRMED"

    db.commit()
    db.refresh(entry)
    return _entry_out(entry)


# ==================== FR-CMP-005 线上初赛异常核查（BR-010） ====================


@router.get("/school-contests/{contest_id}/anomalies", response_model=list[AnomalyOut])
def list_anomalies(contest_id: int, db: Session = Depends(get_db)):
    """FR-CMP-005/BR-010：查询异常行为核查材料，仅展示原始材料与人工结论"""
    _get_contest(db, contest_id)
    rows = (
        db.query(Anomaly)
        .filter(Anomaly.contest_id == contest_id)
        .order_by(Anomaly.id.desc())
        .all()
    )
    return [_anomaly_out(row) for row in rows]


@router.post(
    "/school-contests/{contest_id}/anomalies",
    response_model=AnomalyOut,
    status_code=http_status.HTTP_201_CREATED,
)
def create_anomaly(contest_id: int, payload: AnomalyCreate, db: Session = Depends(get_db)):
    """FR-CMP-005/BR-010：登记线上初赛异常材料，初始状态固定 PENDING_REVIEW，严禁自动判作弊"""
    contest = _get_contest(db, contest_id)

    member = db.query(Member).filter(Member.id == payload.member_id).first()
    if member is None:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail="会员不存在")

    anomaly = Anomaly(
        contest_id=contest.id,
        member_id=member.id,
        member_name=member.name,
        evidence_url=payload.evidence_url,
        description=payload.description,
        status="PENDING_REVIEW",
    )
    db.add(anomaly)
    db.add(
        OperationLog(
            module="竞赛管理",
            action="登记异常核查材料",
            target=f"{contest.name}/{member.name}",
            detail=f"材料状态固定 PENDING_REVIEW，等待人工复核（BR-010）：{payload.evidence_url}",
            operator="赛事组织人员",
        )
    )
    db.commit()
    db.refresh(anomaly)
    return _anomaly_out(anomaly)


@router.put("/school-contests/{contest_id}/anomalies/{anomaly_id}/review", response_model=AnomalyOut)
def review_anomaly(
    contest_id: int, anomaly_id: int, payload: AnomalyReviewRequest, db: Session = Depends(get_db)
):
    """FR-CMP-005/BR-010：人工复核写入三值结论，不覆盖原始材料、不自动 DQ"""
    _get_contest(db, contest_id)

    if payload.review_conclusion not in REVIEW_CONCLUSIONS:
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail="review_conclusion 仅支持 CONFIRMED_VIOLATION | EXONERATED | NEED_MORE_EVIDENCE",
        )

    anomaly = (
        db.query(Anomaly)
        .filter(Anomaly.id == anomaly_id, Anomaly.contest_id == contest_id)
        .first()
    )
    if anomaly is None:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail="异常记录不存在")

    # 仅追加复核字段，evidence_url / description 原始材料保持不变（BR-010）
    anomaly.review_conclusion = payload.review_conclusion
    anomaly.reviewer = payload.reviewer
    anomaly.review_time = _now()
    # 需补充证据时保持“待人工复核”，前端仍可发起二次复核（BR-010）
    if payload.review_conclusion == "NEED_MORE_EVIDENCE":
        anomaly.status = "PENDING_REVIEW"
    else:
        anomaly.status = "REVIEWED"

    db.add(
        OperationLog(
            module="竞赛管理",
            action="异常人工复核",
            target=f"异常记录#{anomaly.id}/{anomaly.member_name}",
            detail=f"复核人:{payload.reviewer} 结论:{payload.review_conclusion}（人工裁决，未自动取消成绩）",
            operator="赛事组织人员",
        )
    )
    db.commit()
    db.refresh(anomaly)
    return _anomaly_out(anomaly)


# ==================== FR-NC 非 XCPC 个人赛事 ====================


@router.get("/non-xcpc", response_model=list[NonXcpcResultOut])
def list_non_xcpc(db: Session = Depends(get_db)):
    """FR-NC-001/002：查询非 XCPC 赛事个人获奖归档"""
    rows = db.query(NonXcpcResult).order_by(NonXcpcResult.id.desc()).all()
    return [_non_xcpc_out(row) for row in rows]


@router.post("/non-xcpc", response_model=NonXcpcResultOut, status_code=http_status.HTTP_201_CREATED)
def create_non_xcpc(payload: NonXcpcResultCreate, db: Session = Depends(get_db)):
    """FR-NC-001/002/BR-008：登记非 XCPC 个人获奖记录（个人制挂 member_id）"""
    member = db.query(Member).filter(Member.id == payload.member_id).first()
    if member is None:
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail="会员不存在")

    row = NonXcpcResult(
        name=payload.name,
        category=payload.category,
        member_id=member.id,
        member_name=member.name,
        award=payload.award,
        award_level=payload.award_level,
    )
    db.add(row)
    db.add(
        OperationLog(
            module="竞赛管理",
            action="登记非XCPC成绩",
            target=f"{payload.category}/{member.name}",
            detail=f"{payload.name} 奖项:{payload.award or '未填写'} 等级:{payload.award_level or '未填写'}",
            operator="赛事组织人员",
        )
    )
    db.commit()
    db.refresh(row)
    return _non_xcpc_out(row)


# ==================== FR-XCPC 队伍赛事 ====================


@router.get("/xcpc", response_model=list[XcpcResultOut])
def list_xcpc(db: Session = Depends(get_db)):
    """FR-XCPC-001..004/BR-008：查询 XCPC 预选赛与正赛队伍成绩"""
    rows = db.query(XcpcResult).order_by(XcpcResult.id.desc()).all()
    return [_xcpc_out(row) for row in rows]


@router.post("/xcpc", response_model=XcpcResultOut, status_code=http_status.HTTP_201_CREATED)
def create_xcpc(payload: XcpcResultCreate, db: Session = Depends(get_db)):
    """FR-XCPC-001..004/BR-008：录入 XCPC 成绩，team_id 必须关联有效队伍档案"""
    team = db.query(Team).filter(Team.id == payload.team_id).first()
    if team is None:
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail="XCPC 赛事成绩必须关联有效队伍档案（BR-008）",
        )

    row = XcpcResult(
        name=payload.name,
        round=payload.round,
        team_id=team.id,
        site=payload.site,
        rank=payload.rank,
        solved=payload.solved,
        penalty=payload.penalty,
        award=payload.award,
    )
    db.add(row)
    db.add(
        OperationLog(
            module="竞赛管理",
            action="录入XCPC成绩",
            target=f"{payload.name}/{team.name}",
            detail=(
                f"赛站:{payload.site or '未填写'} 排名:{payload.rank if payload.rank is not None else '未出'} "
                f"过题:{payload.solved if payload.solved is not None else '未填写'} 奖项:{payload.award or '无'}"
            ),
            operator="赛事组织人员",
        )
    )
    db.commit()
    db.refresh(row)
    return _xcpc_out(row)

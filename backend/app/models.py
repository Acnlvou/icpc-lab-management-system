from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Table,
    Text,
)
from sqlalchemy.orm import relationship

from app.database import Base

# 题目-知识点/能力标签 多对多中间表 (BR-006)
problem_tag_rel = Table(
    "problem_tag_rel",
    Base.metadata,
    Column("problem_id", Integer, ForeignKey("problems.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", Integer, ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class Member(Base):
    __tablename__ = "members"

    id = Column(Integer, primary_key=True, index=True)
    student_no = Column(String(32), unique=True, nullable=False, index=True)
    name = Column(String(64), nullable=False)
    major = Column(String(64), nullable=False, default="软件工程")
    grade = Column(String(32), nullable=False, default="2024级")
    contact = Column(String(64), nullable=False, default="")
    department = Column(String(64), nullable=False, default="竞赛部")
    # 会员资格阶段: CANDIDATE | FORMAL | EXITED (BR-001/002)
    stage = Column(String(32), nullable=False, default="CANDIDATE")
    # 会员职责方向: COMPETITION | NON_COMPETITION | UNDECIDED (BR-002)
    direction = Column(String(32), nullable=False, default="UNDECIDED")
    # 管理状态: ACTIVE | OBSERVATION | DISMISSAL_PENDING | DISMISSED | WITHDRAWN (BR-003)
    status = Column(String(32), nullable=False, default="ACTIVE")
    consecutive_failures = Column(Integer, nullable=False, default=0)
    experience = Column(Text, nullable=False, default="")
    joined_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    assessments = relationship(
        "MemberAssessment", back_populates="member", cascade="all, delete-orphan"
    )
    positions = relationship(
        "OrgPosition", back_populates="member", cascade="all, delete-orphan"
    )
    rewards = relationship(
        "RewardPunishment", back_populates="member", cascade="all, delete-orphan"
    )
    ability_assessments = relationship(
        "AbilityAssessment", back_populates="member", cascade="all, delete-orphan"
    )


class MembershipApplication(Base):
    __tablename__ = "membership_applications"

    id = Column(Integer, primary_key=True, index=True)
    student_no = Column(String(32), nullable=False, index=True)
    name = Column(String(64), nullable=False)
    major = Column(String(64), nullable=False, default="软件工程")
    grade = Column(String(32), nullable=False, default="2024级")
    contact = Column(String(64), nullable=False, default="")
    target_direction = Column(String(32), nullable=False, default="COMPETITION")
    experience = Column(Text, nullable=False, default="")
    # PENDING | APPROVED | REJECTED
    status = Column(String(32), nullable=False, default="PENDING")
    interview_note = Column(Text, nullable=False, default="")
    review_note = Column(Text, nullable=False, default="")
    member_id = Column(Integer, ForeignKey("members.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    reviewed_at = Column(DateTime, nullable=True)


class MemberAssessment(Base):
    __tablename__ = "member_assessments"

    id = Column(Integer, primary_key=True, index=True)
    member_id = Column(Integer, ForeignKey("members.id", ondelete="CASCADE"), nullable=False, index=True)
    cycle = Column(String(64), nullable=False)
    direction = Column(String(32), nullable=False)
    score = Column(Float, nullable=False)
    passed = Column(Boolean, nullable=False, default=True)
    metrics_json = Column(Text, nullable=False, default="{}")
    comment = Column(Text, nullable=False, default="")
    resulting_status = Column(String(32), nullable=False, default="ACTIVE")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    member = relationship("Member", back_populates="assessments")


class OrgPosition(Base):
    __tablename__ = "org_positions"

    id = Column(Integer, primary_key=True, index=True)
    member_id = Column(Integer, ForeignKey("members.id", ondelete="CASCADE"), nullable=False, index=True)
    department = Column(String(64), nullable=False)
    title = Column(String(64), nullable=False)  # 会长/副会长/部长/副部长/干事
    term = Column(String(64), nullable=False)
    is_current = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    member = relationship("Member", back_populates="positions")


class RewardPunishment(Base):
    __tablename__ = "rewards_punishments"

    id = Column(Integer, primary_key=True, index=True)
    member_id = Column(Integer, ForeignKey("members.id", ondelete="CASCADE"), nullable=False, index=True)
    # EXCELLENT_MEMBER | EXCELLENT_STAFF | REWARD | WARNING | CRITICISM | SUSPENSION
    record_type = Column(String(32), nullable=False)
    title = Column(String(128), nullable=False)
    reason = Column(Text, nullable=False, default="")
    is_public = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    member = relationship("Member", back_populates="rewards")


class Tag(Base):
    __tablename__ = "tags"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(64), unique=True, nullable=False, index=True)
    # KNOWLEDGE (算法知识点) | ABILITY (实现能力标签，如模拟/边界处理)
    category = Column(String(32), nullable=False, default="KNOWLEDGE")
    description = Column(Text, nullable=False, default="")

    problems = relationship("Problem", secondary=problem_tag_rel, back_populates="tags")


class Problem(Base):
    __tablename__ = "problems"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(64), unique=True, nullable=False, index=True)
    title = Column(String(160), nullable=False)
    statement = Column(Text, nullable=False, default="")
    sample_input = Column(Text, nullable=False, default="")
    sample_output = Column(Text, nullable=False, default="")
    source = Column(String(64), nullable=False, default="校内题库")
    external_url = Column(String(255), nullable=False, default="")
    # 入门 | 普及 | 提高 | 省选 | NOI (与知识点分离维护 BR-006)
    difficulty = Column(String(32), nullable=False, default="普及")
    status = Column(String(32), nullable=False, default="ACTIVE")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    tags = relationship("Tag", secondary=problem_tag_rel, back_populates="problems")
    solutions = relationship(
        "ProblemSolution", back_populates="problem", cascade="all, delete-orphan"
    )
    list_items = relationship(
        "ProblemListItem", back_populates="problem", cascade="all, delete-orphan"
    )


class ProblemSolution(Base):
    __tablename__ = "problem_solutions"

    id = Column(Integer, primary_key=True, index=True)
    problem_id = Column(Integer, ForeignKey("problems.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(160), nullable=False)
    author_name = Column(String(64), nullable=False, default="题库组")
    idea = Column(Text, nullable=False)
    code = Column(Text, nullable=False, default="")
    language = Column(String(32), nullable=False, default="C++17")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    problem = relationship("Problem", back_populates="solutions")


class ProblemList(Base):
    __tablename__ = "problem_lists"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(160), nullable=False)
    theme = Column(String(64), nullable=False, default="专题强化")
    target_stage = Column(String(64), nullable=False, default="日常训练")
    # 关联能力评估薄弱维度：lang_basic / basic_algo / simulation_logic / boundary_handling / knowledge_combo / coding_debug
    target_dimension = Column(String(64), nullable=False, default="")
    description = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    items = relationship(
        "ProblemListItem",
        back_populates="problem_list",
        cascade="all, delete-orphan",
        order_by="ProblemListItem.sort_order",
    )


class ProblemListItem(Base):
    __tablename__ = "problem_list_items"

    id = Column(Integer, primary_key=True, index=True)
    problem_list_id = Column(Integer, ForeignKey("problem_lists.id", ondelete="CASCADE"), nullable=False)
    problem_id = Column(Integer, ForeignKey("problems.id", ondelete="CASCADE"), nullable=False)
    sort_order = Column(Integer, nullable=False, default=1)

    problem_list = relationship("ProblemList", back_populates="items")
    problem = relationship("Problem", back_populates="list_items")


class AbilityAssessment(Base):
    """个人能力评估（独立于会员考核，面向竞赛会员 BR-005）"""

    __tablename__ = "ability_assessments"

    id = Column(Integer, primary_key=True, index=True)
    member_id = Column(Integer, ForeignKey("members.id", ondelete="CASCADE"), nullable=False, index=True)
    assessment_name = Column(String(128), nullable=False)
    cycle = Column(String(64), nullable=False)
    lang_basic = Column(Integer, nullable=False)
    basic_algo = Column(Integer, nullable=False)
    simulation_logic = Column(Integer, nullable=False)
    boundary_handling = Column(Integer, nullable=False)
    knowledge_combo = Column(Integer, nullable=False)
    coding_debug = Column(Integer, nullable=False)
    overall_score = Column(Float, nullable=False)
    weak_points_json = Column(Text, nullable=False, default="[]")
    summary = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    member = relationship("Member", back_populates="ability_assessments")


class Announcement(Base):
    __tablename__ = "announcements"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(160), nullable=False)
    category = Column(String(32), nullable=False, default="协会事务")
    audience = Column(String(64), nullable=False, default="全体会员")
    content = Column(Text, nullable=False)
    publisher = Column(String(64), nullable=False, default="协会秘书处")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class OperationLog(Base):
    __tablename__ = "operation_logs"

    id = Column(Integer, primary_key=True, index=True)
    module = Column(String(64), nullable=False)
    action = Column(String(64), nullable=False)
    target = Column(String(128), nullable=False)
    detail = Column(Text, nullable=False, default="")
    operator = Column(String(64), nullable=False, default="协会工作人员")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


# ==================== Sprint 4: 队伍与竞赛管理 (FR-TEAM / FR-CMP / FR-NC / FR-XCPC) ====================


class Team(Base):
    """队伍档案（BR-008：队伍为 XCPC 与暑期集训的唯一关联主体，严禁物理删除）"""

    __tablename__ = "teams"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(128), nullable=False)
    season = Column(String(64), nullable=True)
    # ACTIVE | ARCHIVED（归档仅变更状态，不做物理删除）
    status = Column(String(32), nullable=False, default="ACTIVE")
    leader_member_id = Column(
        Integer, ForeignKey("members.id", ondelete="SET NULL"), nullable=True
    )
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    members = relationship(
        "TeamMember",
        back_populates="team",
        cascade="all, delete-orphan",
        order_by="TeamMember.id",
    )
    adjust_logs = relationship(
        "TeamAdjustLog",
        back_populates="team",
        cascade="all, delete-orphan",
        order_by="TeamAdjustLog.id",
    )


class TeamMember(Base):
    """队伍成员能力快照（建队/入队时冻结，会员后续能力变化不改写历史快照 G-01）"""

    __tablename__ = "team_members"

    id = Column(Integer, primary_key=True, index=True)
    team_id = Column(Integer, ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True)
    member_id = Column(Integer, ForeignKey("members.id", ondelete="SET NULL"), nullable=True, index=True)
    name = Column(String(64), nullable=False)
    student_no = Column(String(32), nullable=False, default="")
    role = Column(String(32), nullable=True)
    overall_score = Column(Float, nullable=True)
    lang_basic = Column(Integer, nullable=True)
    basic_algo = Column(Integer, nullable=True)
    simulation_logic = Column(Integer, nullable=True)
    boundary_handling = Column(Integer, nullable=True)
    knowledge_combo = Column(Integer, nullable=True)
    coding_debug = Column(Integer, nullable=True)
    weak_points_json = Column(Text, nullable=False, default="[]")
    # 是否在队：离队只置 False 并追加日志，保留历史
    is_active = Column(Boolean, nullable=False, default=True)
    joined_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    team = relationship("Team", back_populates="members")


class TeamAdjustLog(Base):
    """队伍成员调整流水（Append-Only，G-01/BR-008）"""

    __tablename__ = "team_adjust_logs"

    id = Column(Integer, primary_key=True, index=True)
    team_id = Column(Integer, ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True)
    action = Column(String(32), nullable=False)  # ADD | REMOVE | REPLACE
    member_id = Column(Integer, nullable=False)
    member_name = Column(String(64), nullable=True)
    reason = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    team = relationship("Team", back_populates="adjust_logs")


class SchoolContest(Base):
    """校赛方案（个人选手制，BR-009）"""

    __tablename__ = "school_contests"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(160), nullable=False)
    term = Column(String(64), nullable=True)
    round = Column(String(64), nullable=True)
    # PREPARING | PRELIM_RANKED | FINAL_CONFIRMED
    status = Column(String(32), nullable=False, default="PREPARING")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    entries = relationship(
        "SchoolContestEntry",
        back_populates="contest",
        cascade="all, delete-orphan",
        order_by="SchoolContestEntry.id",
    )


class SchoolContestEntry(Base):
    """校赛个人选手条目（状态机：REGISTERED → PROMOTED → CONFIRMED / ABANDONED，候补池 WAITLISTED）"""

    __tablename__ = "school_contest_entries"

    id = Column(Integer, primary_key=True, index=True)
    contest_id = Column(
        Integer, ForeignKey("school_contests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    member_id = Column(Integer, ForeignKey("members.id", ondelete="SET NULL"), nullable=True, index=True)
    member_name = Column(String(64), nullable=False)
    student_no = Column(String(32), nullable=False, default="")
    prelim_rank = Column(Integer, nullable=True)
    prelim_score = Column(Float, nullable=True)
    # REGISTERED | WAITLISTED | PROMOTED | CONFIRMED | ABANDONED（严禁使用 DECLINED，BR-009）
    status = Column(String(32), nullable=False, default="REGISTERED")
    # 是否为逾期自动确认/递补（BR-009 逾期须标记 auto=True）
    auto = Column(Boolean, nullable=False, default=False)
    confirm_time = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    contest = relationship("SchoolContest", back_populates="entries")


class Anomaly(Base):
    """线上初赛异常行为核查材料（初始 PENDING_REVIEW，仅人工复核，BR-010）"""

    __tablename__ = "contest_anomalies"

    id = Column(Integer, primary_key=True, index=True)
    contest_id = Column(
        Integer, ForeignKey("school_contests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    member_id = Column(Integer, ForeignKey("members.id", ondelete="SET NULL"), nullable=True, index=True)
    member_name = Column(String(64), nullable=False)
    evidence_url = Column(String(255), nullable=False)
    description = Column(Text, nullable=False)
    status = Column(String(32), nullable=False, default="PENDING_REVIEW")
    # CONFIRMED_VIOLATION | EXONERATED | NEED_MORE_EVIDENCE
    review_conclusion = Column(String(64), nullable=True)
    reviewer = Column(String(64), nullable=True)
    review_time = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class NonXcpcResult(Base):
    """非 XCPC 赛事个人成绩归档（蓝桥杯/天梯赛/码蹄杯/百度之星，个人制 member_id，BR-008）"""

    __tablename__ = "non_xcpc_results"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(160), nullable=False)
    category = Column(String(64), nullable=False)
    member_id = Column(Integer, ForeignKey("members.id", ondelete="SET NULL"), nullable=True, index=True)
    member_name = Column(String(64), nullable=False)
    award = Column(String(64), nullable=True)
    award_level = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class XcpcResult(Base):
    """XCPC 网络预选赛/正赛队伍成绩（team_id 非空必填，BR-008）"""

    __tablename__ = "xcpc_results"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(160), nullable=False)
    round = Column(String(64), nullable=True)
    team_id = Column(Integer, ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True)
    site = Column(String(64), nullable=True)
    rank = Column(Integer, nullable=True)
    solved = Column(Integer, nullable=True)
    penalty = Column(Integer, nullable=True)
    award = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    team = relationship("Team")

# ==================== Sprint 3: 训练与集训管理 (FR-TRN / FR-WIN / FR-SUM, BR-007/008) ====================


class TrainingPlan(Base):
    """训练计划（整体节奏 + 个人补强，个人计划留存最近一次能力评估快照 BR-007）"""

    __tablename__ = "training_plans"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(160), nullable=False)
    # OVERALL | PERSONAL
    plan_type = Column(String(32), nullable=False, default="OVERALL")
    member_id = Column(Integer, ForeignKey("members.id", ondelete="SET NULL"), nullable=True, index=True)
    cycle = Column(String(64), nullable=True)
    source_assessment_id = Column(
        Integer, ForeignKey("ability_assessments.id", ondelete="SET NULL"), nullable=True, index=True
    )
    weak_points_snapshot_json = Column(Text, nullable=False, default="[]")
    problem_list_id = Column(
        Integer, ForeignKey("problem_lists.id", ondelete="SET NULL"), nullable=True, index=True
    )
    target_dimension = Column(String(64), nullable=True)
    status = Column(String(32), nullable=False, default="ACTIVE")
    description = Column(Text, nullable=False, default="")
    start_date = Column(String(32), nullable=True)
    end_date = Column(String(32), nullable=True)
    created_at = Column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), nullable=False
    )

    member = relationship("Member")
    problem_list = relationship("ProblemList")
    tasks = relationship(
        "TrainingTask",
        back_populates="plan",
        cascade="all, delete-orphan",
        order_by="TrainingTask.id",
    )


class TrainingTask(Base):
    """训练任务与周打卡考勤（FR-TRN-003~006）"""

    __tablename__ = "training_tasks"

    id = Column(Integer, primary_key=True, index=True)
    plan_id = Column(Integer, ForeignKey("training_plans.id", ondelete="CASCADE"), nullable=True, index=True)
    title = Column(String(160), nullable=False)
    week = Column(String(64), nullable=True)
    problem_list_id = Column(
        Integer, ForeignKey("problem_lists.id", ondelete="SET NULL"), nullable=True, index=True
    )
    member_id = Column(Integer, ForeignKey("members.id", ondelete="SET NULL"), nullable=True, index=True)
    # PENDING | IN_PROGRESS | DONE
    status = Column(String(32), nullable=False, default="PENDING")
    # PRESENT | LATE | ABSENT
    attendance = Column(String(32), nullable=True)
    solved_count = Column(Integer, nullable=False, default=0)
    total_count = Column(Integer, nullable=False, default=0)
    deadline = Column(String(32), nullable=True)
    remark = Column(Text, nullable=False, default="")
    created_at = Column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), nullable=False
    )

    plan = relationship("TrainingPlan", back_populates="tasks")
    member = relationship("Member")
    problem_list = relationship("ProblemList")


class TrainingCamp(Base):
    """寒暑假集训计划（WINTER | SUMMER；暑期集训按 BR-008 须关联非空 team_id）"""

    __tablename__ = "training_camps"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(160), nullable=False)
    # WINTER | SUMMER
    camp_type = Column(String(32), nullable=False, default="WINTER")
    term = Column(String(64), nullable=True)
    # #2 teams 表合入前暂建可空整型列，由业务层强校验 SUMMER 必填正整数（BR-008）
    team_id = Column(Integer, nullable=True, index=True)
    team_name = Column(String(128), nullable=True)
    location = Column(String(128), nullable=True)
    start_date = Column(String(32), nullable=True)
    end_date = Column(String(32), nullable=True)
    status = Column(String(32), nullable=False, default="ACTIVE")
    summary = Column(Text, nullable=True)
    created_at = Column(
        DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), nullable=False
    )

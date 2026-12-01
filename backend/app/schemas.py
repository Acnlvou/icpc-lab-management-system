from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

# ==================== 协会管理 Schemas ====================

class ApplicationCreate(BaseModel):
    student_no: str = Field(..., min_length=3, max_length=32)
    name: str = Field(..., min_length=1, max_length=64)
    major: str = Field(default="软件工程", max_length=64)
    grade: str = Field(default="2024级", max_length=32)
    contact: str = Field(default="", max_length=64)
    target_direction: str = Field(default="COMPETITION")
    experience: str = Field(default="")


class ApplicationReview(BaseModel):
    approved: bool
    interview_note: str = Field(default="")
    review_note: str = Field(default="")
    department: str = Field(default="竞赛部")


class ApplicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    student_no: str
    name: str
    major: str
    grade: str
    contact: str
    target_direction: str
    experience: str
    status: str
    interview_note: str
    review_note: str
    member_id: Optional[int] = None
    created_at: datetime
    reviewed_at: Optional[datetime] = None


class MemberCreate(BaseModel):
    student_no: str = Field(..., min_length=3, max_length=32)
    name: str = Field(..., min_length=1, max_length=64)
    major: str = Field(default="软件工程", max_length=64)
    grade: str = Field(default="2024级", max_length=32)
    contact: str = Field(default="", max_length=64)
    department: str = Field(default="竞赛部", max_length=64)
    stage: str = Field(default="CANDIDATE")
    direction: str = Field(default="UNDECIDED")
    experience: str = Field(default="")


class MemberUpdate(BaseModel):
    name: Optional[str] = None
    major: Optional[str] = None
    grade: Optional[str] = None
    contact: Optional[str] = None
    department: Optional[str] = None
    direction: Optional[str] = None
    experience: Optional[str] = None


class MemberPromote(BaseModel):
    direction: str = Field(..., description="COMPETITION 或 NON_COMPETITION")
    department: str = Field(default="竞赛部")
    note: str = Field(default="通过入会考核，正式转正")


class MemberStatusChange(BaseModel):
    status: str = Field(..., description="ACTIVE | OBSERVATION | DISMISSAL_PENDING | DISMISSED | WITHDRAWN")
    reason: str = Field(..., min_length=1)


class MemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    student_no: str
    name: str
    major: str
    grade: str
    contact: str
    department: str
    stage: str
    direction: str
    status: str
    consecutive_failures: int
    experience: str
    joined_at: datetime


class MemberAssessmentCreate(BaseModel):
    member_id: int
    cycle: str = Field(..., min_length=1, max_length=64)
    score: float = Field(..., ge=0, le=100)
    passed: bool
    metrics: dict[str, Any] = Field(default_factory=dict)
    comment: str = Field(default="")


class MemberAssessmentOut(BaseModel):
    id: int
    member_id: int
    member_name: str
    student_no: str
    cycle: str
    direction: str
    score: float
    passed: bool
    metrics: dict[str, Any]
    comment: str
    resulting_status: str
    created_at: datetime


class OrgPositionCreate(BaseModel):
    member_id: int
    department: str
    title: str
    term: str
    is_current: bool = True


class OrgPositionOut(BaseModel):
    id: int
    member_id: int
    member_name: str
    department: str
    title: str
    term: str
    is_current: bool
    created_at: datetime


class RewardCreate(BaseModel):
    member_id: int
    record_type: str
    title: str
    reason: str = ""
    is_public: bool = True


class RewardOut(BaseModel):
    id: int
    member_id: int
    member_name: str
    record_type: str
    title: str
    reason: str
    is_public: bool
    created_at: datetime


# ==================== 题库管理 Schemas ====================

class TagCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    category: str = Field(default="KNOWLEDGE")  # KNOWLEDGE | ABILITY
    description: str = Field(default="")


class TagOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    category: str
    description: str
    problem_count: int = 0


class ProblemSolutionCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    author_name: str = Field(default="题库组", max_length=64)
    idea: str = Field(..., min_length=1)
    code: str = Field(default="")
    language: str = Field(default="C++17", max_length=32)


class ProblemSolutionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    problem_id: int
    title: str
    author_name: str
    idea: str
    code: str
    language: str
    created_at: datetime


class ProblemCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=64)
    title: str = Field(..., min_length=1, max_length=160)
    statement: str = Field(default="")
    sample_input: str = Field(default="")
    sample_output: str = Field(default="")
    source: str = Field(default="校内题库", max_length=64)
    external_url: str = Field(default="", max_length=255)
    difficulty: str = Field(default="普及")
    status: str = Field(default="ACTIVE")
    tag_ids: list[int] = Field(default_factory=list)


class ProblemUpdate(BaseModel):
    title: Optional[str] = None
    statement: Optional[str] = None
    sample_input: Optional[str] = None
    sample_output: Optional[str] = None
    source: Optional[str] = None
    external_url: Optional[str] = None
    difficulty: Optional[str] = None
    status: Optional[str] = None
    tag_ids: Optional[list[int]] = None


class ProblemBriefOut(BaseModel):
    id: int
    code: str
    title: str
    source: str
    external_url: str
    difficulty: str
    status: str
    tags: list[TagOut]
    solution_count: int
    created_at: datetime


class ProblemDetailOut(ProblemBriefOut):
    statement: str
    sample_input: str
    sample_output: str
    solutions: list[ProblemSolutionOut]


class ProblemListCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    theme: str = Field(default="专题强化")
    target_stage: str = Field(default="日常训练")
    target_dimension: str = Field(default="")
    description: str = Field(default="")
    problem_ids: list[int] = Field(default_factory=list)


class ProblemListItemOut(BaseModel):
    sort_order: int
    problem_id: int
    code: str
    title: str
    difficulty: str
    source: str


class ProblemListOut(BaseModel):
    id: int
    title: str
    theme: str
    target_stage: str
    target_dimension: str
    description: str
    created_at: datetime
    items: list[ProblemListItemOut]


# ==================== 个人能力评估 Schemas ====================

class AbilityAssessmentCreate(BaseModel):
    member_id: int
    assessment_name: str = Field(..., min_length=1, max_length=128)
    cycle: str = Field(..., min_length=1, max_length=64)
    lang_basic: int = Field(..., ge=0, le=100)
    basic_algo: int = Field(..., ge=0, le=100)
    simulation_logic: int = Field(..., ge=0, le=100)
    boundary_handling: int = Field(..., ge=0, le=100)
    knowledge_combo: int = Field(..., ge=0, le=100)
    coding_debug: int = Field(..., ge=0, le=100)
    summary: str = Field(default="")


class WeakPointOut(BaseModel):
    dimension_key: str
    dimension_label: str
    score: int
    level: str
    suggestion: str


class AbilityAssessmentOut(BaseModel):
    id: int
    member_id: int
    member_name: str
    student_no: str
    assessment_name: str
    cycle: str
    lang_basic: int
    basic_algo: int
    simulation_logic: int
    boundary_handling: int
    knowledge_combo: int
    coding_debug: int
    overall_score: float
    weak_points: list[WeakPointOut]
    summary: str
    created_at: datetime


# ==================== 系统辅助 Schemas ====================

class AnnouncementCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    category: str = Field(default="协会事务")
    audience: str = Field(default="全体会员")
    content: str = Field(..., min_length=1)
    publisher: str = Field(default="协会秘书处")


class AnnouncementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    category: str
    audience: str
    content: str
    publisher: str
    created_at: datetime


# ==================== Sprint 4: 队伍与竞赛 Schemas（严格对齐 .spec/api.spec.yaml） ====================


class TeamMemberSnapshot(BaseModel):
    member_id: Optional[int] = None
    name: str
    student_no: str = ""
    role: Optional[str] = None
    overall_score: Optional[float] = None
    lang_basic: Optional[float] = None
    basic_algo: Optional[float] = None
    simulation_logic: Optional[float] = None
    boundary_handling: Optional[float] = None
    knowledge_combo: Optional[float] = None
    coding_debug: Optional[float] = None
    weak_points: list[str] = Field(default_factory=list)


class TeamAdjustLogOut(BaseModel):
    id: int
    team_id: int
    action: str
    member_id: int
    member_name: Optional[str] = None
    reason: Optional[str] = None
    created_at: datetime


class TeamCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    season: Optional[str] = None
    leader_member_id: Optional[int] = None
    member_ids: list[int] = Field(..., description="建队成员，成员能力快照在此时冻结")


class TeamAdjustRequest(BaseModel):
    action: str = Field(..., description="ADD | REMOVE | REPLACE")
    member_id: int
    reason: Optional[str] = None


class TeamOut(BaseModel):
    id: int
    name: str
    season: Optional[str] = None
    status: str
    leader_member_id: Optional[int] = None
    members: list[TeamMemberSnapshot] = Field(default_factory=list)
    adjust_logs: list[TeamAdjustLogOut] = Field(default_factory=list)


class TeamRecommendCandidate(BaseModel):
    id: Optional[int] = None
    name: str
    complementarity_score: float
    members: list[TeamMemberSnapshot] = Field(default_factory=list)
    suggestion: Optional[str] = None


class SchoolContestCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    term: Optional[str] = None
    round: Optional[str] = None


class SchoolContestOut(BaseModel):
    id: int
    name: str
    term: Optional[str] = None
    round: Optional[str] = None
    status: str
    created_at: datetime


class SchoolContestEntryCreate(BaseModel):
    member_id: int
    prelim_rank: Optional[int] = None
    prelim_score: Optional[float] = None
    status: str = Field(default="REGISTERED", description="REGISTERED | WAITLISTED | PROMOTED")


class SchoolContestConfirmRequest(BaseModel):
    entry_id: int
    confirmed: bool
    auto: bool = False


class SchoolContestEntry(BaseModel):
    id: int
    contest_id: int
    member_id: Optional[int] = None
    member_name: str
    student_no: str = ""
    prelim_rank: Optional[int] = None
    prelim_score: Optional[float] = None
    status: str
    auto: bool = False
    confirm_time: Optional[datetime] = None


class AnomalyCreate(BaseModel):
    member_id: int
    evidence_url: str = Field(..., min_length=1, max_length=255)
    description: str = Field(..., min_length=1)


class AnomalyReviewRequest(BaseModel):
    review_conclusion: str = Field(
        ..., description="CONFIRMED_VIOLATION | EXONERATED | NEED_MORE_EVIDENCE"
    )
    reviewer: str = Field(..., min_length=1, max_length=64)


class AnomalyOut(BaseModel):
    id: int
    contest_id: int
    member_id: Optional[int] = None
    member_name: str
    evidence_url: str
    description: str
    status: str
    review_conclusion: Optional[str] = None
    reviewer: Optional[str] = None
    review_time: Optional[datetime] = None


class NonXcpcResultCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    category: str = Field(..., min_length=1, max_length=64)
    member_id: int
    award: Optional[str] = None
    award_level: Optional[str] = None


class NonXcpcResultOut(BaseModel):
    id: int
    name: str
    category: str
    member_id: Optional[int] = None
    member_name: str
    award: Optional[str] = None
    award_level: Optional[str] = None


class XcpcResultCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    round: Optional[str] = None
    team_id: int = Field(..., description="非空必填，关联队伍档案（BR-008）")
    site: Optional[str] = None
    rank: Optional[int] = None
    solved: Optional[int] = None
    penalty: Optional[int] = None
    award: Optional[str] = None


class XcpcResultOut(BaseModel):
    id: int
    name: str
    round: Optional[str] = None
    team_id: int
    team_name: str
    rank: Optional[int] = None
    solved: Optional[int] = None
    penalty: Optional[int] = None
    site: Optional[str] = None
    award: Optional[str] = None


# ==================== Sprint 3: 训练与集训 Schemas（严格对齐 .spec/api.spec.yaml） ====================


class TrainingPlanCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    plan_type: str = Field(default="OVERALL", description="OVERALL | PERSONAL")
    member_id: Optional[int] = None
    cycle: Optional[str] = None
    problem_list_id: Optional[int] = None
    description: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None


class TrainingPlanOut(BaseModel):
    id: int
    name: str
    plan_type: str
    member_id: Optional[int] = None
    member_name: Optional[str] = None
    cycle: Optional[str] = None
    source_assessment_id: Optional[int] = None
    problem_list_id: Optional[int] = None
    problem_list_title: Optional[str] = None
    target_dimension: Optional[str] = None
    status: str
    description: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None


class TrainingTaskCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    plan_id: Optional[int] = None
    week: Optional[str] = None
    member_id: Optional[int] = None
    problem_list_id: Optional[int] = None
    total_count: Optional[int] = Field(default=None, ge=0)
    deadline: Optional[str] = None


class TrainingTaskCheckin(BaseModel):
    attendance: str = Field(..., description="PRESENT | LATE | ABSENT")
    solved_count: int = Field(default=0, ge=0)
    remark: Optional[str] = None


class TrainingTaskOut(BaseModel):
    id: int
    plan_id: Optional[int] = None
    plan_name: Optional[str] = None
    title: str
    week: Optional[str] = None
    problem_list_id: Optional[int] = None
    problem_list_title: Optional[str] = None
    member_id: Optional[int] = None
    member_name: Optional[str] = None
    status: str
    attendance: Optional[str] = None
    solved_count: int
    total_count: int
    deadline: Optional[str] = None
    remark: Optional[str] = None


class TrainingCampCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    camp_type: str = Field(..., description="WINTER | SUMMER")
    term: Optional[str] = None
    team_id: Optional[int] = None
    location: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None


class TrainingCampSummary(BaseModel):
    summary: str = Field(..., min_length=1)


class TrainingCampOut(BaseModel):
    id: int
    name: str
    camp_type: str
    term: Optional[str] = None
    team_id: Optional[int] = None
    team_name: Optional[str] = None
    location: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    status: str
    summary: Optional[str] = None

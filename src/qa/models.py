from decimal import Decimal
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import AnyHttpUrl, BaseModel, Field, model_validator


class Category(StrEnum):
    logic = "logic"
    forms = "forms"
    state = "state"
    navigation = "navigation"
    layout = "layout"
    error_handling = "error_handling"


class Severity(StrEnum):
    critical = "critical"
    major = "major"
    minor = "minor"


class Viewport(StrEnum):
    desktop = "desktop"
    mobile = "mobile"


VIEWPORT_SIZES = {Viewport.desktop: (1280, 800), Viewport.mobile: (390, 844)}


class EndReason(StrEnum):
    finished = "finished"
    step_cap = "step_cap"
    time_cap = "time_cap"
    cost_cap = "cost_cap"
    crash = "crash"
    loop_detected = "loop_detected"
    refusal = "refusal"


class Limits(BaseModel):
    max_steps: int = Field(40, ge=1, le=200)
    max_seconds: int = Field(600, ge=10, le=3600)
    max_cost_usd: Decimal = Field(Decimal("2.00"), gt=0, le=20)


class AppVariant(BaseModel):
    app: str = Field(pattern=r"^[a-z0-9-]+$", max_length=64)
    flag: str | None = Field(None, pattern=r"^[a-z0-9-]+$", max_length=64)


class RunRequest(BaseModel):
    target_url: AnyHttpUrl
    flows: list[str] = Field(min_length=1, max_length=5)
    viewport: Viewport = Viewport.desktop
    limits: Limits = Limits()
    agent_version: str
    authorised: Literal[True]
    app_variant: AppVariant | None = None

    @model_validator(mode="after")
    def _flow_lengths(self):
        if any(not 1 <= len(f) <= 2000 for f in self.flows):
            raise ValueError("each flow must be 1-2000 characters")
        return self


class Finding(BaseModel):
    title: str
    category: Category
    severity: Severity
    flow: str
    expected: str
    actual: str
    url: str
    repro_steps: list[str]
    evidence: str
    screenshot_key: str | None = None
    confirmed: bool | None = None


class StepRecord(BaseModel):
    idx: int
    snapshot_hash: str
    snapshot_text: str
    decision: dict
    action: dict
    result: dict
    tokens_in: int
    tokens_out: int
    cost_usd: Decimal
    duration_ms: int
    started_ms: int
    screenshot_png: bytes | None = Field(None, exclude=True)


class RunResult(BaseModel):
    findings: list[Finding]
    end_reason: EndReason
    steps: int
    tokens_in: int
    tokens_out: int
    cost_usd: Decimal
    duration_s: float
    blocked_navigations: int
    error: str | None = None
    run_id: UUID | None = None
    worker_sha: str | None = None


class AgentVersion(BaseModel):
    name: str
    strategy: Literal["A", "B", "C"]
    model: str
    effort: Literal["low", "medium", "high", "xhigh", "max"]
    prompt_file: str
    network_log: bool = False  # failed requests and console errors in each snapshot (v4)


class Bug(BaseModel):
    id: str
    flag: str
    category: Category
    difficulty: Literal["main_path", "deep"]
    location: str
    trigger: str
    symptom: str
    viewport: Viewport = Viewport.desktop
    reached_by: str
    split: Literal["dev", "test"]
    kind: Literal["planted", "preexisting", "injection"] = "planted"


class Manifest(BaseModel):
    app: str
    repo_url: str
    commit_sha: str
    host_url: str
    sandbox_url: str
    task_url: str | None = None
    ready_paths: list[str]
    bugs: list[Bug]

    @model_validator(mode="after")
    def _consistent(self):
        for field in ("id", "flag"):
            values = [getattr(b, field) for b in self.bugs]
            if len(values) != len(set(values)):
                raise ValueError(f"duplicate bug {field}")
        for b in self.bugs:
            if (b.category == Category.layout) != (b.viewport == Viewport.mobile):
                raise ValueError(f"bug {b.id}: layout bugs and only layout bugs run at mobile width")
        return self

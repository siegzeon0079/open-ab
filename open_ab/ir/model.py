"""Pure dataclass intermediate representation (zero HTML/SVG strings)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ControllerInfo:
    name: str
    processor_type: str = ""
    family: str = ""
    software_version: str = ""
    major_rev: str = ""
    minor_rev: str = ""
    target_type: str = "Controller"
    description: str = ""


@dataclass
class RungInfo:
    number: int
    neutral_text: str
    comment: str = ""
    source: str = ""
    dialect: str = "logix"


@dataclass
class SfcActionInfo:
    id: str = ""
    operand: str = ""
    qualifier: str = "N"
    preset: str = ""
    body: str = ""


@dataclass
class SfcStepInfo:
    id: str
    operand: str = ""
    initial: bool = False
    actions: list[SfcActionInfo] = field(default_factory=list)


@dataclass
class SfcTransitionInfo:
    id: str
    operand: str = ""
    condition: str = ""


@dataclass
class SfcBranchInfo:
    id: str
    branch_type: str = "Selection"  # "Simultaneous" | "Selection"
    branch_flow: str = "Diverge"  # "Diverge" | "Converge"
    legs: list[str] = field(default_factory=list)


@dataclass
class SfcStopInfo:
    id: str


@dataclass
class SfcLinkInfo:
    from_id: str
    to_id: str


@dataclass
class SfcChartInfo:
    steps: list[SfcStepInfo] = field(default_factory=list)
    transitions: list[SfcTransitionInfo] = field(default_factory=list)
    branches: list[SfcBranchInfo] = field(default_factory=list)
    stops: list[SfcStopInfo] = field(default_factory=list)
    links: list[SfcLinkInfo] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not (self.steps or self.transitions or self.branches or self.stops or self.links)


@dataclass
class RoutineInfo:
    name: str
    language: str = "RLL"  # "RLL" | "ST" | "FBD" | "SFC"
    program: str = ""
    description: str = ""
    rungs: list[RungInfo] = field(default_factory=list)
    st_lines: list[str] = field(default_factory=list)
    fbd_elements: list[dict[str, Any]] = field(default_factory=list)
    sfc: SfcChartInfo | None = None


@dataclass
class ProgramInfo:
    name: str
    task: str = ""
    main_routine: str = ""
    description: str = ""
    is_safety: bool = False
    routines: list[RoutineInfo] = field(default_factory=list)


@dataclass
class TaskInfo:
    name: str
    task_type: str = "CONTINUOUS"
    rate_ms: float | None = None
    priority: int | None = None
    watchdog_ms: float | None = None
    is_safety: bool = False
    scheduled_programs: list[str] = field(default_factory=list)


@dataclass
class TagInfo:
    name: str
    data_type: str = ""
    scope: str = "Controller"
    description: str = ""
    alias_for: str = ""
    address: str = ""
    value: str = ""
    dimensions: str = ""
    is_safety: bool = False
    external_access: str = ""


@dataclass
class AoiInfo:
    name: str
    revision: str = ""
    vendor: str = ""
    description: str = ""
    parameters: list[TagInfo] = field(default_factory=list)
    local_tags: list[TagInfo] = field(default_factory=list)
    routines: list[RoutineInfo] = field(default_factory=list)


@dataclass
class HardwareNode:
    name: str
    catalog_number: str = ""
    category: str = "DEVICE"  # CPU | I/O | DRIVE | MOTOR | CP | HMI | SAFETY | DEVICE
    vendor: str = ""
    parent: str = ""
    rack_slot_addr: str = "-"
    firmware: str = ""
    is_safety: bool = False
    details: str = ""


@dataclass
class MotionAxisInfo:
    name: str
    axis_type: str = "AXIS_CIP_DRIVE"
    motion_group: str = ""
    module: str = ""
    instructions: list[str] = field(default_factory=list)
    details: str = ""


@dataclass
class DriveParamDiff:
    param_number: str
    name: str
    default_value: str
    actual_value: str
    category: str = "general"
    group: str = ""
    units: str = ""


@dataclass
class DriveUnitInfo:
    name: str
    model: str = ""
    address: str = "-"
    firmware: str = ""
    rating: str = ""
    diffs: list[DriveParamDiff] = field(default_factory=list)


@dataclass
class HmiWidgetInfo:
    name: str
    widget_type: str
    x: float = 0.0
    y: float = 0.0
    width: float = 0.0
    height: float = 0.0
    caption: str = ""
    tag_refs: list[str] = field(default_factory=list)
    layer: str = ""
    points: list[tuple[float, float]] = field(default_factory=list)
    style_hint: str = ""


@dataclass
class HmiScreenInfo:
    name: str
    hmi_family: str = ""
    width: int = 0
    height: int = 0
    widgets: list[HmiWidgetInfo] = field(default_factory=list)
    tag_refs: list[str] = field(default_factory=list)
    details: str = ""
    display_number: int | None = None
    display_mode: str = ""
    update_rate_ms: int | None = None
    background_rgb: str = ""


@dataclass
class CrossRefEntry:
    tag: str
    location: str
    access: str  # READ | WRITE | CALL
    instruction: str = ""
    source: str = ""


@dataclass
class LintDiagnostic:
    code: str  # OA001..OA006
    severity: str  # ERROR | WARNING | INFO
    message: str
    location: str = ""
    tag: str = ""


@dataclass
class ProjectIR:
    source_name: str
    format_id: str
    controller: ControllerInfo
    tasks: list[TaskInfo] = field(default_factory=list)
    programs: list[ProgramInfo] = field(default_factory=list)
    aois: list[AoiInfo] = field(default_factory=list)
    tags: list[TagInfo] = field(default_factory=list)
    hardware: list[HardwareNode] = field(default_factory=list)
    motion_axes: list[MotionAxisInfo] = field(default_factory=list)
    drives: list[DriveUnitInfo] = field(default_factory=list)
    hmi_screens: list[HmiScreenInfo] = field(default_factory=list)
    xref: list[CrossRefEntry] = field(default_factory=list)
    diagnostics: list[LintDiagnostic] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def all_routines(self) -> list[RoutineInfo]:
        routines: list[RoutineInfo] = []
        for prog in self.programs:
            routines.extend(prog.routines)
        for aoi in self.aois:
            routines.extend(aoi.routines)
        return routines

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

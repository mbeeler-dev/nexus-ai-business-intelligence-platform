"""What a workflow is made of, and the rules it must meet before it can run."""

from collections import defaultdict
from collections.abc import Iterator
from datetime import UTC, datetime, time, timedelta
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo, available_timezones

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.workflows.sources import SOURCES

MAX_STEPS = 40
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]
FieldName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]
Branch = Literal["next", "yes", "no", "error"]
Compare = Literal["=", "≠", ">", "≥", "<", "≤", "contains"]
Action = Literal[
    "send_email", "post_slack", "append_sheet", "create_contact", "send_webhook", "log_decision"
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Position(Strict):
    x: float = Field(default=0, ge=-100_000, le=100_000, allow_inf_nan=False)
    y: float = Field(default=0, ge=-100_000, le=100_000, allow_inf_nan=False)


class Schedule(Strict):
    every: Literal["hour", "day", "week", "month"] = "week"
    at: time = time(8, 0)
    # Monday is 0.
    weekday: int = Field(default=0, ge=0, le=6)
    # 28 at most, so that every month has it.
    day: int = Field(default=1, ge=1, le=28)
    timezone: str = "UTC"

    @field_validator("timezone")
    @classmethod
    def known(cls, value: str) -> str:
        if value not in available_timezones():
            raise ValueError("That is not a time zone, such as America/New_York.")
        return value

    def after(self, moment: datetime) -> datetime:
        """The first slot later than a moment, at the same wall-clock time all year round."""
        zone = ZoneInfo(self.timezone)
        local = moment.astimezone(zone)
        if self.every == "hour":
            # Counted in UTC, so no hour is lost or repeated when the clocks change.
            slot = moment.astimezone(UTC).replace(minute=self.at.minute, second=0, microsecond=0)
            return slot if slot > moment else slot + timedelta(hours=1)
        day = local.date()
        # At most 31 steps, and one more when today's slot has passed.
        while True:
            fits = (
                self.every == "day"
                or (self.every == "week" and day.weekday() == self.weekday)
                or (self.every == "month" and day.day == self.day)
            )
            slot = datetime.combine(day, self.at.replace(tzinfo=None), zone).astimezone(UTC)
            if fits and slot > moment:
                return slot
            day += timedelta(days=1)


class Node(Strict):
    id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,40}$")]
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    position: Position = Position()


class Trigger(Node):
    type: Literal["trigger"]
    on: Literal["manual", "schedule", "webhook", "import"] = "manual"
    schedule: Schedule = Schedule()


class Data(Node):
    """Reads records. Never changes any."""

    type: Literal["data"]
    source: str = Field(default="", max_length=40)
    days: int = Field(default=30, ge=1, le=366)
    limit: int = Field(default=50, ge=1, le=200)
    retries: int = Field(default=1, ge=0, le=3)


class Transform(Node):
    type: Literal["transform"]
    operation: Literal["filter", "sort", "limit", "group"] = "filter"
    field: FieldName = ""
    compare: Compare = "="
    value: Short = ""
    descending: bool = True
    count: int = Field(default=10, ge=1, le=200)


class Condition(Node):
    type: Literal["condition"]
    measure: Literal["count", "sum", "average", "largest", "smallest"] = "count"
    field: FieldName = ""
    compare: Literal["=", "≠", ">", "≥", "<", "≤"] = ">"
    value: float = Field(default=0, allow_inf_nan=False)


class Category(Strict):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    # Used when no AI model is configured.
    keywords: list[Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]] = Field(
        default=[], max_length=30
    )


class AI(Node):
    type: Literal["ai"]
    action: Literal["investigate", "classify", "draft"] = "investigate"
    # investigate: what the agents are asked. draft: how to write.
    instructions: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    # classify
    field: FieldName = ""
    categories: list[Category] = Field(default=[], max_length=12)
    # draft
    subject: Short = ""
    body: Long = ""
    retries: int = Field(default=1, ge=0, le=3)


class ApprovalNode(Node):
    """Stops until a person decides. It holds the exact content of the actions after it."""

    type: Literal["approval"]
    message: Short = ""
    expires_hours: int = Field(default=72, ge=1, le=168)


class ActionNode(Node):
    """Changes something outside the workflow. Only ever does what its approval contains."""

    type: Literal["action"]
    action: Action = "log_decision"
    # One for each row, or one for all of them together.
    per_row: bool = False
    # The email address or Slack channel.
    to: Short = ""
    subject: Short = ""
    body: Long = ""


class Notify(Node):
    """Tells people inside NEXUS who may see the run. Nothing leaves it."""

    type: Literal["notify"]
    subject: Short = ""
    body: Long = ""


AnyNode = Annotated[
    Trigger | Data | Transform | Condition | AI | ApprovalNode | ActionNode | Notify,
    Field(discriminator="type"),
]
WAYS_OUT: dict[str, tuple[Branch, ...]] = {
    "trigger": ("next",),
    "data": ("next", "error"),
    "transform": ("next", "error"),
    "condition": ("yes", "no", "error"),
    "ai": ("next", "error"),
    "approval": ("yes", "no", "error"),
    "action": ("next", "error"),
    "notify": ("next", "error"),
}


class Edge(Strict):
    source: str
    target: str
    branch: Branch = "next"


class Graph(Strict):
    nodes: list[AnyNode] = Field(max_length=MAX_STEPS)
    edges: list[Edge] = Field(max_length=MAX_STEPS * 4)

    def trigger(self) -> Trigger | None:
        return next((n for n in self.nodes if isinstance(n, Trigger)), None)

    def into(self, node: str) -> list[Edge]:
        return [e for e in self.edges if e.target == node]


class Problem(BaseModel):
    # None when it concerns the workflow as a whole.
    node: str | None
    message: str


def problems(graph: Graph) -> list[Problem]:
    """Everything that stops this workflow from running. A draft with problems can be saved."""
    return [Problem(node=node, message=message) for node, message in _problems(graph)]


def _problems(graph: Graph) -> Iterator[tuple[str | None, str]]:
    nodes = {n.id: n for n in graph.nodes}
    if len(nodes) != len(graph.nodes):
        yield None, "Two steps have the same id."
        return
    if any(e.source not in nodes or e.target not in nodes for e in graph.edges):
        yield None, "A connection leads to a step that no longer exists."
        return
    if len({(e.source, e.target, e.branch) for e in graph.edges}) != len(graph.edges):
        yield None, "Two steps are connected twice in the same way."
    triggers = [n.id for n in graph.nodes if isinstance(n, Trigger)]
    if len(triggers) != 1:
        yield None, "A workflow needs exactly one trigger."
        return
    if len(nodes) == 1:
        yield None, "Add at least one step after the trigger."

    outgoing = defaultdict(list)
    for edge in graph.edges:
        outgoing[edge.source].append(edge.target)
        if edge.branch not in WAYS_OUT[nodes[edge.source].type]:
            yield edge.source, f"This kind of step has no “{edge.branch}” way out."
    waiting = {node: len(graph.into(node)) for node in nodes}
    reached = {triggers[0]}
    ready = [node for node, count in waiting.items() if not count]
    ordered = 0
    while ready:
        current = ready.pop()
        ordered += 1
        for target in outgoing[current]:
            if current in reached:
                reached.add(target)
            waiting[target] -= 1
            if not waiting[target]:
                ready.append(target)
    if ordered != len(nodes):
        yield None, "The steps go round in a circle."
        return
    for node in graph.nodes:
        incoming = graph.into(node.id)
        if isinstance(node, Trigger):
            if incoming:
                yield node.id, "Nothing can come before the trigger."
        elif node.id not in reached:
            yield node.id, "This step is not connected to the trigger."
        if isinstance(node, ActionNode):
            # The rule that keeps people in charge: no other way leads to an action.
            gate = nodes[incoming[0].source] if len(incoming) == 1 else None
            if not isinstance(gate, ApprovalNode) or incoming[0].branch != "yes":
                yield (
                    node.id,
                    "An action must come straight after an approval, on its “yes” side, "
                    "and nowhere else.",
                )
        if isinstance(node, ApprovalNode) and not any(
            e.source == node.id and e.branch == "yes" for e in graph.edges
        ):
            yield node.id, "Connect what happens after a yes."
        if isinstance(node, Condition) and node.id not in {e.source for e in graph.edges}:
            yield node.id, "Connect at least one way out."
        for message in _missing(node):
            yield node.id, message


def _missing(node: Any) -> Iterator[str]:
    """Settings that are still empty."""
    match node:
        case Data() if node.source not in SOURCES:
            yield "Choose what to read."
        case Transform() if node.operation != "limit" and not node.field:
            yield "Choose a field."
        case Condition() if node.measure != "count" and not node.field:
            yield "Choose a field to measure."
        case AI(action="investigate") if len(node.instructions) < 3:
            yield "Write what the agents should find out."
        case AI(action="classify"):
            if not node.field:
                yield "Choose the field with the text to sort."
            if len({c.name.lower() for c in node.categories}) < max(2, len(node.categories)):
                yield "Add at least two different categories."
        case AI(action="draft") if not (node.subject and node.body):
            yield "Write a subject and a message to start from."
        case ActionNode(action="send_email") if not (node.to and node.subject and node.body):
            yield "An email needs a recipient, a subject and a message."
        case ActionNode(action="post_slack") if not (node.to and node.body):
            yield "Choose a channel and write a message."
        case ActionNode(action="create_contact") if not (node.to and node.per_row):
            yield "Set the email address, and create one contact for each row."
        case ActionNode(action="log_decision") if not (node.subject and node.body):
            yield "A decision needs a title and a reason."
        case Notify() if not (node.subject and node.body):
            yield "Write a title and a message."

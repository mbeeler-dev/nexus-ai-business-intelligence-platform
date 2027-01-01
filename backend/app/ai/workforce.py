"""Runs an objective through the agents, as a LangGraph graph:

    plan -> specialists, in parallel -> QA -> report -> governance

Everything an agent is not allowed to do is refused here or in Toolbox, in code. Each step is
written to the database as it happens; the live network view reads those records.
"""

import json
import operator
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any, TypedDict

import structlog
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ai.agents import (
    AGENTS,
    MAX_PROPOSALS,
    PLAN_SCHEMA,
    PROPOSING,
    REPORT_SCHEMA,
    SPECIALISTS,
    output_schema,
    route,
)
from app.ai.assistant import RULES, converse, data_note, finish
from app.ai.providers import AIError, Provider, Request, ToolCall, Usage, get_provider
from app.ai.tools import Toolbox, specifications
from app.db import SessionLocal, confine, org_session
from app.models import AgentSetting, AgentTask, Approval, Organization, Run, RunEvent
from app.schemas import (
    AgentOutput,
    AgentSettingsIn,
    Assignment,
    AssistantAnswer,
    Flag,
    Proposal,
    Source,
    Statement,
    ToolRun,
)
from app.services import ask, metrics
from app.services.approvals import LIFETIME, policy

DEFAULTS = AgentSettingsIn(enabled=True, max_retries=1, max_rounds=6, token_budget=100_000)
RETRY_SECONDS = 2.0
log = structlog.get_logger()

# shortcut: runs live in this process, so the API must stay at one worker. Move them to a queue
# such as Redis before adding workers; the database already holds all their state.
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="run")
_shutting_down = threading.Event()


class Stopped(Exception):
    """A person, the emergency stop or a shutdown ended the run."""


class Final(AIError):
    """Trying again would not help."""


@dataclass
class Finding:
    agent: str
    statements: list[Statement]
    sources: list[Source]
    numbers: dict[str, list[float]]
    proposals: list[dict[str, Any]]


class State(TypedDict):
    assignments: list[Assignment]
    findings: Annotated[list[Finding], operator.add]
    # Agents that could not finish.
    failed: Annotated[list[str], operator.add]
    answer: AssistantAnswer | None
    error: str | None


@dataclass
class Step:
    """What one attempt at a task works with."""

    db: Session
    toolbox: Toolbox
    # Asks the model for JSON of this shape. None when no model is in use.
    think: Callable[[str, dict[str, Any], Any], dict[str, Any]] | None

    def use(self, name: str, **arguments: Any) -> Any:
        result = self.toolbox.run(ToolCall("fixed", name, arguments))
        if result.is_error:
            raise Final(result.content)
        return json.loads(result.content)


@dataclass
class Done:
    output: AgentOutput
    numbers: dict[str, list[float]] = field(default_factory=dict)


def load_settings(db: Session, org_id: int) -> dict[str, AgentSettingsIn]:
    saved = {
        row.agent: AgentSettingsIn(
            enabled=row.enabled,
            max_retries=row.max_retries,
            max_rounds=row.max_rounds,
            token_budget=row.token_budget,
            model=row.model,
        )
        for row in db.scalars(select(AgentSetting).where(AgentSetting.org_id == org_id))
    }
    return {key: saved.get(key, DEFAULTS) for key in AGENTS}


class Workforce:
    """One run. Holds no database connection between steps."""

    def __init__(self, run_id: int, model: str | None = None) -> None:
        # Set for evaluations, so that every agent is tested with the same model.
        self.model = model
        with SessionLocal() as db:
            self.run = db.get_one(Run, run_id)
            confine(db, self.run.org_id)
            self.settings = load_settings(db, self.run.org_id)
            self.company = db.get_one(Organization, self.run.org_id).name
            self.data = data_note(db, self.run.org_id)
        self.enabled = {key for key, setting in self.settings.items() if setting.enabled}

    # --- Records --------------------------------------------------------------------------

    def event(self, kind: str, agent: str, text: str, target: str | None = None) -> None:
        with org_session(self.run.org_id) as db:
            db.add(
                RunEvent(
                    org_id=self.run.org_id,
                    run_id=self.run.id,
                    kind=kind,
                    agent=agent,
                    target=target,
                    text=text,
                )
            )
            db.commit()

    def check_stop(self) -> None:
        if _shutting_down.is_set():
            raise Stopped("The server was shut down.")
        with org_session(self.run.org_id) as db:
            cancelled, paused = db.execute(
                select(Run.cancel_requested, Organization.agents_paused)
                .join(Organization, Organization.id == Run.org_id)
                .where(Run.id == self.run.id)
            ).one()
        if paused:
            raise Stopped("The emergency stop was used.")
        if cancelled:
            raise Stopped("The run was cancelled.")

    # --- One task -------------------------------------------------------------------------

    def task(self, agent: str, instruction: str, work: Callable[[Step], Done]) -> Done | None:
        """Do one task with this agent's tools and limits. None means it failed."""
        self.check_stop()
        setting = self.settings[agent]
        provider = get_provider(self.model or setting.model) if self.run.mode == "live" else None
        if self.run.mode == "live" and provider is None:
            raise RuntimeError("The run was started with a model that is no longer configured.")
        with org_session(self.run.org_id) as db:
            task = AgentTask(
                org_id=self.run.org_id,
                run_id=self.run.id,
                agent=agent,
                instruction=instruction,
                status="running",
                model=provider.model if provider else None,
            )
            db.add(task)
            db.commit()
        self.event("started", agent, instruction)
        used = Usage()
        done: Done | None = None
        failure = ""
        stop: Stopped | None = None
        attempt = 0
        for attempt in range(1, setting.max_retries + 2):
            try:
                done = self._attempt(agent, provider, used, work)
                break
            except Stopped as error:
                stop = error
                break
            except AIError as error:
                failure = str(error)
                if isinstance(error, Final) or attempt > setting.max_retries:
                    break
                self.event("retried", agent, failure)
                # Waits, but notices a stop straight away on shutdown.
                _shutting_down.wait(RETRY_SECONDS * attempt)
            except Exception:
                log.exception("agent_failed", run_id=self.run.id, agent=agent)
                failure = f"Something went wrong inside this agent. Reference: run {self.run.id}."
                break
        status = "completed" if done else "cancelled" if stop else "failed"
        with org_session(self.run.org_id) as db:
            db.execute(
                update(AgentTask)
                .where(AgentTask.id == task.id)
                .values(
                    status=status,
                    attempts=attempt,
                    output=done.output.model_dump(mode="json") if done else None,
                    error=str(stop) if stop else failure or None if not done else None,
                    input_tokens=used.input_tokens,
                    output_tokens=used.output_tokens,
                    cost_usd=None if used.cost_usd is None else Decimal(str(used.cost_usd)),
                    finished_at=datetime.now(UTC),
                )
            )
            db.commit()
        if stop:
            raise stop
        if done:
            self.event("finished", agent, _summary(done.output))
        else:
            self.event("failed", agent, failure)
        return done

    def _attempt(
        self, agent: str, provider: Provider | None, used: Usage, work: Callable[[Step], Done]
    ) -> Done:
        spec, setting = AGENTS[agent], self.settings[agent]

        def tool_ran(run: ToolRun) -> None:
            self.event("tool", agent, f"{run.name}{'' if run.ok else ' was refused or failed'}")

        with org_session(self.run.org_id) as db:
            toolbox = Toolbox(
                db,
                self.run.org_id,
                self.run.access_role,
                allowed=spec.tools,
                prefix=spec.prefix,
                on_run=tool_ran,
            )

            def think(extra: str, schema: dict[str, Any], question: Any) -> dict[str, Any]:
                assert provider is not None
                intro = f"You are the {spec.title} agent for {self.company}. {self.data}\n\n"
                chat = provider.start(
                    Request(
                        system=f"{intro}Your job: {spec.role}{extra}\n\n{RULES}",
                        tools=specifications(spec.tools),
                        schema=schema,
                    )
                )

                def before_step() -> None:
                    self.check_stop()
                    spent = (
                        used.input_tokens
                        + used.output_tokens
                        + chat.usage.input_tokens
                        + chat.usage.output_tokens
                    )
                    if spent >= setting.token_budget:
                        raise Final(f"It used its budget of {setting.token_budget:,} tokens.")

                try:
                    reply = converse(
                        db, chat, toolbox, json.dumps(question), setting.max_rounds, before_step
                    )
                finally:
                    usage = chat.usage
                    used.add(usage.input_tokens, usage.output_tokens, usage.cost_usd)
                try:
                    parsed = json.loads(reply)
                except json.JSONDecodeError:
                    parsed = None
                if not isinstance(parsed, dict):
                    raise AIError("The model's reply was not in the expected form.")
                return parsed

            try:
                return work(Step(db, toolbox, think if provider else None))
            except (ValidationError, KeyError, TypeError) as error:
                if provider is None:
                    raise
                raise AIError("The model's reply was not in the expected form.") from error

    # --- The graph's nodes ----------------------------------------------------------------

    def plan(self, state: State) -> dict[str, Any]:
        """The Executive agent splits the objective between specialists."""
        available = [key for key in SPECIALISTS if key in self.enabled]
        if self.run.kind == "research":
            assignments = [Assignment(agent="research", instruction=self.run.objective)]
        else:

            def work(step: Step) -> Done:
                if step.think:
                    team = "\n".join(f"- {key}: {SPECIALISTS[key].role}" for key in available)
                    reply = step.think(
                        "\n\nFor now, only choose who works on the objective. Give each agent "
                        "you need one clear instruction, and leave out the ones you don't. "
                        f"Available agents:\n{team}",
                        PLAN_SCHEMA,
                        {"objective": self.run.objective},
                    )
                    chosen = {
                        a.agent: a
                        for a in map(Assignment.model_validate, reply["assignments"])
                        if a.agent in available
                    }
                    note = None
                else:
                    chosen = {
                        key: Assignment(agent=key, instruction=self.run.objective)
                        for key in route(self.run.objective, self.enabled)
                    }
                    note = "Assigned by matching words in the objective."
                if not chosen:
                    raise AIError("No available agent fits this objective.")
                return Done(
                    AgentOutput(
                        statements=[],
                        sources=[],
                        tools=[],
                        note=note,
                        assignments=list(chosen.values()),
                    )
                )

            done = self.task("executive", "Decide which agents should work on this.", work)
            if done is None:
                return {"error": "The Executive agent could not assign the work."}
            assignments = done.output.assignments
        for assignment in assignments:
            self.event("assigned", "executive", assignment.instruction, assignment.agent)
        return {"assignments": assignments}

    @staticmethod
    def fan_out(state: State) -> list[Send] | str:
        if state.get("error"):
            return END
        return [Send("specialist", assignment) for assignment in state["assignments"]]

    def specialist(self, state: Assignment) -> dict[str, Any]:
        assignment = state
        spec = SPECIALISTS[assignment.agent]

        def work(step: Step) -> Done:
            if step.think:
                limit = PROPOSING.format(limit=MAX_PROPOSALS, actions=", ".join(spec.proposes))
                reply = step.think(
                    limit if spec.proposes else "",
                    output_schema(assignment.agent),
                    {"objective": self.run.objective, "instruction": assignment.instruction},
                )
                statements = [Statement.model_validate(s) for s in reply["statements"]]
                proposals = list(reply.get("proposals", []))[:MAX_PROPOSALS]
                note = None
            else:
                statements, proposals = self._follow_playbook(assignment.agent, step)
                note = None if statements else "Nothing on record answers this."
            answer = finish(step.toolbox, statements, note)
            output = AgentOutput(**answer.model_dump(), proposals=proposals)
            return Done(output, step.toolbox.numbers)

        done = self.task(assignment.agent, assignment.instruction, work)
        if done is None:
            return {"failed": [assignment.agent]}
        finding = Finding(
            assignment.agent,
            done.output.statements,
            done.output.sources,
            done.numbers,
            done.output.proposals,
        )
        return {"findings": [finding]}

    def _follow_playbook(
        self, agent: str, step: Step
    ) -> tuple[list[Statement], list[dict[str, Any]]]:
        """The no-model path: fixed lookups, and a proposal for each critical alert."""
        spec = SPECIALISTS[agent]
        assert spec.playbook is not None
        try:
            last_day = metrics.history(step.db, self.run.org_id).end
        except metrics.NoBusinessData:
            dates: dict[str, Any] = {}
        else:
            period, _ = ask.find_period(self.run.objective.lower(), last_day)
            dates = {"start": str(period.start), "end": str(period.end)}

        def use(name: str, **arguments: Any) -> Any:
            self.check_stop()
            return step.use(name, **arguments)

        statements = spec.playbook(use, self.run.objective, dates)
        proposals: list[dict[str, Any]] = []
        if spec.alerts:
            alerts = use("get_alerts", **({"end": dates["end"]} if dates else {}))["alerts"]
            for alert in (a for a in alerts if a["id"].startswith(spec.alerts)):
                statements.append(
                    Statement(
                        kind="calculation",
                        text=f"{alert['title']}. {alert['detail']}",
                        sources=[alert["source"]],
                    )
                )
                if alert["severity"] == "critical" and "log_decision" in spec.proposes:
                    proposals.append(
                        {
                            "action": "log_decision",
                            "title": f"Review: {alert['title']}"[:200],
                            "text": f"{alert['detail']} Raised by a fixed rule: {alert['rule']}",
                            "recipient": "",
                        }
                    )
        return statements, proposals[:MAX_PROPOSALS]

    def quality(self, state: State) -> dict[str, Any]:
        """The QA agent. What it flags is relabelled, so it can't be reported as fact."""
        findings = state["findings"]
        if "qa" not in self.enabled or not findings:
            return {}
        numbered = list(
            enumerate(((f.agent, s) for f in findings for s in f.statements), 1),
        )

        def work(step: Step) -> Done:
            if step.think:
                reply = step.think(
                    "\n\nYou get the other agents' findings, numbered. Flag by number each one "
                    "that contradicts another, overstates its evidence or doesn't answer the "
                    "objective. Then report on the quality of the data and the findings.",
                    output_schema("qa"),
                    {
                        "objective": self.run.objective,
                        "findings": [
                            {"number": n, "agent": agent, "kind": s.kind, "text": s.text}
                            for n, (agent, s) in numbered
                        ],
                    },
                )
                statements = [Statement.model_validate(s) for s in reply["statements"]]
                flags = [Flag.model_validate(f) for f in reply["flags"]]
            else:
                playbook = AGENTS["qa"].playbook
                assert playbook is not None
                statements, flags = playbook(step.use, self.run.objective, {}), []
            unverified = sum(s.kind == "unverified" for _, (_, s) in numbered)
            note = (
                f"{len(numbered)} statements checked against their sources in code; "
                f"{unverified} could not be verified."
            )
            answer = finish(step.toolbox, statements, note)
            return Done(AgentOutput(**answer.model_dump(), flags=flags), step.toolbox.numbers)

        for finding in findings:
            self.event("handed", finding.agent, "Findings sent for checking", "qa")
        done = self.task("qa", "Check the findings and the data behind them.", work)
        if done is None:
            return {"failed": ["qa"]}
        flagged = {flag.statement for flag in done.output.flags}
        for number, (_, statement) in numbered:
            if number in flagged and statement.kind in ("fact", "calculation"):
                statement.kind = "unverified"
        return {}

    def report(self, state: State) -> dict[str, Any]:
        """The Executive agent writes the answer. Research runs return their findings as is."""
        findings = state["findings"]
        notes = []
        if state["failed"]:
            names = ", ".join(AGENTS[key].title for key in state["failed"])
            notes.append(f"These agents could not finish: {names}.")
        if "qa" not in self.enabled:
            notes.append("The Quality Assurance agent is turned off, so nobody reviewed this.")
        if not findings:
            return {"error": "None of the assigned agents could finish."}
        sources = [source for f in findings for source in f.sources]
        numbers = {key: value for f in findings for key, value in f.numbers.items()}
        if self.run.kind == "research":
            [finding] = findings
            if not finding.statements:
                notes.append("None of the saved web sources match this question. Add one first.")
            answer = AssistantAnswer(
                statements=finding.statements,
                sources=sources,
                tools=[],
                note=" ".join(notes) or None,
            )
            return {"answer": answer}

        def work(step: Step) -> Done:
            step.toolbox.sources.extend(sources)
            step.toolbox.numbers.update(numbers)
            if step.think:
                reply = step.think(
                    "\n\nYou get the other agents' findings. Write the final answer to the "
                    "objective from them, most important first, and cite the same source ids. "
                    'Don\'t rely on a finding marked "unverified".',
                    REPORT_SCHEMA,
                    {
                        "objective": self.run.objective,
                        "findings": [
                            {"agent": f.agent, "statements": [s.model_dump() for s in f.statements]}
                            for f in findings
                        ],
                        "could_not_finish": state["failed"],
                    },
                )
                statements = [Statement.model_validate(s) for s in reply["statements"]]
                # QA's verdict stands, even if the wording is carried over unchanged.
                doubted = {s.text for f in findings for s in f.statements if s.kind == "unverified"}
                for statement in statements:
                    if statement.text in doubted:
                        statement.kind = "unverified"
            else:
                statements = [s for f in findings for s in f.statements]
                notes.append("Put together by fixed rules from each agent's findings.")
            answer = finish(step.toolbox, statements, " ".join(notes) or None)
            return Done(AgentOutput(**answer.model_dump()))

        asked = "qa" if "qa" in self.enabled else findings[0].agent
        self.event("handed", asked, "Findings sent for the report", "executive")
        done = self.task("executive", "Write the report from the findings.", work)
        if done is None:
            return {"error": "The Executive agent could not write the report."}
        return {
            "answer": AssistantAnswer(**done.output.model_dump(include=set(ANSWER_FIELDS))),
        }

    def governance(self, state: State) -> dict[str, Any]:
        """Policy in code first, then the agent, which can only turn more down."""
        proposed = [(f.agent, raw) for f in state["findings"] for raw in f.proposals]
        # A test must not put anything in front of the people who approve.
        if not proposed or self.run.kind == "evaluation":
            return {}
        for agent, raw in proposed:
            self.event("proposed", agent, str(raw.get("title", "")), "governance")
        if "governance" not in self.enabled:
            self.event("blocked", "governance", "The Governance agent is turned off.")
            return {}

        def work(step: Step) -> Done:
            allowed: list[tuple[str, Proposal]] = []
            refused: list[str] = []
            for agent, raw in proposed:
                proposal, reason = policy(step.db, self.run, agent, raw)
                if proposal and any(proposal == other for _, other in allowed):
                    refused.append(f"{proposal.title}: Another agent already proposed it.")
                elif proposal:
                    allowed.append((agent, proposal))
                else:
                    refused.append(f"{raw.get('title', 'Untitled')}: {reason}")
            if step.think and allowed:
                reply = step.think(
                    "\n\nYou get numbered actions that other agents propose. Allow one only if "
                    "it is lawful, honest, supported by the findings, free of private details "
                    "its reader shouldn't see, and safe to carry out as written. A person "
                    "decides after you. Decide on every action and give a one-sentence reason.",
                    output_schema("governance"),
                    {
                        "objective": self.run.objective,
                        "actions": [
                            {"proposal": n, "agent": agent, **p.model_dump()}
                            for n, (agent, p) in enumerate(allowed, 1)
                        ],
                        "findings": [
                            s.model_dump(include={"kind", "text"})
                            for f in state["findings"]
                            for s in f.statements
                        ],
                    },
                )
                verdicts = {d["proposal"]: d for d in reply["decisions"]}
                kept = []
                for number, (agent, proposal) in enumerate(allowed, 1):
                    verdict = verdicts.get(number)
                    # Anything but a clear yes is a no.
                    if verdict and verdict["allow"] is True:
                        kept.append((agent, proposal))
                    else:
                        reason = verdict["reason"] if verdict else "It was not reviewed."
                        refused.append(f"{proposal.title}: {reason}")
                allowed = kept
            expires = datetime.now(UTC) + LIFETIME
            step.db.add_all(
                Approval(
                    org_id=self.run.org_id,
                    run_id=self.run.id,
                    agent=agent,
                    action=proposal.action,
                    payload=proposal.model_dump(),
                    expires_at=expires,
                )
                for agent, proposal in allowed
            )
            step.db.commit()
            note = f"{len(allowed)} of {len(proposed)} proposed actions sent for approval."
            if refused:
                note = f"{note} Turned down: {'; '.join(refused)}"
            return Done(AgentOutput(statements=[], sources=[], tools=[], note=note))

        self.task("governance", "Review the proposed actions.", work)
        return {}

    def execute(self) -> AssistantAnswer:
        graph = StateGraph(State)
        graph.add_node("plan", self.plan)
        graph.add_node("specialist", self.specialist, input_schema=Assignment)
        graph.add_node("quality", self.quality)
        graph.add_node("report", self.report)
        graph.add_node("governance", self.governance)
        graph.add_edge(START, "plan")
        graph.add_conditional_edges("plan", self.fan_out, ["specialist", END])
        graph.add_edge("specialist", "quality")
        graph.add_edge("quality", "report")
        graph.add_conditional_edges(
            "report", lambda state: "governance" if state.get("answer") else END
        )
        graph.add_edge("governance", END)
        result = graph.compile().invoke(
            {"assignments": [], "findings": [], "failed": [], "answer": None, "error": None}
        )
        if result["answer"] is None:
            raise Final(result["error"] or "No report was written.")
        answer: AssistantAnswer = result["answer"]
        return answer


ANSWER_FIELDS = AssistantAnswer.model_fields


def _summary(output: AgentOutput) -> str:
    """One line on what the agent concluded, taken from its output, never its reasoning."""
    if output.assignments:
        names = ", ".join(AGENTS[a.agent].title for a in output.assignments)
        return f"Assigned the work to {names}."
    if output.statements:
        return output.statements[0].text
    return output.note or "Finished with nothing to report."


def execute(run_id: int, model: str | None = None) -> None:
    """Carry out a stored run from start to finish, and record how it ended."""
    values: dict[str, Any]
    try:
        with SessionLocal() as db:
            # Only a queued run starts, so nothing can run twice.
            started = db.scalar(
                update(Run)
                .where(Run.id == run_id, Run.status == "queued")
                .values(status="running", started_at=datetime.now(UTC))
                .returning(Run.id)
            )
            db.commit()
        if started is None:
            return
        answer = Workforce(run_id, model).execute()
        values = {"status": "completed", "answer": answer.model_dump(mode="json")}
    except Stopped as error:
        values = {"status": "cancelled", "error": str(error)}
    except AIError as error:
        values = {"status": "failed", "error": str(error)}
    except Exception:
        log.exception("run_failed", run_id=run_id)
        values = {
            "status": "failed",
            "error": f"Something went wrong on the server. Reference: run {run_id}.",
        }
    with SessionLocal() as db:
        db.execute(
            update(Run).where(Run.id == run_id).values(finished_at=datetime.now(UTC), **values)
        )
        db.commit()


def submit(run_id: int) -> None:
    _pool.submit(execute, run_id)


def fail_interrupted() -> None:
    """At startup nothing can be running yet, so these were cut off by a crash or restart."""
    ended = {
        "error": "The server restarted before this finished.",
        "finished_at": datetime.now(UTC),
    }
    with SessionLocal() as db:
        db.execute(
            update(Run)
            .where(Run.status.in_(("queued", "running")))
            .values(status="failed", **ended)
        )
        db.execute(
            update(AgentTask).where(AgentTask.status == "running").values(status="failed", **ended)
        )
        db.commit()


def shut_down() -> None:
    _shutting_down.set()
    _pool.shutdown(wait=False, cancel_futures=True)

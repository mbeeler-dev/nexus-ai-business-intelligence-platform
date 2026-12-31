"""The nine agents: what each is for, which tools it may use, and what it may propose.

`playbook` is what an agent does when no AI model is configured: fixed lookups with its own
tools, worded by templates. It is real work on real records, but it is not AI.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.ai.assistant import STATEMENTS
from app.schemas import Statement, StatementKind
from app.services.ask import format_value

# Calls one of the agent's tools and returns its result. Raises if the tool fails.
Use = Callable[..., Any]
Playbook = Callable[[Use, str, dict[str, Any]], list[Statement]]

MAX_PROPOSALS = 2


def _say(kind: StatementKind, text: str, *rows: dict[str, Any]) -> Statement:
    return Statement(kind=kind, text=text, sources=[row["source"] for row in rows])


def _marketing(use: Use, _: str, dates: dict[str, Any]) -> list[Statement]:
    result = use("get_breakdown", **dates)
    paid = sorted(
        (c for c in result["channels"] if c["ad_spend"] > 0), key=lambda c: c["contribution"]
    )
    if not paid:
        return []
    said = []
    for label, row in (("best", paid[-1]), ("worst", paid[0]))[: len(paid)]:
        said.append(
            _say(
                "calculation",
                f"{row['channel']} was the {label} paid channel: "
                f"{format_value(row['ad_spend'], 'currency')} of ad spend for a contribution of "
                f"{format_value(row['contribution'], 'currency')} ({result['period']}).",
                row,
            )
        )
    past = [
        row
        for row in use("get_campaigns", end=dates.get("end"))["next_dollar_by_channel"]
        if row["verdict"] == "past the useful level"
    ]
    if past:
        worst = past[-1]
        said.append(
            _say(
                "assumption",
                f"More {worst['channel']} budget would probably not pay off: the next ad dollar is "
                f"estimated to return at most {format_value(worst['high'], 'currency')}.",
                worst,
            )
        )
    return said


def _sales(use: Use, _: str, dates: dict[str, Any]) -> list[Statement]:
    result = use("get_sales_pipeline", **dates)
    total = result["pipeline"]
    said = [
        _say(
            "calculation",
            f"{total['open_leads']} wholesale leads are open, with an estimated value of "
            f"{format_value(total['open_value'], 'currency')}.",
            total,
        )
    ]
    if total["win_rate"] is not None:
        said.append(
            _say(
                "calculation",
                f"{total['won']} leads were won and {total['lost']} lost, a win rate of "
                f"{format_value(total['win_rate'], 'percent')} ({result['period']}).",
                total,
            )
        )
    if len(result["lead_sources"]) > 1:
        best, worst = result["lead_sources"][0], result["lead_sources"][-1]
        said.append(
            _say(
                "calculation",
                f"{best['lead_source']} leads close best at "
                f"{format_value(best['win_rate'], 'percent')}, "
                f"{worst['lead_source']} leads worst at "
                f"{format_value(worst['win_rate'], 'percent')}.",
                best,
                worst,
            )
        )
    if leads := use("get_lead_scores").get("leads"):
        top = leads[0]
        said.append(
            _say(
                "calculation",
                f"{top['company']} is the open lead most likely to be won, with a predicted chance "
                f"of {format_value(top['probability'], 'percent')}.",
                top,
            )
        )
    return said


def _financial(use: Use, _: str, dates: dict[str, Any]) -> list[Statement]:
    result = use("get_metrics", **dates)
    said = []
    for row in result["metrics"]:
        if row["label"] not in ("Net revenue", "Operating profit") or row["value"] is None:
            continue
        before = row["comparison_value"]
        compared = (
            f", against {format_value(before, 'currency')} a year earlier"
            if before is not None
            else ""
        )
        said.append(
            _say(
                "calculation",
                f"{row['label']} was {format_value(row['value'], 'currency')}{compared} "
                f"({result['period']}).",
                row,
            )
        )
    if costs := use("get_expenses", **dates)["expenses"]:
        said.append(
            _say(
                "calculation",
                f"{costs[0]['category']} was the largest overhead at "
                f"{format_value(costs[0]['amount'], 'currency')} over the full months.",
                costs[0],
            )
        )
    unusual = [a for a in use("get_anomalies")["anomalies"] if a["unit"] == "currency"]
    if unusual:
        latest = unusual[0]
        said.append(
            _say(
                "calculation",
                f"{latest['subject']} was {format_value(latest['actual'], 'currency')} from "
                f"{latest['start']} to {latest['end']}, against an expected "
                f"{format_value(latest['expected'], 'currency')}.",
                latest,
            )
        )
    return said


def _customer(use: Use, _: str, dates: dict[str, Any]) -> list[Statement]:
    result = use("get_customer_signals", **dates)
    said = []
    if topics := result["ticket_topics"]:
        top = topics[0]
        said.append(
            _say(
                "calculation",
                f"{top['topic'].replace('_', ' ').capitalize()} is the main support topic: "
                f"{top['tickets']:,} tickets, {format_value(top['share'], 'percent')} of the total "
                f"({result['period']}).",
                top,
            )
        )
    if ratings := result["lowest_rated_products"]:
        low = ratings[0]
        said.append(
            _say(
                "calculation",
                f"{low['product']} has the lowest rating, {low['rating']:.1f} out of 5 over "
                f"{low['reviews']} reviews.",
                low,
            )
        )
    risk = use("get_churn_risk")
    if "customers" in risk:
        said.append(
            _say(
                "calculation",
                f"Of {risk['customers']:,} recent customers, about "
                f"{risk['expected_lost']:,.0f} are predicted not to order within "
                f"{risk['outcome_days']} days. That puts "
                f"{format_value(risk['spend_at_risk'], 'currency')} of spend at risk.",
                risk,
            )
        )
    return said


def _data_science(use: Use, _: str, __: dict[str, Any]) -> list[Statement]:
    row = use("get_forecast")
    model = next(m for m in row["models"] if m["selected"])
    tests = [
        _say(
            "calculation",
            f"The {test['model'].lower()} scored {test['ranking_score']:.2f} at ranking later "
            f"records, against {test['simple_rule_score']:.2f} for a simple rule.",
            test,
        )
        for test in use("get_model_tests")["models"]
    ]
    return [
        _say(
            "calculation",
            f"The next {row['horizon_weeks']} weeks are forecast at "
            f"{format_value(row['horizon_total'], 'currency')} of net revenue. In backtests this "
            f"method was off by {format_value(model['wape'], 'percent')} on average.",
            row,
        ),
        _say("assumption", row["limitations"][-1].replace("It ", "The forecast ", 1), row),
        *tests,
    ]


def _research(use: Use, objective: str, _: dict[str, Any]) -> list[Statement]:
    passages = use("search_web_sources", question=objective[:500])["passages"]
    return [_say("fact", p["passage"], p) for p in passages[:3]]


def _qa(use: Use, _: str, __: dict[str, Any]) -> list[Statement]:
    row = use("check_data")
    problems = [c for c in row["checks"] if c["affected"]]
    text = (
        "; ".join(f"{c['name']}: {c['affected']:,}" for c in problems)
        if problems
        else "No records failed the checks for missing days, empty orders, below-cost sales "
        "and misdated reviews"
    )
    return [_say("fact", f"{text}.", row)]


@dataclass(frozen=True)
class Agent:
    title: str
    # Shown to people, and given to the model as its job.
    role: str
    # Prefix of its source ids, so sources stay distinct when findings are combined.
    prefix: str
    tools: frozenset[str] = frozenset()
    proposes: tuple[str, ...] = ()
    playbook: Playbook | None = None
    # Without a model, an objective that mentions these goes to this agent.
    topics: str = ""
    # The alerts it owns, by the start of the alert's id.
    alerts: tuple[str, ...] = ()

    @property
    def is_specialist(self) -> bool:
        return bool(self.topics)


_ALL = ("log_decision", "send_email")
_SHARED = frozenset({"get_metrics", "get_alerts", "calculate"})

AGENTS: dict[str, Agent] = {
    "executive": Agent(
        title="Executive",
        role="Splits the objective into assignments, then writes the final report from what the "
        "other agents found.",
        prefix="E",
        tools=frozenset({"calculate"}),
    ),
    "marketing": Agent(
        title="Marketing",
        role="Works out which channels and campaigns earn more than they cost.",
        prefix="M",
        tools=_SHARED | {"get_breakdown", "get_trend", "get_campaigns", "search_documents"},
        proposes=_ALL,
        playbook=_marketing,
        topics=r"market|campaign|channel|\bads?\b|advert|spend|traffic|social|convers|promot",
        alerts=("channel-loss",),
    ),
    "sales": Agent(
        title="Sales",
        role="Follows the wholesale lead pipeline, scores open leads and watches product demand.",
        prefix="L",
        tools=_SHARED
        | {"get_sales_pipeline", "get_lead_scores", "get_breakdown", "search_documents"},
        proposes=_ALL,
        playbook=_sales,
        topics=r"sales|sell|lead|pipeline|wholesale|deal|win rate|demand|stock|inventory",
        alerts=("category", "stock"),
    ),
    "research": Agent(
        title="Research",
        role="Answers from the public web pages and documents the company has authorized, "
        "and cites them.",
        prefix="R",
        tools=frozenset({"search_web_sources", "search_documents", "calculate"}),
        playbook=_research,
        topics=r"research|industry|competitor|benchmark|regulat|economy|public source",
    ),
    "financial": Agent(
        title="Financial",
        role="Explains revenue, profit, cost and overheads, and points out unusual expenses.",
        prefix="F",
        tools=_SHARED | {"get_trend", "get_expenses", "get_anomalies", "list_decisions"},
        proposes=("log_decision",),
        playbook=_financial,
        topics=r"financ|profit|margin|revenue|cost|expens|cash|overhead|budget|loss",
    ),
    "customer": Agent(
        title="Customer Intelligence",
        role="Finds what customers complain about, and predicts who will not come back.",
        prefix="C",
        tools=_SHARED
        | {"get_customer_signals", "get_churn_risk", "get_customer_segments", "search_documents"},
        proposes=_ALL,
        playbook=_customer,
        topics=r"customer|support|ticket|review|refund|return|complain|deliver|retention|churn",
        alerts=("refunds", "delivery"),
    ),
    "data_science": Agent(
        title="Data Science",
        role="Forecasts revenue and states how far to trust it and the predictive models.",
        prefix="D",
        tools=frozenset(
            {"get_forecast", "get_model_tests", "get_trend", "get_metrics", "calculate"}
        ),
        playbook=_data_science,
        topics=r"forecast|predict|trend|next (week|month|quarter|year)|outlook|season",
    ),
    "qa": Agent(
        title="Quality Assurance",
        role="Checks the stored data and challenges findings their sources don't support.",
        prefix="Q",
        tools=frozenset({"check_data", "get_metrics", "calculate"}),
        playbook=_qa,
    ),
    "governance": Agent(
        title="Governance",
        role="Reviews every proposed action against policy before a person is asked to approve it.",
        prefix="G",
    ),
}
SPECIALISTS = {key: agent for key, agent in AGENTS.items() if agent.is_specialist}
# Used when the objective names no topic at all.
GENERAL = ("marketing", "sales", "financial", "customer", "data_science")


def route(objective: str, enabled: set[str]) -> list[str]:
    """Pick specialists by the words in the objective. Used when there is no model."""
    text = objective.lower()
    named = [key for key, agent in SPECIALISTS.items() if re.search(agent.topics, text)]
    return [key for key in named or GENERAL if key in enabled]


def _object(**properties: Any) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _list(**properties: Any) -> dict[str, Any]:
    return {"type": "array", "items": _object(**properties)}


_STRING = {"type": "string"}
_INTEGER = {"type": "integer"}
PLAN_SCHEMA = _object(
    assignments=_list(agent={"type": "string", "enum": list(SPECIALISTS)}, instruction=_STRING)
)
REPORT_SCHEMA = _object(statements=STATEMENTS)


def output_schema(key: str) -> dict[str, Any]:
    if key == "governance":
        return _object(
            decisions=_list(proposal=_INTEGER, allow={"type": "boolean"}, reason=_STRING)
        )
    if key == "qa":
        return _object(statements=STATEMENTS, flags=_list(statement=_INTEGER, reason=_STRING))
    if actions := AGENTS[key].proposes:
        return _object(
            statements=STATEMENTS,
            proposals=_list(
                action={"type": "string", "enum": list(actions)},
                title=_STRING,
                text=_STRING,
                recipient={"type": "string", "description": "Email address, or empty."},
            ),
        )
    return REPORT_SCHEMA


PROPOSING = """

You can propose up to {limit} actions for a person to approve: {actions}. Propose one only when \
your findings support it, and write it out in full, because it is carried out exactly as written. \
Nothing happens unless a person approves it. Otherwise return an empty list."""

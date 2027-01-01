"""Ready-made workflows. Each one is a normal workflow that people can run, change or copy."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Workflow
from app.workflows.graph import Graph, problems


def _chain(*nodes: dict[str, Any], edges: str) -> dict[str, Any]:
    """`edges` lists connections such as "read>check check:yes>ask"."""
    links = []
    for link in edges.split():
        origin, target = link.split(">")
        source, _, branch = origin.partition(":")
        links.append({"source": source, "target": target, "branch": branch or "next"})
    return {"nodes": list(nodes), "edges": links}


def _node(key: str, kind: str, label: str, row: int, lane: int = 0, **settings: Any) -> Any:
    position = {"x": lane * 260, "y": row * 120}
    return {"id": key, "type": kind, "label": label, "position": position, **settings}


TEMPLATES: dict[str, tuple[str, str, dict[str, Any]]] = {
    "lead_outreach": (
        "New lead outreach",
        "Scores open leads, drafts an email to the most promising ones and sends the drafts "
        "you approve.",
        _chain(
            _node("start", "trigger", "New leads imported", 0, on="import"),
            _node("read", "data", "Read scored leads", 1, source="leads", limit=200),
            _node("promising", "transform", "Keep likely wins", 2, operation="filter",
                  field="win_chance", compare="≥", value="0.4"),
            _node("best", "transform", "Take the best five", 3, operation="limit", count=5),
            _node("any", "condition", "Any promising leads?", 4),
            _node("write", "ai", "Draft an email to each", 5, action="draft",
                  subject="Parts supply for {{company}}",
                  body="Hello,\n\nThank you for your interest in Apex Performance Supply. We "
                  "supply parts to businesses like {{company}}, with trade pricing and one "
                  "contact for every order.\n\nWould a short call this week suit you?\n\n"
                  "Kind regards,\nApex Performance Supply",
                  instructions="Friendly and brief, under 120 words."),
            _node("ask", "approval", "Send these emails?", 6,
                  message="{{count}} emails to new wholesale leads."),
            _node("send", "action", "Send the emails", 7, action="send_email", per_row=True,
                  to="{{email}}", subject="{{subject}}", body="{{body}}"),
            _node("none", "notify", "Say there were none", 5, 1,
                  subject="No promising leads this time",
                  body="None of the open leads reached a 40% chance of being won."),
            edges="start>read read>promising promising>best best>any any:yes>write write>ask "
            "ask:yes>send any:no>none",
        ),
    ),
    "weekly_report": (
        "Weekly executive report",
        "Every Monday, the agents review the last seven days. You decide whether the report "
        "goes to Slack.",
        _chain(
            _node("start", "trigger", "Every Monday at 8:00", 0, on="schedule",
                  schedule={"every": "week", "at": "08:00", "weekday": 0}),
            _node("numbers", "data", "Read key metrics", 1, source="metrics", days=7),
            _node("review", "ai", "Agents review the week", 2,
                  instructions="Give me an overview of the business for the last 7 days"),
            _node("report", "notify", "Share the report here", 3,
                  subject="Weekly executive report",
                  body="{{text}}\n\nKey metrics, with the week before:\n{{list}}"),
            _node("ask", "approval", "Post it to Slack?", 4,
                  message="The weekly report, for the leadership channel."),
            _node("post", "action", "Post to Slack", 5, action="post_slack", to="#leadership",
                  body="Weekly executive report\n\n{{text}}"),
            _node("partial", "notify", "Share the numbers alone", 3, 1,
                  subject="Weekly numbers, without the review",
                  body="The agents could not finish: {{text}}\n\nKey metrics:\n{{list}}"),
            edges="start>numbers numbers>review review>report report>ask ask:yes>post "
            "review:error>partial",
        ),
    ),
    "churn_risk": (
        "Customer churn investigation",
        "Finds the customers with the most spend at risk, asks the agents why, and logs a "
        "follow-up plan you approve.",
        _chain(
            _node("start", "trigger", "First of the month", 0, on="schedule",
                  schedule={"every": "month", "at": "07:30", "day": 1}),
            _node("read", "data", "Read customers at risk", 1, source="churn", limit=25),
            _node("enough", "condition", "Over $1,000 at risk?", 2, measure="sum",
                  field="spend_at_risk", compare=">", value=1000),
            _node("why", "ai", "Agents look for causes", 3,
                  instructions="Why are customers leaving? Look at churn risk, late deliveries "
                  "and support tickets."),
            _node("ask", "approval", "Log this follow-up?", 4,
                  message="A follow-up for {{count}} customers with the most spend at risk."),
            _node("log", "action", "Add to the decision log", 5, action="log_decision",
                  subject="Follow up with {{count}} customers at risk",
                  body="What the agents found:\n{{text}}"),
            _node("calm", "notify", "Say all is well", 3, 1, subject="Little spend at risk",
                  body="The {{count}} riskiest customers have less than $1,000 at risk together."),
            edges="start>read read>enough enough:yes>why why>ask ask:yes>log enough:no>calm",
        ),
    ),
    "campaign_review": (
        "Campaign performance review",
        "Finds the campaigns that cost more than they bring in and suggests what to stop.",
        _chain(
            _node("start", "trigger", "Every Friday at 9:00", 0, on="schedule",
                  schedule={"every": "week", "at": "09:00", "weekday": 4}),
            _node("read", "data", "Read campaigns", 1, source="campaigns"),
            _node("losing", "transform", "Keep the ones losing money", 2, operation="filter",
                  field="contribution", compare="<", value="0"),
            _node("order", "transform", "Biggest loss first", 3, operation="sort",
                  field="contribution", descending=False),
            _node("any", "condition", "Any losing money?", 4),
            _node("why", "ai", "Agents check the spending", 5,
                  instructions="Which campaigns and channels waste ad spend, and where is there "
                  "room to grow?"),
            _node("ask", "approval", "Log this review?", 6,
                  message="{{count}} campaigns lost money:\n{{list}}"),
            _node("log", "action", "Add to the decision log", 7, action="log_decision",
                  subject="Review {{count}} campaigns that lose money",
                  body="{{list}}\n\nWhat the agents found:\n{{text}}"),
            _node("fine", "notify", "Say all is well", 5, 1, subject="Every campaign pays its way",
                  body="No recent campaign has cost more than it brought in."),
            edges="start>read read>losing losing>order order>any any:yes>why why>ask ask:yes>log "
            "any:no>fine",
        ),
    ),
    "revenue_decline": (
        "Revenue decline investigation",
        "Checks revenue every morning. If the last 30 days are more than 5% below the 30 before, "
        "the agents look into it.",
        _chain(
            _node("start", "trigger", "Every day at 6:30", 0, on="schedule",
                  schedule={"every": "day", "at": "06:30"}),
            _node("read", "data", "Read key metrics", 1, source="metrics", days=30),
            _node("revenue", "transform", "Keep net revenue", 2, operation="filter",
                  field="metric", compare="=", value="Net revenue"),
            _node("down", "condition", "Down more than 5%?", 3, measure="smallest",
                  field="change", compare="<", value=-0.05),
            _node("why", "ai", "Agents investigate", 4,
                  instructions="Why did revenue decline over the last 30 days? Look at channels, "
                  "products, campaigns and unusual weeks."),
            _node("tell", "notify", "Share the findings", 5, subject="Revenue is down",
                  body="{{list}}\n\n{{text}}"),
            _node("ask", "approval", "Log this finding?", 6,
                  message="Keep these findings in the decision log."),
            _node("log", "action", "Add to the decision log", 7, action="log_decision",
                  subject="Revenue decline investigated", body="{{list}}\n\n{{text}}"),
            _node("steady", "notify", "Say revenue is steady", 4, 1, subject="Revenue is steady",
                  body="Net revenue is not down more than 5%.\n{{list}}"),
            edges="start>read read>revenue revenue>down down:yes>why why>tell tell>ask "
            "ask:yes>log down:no>steady",
        ),
    ),
    "feedback_sorting": (
        "Customer feedback sorting",
        "Sorts recent support tickets and reviews by topic and counts them.",
        _chain(
            _node("start", "trigger", "Started by hand", 0),
            _node("read", "data", "Read recent feedback", 1, source="feedback", days=30,
                  limit=200),
            _node("sort", "ai", "Sort by topic", 2, action="classify", field="text", categories=[
                {"name": "Praise", "keywords": [
                    "great", "excellent", "perfect", "love", "better than", "would buy again",
                    "recommend"]},
                {"name": "Faulty part", "keywords": [
                    "fault", "broke", "defect", "crack", "failed", "stopped working", "leak",
                    "flicker", "warning"]},
                {"name": "Order change", "keywords": [
                    "cancel", "change", "address", "swap", "mistake"]},
                {"name": "Late delivery", "keywords": [
                    "arriv", "tracking", "shipping took", "delivery took", "is late",
                    "promised date"]},
                {"name": "Wrong fit", "keywords": [
                    "fit", "bolt pattern", "part number", "not match"]},
            ]),
            _node("count", "transform", "Count each topic", 3, operation="group",
                  field="category"),
            _node("tell", "notify", "Share the counts", 4, subject="Customer feedback by topic",
                  body="{{list}}"),
            edges="start>read read>sort sort>count count>tell",
        ),
    ),
}  # fmt: skip


def install(db: Session, org_id: int, owner_id: int) -> int:
    """Give a company the templates it never had. One it deleted does not come back."""
    known = set(
        db.scalars(
            select(Workflow.template).where(
                Workflow.org_id == org_id, Workflow.template.is_not(None)
            )
        )
    )
    missing = [key for key in TEMPLATES if key not in known]
    for key in missing:
        db.add(from_template(key, org_id, owner_id))
    return len(missing)


def from_template(key: str, org_id: int, owner_id: int) -> Workflow:
    name, description, raw = TEMPLATES[key]
    graph = Graph.model_validate(raw)
    assert not problems(graph), problems(graph)
    return Workflow(
        org_id=org_id,
        name=name,
        description=description,
        graph=graph.model_dump(mode="json"),
        template=key,
        owner_id=owner_id,
    )

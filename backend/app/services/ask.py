"""Answers business questions by matching known metrics and periods. It is not a language model:
it either computes exactly what it understood, and says what that was, or declines."""

import re
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.schemas import AnswerOut, Figure, Metric, Period
from app.services import metrics

SUGGESTIONS = [
    "What was our profit last quarter?",
    "Revenue by category in the last 90 days",
    "How has acquisition cost changed this year?",
    "Which channels are losing money?",
]
# First match wins, so longer phrases come before the words they contain.
_METRICS: list[tuple[str, str]] = [
    (r"\b(cac|acquisition costs?|cost (per|to acquire)( a| new)* customers?)\b", "cac"),
    (r"\b(ltv|clv|lifetime value|customer value)\b", "ltv"),
    (r"\b(conversions?|convert(s|ing)?)\b", "conversion_rate"),
    (r"\b(retention|retain(ed|ing)?|repeat customers?)\b", "retention_rate"),
    (r"\b(profits?|profitab\w+|earnings)\b", "operating_profit"),
    (r"\b(revenue|sales|turnover)\b", "net_revenue"),
]
_MONTHS = "january february march april may june july august september october november december"
_MONTH_RE = re.compile(rf"\b(?:in|for|during|of)\s+({'|'.join(_MONTHS.split())})\b(?:\s+(20\d\d))?")
# Asking for these needs reasoning, or a filter this module cannot apply.
_UNSUPPORTED = re.compile(
    r"\b(why|should|recommend|cause[sd]?|because|gross|forecast|predict|next|will|region|segment|"
    r"product|products|campaigns?|excluding|except|without|versus|vs|per|average|today|yesterday|"
    r"tomorrow|between|since|before|after|until|from)\b"
)


def _month_period(year: int, month: int, length: int = 1) -> Period:
    start = date(year, month, 1)
    index = year * 12 + month - 1 + length
    return Period(start=start, end=date(index // 12, index % 12 + 1, 1) - timedelta(days=1))


def find_period(question: str, today: date) -> tuple[Period, str]:
    """Return the period asked for and the question with that phrase removed."""

    def cut(match: re.Match[str]) -> str:
        return question[: match.start()] + " " + question[match.end() :]

    def back(days: int) -> Period:
        return Period(start=today - timedelta(days=days - 1), end=today)

    if m := re.search(r"\b(?:last|past|previous) (\d{1,3}) (day|week|month)s?\b", question):
        count = int(m[1])
        if count and m[2] == "month":
            index = today.year * 12 + today.month - count
            return _month_period(index // 12, index % 12 + 1, count), cut(m)
        if count:
            return back(count * (7 if m[2] == "week" else 1)), cut(m)
    if m := re.search(r"\bq([1-4])\s+(20\d\d)\b", question):
        return _month_period(int(m[2]), int(m[1]) * 3 - 2, 3), cut(m)
    if m := _MONTH_RE.search(question):
        month = _MONTHS.split().index(m[1]) + 1
        year = int(m[2]) if m[2] else today.year - (month > today.month)
        return _month_period(year, month), cut(m)
    if m := re.search(r"\b(this|last|previous) (week|month|quarter|year)\b", question):
        previous = m[1] != "this"
        if m[2] == "week":
            this_week = back(7)
            shift = timedelta(days=7 * previous)
            return Period(start=this_week.start - shift, end=this_week.end - shift), cut(m)
        length = {"month": 1, "quarter": 3, "year": 12}[m[2]]
        index = today.year * 12 + (today.month - 1) // length * length - length * previous
        return _month_period(index // 12, index % 12 + 1, length), cut(m)
    if m := re.search(r"\bin (20\d\d)\b", question):
        return _month_period(int(m[1]), 1, 12), cut(m)
    return back(90), question


def format_value(value: float, unit: str) -> str:
    if unit == "percent":
        return f"{value:.1%}"
    sign = "−" if value < 0 else ""
    return f"{sign}${abs(value):,.0f}" if abs(value) >= 1000 else f"{sign}${abs(value):,.2f}"


def _declined(text: str) -> AnswerOut:
    return AnswerOut(answered=False, text=text, suggestions=SUGGESTIONS)


def _change_text(metric: Metric, compared: Period | None) -> str:
    if metric.change is None or compared is None:
        return "There is not enough history to compare it with a year earlier."
    direction = "up" if metric.change > 0 else "down"
    size = {
        "relative": f"{abs(metric.change):.1%}",
        "points": f"{abs(metric.change) * 100:.1f} percentage points",
        "absolute": format_value(abs(metric.change), metric.unit),
    }[metric.change_kind]
    old = format_value(metric.comparison_value or 0, metric.unit)
    return f"That is {direction} {size} on the same days a year earlier ({old})."


def answer(db: Session, org_id: int, question: str) -> AnswerOut:
    available = metrics.history(db, org_id)
    asked = question.lower()
    wanted, rest = find_period(asked, available.end)
    # A number or a second period left over means part of the question was not understood.
    if _UNSUPPORTED.search(rest) or re.search(r"\d|\b(last|this|past|month|quarter|year)\b", rest):
        return _declined(
            "I can't answer that one yet. This bar looks up metrics for one period at a time; "
            "it does not explain causes, compare custom periods or make predictions."
        )
    try:
        period = metrics.resolve_period(available, wanted.start, wanted.end)
    except metrics.EmptyRange as error:
        return _declined(str(error))

    span = f"{period.start:%b} {period.start.day}, {period.start.year} to "
    span += f"{period.end:%b} {period.end.day}, {period.end.year}"
    if period != wanted:
        span += " (the part of that period with data)"

    key = next((k for pattern, k in _METRICS if re.search(pattern, rest)), None)
    channel_rows = metrics.channels(db, org_id, period)
    category_rows = metrics.category_revenue(db, org_id, period)

    if re.search(r"\bchannels?\b", rest) and re.search(
        r"\b(losing|lose|loss|unprofitable)\b", rest
    ):
        losing = [r for r in channel_rows if r.contribution < 0]
        named = " and ".join(r.channel for r in losing) or "No channel"
        verb = "is" if len(losing) < 2 else "are"
        return AnswerOut(
            answered=True,
            text=f"{named} {verb} losing money after ad spend, {span}.",
            period=period,
            figures=[
                Figure(label=r.channel, value=r.contribution, unit="currency") for r in channel_rows
            ],
            formula="Gross profit from the channel's orders − its ad spend",
        )

    if key is None:
        return _declined("I didn't recognise a metric in that question.")

    named_channel = next((r for r in channel_rows if r.channel.lower() in rest), None)
    named_category = next((c for c in category_rows if c.lower() in rest), None)
    if (
        named_channel
        or named_category
        or re.search(r"\b(by|which|each)\b|\bchannel|\bcategor", rest)
    ):
        by_category = named_category or re.search(r"\bcategor", rest)
        by_channel = named_channel or re.search(r"\bchannel", rest)
        if (
            by_category
            and by_channel
            or not (by_category or by_channel)
            or (key != "net_revenue" and not (by_channel and key == "conversion_rate"))
        ):
            return _declined(
                "I can break down revenue by channel or category, and conversion by channel. "
                "Other breakdowns are not available yet."
            )
        percent = key == "conversion_rate"
        values = (
            dict(category_rows)
            if by_category
            else {
                r.channel: (r.conversion_rate or 0) if percent else r.net_revenue
                for r in channel_rows
            }
        )
        figures = [
            Figure(label=k, value=v, unit="percent" if percent else "currency")
            for k, v in sorted(values.items(), key=lambda kv: -kv[1])
        ]
        lead = named_category or (named_channel.channel if named_channel else figures[0].label)
        what = "conversion rate" if percent else "net revenue"
        described = "was" if named_category or named_channel else "leads, at"
        value = format_value(values[lead], figures[0].unit)
        text = f"{lead} {what} {described} {value}, {span}."
        return AnswerOut(
            answered=True,
            text=text,
            period=period,
            figures=figures,
            formula="Orders ÷ sessions, per channel"
            if percent
            else "Gross sales − discounts − refunds, split by group",
        )

    result = metrics.summary(db, org_id, period.start, period.end, "year")
    metric = next(m for m in result.metrics if m.key == key)
    if metric.value is None:
        return _declined(f"{metric.label} is not available there. {metric.unavailable_reason}")
    return AnswerOut(
        answered=True,
        text=f"{metric.label} was {format_value(metric.value, metric.unit)}, {span}. "
        + _change_text(metric, result.comparison_period),
        period=period,
        figures=[Figure(label=metric.label, value=metric.value, unit=metric.unit), *metric.inputs],
        formula=metric.formula,
    )

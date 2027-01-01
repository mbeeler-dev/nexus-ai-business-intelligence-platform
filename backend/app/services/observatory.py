"""How the AI in this workspace is doing, counted from what each answer, agent task and workflow
step stored about itself. Test runs are left out, because they would drown the real use."""

from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas import (
    ApprovalStats,
    DayRow,
    FailureRow,
    ModelRow,
    ObservatoryOut,
    Portion,
    WorkflowRow,
    WorkRow,
)

# One row for each finished piece of work. Cancelled work is neither a success nor a failure.
# The Executive agent repeats what the others said, so its statements are not counted again.
_WORK = """
with work as (
    select 'assistant' as kind, created_at as at, model, answer->>'error' as error,
           (answer->>'error') is null as ok, latency_ms::float8 as ms,
           coalesce(input_tokens, 0) + coalesce(output_tokens, 0) as tokens, cost_usd,
           mode = 'live' and cost_usd is null as unpriced, answer->'statements' as statements
    from messages where org_id = :org and created_at >= :since
    union all
    select 'agents', t.started_at, t.model, t.error, t.status = 'completed',
           extract(epoch from t.finished_at - t.started_at) * 1000,
           t.input_tokens + t.output_tokens, t.cost_usd,
           t.model is not null and t.cost_usd is null,
           case when t.agent <> 'executive' then t.output->'statements' end
    from agent_tasks t join runs r on r.org_id = t.org_id and r.id = t.run_id
    where t.org_id = :org and t.started_at >= :since and r.kind <> 'evaluation'
      and t.status in ('completed', 'failed')
    union all
    select 'workflows', started_at, model, error, status = 'completed',
           extract(epoch from finished_at - started_at) * 1000,
           input_tokens + output_tokens, cost_usd,
           model is not null and cost_usd is null, null
    from workflow_steps
    where org_id = :org and started_at >= :since and status in ('completed', 'failed')
      and output->>'approval_id' is null
)
"""
_KINDS = """
select kind, count(*) filter (where ok) as completed, count(*) filter (where not ok) as failed,
       percentile_cont(0.5) within group (order by ms) as median_ms,
       percentile_cont(0.95) within group (order by ms) as slow_ms
from work group by kind order by kind
"""
_DAILY = """
select d::date as day, count(*) filter (where ok) as completed,
       count(*) filter (where not ok) as failed, coalesce(sum(tokens), 0) as tokens
from generate_series((:since at time zone 'utc')::date, (now() at time zone 'utc')::date,
                     interval '1 day') d
left join work on (at at time zone 'utc')::date = d::date
group by 1 order by 1
"""
_MODELS = """
select model, count(*) as calls, count(*) filter (where not ok) as failed,
       percentile_cont(0.5) within group (order by ms) as median_ms,
       sum(tokens) as tokens, coalesce(sum(cost_usd), 0)::float8 as cost_usd,
       count(*) filter (where unpriced) as unpriced,
       coalesce(sum(c.unsupported), 0) as unsupported, coalesce(sum(c.claims), 0) as claims
from work left join lateral (
    select count(*) filter (where s->>'kind' = 'unverified') as unsupported, count(*) as claims
    from jsonb_array_elements(statements) s
    where s->>'kind' in ('fact', 'calculation', 'unverified')
) c on true
where kind <> 'workflows' or model is not null
group by model order by calls desc
"""
_FAILURES = """
select kind, error, count(*) as count, max(at) as latest from work
where error is not null and not ok group by kind, error order by latest desc limit 8
"""
_APPROVALS = """
select count(*) filter (where status = 'approved') as approved,
       count(*) filter (where status = 'rejected') as rejected,
       count(*) filter (where status = 'expired'
                        or (status = 'pending' and expires_at <= now())) as expired,
       count(*) filter (where status = 'pending' and expires_at > now()) as pending,
       percentile_cont(0.5) within group (order by extract(epoch from decided_at - created_at) / 60)
           filter (where status in ('approved', 'rejected')) as median_minutes
from approvals where org_id = :org and created_at >= :since
"""
_WORKFLOWS = """
select w.name, count(*) as runs, count(*) filter (where r.status = 'completed') as completed,
       count(*) filter (where r.status = 'failed') as failed,
       percentile_cont(0.5) within group (order by s.ms) as median_ms
from workflow_runs r join workflows w on w.org_id = r.org_id and w.id = r.workflow_id
left join lateral (
    select sum(extract(epoch from finished_at - started_at)) * 1000 as ms from workflow_steps
    where org_id = r.org_id and run_id = r.id and output->>'approval_id' is null
) s on true
where r.org_id = :org and r.created_at >= :since
group by w.id, w.name order by runs desc, w.name limit 10
"""


def observe(db: Session, org_id: int, days: int, *, with_errors: bool) -> ObservatoryOut:
    since = db.scalar(
        text("select date_trunc('day', now(), 'utc') - make_interval(days => :back)"),
        {"back": days - 1},
    )

    def rows(query: str) -> list[dict[str, Any]]:
        found = db.execute(text(query), {"org": org_id, "since": since})
        return [dict(row) for row in found.mappings()]

    return ObservatoryOut(
        days=days,
        work=[WorkRow(**row) for row in rows(_WORK + _KINDS)],
        daily=[DayRow(**row) for row in rows(_WORK + _DAILY)],
        models=[
            ModelRow(**row, unsupported=Portion(count=count, of=row.pop("claims")))
            for row in rows(_WORK + _MODELS)
            for count in [row.pop("unsupported")]
        ],
        approvals=ApprovalStats(**rows(_APPROVALS)[0]),
        workflows=[WorkflowRow(**row) for row in rows(_WORKFLOWS)],
        failures=[FailureRow(**row) for row in rows(_WORK + _FAILURES)] if with_errors else None,
    )

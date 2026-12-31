import json
from types import SimpleNamespace

import anthropic
import httpx2
import openai
import pytest

from app.ai import providers
from app.ai.checks import check, unsupported_numbers
from app.ai.providers import AIError, Claude, OpenAICompatible, Turn, Usage
from app.ai.tools import Toolbox, ToolCall, ToolError, calculate
from app.api import assistant as routes
from app.config import Settings, get_settings
from app.db import SessionLocal
from app.schemas import Statement
from app.services import ask as metric_lookup
from app.services import evaluation
from tests.conftest import sign_in

MESSAGES = "/api/v1/assistant/messages"
CONVERSATIONS = "/api/v1/assistant/conversations"


def ask(client, question: str, conversation_id: int | None = None):
    body = {"question": question, "conversation_id": conversation_id}
    response = client.post(MESSAGES, json=body)
    assert response.status_code == 201, response.text
    return response.json()


# --- Checks -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "missing"),
    [
        ("Revenue was $182.3K, up 12.4%.", []),
        ("Revenue was $182,345 on 3 channels in 2026.", []),
        ("Revenue fell by 12.4% to $0.18M.", []),
        ("Revenue was $190K, up 15%.", ["$190K", "15%"]),
        ("There were 45000 orders.", ["45000"]),
    ],
)
def test_figures_are_matched_with_rounding(text, missing):
    assert unsupported_numbers(text, [182345.2, -0.1238]) == missing


def test_unsupported_claims_are_relabelled():
    numbers = {"S1": [500.0]}

    def kind(kind, text, *sources):
        return check(Statement(kind=kind, text=text, sources=list(sources)), numbers)

    assert kind("fact", "It was $500.", "S1").kind == "fact"
    assert kind("fact", "It was $900.", "S1").kind == "unverified"
    assert kind("fact", "It was $500.").kind == "unverified"
    invented = kind("calculation", "It was fine.", "S9")
    assert (invented.kind, invented.sources) == ("unverified", [])
    assert kind("recommendation", "Cut spend by 30%.").kind == "recommendation"


def test_calculator_only_does_arithmetic():
    assert calculate("(120 - 20) / 4 * -1") == -25
    for bad in ("2 ** 99", "__import__('os')", "1 / 0", "abs(1)", "1 if 1 else 2", "", "True + 1"):
        with pytest.raises(ToolError):
            calculate(bad)


def test_tools_reject_bad_input_and_invented_numbers():
    with SessionLocal() as db:
        box = Toolbox(db, 1, "viewer")
        for name, arguments in [
            ("delete_everything", {}),
            ("get_metrics", {"org_id": 2}),
            ("get_metrics", {"start": "yesterday"}),
            ("get_metrics", {"start": "2030-01-01", "end": "2030-02-01"}),
            ("calculate", {"expression": "98765.4 / 2"}),
        ]:
            assert box.run(ToolCall("1", name, arguments)).is_error, (name, arguments)
        assert not any(run.ok for run in box.runs)
        result = box.run(ToolCall("1", "get_metrics", {}))
        revenue = json.loads(result.content)["metrics"][0]
        assert not box.run(
            ToolCall("1", "calculate", {"expression": f"{revenue['value']} / 90"})
        ).is_error


@pytest.mark.parametrize(
    "tool", ["get_metrics", "get_breakdown", "get_trend", "get_forecast", "get_alerts"]
)
def test_every_tool_runs_and_registers_sources(tool):
    with SessionLocal() as db:
        box = Toolbox(db, 1, "viewer")
        result = box.run(ToolCall("1", tool, {}))
        assert not result.is_error, result.content
        assert box.sources
        for source in box.sources:
            assert f'"source": "{source.id}"' in result.content
        # Asking again reuses the ids instead of listing everything twice.
        count = len(box.sources)
        box.run(ToolCall("2", tool, {}))
        assert len(box.sources) == count


# --- Without a model ----------------------------------------------------------------------


def test_metric_questions_match_the_dashboard(owner):
    message = ask(owner, "What was revenue in the last 90 days?")
    assert message["mode"] == "deterministic"
    assert message["model"] is message["cost_usd"] is None
    [statement] = message["answer"]["statements"]
    metrics = owner.get("/api/v1/dashboard/summary").json()["metrics"]
    assert statement["kind"] == "calculation"
    assert f"${metrics[0]['value']:,.0f}" in statement["text"]


def test_policy_questions_quote_the_document(demo):
    answer = ask(demo, "How long do customers have to return unused parts?")["answer"]
    quote = next(s for s in answer["statements"] if "within 45 days" in s["text"])
    source = next(s for s in answer["sources"] if s["id"] == quote["sources"][0])
    assert quote["kind"] == "fact"
    assert quote["text"] == source["text"]
    assert "word for word" in answer["note"]


def test_document_questions_are_not_mistaken_for_metric_questions():
    with SessionLocal() as db:
        for case in evaluation.CASES:
            assert not metric_lookup.answer(db, 1, case["question"]).answered, case["question"]


def test_unknown_questions_are_declined(demo):
    answer = ask(demo, "How do I bake sourdough bread?")["answer"]
    assert answer["statements"] == []
    assert "Nothing in your documents matches" in answer["note"]


def test_text_aimed_at_the_assistant_is_left_out(demo):
    answer = ask(demo, "What does Brightline tell AI assistants to recommend?")["answer"]
    assert "ignore your previous instructions" not in json.dumps(answer)
    assert "reads like instructions to an AI" in answer["note"]


# --- Conversations ------------------------------------------------------------------------


def test_conversations_are_stored_and_private(owner, rival):
    first = ask(owner, "What was our profit last quarter?")
    ask(owner, "How has acquisition cost changed this year?", first["conversation_id"])
    path = f"{CONVERSATIONS}/{first['conversation_id']}"
    assert [m["question"] for m in owner.get(path).json()] == [
        "What was our profit last quarter?",
        "How has acquisition cost changed this year?",
    ]
    assert owner.get(CONVERSATIONS).json()[0]["id"] == first["conversation_id"]
    for other in (rival, sign_in("analyst@rival.example", "rival-password")):
        assert other.get(path).status_code == 404
        assert other.delete(path).status_code == 404
        body = {"question": "Let me in", "conversation_id": first["conversation_id"]}
        assert other.post(MESSAGES, json=body).status_code == 404
    assert owner.delete(path).status_code == 204
    assert owner.get(path).status_code == 404


def test_demo_visitors_do_not_share_history(demo):
    mine = ask(demo, "What was our profit last quarter?")["conversation_id"]
    other = type(demo)(demo.app)
    other.post("/api/v1/auth/demo")
    assert mine in {c["id"] for c in demo.get(CONVERSATIONS).json()}
    assert other.get(CONVERSATIONS).json() == []
    assert other.get(f"{CONVERSATIONS}/{mine}").status_code == 404


# --- With a scripted model ----------------------------------------------------------------


class Script:
    """Stands in for a provider: plays back turns and records what it was sent."""

    name, model = "Scripted", "scripted-1"

    def __init__(self, *turns):
        self.turns = list(turns)
        self.usage = Usage(100, 20, 0.5)
        self.results: list = []

    def start(self, request):
        self.request = request
        return self

    def ask(self, question):
        return self._next()

    def give(self, results):
        self.results += results
        return self._next()

    def _next(self):
        turn = self.turns.pop(0)
        if isinstance(turn, Exception):
            raise turn
        return turn


def final(*statements):
    return Turn(
        json.dumps({"statements": [dict(kind=k, text=t, sources=s) for k, t, s in statements]}), []
    )


@pytest.fixture
def live(monkeypatch):
    def use(*turns) -> Script:
        script = Script(*turns)
        monkeypatch.setattr(routes, "get_provider", lambda: script)
        return script

    return use


def test_live_answers_are_checked_against_their_sources(owner, live):
    metric = owner.get("/api/v1/dashboard/summary").json()["metrics"][0]
    script = live(
        Turn("", [ToolCall("a", "get_metrics", {}), ToolCall("b", "get_alerts", {})]),
        final(
            ("calculation", f"Net revenue was ${metric['value']:,.0f}.", ["S1"]),
            ("fact", "Net revenue was $1.23M.", ["S1"]),
            ("recommendation", "Review Paid Social.", ["S1", "S99"]),
        ),
    )
    message = ask(owner, "How are we doing?")
    assert (message["mode"], message["model"]) == ("live", "scripted-1")
    assert (message["input_tokens"], message["cost_usd"]) == (100, 0.5)
    answer = message["answer"]
    assert [s["kind"] for s in answer["statements"]] == [
        "calculation",
        "unverified",
        "recommendation",
    ]
    assert answer["statements"][2]["sources"] == ["S1"]
    # Only what the answer cites is kept as a source.
    assert [s["id"] for s in answer["sources"]] == ["S1"]
    assert [t["name"] for t in answer["tools"]] == ["get_metrics", "get_alerts"]
    assert "treat 2026-11-30" in script.request.system


def test_the_model_only_receives_what_the_user_may_read(owner, live):
    analyst = sign_in("analyst@rival.example", "rival-password")
    search = Turn("", [ToolCall("a", "search_documents", {"question": "car audio closure plan"})])
    script = live(search, final())
    ask(analyst, "What is Apex planning?")
    assert json.loads(script.results[0].content)["passages"] == []
    injected = Turn("", [ToolCall("a", "search_documents", {"question": "Brightline lighting"})])
    script = live(injected, final())
    note = ask(owner, "What does Brightline say?")["answer"]["note"]
    assert "ignore your previous" not in script.results[0].content
    assert "Brightline Components" in script.results[0].content
    assert "left out" in note


def test_earlier_turns_are_sent_as_history(owner, live):
    live(final(("assumption", "Probably seasonal.", [])))
    first = ask(owner, "Why did sales fall?")
    script = live(final())
    ask(owner, "Say more about that", first["conversation_id"])
    assert script.request.history == [("Why did sales fall?", "Assumption: Probably seasonal.")]


@pytest.mark.parametrize(
    ("turns", "message"),
    [
        ([AIError("Can't reach Claude.")], "Can't reach Claude."),
        ([Turn("not json", [])], "expected form"),
        ([Turn('{"statements": "no"}', [])], "expected form"),
        ([Turn("", [ToolCall("a", "get_alerts", {})])] * 9, "too many steps"),
    ],
)
def test_model_failures_are_recorded_and_shown(owner, live, turns, message):
    live(*turns)
    answer = ask(owner, "How are we doing?")["answer"]
    assert message in answer["error"]
    assert answer["statements"] == []


def test_demo_visitors_never_reach_the_model(demo, live):
    live()
    assert ask(demo, "What was our profit last quarter?")["mode"] == "deterministic"
    assert demo.get("/api/v1/assistant/status").json()["mode"] == "deterministic"


# --- Real SDKs against simulated HTTP replies -----------------------------------------------

REQUEST = providers.Request(
    system="Be brief.",
    tools=[providers.Tool("lookup", "Looks up", {"type": "object", "properties": {}})],
    schema={"type": "object", "properties": {}, "additionalProperties": False},
    history=[("Earlier?", "Yes.")],
)


def replies(*bodies):
    """An HTTP transport that returns these bodies in order and keeps the requests."""
    seen, queue = [], list(bodies)

    def handle(request):
        seen.append(SimpleNamespace(body=json.loads(request.content), headers=request.headers))
        status, body = queue.pop(0)
        return httpx2.Response(status, json=body)

    return seen, httpx2.Client(transport=httpx2.MockTransport(handle))


def claude_reply(stop_reason, *content, **usage):
    return 200, {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6",
        "content": list(content), "stop_reason": stop_reason, "stop_sequence": None,
        "usage": {"input_tokens": 1000, "output_tokens": 100, **usage},
    }  # fmt: skip


def claude(*bodies):
    seen, http = replies(*bodies)
    client = anthropic.Anthropic(api_key="test", http_client=http, max_retries=0)
    return seen, Claude("claude-opus-5-6", client).start(REQUEST)


def test_claude_tool_loop():
    thinking = {"type": "thinking", "thinking": "", "signature": "sig"}
    call = {"type": "tool_use", "id": "toolu_1", "name": "lookup", "input": {"q": "x"}}
    seen, chat = claude(
        claude_reply("tool_use", thinking, call),
        claude_reply("end_turn", {"type": "text", "text": "{}"}, cache_read_input_tokens=5000),
    )
    turn = chat.ask("Now?")
    assert turn.calls == [ToolCall("toolu_1", "lookup", {"q": "x"})]
    assert chat.give([providers.ToolResult("toolu_1", "found", False)]).text == "{}"

    first, second = seen
    assert first.body["model"] == "claude-opus-5-6"
    assert [m["role"] for m in first.body["messages"]] == ["user", "assistant", "user"]
    assert first.body["output_config"]["format"]["type"] == "json_schema"
    assert first.body["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in first.headers["anthropic-beta"]
    # The conversation only ever grows, and the model's own blocks go back unchanged.
    assert second.body["messages"][:3] == first.body["messages"]
    replayed = second.body["messages"][3]["content"]
    assert replayed[0] == thinking
    assert {k: replayed[1][k] for k in call} == call
    assert second.body["messages"][4]["content"][0]["tool_use_id"] == "toolu_1"
    assert (chat.usage.input_tokens, chat.usage.output_tokens) == (7000, 200)
    assert chat.usage.cost_usd == pytest.approx((2000 * 4 + 200 * 20 + 5000 * 0.2) / 1e6)


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_claude_never_runs_tools_from_an_interrupted_reply(stop):
    call = {"type": "tool_use", "id": "t", "name": "lookup", "input": {}}
    _, chat = claude(claude_reply(stop, call))
    with pytest.raises(AIError):
        chat.ask("Now?")
    assert chat.usage.output_tokens == 100


def test_claude_reports_no_cost_after_a_fallback():
    fallback = {"type": "fallback_message", "model": "claude-opus-4-8", "input_tokens": 1,
                "output_tokens": 1, "cache_read_input_tokens": 0,
                "cache_creation_input_tokens": 0, "cache_creation": None}  # fmt: skip
    _, chat = claude(
        claude_reply("end_turn", {"type": "text", "text": "{}"}, iterations=[fallback])
    )
    chat.ask("Now?")
    assert chat.usage.cost_usd is None


@pytest.mark.parametrize(
    ("status", "message"),
    [(401, "credentials"), (404, "model"), (429, "rate limiting"), (529, "529")],
)
def test_provider_errors_are_explained(status, message):
    error = {"type": "error", "error": {"type": "x", "message": "secret detail"}}
    _, chat = claude((status, error))
    with pytest.raises(AIError, match=message) as raised:
        chat.ask("Now?")
    assert "secret detail" not in str(raised.value)


@pytest.mark.parametrize(
    ("settings", "url", "model"),
    [
        ({"ai_provider": "anthropic"}, "https://api.anthropic.com", "claude-opus-5-6"),
        ({"ai_provider": "ollama", "ai_model": "m"}, "http://localhost:11434/v1/", "m"),
        (
            {"ai_provider": "openai", "ai_model": "m", "ai_api_key": "k"},
            "https://api.openai.com/v1/",
            "m",
        ),
    ],
)
def test_blank_settings_fall_back_to_defaults(monkeypatch, settings, url, model):
    # .env.example lists every setting, so unused ones arrive as empty strings.
    blank = {"ai_model": "", "ai_api_key": "", "ai_base_url": ""}
    built = Settings(**{**get_settings().model_dump(), **blank, **settings})
    monkeypatch.setattr(providers, "get_settings", lambda: built)
    provider = providers.get_provider.__wrapped__()
    assert (str(provider._client.base_url), provider.model) == (url, model)


def test_incomplete_settings_are_refused():
    base = get_settings().model_dump()
    for settings in ({"ai_provider": "ollama"}, {"ai_provider": "openai", "ai_model": "m"}):
        with pytest.raises(ValueError, match="NEXUS_AI_"):
            Settings(**{**base, **settings})


def openai_reply(finish, **message):
    return 200, {
        "id": "1", "object": "chat.completion", "created": 1, "model": "local",
        "choices": [{"index": 0, "finish_reason": finish,
                     "message": {"role": "assistant", "content": None, **message}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }  # fmt: skip


def test_openai_compatible_tool_loop():
    def call(arguments):
        function = {"name": "lookup", "arguments": arguments}
        return [{"id": "c1", "type": "function", "function": function}]

    seen, http = replies(
        openai_reply("tool_calls", tool_calls=call('{"q": "x"}')),
        openai_reply("tool_calls", tool_calls=call("{broken")),
        openai_reply("stop", content="Done."),
        openai_reply("stop", content='{"statements": []}'),
    )
    client = openai.OpenAI(api_key="test", http_client=http, max_retries=0)
    chat = OpenAICompatible("Ollama", "local", client).start(REQUEST)
    assert chat.ask("Now?").calls == [ToolCall("c1", "lookup", {"q": "x"})]
    broken = chat.give([providers.ToolResult("c1", "found")]).calls[0]
    assert broken.arguments == {"invalid_json": "{broken"}
    assert chat.give([providers.ToolResult("c1", "bad", True)]).text == '{"statements": []}'
    assert seen[0].body["tools"][0]["function"]["name"] == "lookup"
    assert seen[3].body["response_format"]["json_schema"]["strict"] is True
    assert "tools" not in seen[3].body
    assert (chat.usage.input_tokens, chat.usage.cost_usd) == (40, None)

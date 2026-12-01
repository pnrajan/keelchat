"""Typed items: what a reply shows besides its text, and how a channel without a renderer says it."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from keelchat.analytics.models import AnalysisResult
from keelchat.channels import CHANNELS
from keelchat.runtime.context import OutboundMessage, TurnFacts
from keelchat.runtime.items import ChartHint, Column, Entry, Listing, Table, chart_hint

REGIONS = Table(
    title="Revenue by region",
    columns=[Column(name="region", type="text"), Column(name="revenue", type="number")],
    rows=[["US", 30990], ["EU", 12000]],
    row_count=2,
)


def result(columns: list[tuple[str, str]], rows: list[list[object]], status: str = "ok") -> AnalysisResult:
    return AnalysisResult.model_validate(
        {
            "status": status,
            "input": {"question": "q", "resolved_question": "Revenue by region", "dataset": "sales", "dataset_version": "v1"},
            "data": {
                "sql": "SELECT 1",
                "columns": [{"name": n, "type": "ANY", "kind": k} for n, k in columns],
                "rows": rows,
                "row_count": len(rows),
                "truncated": False,
            },
            "outcome": {"method": "sql", "findings": [], "statistics": {}, "limitations": [], "attempts": {"sql": 1}},
            "summary": "US leads.",
            "recommendations": [{"action": f"Do {i}", "rationale": "r", "based_on": ["F1"], "confidence": "low"} for i in range(5)],
        }
    )


def test_a_chart_must_point_at_the_tables_own_columns():
    with pytest.raises(ValidationError, match="chart.y"):
        Table(**{**REGIONS.model_dump(), "chart": {"mark": "bar", "x": "region", "y": "sales"}})
    ok = Table(**{**REGIONS.model_dump(), "chart": {"mark": "bar", "x": "region", "y": "revenue"}})
    assert ok.chart is not None and ok.chart.mark == "bar"


def test_code_picks_the_chart_from_the_column_types():
    num, text, date = Column(name="n", type="number"), Column(name="t", type="text"), Column(name="d", type="date")
    assert chart_hint([date, num], [["2024-01", 1]]) == ChartHint(mark="line", x="d", y="n")
    assert chart_hint([text, num], [["a", 1], ["b", 2]]) == ChartHint(mark="bar", x="t", y="n")
    assert chart_hint([text, num], [[f"c{i}", i] for i in range(21)]) is None  # too many categories for a bar
    assert chart_hint([num, Column(name="m", type="number")], [[1, 2]]) == ChartHint(mark="point", x="n", y="m")
    assert chart_hint([date, text, num], [["2024-01", "a", 1], ["2024-01", "b", 2]]) == ChartHint(mark="line", x="d", y="n", series="t")
    assert chart_hint([text, num, Column(name="m", type="number")], [["a", 1, 2]]) is None
    assert chart_hint([num], [[1]]) is None


def test_text_fallbacks_say_the_same_as_the_old_renderers():
    jobs = Listing.from_rows([{"id": "j1", "title": "Backend Engineer", "location": "Austin", "pay": "$120k"}, {"title": "Analyst"}], select="one")
    assert jobs.text("as posted") == "1. Backend Engineer — Austin — $120k (as posted)\n2. Analyst (as posted)"
    options = Listing(entries=[Entry(key="a", label="Yes"), Entry(key="b", label="No")], select="one")
    assert options.text("as posted") == "(a) Yes\n(b) No"  # a keyed entry is picked by its key, and is never "as posted"
    assert Listing(title="Sources", entries=[Entry(label="Benefits")]).text() == "Sources:\n1. Benefits"
    assert REGIONS.text() == "Revenue by region (2 rows)\nregion, revenue\nUS, 30990\nEU, 12000"
    long = Table(title="t", columns=REGIONS.columns, rows=[["r", i] for i in range(9)], row_count=40)
    assert long.text().endswith("r, 4\n… and 35 more")


def test_an_analysis_shows_as_a_table_with_a_chart():
    (table,) = result([("region", "text"), ("revenue", "number")], [["US", 30990.0], ["EU", 12000.0]]).items()
    assert isinstance(table, Table) and table.title == "Revenue by region" and table.row_count == 2
    assert [c.type for c in table.columns] == ["text", "number"] and table.chart == ChartHint(mark="bar", x="region", y="revenue")
    (series,) = result([("month", "date"), ("orders", "number")], [["2024-01-01", 3]]).items()
    assert series.chart == ChartHint(mark="line", x="month", y="orders")
    assert result([], [], status="failed").items() == []  # nothing to show
    assert result([("flag", "bool")], [[True]]).items()[0].chart is None


def test_channels_render_items_or_fall_back_to_text():
    jobs = Listing.from_rows([{"title": "Backend Engineer", "location": "Austin"}], select="one")
    msg = OutboundMessage("Here you go", items=[jobs, REGIONS], facts=TurnFacts(resume_token="x"))
    web = CHANNELS["web"].render(msg)[0].payload
    assert web["items"][0]["kind"] == "list" and web["items"][1]["chart"] is None and web["facts"]["resume_token"] == "x"
    sms = " ".join(m.text for m in CHANNELS["sms"].render(msg))
    assert "1. Backend Engineer — Austin" in sms and "US, 30990" in sms and "resume" not in sms
    wa = CHANNELS["whatsapp"].render(msg)
    rows = wa[-1].payload["interactive"]["action"]["sections"][0]["rows"]
    assert rows == [{"id": "1", "title": "Backend Engineer", "description": "Austin"}]  # only a selectable listing becomes a WhatsApp list
    assert all(m.payload.get("type") != "interactive" for m in CHANNELS["whatsapp"].render(OutboundMessage("x", items=[REGIONS])))
    again = OutboundMessage.from_dict(msg.to_dict())
    assert again == msg


# ---------------------------------------------------------------- guardrails: what can never happen


def test_only_the_two_kinds_exist_and_nothing_else_gets_in():
    """An item is a Table or a Listing with exactly the declared fields: a model cannot smuggle markup, an unknown kind or
    an extra field into what a channel renders."""
    from keelchat.runtime.items import ITEMS

    with pytest.raises(ValidationError):
        ITEMS.validate_python([{"kind": "image", "url": "https://x/y.png"}])
    with pytest.raises(ValidationError):
        ITEMS.validate_python([{**REGIONS.model_dump(), "html": "<script>"}])
    with pytest.raises(ValidationError):
        Listing(entries=[{"label": "a", "onclick": "x()"}])  # type: ignore[list-item]
    with pytest.raises(ValidationError, match="select"):
        Listing(entries=[Entry(label="a")], select="buttons")  # type: ignore[arg-type]


def test_facts_never_reach_a_text_channel_and_items_survive_the_cache():
    """Facts are for the console: SMS, Slack and WhatsApp never carry the resume token, the plan or the analysis. The
    outbound message is JSON through the duplicate cache and the session store and comes back identical."""
    import json

    from keelchat.runtime.items import Thought
    from keelchat.state.models import Turn

    facts = TurnFacts(
        resume_token="tok-secret",
        reasoning=Thought(need="n", unknown="", plan=["p1"], rules=[], added_rules=[]),
        analysis=result([("region", "text")], [["US"]]),
    )
    msg = OutboundMessage("Reply", items=[REGIONS], facts=facts)
    for ch in ("sms", "slack", "whatsapp"):
        rendered = " ".join(m.text + json.dumps(m.payload) for m in CHANNELS[ch].render(msg))
        assert "tok-secret" not in rendered and "p1" not in rendered and "SELECT" not in rendered and "US, 30990" in rendered
    web = CHANNELS["web"].render(msg)[0].payload
    assert web["facts"]["resume_token"] == "tok-secret" and web["facts"]["analysis"]["data"]["sql"] == "SELECT 1"
    assert OutboundMessage.from_dict(json.loads(json.dumps(msg.to_dict()))) == msg  # Redis and Postgres see JSON
    turn = Turn.model_validate_json(Turn(role="agent", text="Reply", items=[REGIONS]).model_dump_json())
    assert turn.items == [REGIONS]
    assert Turn.model_validate({"role": "agent", "text": "old"}).items == []  # rows written before items exist still load


def test_survey_options_and_sources_are_listings():
    from keelchat.capabilities.nodes.survey import _options_block
    from keelchat.capabilities.nodes.survey_answers import SurveyQuestion

    (one,) = _options_block(SurveyQuestion(key="src", prompt="How did you hear about us?", kind="single_choice", options=["Search engine", "A friend"]))
    assert isinstance(one, Listing) and one.select == "one" and one.text() == "(a) Search engine\n(b) A friend"
    (many,) = _options_block(SurveyQuestion(key="why", prompt="What matters?", kind="multi_choice", options=["Price", "Quality"], max_select=2))
    assert many.select == "many"
    assert _options_block(SurveyQuestion(key="open", prompt="Anything else?")) == []
    rows = CHANNELS["whatsapp"].render(OutboundMessage("Pick", items=[one]))[-1].payload["interactive"]["action"]["sections"][0]["rows"]
    assert [r["id"] for r in rows] == ["a", "b"]  # a WhatsApp reply carries the letter the survey parses


def test_column_kinds_come_from_the_frame_not_the_type_name():
    """pandas classifies the result's columns: a DECIMAL (objects to pandas) is a number, a DATE a date, a flag a bool."""
    import duckdb
    import pandas as pd

    from keelchat.analytics.duck import column_kind

    frame = duckdb.sql("SELECT DATE '2024-01-01' AS d, 1.50::DECIMAL(10,2) AS amount, 3::BIGINT AS n, true AS ok, 'x' AS name, NULL::VARCHAR AS empty").df()
    assert [column_kind(frame[c]) for c in frame.columns] == ["date", "number", "number", "bool", "text", "text"]
    # a month formatted as text by the SQL (strftime) is still a date, so a trend draws a line; a code like US is not
    months = duckdb.sql("SELECT * FROM (VALUES ('2026-01'), ('2026-02')) t(m) UNION ALL SELECT NULL").df()
    assert column_kind(months["m"]) == "date" and column_kind(pd.Series(["US", "2026-01"])) == "text"

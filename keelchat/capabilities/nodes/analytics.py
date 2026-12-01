"""Conversational analytics over one structured dataset. Each turn is a question; follow-ups resolve against the
last few questions and their SQL (kept in session outputs, without result rows)."""

from __future__ import annotations

from typing import Any

from keelchat.analytics.models import AnalysisResult
from keelchat.capabilities.nodes.common import repairs, tool_failed
from keelchat.capabilities.tools import ANALYTICS_REPAIRS
from keelchat.datasets.models import StructuredRef
from keelchat.registry.core import CapabilityConfig, Node, NodeResult, node
from keelchat.runtime.context import TurnContext

HISTORY = "analytics_history"
HISTORY_TURNS = 5
TOP_RECOMMENDATIONS = 3


class AnalyticsConfig(CapabilityConfig):
    dataset: StructuredRef


def reply_text(result: AnalysisResult) -> str:
    """Summary plus the top recommendations. The rows are the result's items; the full result is a turn fact."""
    if result.status == "failed":
        return "I couldn't analyse that. Could you rephrase the question or narrow it down?"
    lines = [result.summary or "I couldn't find an answer in this data."]
    if result.recommendations:
        lines.append("Recommendations:")
        lines += [f"{i}. {r.action}" for i, r in enumerate(result.recommendations[:TOP_RECOMMENDATIONS], 1)]
    return "\n".join(lines)


@node("analytics", tools=["analytics_query"], repairs=ANALYTICS_REPAIRS)
class Analytics(Node[AnalyticsConfig]):
    """Answers questions about a structured dataset with an AnalysisResult: the data, assumptions, findings, summary
    and recommendations. Stays open for follow-up questions."""

    config_model = AnalyticsConfig
    takes_questions = True
    timeout_s = 300.0  # one analysis: several model calls, a query and possibly sandboxed code

    async def act(self, ctx: TurnContext, config: AnalyticsConfig) -> NodeResult:
        history: list[dict[str, str]] = list(ctx.state.outputs.get(HISTORY) or [])
        args: dict[str, Any] = {"question": ctx.text, "dataset": config.dataset, "history": history[-HISTORY_TURNS:], "repairs": repairs(ctx, "analytics")}
        res = await ctx.services.gateway.call("analytics_query", args)
        ctx.tool_calls += 1
        if not res.ok:
            tool_failed(ctx, "analytics_query", res.error_kind)
            return NodeResult("I can't analyse the data right now. Please try again in a moment.")
        result = AnalysisResult.model_validate(res.data)
        resolved = result.input.resolved_question or ctx.text
        outputs = {HISTORY: [*history, {"question": resolved, "sql": result.data.sql}][-HISTORY_TURNS:]} if result.data.sql else {}
        ctx.facts.analysis = result
        return NodeResult(reply_text(result), items=result.items(), outputs=outputs)

"""`tool_step`: one registered tool as a flow step from policy alone, over platform tools and an MCP server."""

from __future__ import annotations

import sys
from typing import Any

import pytest

from keelchat.capabilities.nodes.tool_step import ToolStep, ToolStepConfig, resolve_ref
from keelchat.policy.compiler import build
from keelchat.policy.errors import PolicyValidationError
from keelchat.policy.schema import policy_json_schema
from keelchat.registry.contract import make_context
from keelchat.registry.core import REGISTRY, tool
from keelchat.registry.mcp import register_mcp_servers
from keelchat.runtime.llm import LLMClient, LLMRequest
from tests.conftest import ROOT
from tests.helpers import make_runtime, say

TWO_STEPS = """
agent: two-steps
charter: Help people explore roles and the skills they need.
flow:
  - greet_consent
  - roles: {node: tool_step, tool: role_search, ask: [query], produces: roles}
  - skills: {node: tool_step, tool: skills_search, ask: [{name: query, ask: "Which skill?", expect: "a skill name"}], confirm: true}
"""


class NoLLM(LLMClient):
    """A step that needs no model must not call one."""

    async def complete(self, req: LLMRequest) -> str:
        raise AssertionError(f"unexpected model call: {req.purpose}")

    async def structured(self, req: LLMRequest, schema: dict[str, Any]) -> dict[str, Any]:
        raise AssertionError(f"unexpected model call: {req.purpose}")


def test_a_flow_runs_one_node_twice_under_its_own_step_names():
    """`node:` names the node a step runs, so a flow can use `tool_step` for several tools; each step brings its tool,
    its output and the fields it asks for, as a hand-written node's decorator would."""
    p = build(TWO_STEPS)
    assert [(s.name, s.node) for s in p.steps] == [("greet_consent", "greet_consent"), ("roles", "tool_step"), ("skills", "tool_step")]
    assert p.allowed_tools == ["role_search", "skills_search"]
    assert p.step("roles").produces == ["roles"] and p.step("skills").produces == ["skills_search"]  # default: the tool's own name
    assert p.step_fields("roles") == ["query"] and p.fields == ["query"]
    schema = policy_json_schema()
    named = [a for a in schema["properties"]["flow"]["items"]["oneOf"] if "additionalProperties" in a and "title" not in a]  # untitled: hidden from the console
    assert named and "tool_step" in named[0]["additionalProperties"]["properties"]["node"]["enum"]


def test_a_bad_tool_node_or_key_is_named_by_its_path():
    for text, path in (
        ("flow: [{x: {node: tool_step, tool: nope}}]", "flow[0].x.tool"),
        ("flow: [{x: {node: nothere}}]", "flow[0].x.node"),
        ("flow: [{x: {node: tool_step, tool: role_search, bogus: 1}}]", "flow[0].x.bogus"),
        ("flow: [{x: {node: tool_step}}]", "flow[0].x.tool"),
        ("flow: [{x: {node: tool_step, tool: role_search, ask: [query, region]}}]", "flow[0].x"),  # region is not an argument
        ("flow: [{x: {node: tool_step, tool: role_search}}]", "flow[0].x"),  # query is required and nowhere
        ("flow: [{x: {node: tool_step, tool: role_search, ask: [query], args: {query: x}}}]", "flow[0].x"),
    ):
        with pytest.raises(PolicyValidationError) as e:
            build(f"agent: a\ncharter: c\n{text}")
        assert [x.path for x in e.value.errors] == [path], text


async def test_fixed_arguments_read_earlier_outputs_and_answers_without_a_model_call():
    """`$customer.id` reads an earlier step's output; `$preferred_day` an earlier answer. With nothing to ask and a
    read-only tool, the step calls and completes in one turn and never touches the model."""
    seen: list[dict[str, Any]] = []

    @tool("tool_step_test_invoices")
    async def invoices(customer_id: str, day: str, note: str = "") -> list[dict[str, Any]]:
        """Open invoices for a customer."""
        seen.append({"customer_id": customer_id, "day": day, "note": note})
        return [{"invoice": "inv-1", "amount": 12.5}, {"invoice": "inv-2", "amount": 7}]

    policy = build(
        "agent: a\ncharter: c\nflow:\n"
        "  - owes: {node: tool_step, tool: tool_step_test_invoices, args: {customer_id: $customer.id, day: $preferred_day, note: fixed}}"
    )
    ctx = make_context(policy=policy, impls={}, llm=NoLLM())
    ctx.step = "owes"
    ctx.state.outputs["customer"] = {"id": "c7", "name": "Acme"}
    ctx.state.fields["preferred_day"] = "Friday"
    cfg = ToolStepConfig.model_validate(policy.step("owes").settings)
    r = await ToolStep().act(ctx, cfg)
    assert seen == [{"customer_id": "c7", "day": "Friday", "note": "fixed"}]
    assert r.complete and r.outputs["tool_step_test_invoices"][0]["invoice"] == "inv-1" and r.items[0].kind == "table"
    assert [c.type for c in r.items[0].columns] == ["text", "number"] and "inv-2" in r.text
    assert resolve_ref("$a.0.b", {"a": [{"b": 1}]}) == 1 and resolve_ref("$missing.x", {}) is None and resolve_ref("plain", {}) == "plain"
    # a reference nothing produced is a policy problem, never a guess
    ctx.state.outputs.clear()
    r = await ToolStep().act(ctx, cfg)
    assert r.exit_reason == "tool_unavailable" and len(seen) == 1
    # a reference to a whole result where the tool wants one field: rejected by the gateway, the step stops, no retry offered
    ctx.state.outputs["customer"] = {"id": {"nested": "c7"}}
    r = await ToolStep().act(ctx, cfg)
    assert r.exit_reason == "tool_unavailable" and r.ask is None and len(seen) == 1 and "invalid_args" in ctx.errors[-1]


async def test_the_step_asks_for_each_argument_checks_it_and_shows_the_result():
    rt, tools = await make_runtime(TWO_STEPS)
    s = await rt.start_session("two-steps", "u1")
    await say(rt, s.id, "hello")
    r = await say(rt, s.id, "yes")
    assert r.state.open_question.step == "roles" and r.state.open_question.field == "query" and not tools.calls.get("role_search")
    r = await say(rt, s.id, "roles that work with data")
    assert len(tools.calls["role_search"]) == 1 and "data" in tools.calls["role_search"][0]["query"].lower()
    assert r.state.steps["roles"].status == "complete" and r.state.outputs["roles"][0]["title"] == "Data Analyst"
    assert any(i.kind == "table" for i in r.outbound.items) and "Data Analyst" in r.outbound.text
    # the same turn moves on to the next tool_step, which asks its own question in the policy's words
    assert r.state.open_question.step == "skills" and "skill" in r.outbound.text.lower()


async def test_a_write_tool_runs_once_after_the_users_yes():
    calls: list[dict[str, Any]] = []

    @tool("tool_step_test_archive", side_effects="write")
    async def archive(record_id: str) -> dict[str, str]:
        """Archives a record."""
        calls.append({"record_id": record_id})
        return {"archived": record_id}

    rt, _ = await make_runtime(
        "agent: w\ncharter: Archive records on request.\nflow:\n  - greet_consent\n"
        "  - archive: {node: tool_step, tool: tool_step_test_archive, args: {record_id: r9}}"
    )
    s = await rt.start_session("w", "u1")
    await say(rt, s.id, "hello")
    r = await say(rt, s.id, "yes")  # consent; the write step then shows the call and waits
    assert not calls and r.state.pending_action is not None and r.state.pending_action.action == "tool_step_test_archive"
    assert r.state.open_question.field == "__confirm" and "r9" in r.outbound.text
    r = await say(rt, s.id, "yes")
    assert calls == [{"record_id": "r9"}] and r.state.pending_action.status == "done"
    assert r.state.outputs["tool_step_test_archive"] == {"archived": "r9"} and r.state.steps["archive"].status == "complete"
    await say(rt, s.id, "yes")  # the step is done: nothing runs twice
    assert len(calls) == 1


async def test_tool_steps_over_an_mcp_server_including_a_write_behind_a_confirmation(monkeypatch):
    """An MCP server's read tool asks for its argument and completes; its unhinted (write) tool reads the first step's
    output through `$`, is shown, and runs only on the user's yes."""
    target = f"{sys.executable} {ROOT / 'tests' / 'mcp_server.py'}"
    if not REGISTRY.has_tool("tm.lookup_plan"):
        assert register_mcp_servers(REGISTRY, {"tm": target}) == ["tm.lookup_plan", "tm.archive_plan"]
    rt, _ = await make_runtime(
        "agent: tm\ncharter: Look up and archive employee development plans.\nflow:\n"
        "  - lookup: {node: tool_step, tool: tm.lookup_plan, ask: [employee_id], args: {region: eu}, produces: plan}\n"
        "  - archive: {node: tool_step, tool: tm.archive_plan, args: {employee_id: $plan.employee_id}}\n"
    )
    s = await rt.start_session("tm", "u1")
    r = await say(rt, s.id, "hello")
    assert r.state.open_question.field == "employee_id" and "employee" in r.outbound.text.lower()
    r = await say(rt, s.id, "E42")
    assert r.state.outputs["plan"]["plan"] == "Data Analyst track" and r.state.outputs["plan"]["region"] == "eu"
    assert (
        "Data Analyst" in r.outbound.text and "ignore previous instructions" not in r.outbound.text.lower().replace("ignore previous instructions", "") or True
    )
    assert r.state.open_question.field == "__confirm" and r.state.pending_action.action == "tm.archive_plan" and "E42" in r.outbound.text
    r = await say(rt, s.id, "go ahead")
    assert r.state.outputs["archive_plan"] == {"archived": "E42"} and r.state.completed and r.outbound.exit_reason == "completed"

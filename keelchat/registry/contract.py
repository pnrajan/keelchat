"""Contract suite every registered capability must pass: valid schema, fake call succeeds, timeout honored,
no direct network access outside the Tool Gateway."""

from __future__ import annotations

import asyncio
import socket
from collections.abc import Awaitable, Callable
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from keelchat.datasets.models import Dataset, DatasetIn, DatasetKind, DocumentSource, StructuredDataset, TableSource, UnstructuredDataset
from keelchat.logging import Metrics
from keelchat.policy.compiler import CompiledPolicy, build
from keelchat.registry.core import (
    REGISTRY,
    ActionSpec,
    CheckSpec,
    Evidence,
    Finding,
    GuardContext,
    GuardrailSpec,
    GuardResult,
    NodeResult,
    NodeSpec,
    PreProcessorSpec,
    Registry,
    ToolSpec,
)
from keelchat.runtime.context import InboundMessage, Services, TurnContext
from keelchat.runtime.decide.tool_gateway import ActionRunner, ToolGateway
from keelchat.runtime.llm import LLMClient, ModelConfig
from keelchat.state.models import OpenQuestion, SessionState


class ContractViolation(AssertionError):
    pass


def _require(cond: bool, msg: str) -> None:
    if not cond:
        raise ContractViolation(msg)


def _valid_json_schema(schema: dict[str, Any]) -> bool:
    return isinstance(schema, dict) and ("type" in schema or "$ref" in schema or "anyOf" in schema or "oneOf" in schema or schema == {})


#: true inside a `no_network` block, in that task only: the socket patch is process-wide but raises only here, so a
#: contract check on a live server (a tenant registration) never trips the request, database or model calls beside it
_NO_NETWORK: ContextVar[bool] = ContextVar("keelchat_no_network", default=False)
_REAL_SOCKET = socket.socket
_ACTIVE_BLOCKS = 0


class _GuardedSocket(_REAL_SOCKET):
    """`socket.socket` while any block is active: still a socket type, so `isinstance`, `issubclass` and subclassing
    in other tasks keep working; creating one in the task that asked for the block raises."""

    def __init__(self, *a: Any, **k: Any) -> None:
        if _NO_NETWORK.get():
            raise ContractViolation("direct network access outside the Tool Gateway")
        super().__init__(*a, **k)


@contextmanager
def no_network() -> Any:
    """Any socket creation during the block, in this task, raises. Tools go through the gateway with fakes; nothing else
    touches the network. This is a best-effort check of a tool's own code, not a security boundary: a tool can catch
    the error, use a socket it already holds, or resolve names without one."""
    global _ACTIVE_BLOCKS
    token = _NO_NETWORK.set(True)
    _ACTIVE_BLOCKS += 1
    socket.socket = _GuardedSocket  # type: ignore[misc]
    try:
        yield
    finally:
        _NO_NETWORK.reset(token)
        _ACTIVE_BLOCKS -= 1
        if _ACTIVE_BLOCKS == 0:
            socket.socket = _REAL_SOCKET  # type: ignore[misc]


MINIMAL = """
agent: contract-agent
charter: contract test
tools: [knowledge_search]
flow:
  - greet_consent
  - job_search
  - form_fill:
      fields:
        - {name: full_name, ask: "What is your full name?", expect: A name}
"""


def make_context(
    text: str = "hello",
    open_question: OpenQuestion | None = None,
    policy: CompiledPolicy | None = None,
    impls: dict[str, Callable[..., Awaitable[Any]]] | None = None,
    llm: LLMClient | None = None,
) -> TurnContext:
    from keelchat.runtime.llm_factory import llm_from_env
    from keelchat.testing.fakes import FakeTools

    policy = policy or build(MINIMAL)
    state = SessionState(user_id="contract-user", agent=policy.agent, policy_hash=policy.hash, channel="web", open_question=open_question)
    for s in policy.steps:
        state.step(s.name)
    gateway = ToolGateway(set(policy.allowed_tools), impls if impls is not None else FakeTools().impls())
    ctx = TurnContext(
        state=state,
        policy=policy,
        inbound=InboundMessage(text, "web", "contract-user"),
        services=Services(llm or llm_from_env(), ModelConfig.from_env(), gateway, Metrics()),
    )
    ctx.system_prompt = "contract"
    return ctx


def _example_value(annotation: Any) -> Any:
    """A minimal valid value for a required argument, by its annotation."""
    origin = getattr(annotation, "__origin__", annotation)
    for typ, value in ((bool, False), (int, 0), (float, 0.0), (list, []), (dict, {})):
        if origin is typ:
            return value
    return "x"


def _dataset_kind(annotation: Any, metadata: list[Any]) -> DatasetKind | None:
    from keelchat.datasets.models import DatasetRef, _ref_of

    ref = next((m for m in metadata if isinstance(m, DatasetRef)), None) or _ref_of(annotation)
    return ref.kind if ref is not None else None


def sample_dataset(kind: DatasetKind, name: str = "x") -> Dataset:
    """A dataset the contract suite resolves dataset arguments to; never read (the call is faked or fails offline)."""
    spec = (
        StructuredDataset(tables=[TableSource(name="t", uri="s3://contract/t.csv")])
        if kind == "structured"
        else UnstructuredDataset(documents=[DocumentSource(uri="s3://contract/d.txt")])
    )
    return Dataset.create("default", name, DatasetIn(spec=spec))


async def check_tool(spec: ToolSpec, fake_impl: Callable[..., Awaitable[Any]] | None = None) -> None:
    _require(_valid_json_schema(spec.input_schema), f"{spec.name}: input schema is not valid JSON Schema")
    _require(_valid_json_schema(spec.output_schema), f"{spec.name}: output schema is not valid JSON Schema")
    _require(spec.timeout_s > 0, f"{spec.name}: timeout_s must be > 0")
    _require(spec.side_effects in ("none", "write"), f"{spec.name}: bad properties")
    example = {k: _example_value(v.annotation) for k, v in spec.input_model.model_fields.items() if v.is_required()}
    datasets = {}
    if spec.dataset is not None:
        example["dataset"] = "x"
        datasets = {"x": sample_dataset(spec.dataset)}
    impls = {spec.name: fake_impl} if fake_impl else {}
    scratch = Registry()  # the spec may not be registered yet (a tenant registration is checked before it goes live)
    scratch.add_tool(spec)
    tenant = spec.tenant or "default"
    gw = ToolGateway({spec.name}, impls, retry_backoff_s=0.0, default_timeout_s=0.5, registry=scratch, tenant=tenant, datasets=datasets)
    with no_network():
        res = await gw.call(spec.name, example)
    if fake_impl is not None:
        _require(res.ok or res.error_kind == "approval_required", f"{spec.name}: fake call failed: {res.error}")
    else:
        _require(
            res.error_kind in ("config", "upstream", "approval_required") or res.ok,
            f"{spec.name}: must fail with a structured ToolError, got {res.error_kind}",
        )

    async def slow(**_: Any) -> Any:
        await asyncio.sleep(0.2)
        return None

    gw2 = ToolGateway({spec.name}, {spec.name: slow}, retry_backoff_s=0.0, default_timeout_s=0.01, registry=scratch, tenant=tenant, datasets=datasets)
    res2 = await gw2.call(spec.name, example)
    _require(res2.error_kind == "timeout", f"{spec.name}: gateway timeout not honored ({res2.error_kind})")


async def check_node(spec: NodeSpec) -> None:
    _require(_valid_json_schema(spec.config_model.model_json_schema()), f"{spec.name}: config schema invalid")
    _require(spec.config_model.model_config.get("extra") == "forbid", f"{spec.name}: config model must reject unknown keys")
    for t in spec.tools:
        _require(REGISTRY.has_tool(t), f"{spec.name}: declares unregistered tool {t!r}")
    ctx = make_context()
    step = next((s for s in ctx.policy.steps if s.node == spec.name), None)
    settings: dict[str, Any] = dict(step.settings) if step else dict(spec.cls.example)
    ctx.step = step.name if step else spec.name
    # a required dataset reference gets a sample dataset of its kind, which the gateway can resolve
    for fname, info in spec.config_model.model_fields.items():
        kind = _dataset_kind(info.annotation, info.metadata)
        if kind is not None and fname not in settings:
            settings[fname] = "x"
            ctx.services.gateway.datasets["x"] = sample_dataset(kind)
    cfg = spec.config_model.model_validate(settings)
    declared = spec.cls.declared(cfg)
    for t in declared.tools:
        _require(REGISTRY.has_tool(t), f"{spec.name}: its example settings name unregistered tool {t!r}")
    ctx.services.gateway.allowed |= set(spec.tools) | set(declared.tools)
    r = await asyncio.wait_for(spec.cls().act(ctx, cfg), timeout=spec.cls.timeout_s)  # may call the configured model
    _require(isinstance(r, NodeResult) and isinstance(r.text, str), f"{spec.name}.act must return NodeResult with str text")


async def check_guardrail(spec: GuardrailSpec) -> None:
    _require(spec.stage in ("input", "output"), f"{spec.name}: stage must be input|output")
    g = spec.cls()
    for text in ("", "Hello, I am looking for a backend role in Austin.", "x" * 10_000):
        with no_network():
            r = await asyncio.wait_for(g.check(text, GuardContext()), timeout=spec.cls.timeout_s)
        _require(isinstance(r, GuardResult), f"{spec.name}.check must return GuardResult")
        if r.flagged:
            _require(bool(r.reason), f"{spec.name}: flagged results need a reason")
            if r.redacted is not None:
                _require(r.redacted != text, f"{spec.name}: redacted text must differ")


async def check_action(spec: ActionSpec, fake_impl: Callable[..., Awaitable[Any]] | None = None) -> None:
    _require(_valid_json_schema(spec.input_schema) and _valid_json_schema(spec.output_schema), f"{spec.name}: schemas must be valid JSON Schema")
    _require(spec.by == "candidate" and spec.timeout_s > 0, f"{spec.name}: bad action properties")
    example = {k: ("x" if v.annotation is str else {}) for k, v in spec.input_model.model_fields.items() if v.is_required()}
    runner = ActionRunner({spec.name: fake_impl} if fake_impl else {})
    rejected = await runner.run(spec.name, example, candidate_action=None)
    _require(rejected.error_kind == "candidate_only", f"{spec.name}: must be rejected without the candidate's action")
    gw = ToolGateway({spec.name})
    _require((await gw.call(spec.name, example)).error_kind == "candidate_only", f"{spec.name}: the gateway must reject actions")
    if fake_impl is not None:
        with no_network():
            ok = await runner.run(spec.name, example, candidate_action=spec.name)
        _require(ok.ok, f"{spec.name}: fake call failed: {ok.error}")


async def check_preprocessor(spec: PreProcessorSpec) -> None:
    _require(isinstance(spec.order, int) and spec.cls.timeout_s > 0, f"{spec.name}: order must be an int and timeout_s > 0")
    ctx = make_context("hello there")
    out = await asyncio.wait_for(spec.cls().run(ctx), timeout=spec.cls.timeout_s)  # may call the configured model
    _require(out is ctx, f"{spec.name}.run must return the TurnContext it received")


def check_check(spec: CheckSpec) -> None:
    """A check is pure code: no network, a Finding or None for any text, a reason when it rejects, and a pass for a
    plain, grounded reply (a check that rejects everything is not a check)."""
    grounded = ("Breakfast is served until 11:00 on Saturday.", Evidence(sources=["Breakfast is served 6:30 to 10:30, 11:00 on weekends."]))
    with no_network():
        for text in ("", "Hello, I am looking for a backend role in Austin.", "x" * 10_000):
            r = spec.fn(text, Evidence(sources=[text]))
            _require(r is None or isinstance(r, Finding), f"{spec.name} must return Finding or None")
            if r is not None:
                _require(bool(r.unmet or r.unsupported), f"{spec.name}: a rejection needs `unmet` or `unsupported`")
        _require(spec.fn(*grounded) is None, f"{spec.name}: must pass a plain, grounded reply")


async def check_capability(kind: str, name: str, fake_impl: Callable[..., Awaitable[Any]] | None = None) -> None:
    if kind == "tool":
        await check_tool(REGISTRY.tool(name), fake_impl)
    elif kind == "action":
        await check_action(REGISTRY.action(name), fake_impl)
    elif kind == "preprocessor":
        await check_preprocessor(REGISTRY.preprocessor(name))
    elif kind == "node":
        await check_node(REGISTRY.node(name))
    elif kind == "guardrail":
        await check_guardrail(REGISTRY.guardrail(name))
    elif kind == "check":
        check_check(REGISTRY.check(name))
    else:  # pragma: no cover
        raise ContractViolation(f"unknown kind {kind}")


def all_registered() -> list[tuple[str, str]]:
    REGISTRY.discover()
    return [(e.kind, e.name) for e in REGISTRY.manifest().entries]

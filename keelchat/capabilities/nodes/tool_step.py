"""`tool_step`: one registered tool as a flow step, from policy alone. Asks for the arguments it is told to collect
(each checked against the tool's schema), fills the rest from fixed values or earlier outputs, calls through the
gateway and completes with the result. A write tool, or `confirm: true`, runs only after the user confirms the exact
call shown, once. Code owns the loop; the model phrases the questions and the result."""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Any

from pydantic import Field, field_validator, model_validator

from keelchat.capabilities.nodes.common import affirm, affirm_failed, answers_for, tool_failed
from keelchat.capabilities.nodes.form_fill import EXPECT_SCHEMA
from keelchat.logging import get_logger
from keelchat.registry.core import REGISTRY, CapabilityConfig, Declared, Node, NodeResult, node
from keelchat.runtime.context import TurnContext
from keelchat.runtime.items import Column, ColumnType, Entry, Item, Listing, Scalar, Table
from keelchat.runtime.llm import LLMRequest
from keelchat.state.models import PendingAction, now

log = get_logger("tool_step")

#: how long a shown call stays confirmable; after that it is shown again
CONFIRM_WINDOW_S = 15 * 60
CONFIRM = "__confirm"
#: a fixed argument whose value starts with `$` reads an earlier output or answer: "$customer.id", "$preferred_day"
REF = "$"
NAME = re.compile(r"^[a-zA-Z][a-zA-Z0-9_-]*$")


class AskSpec(CapabilityConfig):
    """An argument collected from the user. `ask` and `expect` default to what the tool's schema says about it."""

    name: str = Field(pattern=NAME.pattern)
    ask: str = ""
    expect: str = ""


class ToolStepConfig(CapabilityConfig):
    #: the registered tool this step calls (a platform tool, a tenant's HTTP tool, or an MCP server's `alias.tool`)
    tool: str = Field(min_length=1)
    #: arguments collected from the user before the call, in order: a name, or {name, ask, expect}
    ask: list[AskSpec] = Field(default_factory=list)
    #: fixed arguments; a string starting with `$` reads an earlier output or answer by dotted path ("$customer.id")
    args: dict[str, Any] = Field(default_factory=dict)
    #: show the call and run it only on the user's yes; always on for a write tool
    confirm: bool = False
    #: the output name the result is kept under (completes the step); default: the tool's own name
    produces: str = Field(default="", pattern=r"^$|^[a-z][a-z0-9_]*$")
    #: show a list result as a list or table item (channels render it); the model never rewrites one
    show: bool = True
    #: what the reply should do with the result, in a sentence; default: tell them what the tool returned
    closing: str = ""

    @field_validator("ask", mode="before")
    @classmethod
    def _names(cls, v: Any) -> Any:
        if not isinstance(v, list):
            raise ValueError("ask is a list of argument names or {name, ask, expect} mappings")
        return [{"name": a} if isinstance(a, str) else a for a in v]

    @model_validator(mode="after")
    def _arguments_match_the_tool(self) -> ToolStepConfig:
        """Every `ask` and `args` name is an argument of the tool, and every required argument is covered. A tool the
        registry lacks is reported by the build itself (a tenant's tool is checked there, with the tenant)."""
        if not REGISTRY.has_tool(self.tool):
            return self
        fields = REGISTRY.tool(self.tool).input_model.model_fields
        named = [a.name for a in self.ask] + list(self.args)
        if unknown := [n for n in named if n not in fields]:
            raise ValueError(f"{self.tool} takes {sorted(fields)}, not {unknown}")
        if twice := sorted({n for n in named if named.count(n) > 1}):
            raise ValueError(f"named in both ask and args: {twice}")
        if missing := [n for n, f in fields.items() if f.is_required() and n not in named]:
            raise ValueError(f"{self.tool} needs {missing}: add them to ask or args")
        return self

    @property
    def output(self) -> str:
        return self.produces or re.sub(r"[^a-z0-9_]", "_", self.tool.rsplit(".", 1)[-1].lower()).strip("_")


def _label(name: str) -> str:
    return name.replace("_", " ").replace("-", " ")


def resolve_ref(value: Any, roots: dict[str, Any]) -> Any:
    """`$a.b.c` → roots["a"]["b"]["c"] (dict keys or list indexes); anything else is itself."""
    if not isinstance(value, str) or not value.startswith(REF):
        return value
    cur: Any = roots
    for part in value[len(REF) :].split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None
    return cur


def _column_type(values: list[Any]) -> ColumnType:
    present = [v for v in values if v is not None]
    if present and all(isinstance(v, bool) for v in present):
        return "bool"
    if present and all(isinstance(v, int | float) and not isinstance(v, bool) for v in present):
        return "number"
    return "text"


def _scalar(v: Any) -> Scalar:
    return v if isinstance(v, int | float | str | bool) or v is None else str(v)


def items_for(title: str, data: Any) -> list[Item]:
    """A table for rows, a list for plain entries; nothing for a scalar or a mapping (they are said in the text)."""
    if isinstance(data, list) and data and all(isinstance(r, dict) for r in data):
        keys = list(dict.fromkeys(k for r in data for k in r))
        cols = [Column(name=k, type=_column_type([r.get(k) for r in data])) for k in keys]
        rows = [[_scalar(r.get(k)) for k in keys] for r in data]
        return [Table(title=title, columns=cols, rows=rows, row_count=len(rows))]
    if isinstance(data, list) and data and all(isinstance(r, str | int | float) for r in data):
        return [Listing(title=title, entries=[Entry(label=str(r)) for r in data])]
    return []


def _lines(data: Any, prefix: str = "") -> list[str]:
    """`label: value` lines for a result's mappings, nested ones flattened ("target datetime: ..."); empty values left out."""
    if isinstance(data, dict):
        out: list[str] = []
        for k, v in data.items():
            out += _lines(v, f"{prefix}{_label(str(k))} ")
        return out
    if isinstance(data, list):
        return [f"{prefix.strip()}: {', '.join(str(v) for v in data)}"] if data and all(isinstance(v, str | int | float) for v in data) else []
    return [] if data is None or data == "" else [f"{prefix.strip()}: {data}"]


def plain(data: Any) -> str:
    if isinstance(data, dict):
        return "\n".join(_lines(data)) or "Done."
    if isinstance(data, list):
        return f"{len(data)} results"
    return str(data)


@node("tool_step")
class ToolStep(Node[ToolStepConfig]):
    """Collects what one tool needs from the user, calls it, and tells them the result."""

    config_model = ToolStepConfig
    example = {"tool": "role_search", "ask": ["query"]}

    @classmethod
    def declared(cls, config: Any) -> Declared:
        cfg: ToolStepConfig = config
        return Declared(tools=(cfg.tool,), produces=(cfg.output,), fields=tuple(a.name for a in cfg.ask))

    # ------------------------------------------------------------- what the tool's schema says about an argument

    def _spec_for(self, ctx: TurnContext, cfg: ToolStepConfig, a: AskSpec) -> tuple[str, str]:
        """(ask, expect) for an argument: the policy's words, else the tool's description of it, else its type."""
        field = ctx.services.gateway.spec(cfg.tool).input_model.model_fields.get(a.name)
        desc = (field.description or "") if field is not None else ""
        kind = getattr(field.annotation, "__name__", "") if field is not None else ""
        expect = a.expect or desc or (f"a {kind} value" if kind else "a value") + f" for {_label(a.name)}"
        ask = a.ask or (f"What is the {_label(a.name)}?" if not desc else f"What is the {_label(a.name)}? ({desc})")
        return ask, expect

    async def _check(self, ctx: TurnContext, name: str, expect: str, value: str) -> tuple[bool, str, str]:
        system = (
            f"Decide whether the value satisfies the expectation for argument '{name}'. Expectation: {expect}. "
            "Return valid=true with normalized = the value as the user wrote it, trimmed, with only obvious typo or casing fixes; "
            "otherwise valid=false and a short reason."
        )
        req = LLMRequest(
            "expect",
            ctx.services.models.classify,
            system,
            [{"role": "user", "content": value}],
            max_tokens=256,
            effort=ctx.services.models.effort_classify,
            metadata={"field": name, "value": value},
        )
        out = await ctx.services.llm.structured(req, EXPECT_SCHEMA)
        ctx.llm_calls += 1
        return bool(out.get("valid")), str(out.get("normalized") or value), str(out.get("reason", ""))

    # ------------------------------------------------------------- the call

    def _args(self, ctx: TurnContext, cfg: ToolStepConfig) -> tuple[dict[str, Any], list[str]]:
        """The call's arguments and the names of fixed references that found nothing."""
        st = ctx.state
        roots: dict[str, Any] = {**st.fields, **st.outputs}
        args: dict[str, Any] = {}
        missing: list[str] = []
        for k, v in cfg.args.items():
            resolved = resolve_ref(v, roots)
            if resolved is None and isinstance(v, str) and v.startswith(REF):
                missing.append(k)
            else:
                args[k] = resolved
        for a in cfg.ask:
            if a.name in st.fields:
                args[a.name] = st.fields[a.name]
        return args, missing

    async def _call(self, ctx: TurnContext, cfg: ToolStepConfig, step: str, args: dict[str, Any]) -> NodeResult:
        res = await ctx.services.gateway.call(cfg.tool, args)
        ctx.tool_calls += 1
        pending = ctx.state.pending_action
        if not res.ok:
            if pending is not None and pending.action == cfg.tool and pending.status == "pending":
                pending.status = "unknown" if res.error_kind == "timeout" else "failed"
            gave_up = tool_failed(ctx, cfg.tool, res.error_kind)
            label = _label(cfg.tool.rsplit(".", 1)[-1])
            if res.error_kind in ("invalid_args", "unknown", "not_allowed"):  # the policy's arguments, not the backend: a retry cannot help
                log.error("tool_step call rejected", step=step, tool=cfg.tool, kind=res.error_kind, fix=res.fix)
                return NodeResult(
                    f"I can't complete {label}: this step isn't set up right.",
                    goal=f"Say {label} can't be completed because the step isn't set up right, and you'll stop here.",
                    exit_reason="tool_unavailable",
                )
            if gave_up or (pending is not None and pending.status == "unknown"):
                return NodeResult(
                    f"I couldn't complete {label} right now.",
                    goal=f"Say {label} isn't working right now and you'll stop here.",
                    exit_reason="tool_unavailable",
                )
            return NodeResult(
                f"I couldn't complete {label} just now. Say 'again' to retry, or tell me what to change.",
                goal=f"Say {label} didn't work just now, and offer to try again or change something.",
                ask=(CONFIRM, "Try again?", "yes or no"),
            )
        if pending is not None and pending.action == cfg.tool:
            pending.status = "done"
        data = res.data
        label = _label(cfg.tool.rsplit(".", 1)[-1])
        items = items_for(label, data) if cfg.show else []
        # the plain text carries every fact: the rewrite must keep each one or the plain version is sent, so nothing is
        # invented. A table or list item is also given to channels that render one.
        text = items[0].text() if items else plain(data)
        goal = cfg.closing or f"Tell them what {label} returned, using only these facts."
        return NodeResult(text, goal=goal, items=items, outputs={cfg.output: data}, complete=True)

    def _confirm(self, ctx: TurnContext, cfg: ToolStepConfig, args: dict[str, Any], lead: str = "") -> NodeResult:
        """Show the exact call; the next yes runs this call, once, within the window."""
        st = ctx.state
        pending = st.pending_action
        if pending is None or pending.status != "pending" or pending.expired() or not pending.matches(cfg.tool, args):
            st.pending_action = PendingAction(action=cfg.tool, args_hash=PendingAction.hash_args(args), expires_at=now() + timedelta(seconds=CONFIRM_WINDOW_S))
        label = _label(cfg.tool.rsplit(".", 1)[-1])
        shown = ", ".join(f"{_label(k)} {v}" for k, v in args.items()) or "no arguments"
        ask = f"{lead}I'll {label} with {shown}. Shall I go ahead?"
        return NodeResult(ask, goal=f"Show exactly what you'll do ({label}: {shown}) and ask for a yes before doing it.", ask=(CONFIRM, ask, "yes or no"))

    # ------------------------------------------------------------- the turn

    async def act(self, ctx: TurnContext, config: ToolStepConfig) -> NodeResult:
        cfg, st = config, ctx.state
        step = ctx.step or "tool_step"
        q = st.open_question
        answers = {k: v for k, v in answers_for(ctx, step).items() if str(v).strip()}
        prefix, goal = "", ""
        if cfg.output in st.outputs and st.outputs[cfg.output] is not None:  # reopened after an edit: the old result no longer holds
            st.outputs.pop(cfg.output, None)

        if q and q.step == step and q.field == CONFIRM and answers:
            meant = await affirm(ctx, next(iter(answers.values())), q.ask)
            args, missing = self._args(ctx, cfg)
            pending = st.pending_action
            if meant == "yes":
                if pending is not None and pending.action == cfg.tool and pending.status == "done":
                    ctx.decide("step", "call_replayed", reason=pending.id, ref=step, ok=False)
                    return NodeResult(
                        "That was already done; I won't do it twice.",
                        goal="Say it was already done and won't be repeated.",
                        outputs={cfg.output: st.data.get(f"{step}.result")},
                        complete=True,
                    )
                if (
                    pending is not None
                    and pending.action == cfg.tool
                    and pending.status == "pending"
                    and not pending.expired()
                    and pending.matches(cfg.tool, args)
                ):
                    r = await self._call(ctx, cfg, step, args)
                    if r.complete:
                        st.data[f"{step}.result"] = r.outputs.get(cfg.output)
                    return r
                if pending is not None and pending.action == cfg.tool and pending.status in ("failed", "unknown"):
                    st.pending_action = None  # a clear failure: a fresh confirmation may retry
                    return self._confirm(ctx, cfg, args)
                if self._needs_confirm(ctx, cfg):
                    return self._confirm(ctx, cfg, args, "That had expired or changed, so here it is again. ")
                return await self._call(ctx, cfg, step, args)  # a retry after a failure, read-only tool: no binding needed
            if meant == "no":
                st.pending_action = None
                return NodeResult("Okay, I won't do that.", goal="Say you won't do it.", outputs={cfg.output: {"declined": True}}, complete=True)
            if affirm_failed(ctx):
                return NodeResult(f"Sorry, I didn't catch that. {q.ask}", goal="Say you didn't catch that, and ask again.", ask=(CONFIRM, q.ask, "yes or no"))
            return NodeResult(f"Please answer yes or no. {q.ask}", goal="Ask for a yes or no.", ask=(CONFIRM, q.ask, "yes or no"))

        by_name = {a.name: a for a in cfg.ask}
        for name, value in answers.items():
            a = by_name.get(name)
            if a is None or name in st.fields:
                continue
            _, expect = self._spec_for(ctx, cfg, a)
            valid, normalized, reason = await self._check(ctx, name, expect, str(value))
            if valid:
                st.fields[name] = normalized
                ctx.validated_answers[name] = normalized
                st.reasks.pop(name, None)
                prefix, goal = "Thanks.\n", "Acknowledge their answer in a few words."
                continue
            n = st.reasks.get(name, 0) + 1
            st.reasks[name] = n
            if n >= ctx.policy.defaults.reasks:
                return NodeResult(
                    f"I wasn't able to get a valid {_label(name)}.",
                    goal=f"Say you couldn't get a valid {_label(name)}, so you'll stop here.",
                    exit_reason="max_reasks",
                )
            ask, expect = self._spec_for(ctx, cfg, a)
            return NodeResult(
                f"I didn't quite get that{(' (' + reason + ')') if reason else ''}. {ask}",
                goal=f"Their {_label(name)} didn't look right" + (f" ({reason})" if reason else "") + ": say so kindly and ask again.",
                ask=(name, ask, expect),
            )

        for a in cfg.ask:
            if a.name not in st.fields:
                ask, expect = self._spec_for(ctx, cfg, a)
                return NodeResult(prefix + ask, goal=" ".join(g for g in (goal, "Ask the next question.") if g), ask=(a.name, ask, expect))

        args, missing = self._args(ctx, cfg)
        if missing:  # a fixed reference to an output no earlier step produced: a policy problem, never a guess
            log.error("tool_step reference unresolved", step=step, tool=cfg.tool, missing=missing)
            ctx.errors.append(f"{step}: unresolved {missing}")
            return NodeResult(
                "I'm missing something I need for this step.", goal="Say you're missing something needed here, so you'll stop.", exit_reason="tool_unavailable"
            )
        if self._needs_confirm(ctx, cfg):
            return self._confirm(ctx, cfg, args, prefix)
        r = await self._call(ctx, cfg, step, args)
        if prefix and r.complete:
            r.text, r.goal = prefix + r.text, f"{goal} Then {r.goal}"
        return r

    def _needs_confirm(self, ctx: TurnContext, cfg: ToolStepConfig) -> bool:
        return cfg.confirm or ctx.services.gateway.spec(cfg.tool).side_effects == "write"

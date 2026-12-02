from __future__ import annotations

from dataclasses import dataclass, field

from keelchat.reasoning import Check, CheckResult, Issue, Plan, Task, normalize_checks, verified
from keelchat.runtime.llm import ModelConfig
from tests.helpers import RecordingLLM

MODELS = ModelConfig.from_env()


@dataclass
class Sum(Task[str]):
    """A calculation whose first answer is wrong; the right one comes only once a reviewer's problems are fed back."""

    answers: list[str]
    given: list[CheckResult] = field(default_factory=list)
    seen: list[tuple[Plan, list[Check], list[Issue]]] = field(default_factory=list)

    def brief(self) -> str:
        return "Task: compute 17 * 24 + 9 and answer with the number only."

    async def produce(self, plan: Plan, checks: list[Check], feedback: list[Issue]) -> str:
        self.seen.append((plan, checks, feedback))
        return self.answers[min(len(self.seen), len(self.answers)) - 1]

    def evidence(self, out: str) -> str:
        return "The expression: 17 * 24 + 9"

    def results(self, out: str) -> list[CheckResult]:
        return self.given


async def test_plan_and_checks_come_before_the_work_and_a_failed_verification_loops():
    llm = RecordingLLM()
    task = Sum(answers=["399", "417"])
    out, v = await verified(llm, MODELS, task, rounds=2)
    assert out == "417" and v.passed and v.rounds == 2 and v.llm_calls == len(llm.calls) == 3
    assert [c.purpose for c in llm.calls][:2] == ["reasoning_prepare", "reasoning_verify"]  # planned before any work
    plan, checks, first_feedback = task.seen[0]
    assert plan.method and plan.rationale and checks and not first_feedback
    _, _, second_feedback = task.seen[1]
    assert second_feedback and all(i.stage == "answer" for i in second_feedback)  # the wrong answer was sent back
    assert {r.id for r in v.results} == {c.id for c in v.checks} and all(r.passed for r in v.results)


async def test_an_answer_that_never_passes_stops_at_the_budget_unverified():
    task = Sum(answers=["399"])
    out, v = await verified(RecordingLLM(), MODELS, task, rounds=1)
    assert out == "399" and not v.passed and v.rounds == 2 and len(task.seen) == 2 and v.issues


async def test_checks_run_in_code_decide_even_when_the_verifier_is_satisfied():
    failed = CheckResult(id="c_code", passed=False, detail="AssertionError: n == len(df)")
    task = Sum(answers=["417"], given=[failed])
    llm = RecordingLLM()
    _, v = await verified(llm, MODELS, task, rounds=0)
    assert not v.passed and v.rounds == 1 and failed in v.results and any("c_code" in i.problem for i in v.issues)
    assert not llm.calls_for("reasoning_verify") and v.llm_calls == 1  # a failed runnable check needs no verdict


def test_checks_that_cannot_fail_are_not_run_as_code():
    raw = [
        {"id": "c1", "claim": "p-value is a probability", "code": "assert 0 <= answer['p_value'] <= 1"},
        {"id": "c2", "claim": "n matches the rows", "code": "print(answer)"},  # no assert: it cannot fail
        {"id": "c1", "claim": "duplicate id", "code": ""},
        {"id": "", "claim": "", "code": ""},
    ]
    checks = normalize_checks(raw, code=True)
    assert [(c.id, bool(c.code)) for c in checks] == [("c1", True), ("c2", False), ("c3", False)]
    assert all(not c.code for c in normalize_checks(raw, code=False))


async def test_an_unreadable_plan_is_asked_for_again_then_kept_as_text():
    """A model can send the plan as a cut-off JSON string. The plan is asked for once more; if it is still unreadable,
    its text is kept as the method rather than failing the reply."""
    from typing import Any

    from keelchat.reasoning import prepare
    from keelchat.runtime.llm import LLMClient, LLMRequest

    class Broken(LLMClient):
        def __init__(self, plans: list[Any]):
            self.plans, self.calls = plans, 0

        async def complete(self, req: LLMRequest) -> str:
            raise AssertionError("not used")

        async def structured(self, req: LLMRequest, schema: dict[str, Any]) -> dict[str, Any]:
            self.calls += 1
            return {"plan": self.plans.pop(0), "checks": [{"id": "c1", "claim": "it answers"}]}

    good = {"method": "read the passages", "rationale": "grounded"}
    llm = Broken(['{"method": "read the pass', good])
    plan, checks = await prepare(llm, MODELS, Sum(["4"]))
    assert (plan.method, llm.calls, [c.claim for c in checks]) == ("read the passages", 2, ["it answers"])
    llm = Broken(['{"method": "read the pass', '{"method": "still cut'])
    plan, _ = await prepare(llm, MODELS, Sum(["4"]))
    assert plan.method.startswith('{"method": "still cut') and llm.calls == 2


async def test_a_verifier_issue_with_an_extra_key_is_kept_not_fatal():
    """A provider can add a key the schema forbids (seen live: `sql: ""` on an issue). The issue is still a problem to
    feed back; an unreadable one is dropped. Neither fails the analysis."""
    from typing import Any

    from keelchat.reasoning import verify
    from keelchat.runtime.llm import LLMClient, LLMRequest

    class Chatty(LLMClient):
        async def complete(self, req: LLMRequest) -> str:
            raise AssertionError("not used")

        async def structured(self, req: LLMRequest, schema: dict[str, Any]) -> dict[str, Any]:
            return {
                "checks": [{"id": "c1", "passed": True, "detail": "ok", "note": "extra"}],
                "issues": [
                    {"stage": "answer", "problem": "the total is off by one", "sql": ""},
                    {"stage": "answer", "problem": None},
                    {"stage": "nowhere", "problem": "wrong stage"},
                ],
            }

    plan, checks = Plan(method="sum", rationale="r"), [Check(id="c1", claim="it adds up")]
    results, issues = await verify(Chatty(), MODELS, Sum(["4"]), plan, checks, [], "4")
    assert [(r.id, r.passed) for r in results] == [("c1", True)]
    assert [(i.stage, i.problem) for i in issues] == [("answer", "the total is off by one")]

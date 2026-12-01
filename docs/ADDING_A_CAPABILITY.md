# Adding a capability

One decorated function or class. No runtime change. Most of what an extension needs imports from the top level:
`from keelchat import tool, node, Node, NodeResult, guardrail, ...`. A few names come from submodules: dataset refs
from `keelchat.datasets.models`, `check_vector_store` from `keelchat.testing`, and channel helpers from
`keelchat.channels`.

## Start here: your first step in ten minutes

```bash
uv run keelchat new package acme_caps --out my_bot      # a tool, a step, a guardrail, an agent and a contract test
cd my_bot
PYTHONPATH=. KEELCHAT_CAPABILITY_PACKAGES=acme_caps uv run --project <keelchat checkout> keelchat build acme-caps-agent.yaml
PYTHONPATH=. uv run --project <keelchat checkout> pytest test_acme_caps.py
```

The node check calls the configured model: copy your `.env` into `my_bot` (or export `KEELCHAT_LLM` and its key)
before you run the test. The files build and pass the contract suite as written. Read them in this order:

1. **`acme_caps/tools.py`: the tool.** An async function. Its type hints become the schema, and its docstring is what
   the model reads. It talks to your system; here a dictionary stands in.
2. **`acme_caps/steps.py`: the step.** The core idea of keelchat is that **code decides and the model phrases**. Each
   turn the runtime calls `act()`, and you return one `NodeResult`:
   - **Need something from the user?** Return `ask=(field, sample wording, expect)`. The model words the question
     to fit the conversation. The answer is checked against `expect` before it reaches you.
   - **Got the answer?** Next turn, `answers_for(ctx, "<step name>")` holds the checked value.
   - **Call the tool** through `ctx.services.gateway.call(...)`, never directly. The gateway applies the allow list,
     timeout, retries and scrubbing.
   - **Done?** Return `outputs={...}, complete=True`. The flow moves to the next step in the same turn.
   - `text` is the plain reply with the facts, and `goal` is what the reply must achieve. The model rewrites `text`
     to meet `goal`, and a checker makes sure nothing is invented.
- **Showing something?** Return `items=[...]`: a `Table` (rows, with the chart their shape allows, chosen by code) or a
  `Listing` (entries; `select="one"` makes them buttons or a pick list). Channels render an item or say `item.text()`;
  the model never rewrites one. What the turn established for the console (a plan, an analysis, a handoff ticket)
  goes on `ctx.facts`, not in the reply.
3. **`acme_caps/guardrails.py`: the guardrail.** It runs on every reply, flags what it finds and supplies a
   replacement.
4. **`acme-caps-agent.yaml`: the agent.** It uses the step by name in `flow:` and the guardrail by name in
   `guardrails:`.

Then change the tool to call your system, and run the build and the test again. The sections below cover every option.

## Tool

```python
from keelchat import tool


@tool("salary_lookup", timeout_s=3.0, retries=1)  # translate=False, side_effects="write" as needed
async def salary_lookup(title: str, location: str = "") -> dict[str, str]:
    """Median salary for a title in a location."""  # the docstring is the description shown to the planner
    ...
```

Input schema comes from the type hints, output schema from the return hint. The gateway validates what the tool returns against that hint: a backend answering another shape is a `bad_output` failure, never data. Raise `ToolError(name, kind, message)`
for failures. `retries` is how many times the gateway retries after a timeout or any error (default 1). After three failed calls in a
row the tool's circuit opens for 30 seconds for that tenant in that process, across turns, and calls fail fast until
then. An argument named `tenant`, `user_id`, `session_id` or `agent` is always set from the server's context, never
from the caller. A result longer than 16,000 characters is cut before it enters a prompt. A call with the wrong tool name, a
tool the policy doesn't allow, or bad arguments is rejected with a `fix` written by code (each wrong field, and the
arguments the tool takes); the planner gets it and may call again, up to `tool_corrections` (2) times per tool per
turn, then the tool is dropped for that turn. The planner never calls a write tool. A write tool
(`side_effects="write"`) is not retried unless you pass `retries` yourself. Don't retry anything that isn't safe to
repeat. Never open sockets outside the function the gateway calls. Tool output goes into
prompts as data, never as instructions. Anything that changes something (book, pay, submit) is an
[action](#candidate-only-action), not a tool. Allow it in a policy with `tools: [salary_lookup]`. Full example:
[`examples/extensions/booking_caps/tools.py`](../examples/extensions/booking_caps/tools.py).

## MCP server

```bash
KEELCHAT_MCP_SERVERS="tm=https://talent.example.com/mcp, time=uvx mcp-server-time"
KEELCHAT_MCP_HEADERS_TM="Authorization: Bearer ${TM_TOKEN}"   # headers for alias TM; values never logged
```

Each tool registers as `<alias>.<tool>`, with the server's schema and description. Calls go through the Tool Gateway.
Allow a tool with `tools: [tm.career_navigation]`, or run it as a step with [`tool_step`](POLICY_LANGUAGE.md#tool_step-settings).

- `https://` targets are streamable-HTTP servers. Plain `http://` is refused except on loopback.
- Any other target is a stdio command. It starts per call; use HTTP in production.
- Servers are listed once, at startup. A server that is down is logged and skipped.
- A tool is read-only when the server sets `readOnlyHint`. Otherwise it is a write: never retried, nodes only.
- The hint is the server's claim. Don't list a tool that must have no side effects.

Public servers, keyless and read-only (checked 2026-12-01; see `examples/dev_docs_helper.yaml`, `examples/time_steps.yaml`):

| Server | Entry | Tools |
|---|---|---|
| Time (reference, stdio) | `time=uvx mcp-server-time` | `get_current_time`, `convert_time`, `get_time_ago` |
| Context7 library docs | `context7=https://mcp.context7.com/mcp` | `resolve-library-id`, `query-docs` |
| Microsoft Learn | `mslearn=https://learn.microsoft.com/api/mcp` | `microsoft_docs_search`, `microsoft_code_sample_search`, `microsoft_docs_fetch` |
| Cloudflare docs | `cfdocs=https://docs.mcp.cloudflare.com/mcp` | `search_cloudflare_documentation`, `migrate_pages_to_workers_guide` |
| Hugging Face Hub | `hf=https://huggingface.co/mcp` | `hub_repo_search`, `hub_repo_details`, `hf_fs`, `hf_whoami` |

DeepWiki (`https://mcp.deepwiki.com/mcp`) sets no hints, so its tools are writes.

## HTTP endpoint (Tool Registry API)

A customer registers an endpoint at runtime; it becomes a tool visible only to that tenant's agents:

```bash
curl -X POST localhost:8000/v1/tenants/acme/tools -H 'content-type: application/json' -d '{
  "name": "crm_lookup",
  "description": "Customer tier and open tickets from the CRM.",
  "url": "https://crm.acme.example/lookup",
  "input_schema": {"type": "object", "properties": {"customer_id": {"type": "string"}}, "required": ["customer_id"]},
  "output_schema": {"type": "object"},
  "timeout_s": 5, "retries": 1, "side_effects": "none",
  "headers": {"authorization": "Bearer ..."}
}'
```

The gateway POSTs the validated arguments as JSON and treats the JSON reply as data. The URL must resolve to a
public address (`KEELCHAT_ALLOW_PRIVATE_TOOL_URLS=1` lifts this for local development). Mark endpoints that
change something `"side_effects": "write"` with `"retries": 0`: they are never retried or offered to the planner.
A name is immutable once registered, because pinned policies may use it; register a new name to change one. The
registration passes the contract suite before it goes live; `GET /v1/tenants/{tenant}/tools` lists a tenant's tools (never their headers),
`GET /v1/registry?tenant=acme` shows platform, MCP and tenant tools together. With `DATABASE_URL` set,
registrations are stored in Postgres (`tenant_tools`): they survive restarts, every replica loads them, and the
table's key settles duplicate names. Without it they live in process memory. Registered headers are stored as given,
so treat that table like any other secret store.

## Node

```python
from keelchat import CapabilityConfig, Node, NodeResult, node


class MyConfig(CapabilityConfig):
    greeting: str = "Hi"


@node("my_step", tools=["knowledge_search"], produces=["my_output"])
class MyStep(Node[MyConfig]):
    config_model = MyConfig

    async def act(self, ctx, config):
        return NodeResult("…", ask=("field", "Ask…", "expect…"))  # or outputs={...}, complete=True
```

`produces` are the outputs that make the step complete: `complete=True` is ignored until every name in `produces` is
set in `outputs`. `tools` join the agent's allow list. A node whose settings name a tool or an output overrides
`declared(config) -> Declared(tools, produces, fields)`; one whose config has required keys sets `example`, the
settings the contract suite runs it with (see `tool_step`). `requires:` on a flow entry lists the steps that must finish
first (default: the step before). Use it in a policy as `- my_step: {greeting: Hello}`. A worked example that
calls a tool, offers choices and completes on the user's pick:
[`examples/extensions/booking_caps/steps.py`](../examples/extensions/booking_caps/steps.py). The built-in steps are
`greet_consent`, `form_fill`, `survey`, `conversation_survey`, `knowledge`, `analytics`, `job_search`, `tool_step`, `handoff`
and `exit`; [`form_fill.py`](../keelchat/capabilities/nodes/form_fill.py) is a good one to read first.

- **Datasets.** A config field typed `StructuredRef` or `UnstructuredRef` (`keelchat.datasets.models`) names a
  dataset; the build checks it exists with that kind. A tool that reads one declares `@tool(..., dataset="structured")`
  and takes `dataset: Dataset`: the model passes a name, the gateway passes the tenant's resolved dataset.
- **Repairs.** `@node(..., repairs={"sql": 3, "code": 3})` sets how many times each stage may fix its own model
  output from the error it got. Each value is the default and the maximum; policies may lower it (`limits.repairs`,
  or `repairs:` on the step). Without it a node gets one `default` stage at the platform value (2). A tool declares
  the same with `repairs=` and a `repairs: dict[str, int] | None = None` parameter, which the gateway fills and caps.
- **Verified reasoning.** A capability that reasons or calculates runs its work through
  `keelchat.reasoning.verified(llm, models, task, rounds)`. The task supplies `brief()` (the question and trusted
  context), `produce(plan, checks, feedback)` (one attempt, with the reviewer's problems from the last one),
  `evidence()` and `answer()` (what the verifier reads), `results()` (checks it ran itself, e.g. assertions in a
  sandbox), `settled(out)` (true when there is nothing to verify, such as failed work; the answer is returned as is),
  and `stages` (where a problem can be sent back). The loop writes the plan and checks before the first
  attempt, verifies each attempt, and counts rounds; declare the budget as a `verify` repair stage
  (`repairs={"verify": 2}`) and pass the step's value as `rounds`. When `passed` is false, do not present the result
  as verified. Examples: `capabilities/nodes/knowledge.py` (claims checked against passages) and
  `analytics/analyst.py` (code checks enforced by `final_answer`).
- **Replies are directed, not scripted.** A node does not write the conversation. Its `NodeResult` carries `goal`
  (what the reply must achieve this turn, in a sentence) and `text` (a plain version with the facts; sent as is when
  replies are not rewritten or the model is down). When it needs something from the user it sets `ask=(field, sample
  wording, expect)`: the model phrases the question from the conversation, and the answer is still validated in code
  against `expect`. The node's docstring is its ability, shown to the model. See `capabilities/nodes/form_fill.py`.
- **Reply verifier.** `@node(..., verify=True)` (the default) checks each phrased reply before it is sent: the goal is
  met, the right thing is asked, nothing is invented. Problems get one rewrite, then the plain version is sent.
  `verify=False` passes replies through; a policy can override per step (`- greet_consent: {verify: false}`).
- **Questions as input.** `takes_questions = True` on the class routes in-scope questions to the step instead of
  counting them as digressions (an analyst, a Q&A step).

## Candidate-only action

```python
from keelchat import action


@action("withdraw_application", by="candidate")
async def withdraw_application(application_id: str) -> dict[str, str]: ...
```

Not a tool: the gateway rejects it from nodes and the planner. It runs only through `ActionRunner` when the
candidate's own action proves it (`InboundMessage.action` from the channel, or an explicit reply a node maps to it).
A node that offers one shows what will happen and records a `PendingAction` on the session (operation id, action,
hash of the exact arguments, expiry); the confirmation runs only that operation, once (`form_fill`'s review and
submit is the model to copy). Declare `operation_id: str = ""` to receive the operation's id as an idempotency key;
the runner sets it, a caller cannot. On a timeout, treat the outcome as unknown: do not resend on your own.

## Pre-processor

```python
from keelchat import PreProcessor, preprocessor


# built-ins: receiver 10, opt_out 15, handoff_request 16, language 20, shorthand 30, entity_normalization 40,
# input_guardrails 50, confirm_stop 55
@preprocessor("spam_filter", order=45)
class SpamFilter(PreProcessor):
    async def run(self, ctx):
        if looks_like_spam(ctx.text):
            ctx.short_circuit_with("I can't process that message.")
        return ctx
```

## Guardrail

```python
from keelchat import Guardrail, GuardResult, guardrail


@guardrail("no_competitors", stage="output")
class NoCompetitors(Guardrail):
    async def check(self, text, ctx):
        if "Globex" not in text:
            return GuardResult()
        return GuardResult(flagged=True, reason="names a competitor", redacted=text.replace("Globex", "another company"))
```

List it in a policy: `guardrails: {output: [pii, profanity, no_competitors]}`. Without `guardrails`, input gets
`prompt_injection` and `sql_injection`, and output gets `pii` and `profanity`. A list you give replaces that stage's
defaults, so repeat any you want to keep. `prompt_injection` and `pii` always run. Input
guardrails can stop a turn; output guardrails redact or replace the reply. Flagged turns are never written to memory.
Full example: [`examples/extensions/booking_caps/guardrails.py`](../examples/extensions/booking_caps/guardrails.py).

## Check

A check is code that reads a draft before any model verifier does, and rejects it in the verifier's own terms. Every
registered check runs on every draft the planner writes and every rewrite the Rewriter makes; there is no list in the
policy. A rejection goes back to the planner (or the Rewriter) as typed feedback, and the model verifier is not asked
that round.

```python
from keelchat import Evidence, Finding, check


@check("no_competitor_prices")
def no_competitor_prices(draft: str, ev: Evidence) -> Finding | None:
    """Prices in a reply come from our own price list, never from a competitor passage."""
    if "Globex" in draft and "$" in draft:
        return Finding("calculation_error", "prices from our list only", "quotes a Globex price")
    return None
```

`Evidence` carries the sources the draft must stay within (tool outputs, the plain version, the user's words), the
question the step still has to ask, and the policy's internal names. `Finding.issue` is one of the verifier's issues
(`incomplete`, `calculation_error`, `missing_evidence`, `conflicting_evidence`, `missing_user_information`,
`policy_violation`); `unmet` is written for the model that redrafts. A check calls no model and touches no network;
the contract suite runs it on empty, plain and very long text and requires that a plain, grounded reply passes.
Built in: `no_reasoning_leak`, `no_internal_names`, `numbers_grounded`, `question_kept`
([`keelchat/capabilities/checks.py`](../keelchat/capabilities/checks.py)).

## Channel

A channel turns its platform's payload into an `InboundMessage`, and a channel-neutral reply into its own messages
within its limits.

```python
from keelchat.channels import CHANNELS
from keelchat.channels.base import Channel, split_text
from keelchat.runtime.context import ChannelMessage, InboundMessage


class Telegram(Channel):
    name = "telegram"

    def normalize(self, payload):
        m = payload["message"]
        return InboundMessage(text=m.get("text", ""), channel="telegram", user_id=f"tg:{m['chat']['id']}", channel_message_id=str(m["message_id"]))

    def render(self, message):
        return [ChannelMessage(chunk) for chunk in split_text(message.text, 4096)]


CHANNELS.setdefault("telegram", Telegram())
```

Open sessions with `"channel": "telegram"` and post the raw update as the turn's `payload`; your webhook sends the
rendered messages back. Override `compliance()` for opt-out words the platform requires (see `channels/sms.py`). Full
example: [`examples/extensions/booking_caps/telegram.py`](../examples/extensions/booking_caps/telegram.py).

## Knowledge search parts

Knowledge search has four replaceable parts. Each has an interface, a decorator that registers it by name, and a
setting that picks it (a registered name, or `package.module:Name` without registering). All are importable from
`keelchat`.

| Part | Interface | Register | Setting | Built in |
|---|---|---|---|---|
| Embedding model | `Embedder`: `dim`, `id`, `embed(texts)` | `@embedder("name")` | `KNOWLEDGE_EMBEDDER` (+ `KNOWLEDGE_EMBED_MODEL`) | `litellm`, `chonkie`, `sentence-transformers`, `siliconflow`, `hash` |
| Splitting into passages | `Chunker`: `chunk(text)` | `@chunker("name")` | `KNOWLEDGE_CHUNKER` | `chonkie` (default when installed), `semantic`, `sentences` |
| Indexing method | `Indexer`: `chunks(doc)` | `@indexer("name")` | `KNOWLEDGE_STRATEGY`, or `strategy:` on a knowledge base | `simple`, `contextual`, `raptor`, `full_context` |
| Vector store | `VectorIndex`: `upsert`, `search`, `delete_doc`, `count`, optional `doc_ids` | `@vector_store("name")` | `KNOWLEDGE_VECTOR_STORE` | `memory`, `lancedb`, `qdrant`, `chroma`, `pgvector` |

What each factory receives: an embedder its model name (`KNOWLEDGE_EMBED_MODEL`, or nothing); a chunker the
embedder; an indexing method an `IndexContext` (`embedder`, `chunker`, and `llm`/`models` for summaries, which
`need_llm()` returns or refuses); a vector store a `VectorStoreConfig` (`uri`, a `table` per embedder, `dim`).

```python
from keelchat import Embedder, VectorIndex, VectorStoreConfig, embedder, vector_store


@embedder("acme")
class AcmeEmbedder(Embedder):
    dim = 768

    def __init__(self, model: str = "acme-embed-1"):
        self.model = model

    @property
    def id(self) -> str:  # names the model: each embedder's vectors get their own table
        return f"acme:{self.model}"

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return await acme_client.embed(self.model, texts)


@vector_store("acme_store")
class AcmeStore(VectorIndex):
    def __init__(self, cfg: VectorStoreConfig):
        self.table, self.dim = cfg.table, cfg.dim

    ...  # upsert, search (filter on chunk.dataset), delete_doc, count
```

Don't register a part under a built-in name: it replaces the built-in. The optional `doc_ids(dataset)` returns the
documents that have chunks in a dataset, so the service can embed again any whose vectors are missing. Without it,
only an empty dataset is filled again.

A vector store must keep datasets apart, honour `max_level`, replace a chunk upserted again with the same id, and return
whole chunks with cosine similarity as the score. `check_vector_store` tests all of it, and `doc_ids` when the store
has it; run it on an empty store:

```python
from keelchat.testing import check_vector_store


async def test_my_store():
    await check_vector_store(AcmeStore(VectorStoreConfig(uri=None, table="chunks_test", dim=0)))
```

Then `KNOWLEDGE_EMBEDDER=acme KNOWLEDGE_VECTOR_STORE=acme_store`, with the package made discoverable as below. With a
separate Knowledge Service (`KNOWLEDGE_URL` set, as `./run.sh` does), the parts run in that process: set
`KEELCHAT_CAPABILITY_PACKAGES` there too. A custom indexing method is also offered in the console's **Knowledge base**
panel. `GET /v1/registry` lists every part under `knowledge`, and `using` names the embedder, chunker and indexing
method in use. Switching embedders re-indexes rather than mixing vectors that can't be compared.

## Make it discoverable

- In this repo: put the module under `keelchat/capabilities/`.
- In any importable package: list it in `KEELCHAT_CAPABILITY_PACKAGES=acme_caps,other_pkg`; every module in it
  is imported at startup and at build.
- In your own package: declare an entry point and ship it (`examples/contrib_tool` is the template):

```toml
[project.entry-points."keelchat.capabilities"]
salary_lookup = "contrib_tool.salary:register"
```

## Pass the contract suite

```python
from keelchat import check_capability

await check_capability("tool", "salary_lookup", fake_impl)
```

It checks: schemas are valid JSON Schema, a fake call succeeds, the gateway timeout is honored, the tool's own code
opens no socket during the fake call (a best-effort check, not a security boundary: code that runs in process is
trusted), actions are rejected without the candidate's action, and pre-processors return the context. `tests/test_registry.py` runs it over everything registered. Then reference the
name in a policy and run `keelchat build`.

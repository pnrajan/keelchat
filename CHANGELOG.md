# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- **Any tool as a flow step.** `- find: {node: tool_step, tool: crm.lookup_customer, ask: [name]}` asks for the
  listed arguments, fills the rest from earlier results, calls, and completes. A write runs only after the user
  confirms the call. `node:` lets a flow use one node several times. [Settings](docs/POLICY_LANGUAGE.md#tool_step-settings).
- **Keyed MCP servers.** `KEELCHAT_MCP_HEADERS_<ALIAS>` sends headers to one server; values are never logged.
  External servers must use HTTPS. Five public read-only servers: [Adding a capability](docs/ADDING_A_CAPABILITY.md#mcp-server).
- **Charts in the console and the website widget.** A reply's table draws the chart its shape allows (bar, line or
  points, picked by code from the column kinds) with Vega-Lite; a selectable listing's entries are buttons that send the
  entry's key or number. The widget loads the chart module from the API host, never from a third party. A month
  formatted as text by the SQL counts as a date, so a trend draws a line. [Features](docs/FEATURES.md#answer-questions-about-data).
- **Checks**: code that reads every draft before a model verifier does, registered with `@check` and run on every
  planner draft and every rewrite; a rejection goes back as the verifier's own typed feedback and the model verifier is
  not asked that round. Built in: `no_reasoning_leak` (a model thinking out loud), `no_internal_names`,
  `numbers_grounded` (every figure in a source), `question_kept`. When every rewrite fails and the plain version goes
  out without a matched rule, the audit log records `rules_unspoken`. [Adding a capability](docs/ADDING_A_CAPABILITY.md#check).
- The hash of every example policy is pinned in `tests/test_policy.py`, so a change that would strand sessions pinned
  on a saved policy fails CI unless it is deliberate and noted. [What stays stable](docs/POLICY_LANGUAGE.md#what-stays-stable)
  states the compatibility promise: saved hashes hold, documented keys hold, deliberate changes are announced.
- The planner–verifier loop closes: the verifier returns a typed verdict (`issue`, `unmet`, `evidence`,
  `repairable`, unsupported claims) that goes back to the planner as data on its next step; the planner can call a
  tool, recalculate, revise, or `ask` the user one question. A missing, late or malformed verdict approves nothing;
  the same issue twice stops the loop; a grounded but incomplete draft is delivered as a partial answer with the gap
  named; a policy violation stops the path. Deterministic tests in `tests/test_planner_loop.py` (`ScriptedLLM`).
- A tool that failed enters the prompt as `unavailable`; its error kind and text stay in the logs, so a bot never tells
  the user "configuration error" or "circuit open". The gap named in a partial answer is a short phrase about the ask,
  or a generic one, never the verifier's commentary.
- A confirmed action is bound to what was shown: `form_fill` records a `PendingAction` (operation id, argument hash,
  15-minute window) at the review; "submit" runs only that operation, once; a changed or expired confirmation shows
  the review again; a timeout leaves the outcome `unknown` and is never resent on its own; actions that declare
  `operation_id` receive it as an idempotency key.
- Closed gaps the architecture audit confirmed: output guardrails run one after another so redactions compose and a
  block is final; a guardrail missing from the registry fails closed on input and open on output; tool circuit
  breakers are per tenant and per process and outlive the turn; a tool result is cut at 16,000 characters before it
  enters a prompt; identity arguments (`tenant`, `user_id`, `session_id`, `agent`) on tools and actions come from the
  server, never the caller; an MCP tool is a write unless the server says `readOnlyHint`; the contract suite's socket
  guard raises only in the task that asked for it; a retired policy stops its sessions at once, cached or not, and a
  pinned policy whose YAML no longer compiles to its hash fails closed; the handoff inbox withholds sensitive memory
  values; in-flight memory writes are drained at shutdown. [Architecture](docs/ARCHITECTURE.md#7-boundaries-and-contracts) states the
  delivery guarantees and the remaining limits plainly.
- Wrong tool calls correct themselves: the Tool Gateway rejects a wrong name, a tool the policy doesn't allow, or bad
  arguments with a `fix` written by code (each wrong field and the arguments the tool takes). The planner calls again
  with it, up to 2 times per tool per turn (counted in code), then drops the tool. The planner refuses write tools in
  code before the gateway.
- [Building agents with keelchat: a plain guide](docs/guide/building-agents.pdf) (PDF, LaTeX source beside it): diagrams, six
  recipes (support, booking, survey, documents, data, your own tool), testing, extending and going live. Every YAML
  example builds (`tests/test_guide.py`).
- Demo: while it asks questions or drafts, a generic working animation, like chat apps: a spinner, a shimmering
  "Thinking…" line, the seconds so far, and placeholder lines drawing like a document being written; still when the
  visitor prefers reduced motion.
- Demo: before the first draft, the drafting model reads the description against what a policy can express, says
  what it understood, and asks 2-5 questions it judges matter most for that bot (no fixed topics), each with a line of
  guidance and options to click (or your own words); the answers go into the draft. Drafting uses Claude Sonnet 5.5
  through OpenRouter. `keelchat.policy.drafter.clarify` and `with_answers`.
- chonkie splits documents into passages (semantic by default) and provides a small local embedding model, used when
  no API embedding model is set; included in the `api` and `knowledge` extras and the Docker image.
- Vector stores for Qdrant, Chroma and pgvector (`KNOWLEDGE_VECTOR_STORE`), and `keelchat.testing.check_vector_store`
  to test any store, your own included.
- Knowledge search parts are replaceable: embedding model (`@embedder`: any provider through litellm,
  sentence-transformers locally), passage splitting (`@chunker`), indexing method (`@indexer`, also usable as a
  knowledge base's `strategy`), and vector store (`@vector_store`). Each is picked by a setting
  (`KNOWLEDGE_EMBEDDER`, `KNOWLEDGE_CHUNKER`, `KNOWLEDGE_STRATEGY`, `KNOWLEDGE_VECTOR_STORE`); `GET /v1/registry`
  lists them. Each embedder gets its own index table.
- **Knowledge bases** in Compose: upload files and web pages, or pick one you've made; the bot change is proposed to
  apply. `POST /v1/tenants/{t}/documents`.
- Each knowledge base picks its indexing method from its documents (full context, contextual retrieval, RAPTOR, or
  search) and says why; `strategy` and `top_k` override.
- Without `KNOWLEDGE_URL`, the API indexes and searches knowledge bases itself, so Render, Fly.io and `scripts/try.sh`
  answer from documents with nothing else to run. The Docker image sets `KEELCHAT_DATA_ROOT=/data`.
- Releases publish to PyPI from GitHub with Trusted Publishing (`.github/workflows/release.yml`); steps in
  CONTRIBUTING.md.

### Changed

- A reply's `items` are typed (`keelchat/runtime/items.py`): a `Table` (rows, with the chart hint code picks from the
  column kinds) or a `Listing` (entries, selectable or not). What the turn established for the console (handoff ticket,
  resume token, plan, verification, analysis) moved from `items` to `facts`. Channels render an item or say
  `item.text()`; text channels read the same as before. The gateway validates tool output against the tool's return
  hint (`bad_output` on a mismatch), and `analytics_query` declares `AnalysisResult`, so `sales_analyst.yaml` hashes
  differently: sessions pinned on the old hash fail closed after an upgrade and start again. Extensions that returned
  dict items return a `Listing` (`examples/extensions/booking_caps/steps.py`)..

- With OpenRouter by key, `KEELCHAT_MODEL_VERIFY` unset means the classify model, as the planner's grounding check
  already was, instead of the generate model; a reasoning writer set with `KEELCHAT_MODEL_GENERATE` no longer spends
  thousands of hidden tokens on a two-field verdict. Anthropic deploys are unchanged.
- The eval judge defaults to `openrouter/anthropic/claude-haiku-5.5` in `.env.example`: it agreed with every
  support-assistant label in two calibration runs; Kimi K2.5 passed out-of-scope replies. The support thresholds record
  the new calibration; [Evals](docs/EVALS.md) lists both judges.
- A clone with no model key runs `uv run pytest` and gets the offline tests, with the model tests skipped and a header
  saying so, instead of a usage error. `uv run pytest -m smoke` is the short real-model set (flow, planner loop,
  confirmations), for a quick check before the full suite.
- README speaks to one reader, the developer: install, key, build, serve in four lines up top; the browser demo and
  Compose follow; Status says keelchat is self-hosted by design and points at what stays stable.
- OpenRouter is the default model provider. With `KEELCHAT_LLM` unset, the provider follows the key that is set:
  `ANTHROPIC_API_KEY` means Anthropic directly as before; `OPENROUTER_API_KEY` alone means litellm on
  `openrouter/anthropic/claude-haiku-5.5` for both tiers, so a deploy with only that key starts. (Kimi K2.5 was the
  writer for a day: measured, it spends 1,700-2,500 reasoning tokens and 46-69 s on a short reply, leaks its reasoning
  into the reply when told not to reason, and costs five times Haiku's list price; `KEELCHAT_MODEL_GENERATE` still
  takes it or any other model.) `.env.example`, `./setup.sh` (first choice, Enter picks it), the LiteLLM gateway config, the
  Render blueprint and the demo follow. SiliconFlow remains a choice; knowledge embeddings still default to it
  (OpenRouter has no embeddings).
- `widget.js` takes `data-host`: the address the chat runs from, when the script itself is served from a CDN.
- Docs checked against the code and corrected throughout (policy defaults, guardrail defaults, memory types,
  architecture, knowledge search, the API walkthrough, extension examples). A plugin README; complete policies in the
  docs are built by `tests/test_docs.py`.
- README and docs screenshots re-taken from the current console and demo: Compose shows the Knowledge base panel; a new
  image shows the demo's questions before drafting.

### Fixed

- The policy drafter keeps the first key of a reply that starts with a stray space (Kimi K2.5 writes ` agent: ...`):
  the YAML extractor skipped that line, every draft came back with `agent: Field required`, and the demo's Try button
  failed. The public demo drafts on Claude Haiku 5.5 now (measured 2026-11-16: 60 s a draft on Kimi, 2 s on Haiku).
- `numbers_grounded` accepts a figure with a word hung on it ("30-day") when the sources give the figure ("30 days");
  it rejected the Rewriter's every reply to "can I return something after 30 days?". An id (`ORD-99999`) or a date is
  still held to the sources whole. The check's log line names the figures it rejected.
- The public demo's support bot has a shop's documents to answer from (returns, refunds, damaged items, delivery) instead
  of the fake knowledge tool's HR passages: the page's own "How long do refunds take?" card got "I couldn't find that".
- A rule whose `then` asks for something ("ask for the order number") no longer deadlocks the Rewriter while a step
  asks for something else (consent): the writer and the reply verifier both hold that the step's question comes first
  and the rule's request waits for its step, so the rule's statement ("a free replacement can be sent") is spoken
  instead of every rewrite failing and the plain version going out (`rules_unspoken` in the audit log).
- A model whose reasoning counts against `max_tokens` (Kimi K2.5) no longer returns an empty reply when the reasoning
  used the whole budget: every budget gets headroom for the reasoning, and an empty reply cut at the budget is asked
  for once more. Before, the Rewriter's rewrites came back empty and the plain version was sent; the reply verifier on
  Kimi failed the same way and took minutes.
- Kimi K2.5 through OpenRouter no longer thinks out loud in replies ("The user wants to know..."): told not to reason
  it put its reasoning in the reply text; it is now left to reason, which it returns in a separate field, and a
  structured call cut by the reasoning tokens is asked again with more.
- `pip install keelchat` with only `OPENROUTER_API_KEY` works: litellm is a core dependency now, since the default
  provider goes through it. A missing optional dependency (boto3, pypdf, asyncpg, chonkie) says which extra installs it
  instead of a bare `ModuleNotFoundError`.
- Adding `tool_corrections` to the defaults had changed the hash of every saved policy, so after a restart a session
  pinned before the deploy failed closed (`PolicyRetired`). Defaults added after policies were first saved
  (`HASH_SINCE_ADDED`) stay out of the hash at their default value; saved hashes are unchanged.
- The planner delivers no part of a path the verifier found a policy violation on, and the gap it names with a
  partial answer is that draft's own gap. A review reached without a bound confirmation asks to confirm this
  version instead of saying the application changed. `widget.js` accepts `data-host` without a scheme.
- `@tool(..., side_effects="write")` is no longer retried by default (a retried write could happen twice), as HTTP
  and MCP tools already weren't; an explicit `retries` is kept.
- `KEELCHAT_LLM=litellm` works with any provider litellm supports, using its usual key variables (e.g.
  `GEMINI_API_KEY`); a missing one is named at start. `run.sh` no longer limits it to three providers.
- `keelchat new package`: the generated tests pass when run from the package folder (no pytest plugin needed; the
  model key is read from a `.env` there).
- A bad memory item's error names its position (`memory[1].type`).
- The MCP server's instructions no longer name a tool that doesn't exist.
- `deploy/fly.toml` sets `KEELCHAT_CLIENT_IP_HEADER`, so the public widget's per-visitor limits see each visitor.
- pgvector finds a small knowledge base beside a large one (iterative index scans), and takes embeddings over 2000
  dimensions; tables are created by one process at a time.
- Qdrant and Chroma refuse an `s3://` index address instead of writing to a local folder named after it.
- A re-index that failed part-way embeds the documents still missing; a changed method is applied after a restart.
- An embedding model litellm can't route (an older `.env`'s SiliconFlow model name, no key) no longer breaks indexing;
  embedding failures return 502 with a short reason.
- A vector store, chunker or embedder you register under a built-in name is kept.
- Tests that build the knowledge service no longer read `KNOWLEDGE_S3_BUCKET` from `.env`, so they never write to a
  real bucket. A local Qdrant no longer warns about filter indexes.
- A knowledge base whose documents were kept but whose vectors were missing (a new vector store or embedding model) is
  embedded again instead of being skipped as unchanged.
- A nested object sent by the model as a JSON string is read as the object; a plan cut off mid-way is asked for again.
- The launch checklist no longer calls a bot's knowledge base sample data.
- Dataset responses include `kind`, which the console's YAML editor reads.

## [0.2.0] - 2026-11-11

### Added

- **Compose:** describe a bot in plain English, read back what it will do, change it in plain words, try it.
- **Rules:** `rules:` on agents and steps; `handoff: true` passes the chat to a person in code.
- **Steps:** `think: true` (plan each reply), `curious: true` (one follow-up on thin answers), `closing` on
  `form_fill`, `small_talk`, `model: small | large`, `high_stakes`.
- **Testing:** console Tests, Rate and Judge tabs; `keelchat evals generate | run | check | calibrate`; `--trials`;
  suggested policy fixes from ratings.
- **Handoffs** resume after a person resolves them (`callback_url`, `handoff.timeout`).
- **Deploy** to your own Render (Deploy button) or Fly.io (GitHub workflow); `./setup.sh` and `scripts/local.sh` for
  local runs.
- **Extending:** `from keelchat import ...`, `keelchat new agent | package`, `py.typed`.
- **Costs:** token and cost per model call (`@metered`), LiteLLM gateway and Headroom savings, DuckDB dashboards.
- [The policy language](docs/POLICY_LANGUAGE.md): every key on one page.

### Changed

- Settings are `KEELCHAT_*`; Redis sessions use the prefix `keelchat:`.
- Eval sets: `thresholds.yaml` takes `policy:`; import from `keelchat.evals`.

### Fixed

- Hidden model reasoning no longer uses up the token budget (OpenRouter, SiliconFlow).
- A session resumes only on the build it started on.
- Answers from documents that don't cover the question say so.
- Docker image: Postgres connections work as the unprivileged user.

## [0.1.0]

### Added

- First open-source release: YAML-defined chatbots on one shared runtime, with a capability registry, channels,
  stores, Knowledge and Analytics services, a simulator, evals and a test console.

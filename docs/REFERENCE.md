# Reference

Commands, routes, keys, model routing, dashboards, settings, deployment and troubleshooting. Start with the
[README](../README.md) for the quickstart.

- [CLI](#cli) · [HTTP API](#http-api) · [Tenants and API keys](#tenants-and-api-keys)
- [Model routing](#model-routing) · [Dashboards and long-term metrics](#dashboards-and-long-term-metrics) · [Configuration](#configuration)
- [Deployment](#deployment) · [Troubleshooting](#troubleshooting)


## CLI

```bash
uv run keelchat new agent|package <name>                # starter files that build and pass the contract suite
uv run keelchat build <policy.yaml>                     # validate and compile
uv run keelchat schema                                  # JSON Schema of the policy, from the registry
uv run keelchat registry                                # tools, steps, guardrails, pre-processors
uv run keelchat serve --port 8000                       # the runtime API
uv run keelchat simulate <policy.yaml> <script.yaml>    # scripted conversations
uv run keelchat evals run [evals/<agent>]               # evaluation harness
uv run keelchat evals check|generate|calibrate|export   # judged checks, sets from a policy, judge agreement, a session as a case
uv run keelchat knowledge serve|add ...                 # Knowledge Service and indexing
uv run keelchat analytics serve                         # Analytics Service
```

## HTTP API

Interactive docs at `/docs`. The main routes:

| Route | Does |
|---|---|
| `POST /v1/agents`, `POST /v1/agents/validate`, `POST /v1/agents/draft`, `POST /v1/agents/edit` | compile a policy to try it, report its errors, draft one from a description, change one as asked in plain words (`{yaml, instruction}` → YAML, a line per change, errors left) |
| `POST /v1/tenants/{t}/agents`, `GET .../agents/{agent}/versions`, `POST .../versions/{n}/activate` | save versions, list them, roll back |
| `POST /v1/sessions`, `POST /v1/sessions/{id}/turns`, `GET /v1/sessions/{id}/state` | talk to an agent; a new session picks up the user's unfinished one on the same build unless `resume: false` |
| `POST /v1/tenants/{t}/agents/{agent}/simulate` | simulated users on fake tools |
| `POST`, `GET /v1/tenants/{t}/agents/{agent}/reviews`, `GET .../reviews/labels.yaml`, `.../reviews/replay.yaml`, `POST .../reviews/suggest` | people's ratings of conversations; as judge labels and replay cases; policy changes that answer them |
| `GET /v1/critic`, `POST /v1/tenants/{t}/agents/{agent}/critique` | the judge model; its verdict on one trial conversation (`{turns, yaml}`): problems by turn, policy and code fixes |
| `POST /v1/tenants/{t}/agents/{agent}/fixes`, `GET /v1/tenants/{t}/fixes?agent=&status=`, `GET`, `PATCH .../fixes/{id}` | code fixes kept for a developer or Claude Code; one with `issue_markdown`; close, note or link an issue |
| `POST`, `GET /v1/tenants/{t}/agents/{agent}/tests`, `DELETE .../tests/{id}`, `POST .../tests/run`, `POST .../tests/draft`, `GET .../tests.yaml` | tests kept with the agent: save, run on the current build, draft from the policy, export |
| `POST /v1/tenants/{t}/tools`, `PUT /v1/tenants/{t}/datasets/{name}` | register HTTP tools and datasets |
| `POST /v1/tenants/{t}/agents/{agent}/embeds` | publish as a widget, link and app |
| `GET /v1/tenants/{t}/handoffs`, `.../audit`, `.../dashboard`, `.../usage` | inbox, decision log, outcomes, cost |
| `GET /v1/tenants/{t}/agents/{agent}/findings`, `.../findings/aggregates`, `.../responses.csv` | survey results |
| `POST`/`GET /v1/tenants/{t}/keys`, `PUT /v1/tenants/{t}/plan` | API keys; per-tenant monthly limits |
| `GET /v1/registry`, `GET /v1/schema`, `GET /v1/metrics`, `/mcp` | capabilities, policy schema, latency, the MCP server |

## Tenants and API keys

`KEELCHAT_API_KEY` is the admin key. Issue keys per tenant with `POST /v1/tenants/{t}/keys`; each is shown once and
stored as a hash. A key reaches only its own tenant.

| Scope | Allows |
|---|---|
| `build` | everything in its tenant |
| `read` | read-only access |
| `runtime` | sessions and turns only: the key for a website or messaging backend |

With `KEELCHAT_JWT_SECRET`, keys are signed JWTs whose tenant, scopes and expiry are set by the server.

## Model routing

<p align="center"><img src="assets/routing.svg" alt="keelchat calls a provider directly, or a LiteLLM gateway, or Headroom in front of the gateway" width="720"></p>

| Layout | Set |
|---|---|
| By key (default) | `KEELCHAT_LLM` unset: `ANTHROPIC_API_KEY` alone means Anthropic directly (`claude-opus-5-5`, `claude-haiku-5-5`); `OPENROUTER_API_KEY` alone means litellm on `openrouter/anthropic/claude-haiku-5.5` for both tiers. `KEELCHAT_MODEL_*` override either |
| Anthropic directly | `KEELCHAT_LLM=anthropic` and `ANTHROPIC_API_KEY` |
| Any litellm provider | `KEELCHAT_LLM=litellm` and the provider's usual key variable: OpenAI (`OPENAI_API_KEY`), OpenRouter, SiliconFlow, Gemini (`GEMINI_API_KEY` for `gemini/...`), Bedrock, Ollama and others. Model ids are litellm's, like `openai/gpt-4o-mini` or `siliconflow/<model>` |
| LiteLLM gateway | `LITELLM_PROXY_URL`, `LITELLM_PROXY_KEY`; model ids are the gateway's aliases |
| Headroom → LiteLLM | add `HEADROOM_PROXY_URL`; context is compressed before the gateway |

`KEELCHAT_MODEL_CLASSIFY` (intents, validation, planning) and `KEELCHAT_MODEL_GENERATE` (replies) are the two tiers, and
`KEELCHAT_MODEL_VERIFY` checks reasoning and replies (unset: the classify model with OpenRouter by key, the generate
model otherwise). `KEELCHAT_MODEL_CRITIC` names a stronger model that judges trial
conversations in the console's Judge tab; unset, the tab explains how to turn it on.

**Cost tracking** works with every layout. Each model call is recorded with its tokens in and out, cached tokens,
time and cost, and summed by model, purpose, agent and day on the console's **Settings** page
(`GET /v1/tenants/{t}/usage`). The Analytics Service's own calls are added to the turn that asked.
- Behind a LiteLLM gateway, aliases like `large` are priced as the model the gateway actually routed to, or at the
  cost the gateway reports.
- Behind Headroom, the tokens it removed are shown as **saved**. Headroom compresses tool-result messages, not chat
  text, so savings depend on the traffic.
- Prices come from `KEELCHAT_MODEL_PRICES`, then the gateway, then OpenRouter's public list, then litellm's.
- A model client you write yourself gets all of this by decorating its provider call with `@metered`
  ([`runtime/usage.py`](../keelchat/runtime/usage.py)).

## Dashboards and long-term metrics

Every model call, turn, answer, exit and handoff is an audit record. The dashboards (cost, outcomes, the audit
summary and key metrics) add those records up in **DuckDB** over the whole window you ask for; there is no row cap.

| Where records are | How the dashboards read them | Set |
|---|---|---|
| In memory | inserted into DuckDB | nothing (development, tests) |
| Postgres (recent) | `COPY` of one tenant's window into DuckDB | `DATABASE_URL` |
| S3 archive (older) | DuckDB reads the Iceberg table's Parquet files on S3 directly, only that tenant's days | `AUDIT_ARCHIVE_WAREHOUSE=s3://bucket/prefix` |

With the archive on, records are copied to S3 hourly. Postgres keeps the last 7 days (`AUDIT_HOT_DAYS`), the archive keeps everything
up to `AUDIT_RETENTION_DAYS`, and each dashboard reads older days from S3 and recent ones from Postgres, counting
each record once. S3 credentials come from the usual AWS variables (`AWS_ENDPOINT_URL_S3` for MinIO). Athena,
Spark, Trino or your own DuckDB can read the same table. How it works: [ARCHITECTURE.md](ARCHITECTURE.md).

## Configuration

Everything is an environment variable, loaded from `.env`. [`.env.example`](../.env.example) lists the keys users
set, with comments and defaults. Only the model provider is required; everything else runs in memory when unset.

<details>
<summary><b>All variables</b></summary>

| Variable | Purpose |
|---|---|
| `KEELCHAT_LLM`, `*_API_KEY`, `KEELCHAT_MODEL_*` | provider, key and model tiers; a missing key raises, nothing falls back to a fake |
| `KEELCHAT_API_KEY`, `KEELCHAT_JWT_SECRET` | the admin key; signed tenant keys |
| `KEELCHAT_TENANT_KEYS` | fixed keys per tenant, `acme:key,globex:key2`; each reaches only its tenant (API, console and `/mcp`) |
| `KEELCHAT_MCP_ALLOWED_HOSTS` | host names `/mcp` accepts, comma-separated; turns on its DNS-rebinding check. Unset: the key alone guards it |
| `KEELCHAT_CLIENT_IP_HEADER` | the proxy header that carries the visitor's address (`Fly-Client-IP` on Fly.io), for the public widget's per-visitor rate limits. Unset: the connection's address, so behind a proxy every visitor shares one limit |
| `REDIS_URL`, `DATABASE_URL` | Redis for sessions; Postgres for memory, versions, datasets, tools, audit, handoffs and rate limits. In-process when unset (`scripts/db.sh up` starts both) |
| `KEELCHAT_CAPABILITY_PACKAGES`, `KEELCHAT_MCP_SERVERS` | extension packages and MCP servers to load capabilities from; an HTTP server is `https://` unless on loopback |
| `KEELCHAT_MCP_HEADERS_<ALIAS>` | `Name: value` pairs, comma-separated, sent on every request to that HTTP MCP server (`Authorization: Bearer …`); never logged |
| `KNOWLEDGE_URL`, `ANALYTICS_URL`, `KEELCHAT_DATA_ROOT`, `KEELCHAT_DATA_BUCKETS` | the Knowledge and Analytics Services, and where dataset sources may live. Without `KNOWLEDGE_URL`, knowledge bases are indexed and searched inside the API. The Docker image sets `KEELCHAT_DATA_ROOT=/data` |
| `KNOWLEDGE_EMBEDDER`, `KNOWLEDGE_EMBED_MODEL` | the embedding model for knowledge search: `litellm`, `chonkie`, `sentence-transformers`, `siliconflow`, `hash`, a registered name or `package.module:Name`; unset, the best available ([Embeddings](FEATURES.md#answer-from-documents)) |
| `KNOWLEDGE_EMBED_DIM` | `litellm` embedder: the vector size, for a model whose size is not known |
| `KNOWLEDGE_EMBED_API_BASE` | `litellm` embedder: the address of a compatible embedding server |
| `KNOWLEDGE_CHUNKER`, `KNOWLEDGE_CHONKIE`, `KNOWLEDGE_CHUNK_SIZE`, `KNOWLEDGE_CHONKIE_MODEL` | how documents are split: `chonkie` (default when installed; `semantic`, `recursive`, `sentence` or `token`, size in tokens, the model its semantic chunker uses), `semantic`, `sentences`, or your own |
| `KNOWLEDGE_VECTOR_STORE`, `QDRANT_URL`, `QDRANT_API_KEY`, `CHROMA_URL`, `KNOWLEDGE_PGVECTOR_URL` | where vectors are kept: `memory`, `lancedb`, `qdrant`, `chroma`, `pgvector`, or your own ([Knowledge search parts](ADDING_A_CAPABILITY.md#knowledge-search-parts)) |
| `KNOWLEDGE_STRATEGY` | unset: each knowledge base picks its indexing method from its documents; set to use one method for all |
| `KEELCHAT_SANDBOX` | `local` or `agentcore`: where statistics code runs; unset for SQL-only answers |
| `KEELCHAT_SANDBOX_MEMORY_MB`, `KEELCHAT_SANDBOX_CPU_S` | `local` sandbox limits per run (default 1024 MB, 60 s) |
| `ANALYTICS_MAX_DATASETS`, `ANALYTICS_MEMORY_LIMIT`, `ANALYTICS_THREADS`, `ANALYTICS_STATS_CAP` | Analytics Service: datasets kept loaded (8), DuckDB memory (`2GB`) and threads (2), rows statistics are computed over (100000) |
| `KEELCHAT_UPLOADS_BUCKET` | S3 bucket for uploaded content and files; unset, a folder under `KEELCHAT_DATA_ROOT`. Uploads need one of the two |
| `KEELCHAT_EMBED_SECRET`, `KEELCHAT_PUBLIC_URL` | signs widget conversation tokens; the public address links point at |
| `VOICE_STT_MODEL`, `VOICE_TTS_MODEL`, `TWILIO_AUTH_TOKEN` | voice in the widget; phone calls through Twilio |
| `VOICE_STT_API_KEY`, `VOICE_STT_BASE_URL` | key and address for the speech-to-text model; unset, the provider's usual key |
| `HANDOFF_URL`, `HANDOFF_TOKEN` | where `handoff_webhook` sends each handoff |
| `MEM0_API_KEY` or `MEM0_QDRANT_URL` | user memory in mem0 instead of Postgres; self-hosted: `MEM0_COLLECTION` (`keelchat_memory`), `MEM0_HISTORY_DB` |
| `AUDIT_RETENTION_DAYS`, `AUDIT_ARCHIVE_WAREHOUSE` | audit retention; an archive in an Apache Iceberg table on S3 |
| `KEELCHAT_DUCKDB_EXTENSIONS` | where DuckDB's iceberg, httpfs and aws extensions are installed (the Docker image sets it), so dashboards read the archive without a download |
| `SENTRY_DSN`, `SENTRY_RELEASE` | errors and traces per stage and model call; no message text is sent |
| `KEELCHAT_TOOLS=fake` | development only: fake backends for tools whose URL is unset |
| `KEELCHAT_ALLOW_PRIVATE_TOOL_URLS=1` | development only: lets tenant HTTP tools call private and loopback addresses |

</details>

## Deployment

```bash
docker build -t keelchat . && docker run -p 8080:8080 --env-file .env keelchat
```

One `Dockerfile` builds the API (with the console), the Knowledge Service or the Analytics Service.
`--build-arg EXTRAS=...` picks the dependencies: `api` (the default), `knowledge`, or `analytics sandbox agentcore`.
The run command picks the service (examples at the top of the `Dockerfile`). `deploy/entrypoint.sh` only takes
ownership of mounted volumes and drops root. The image runs as a non-root user and exposes `/health`. `docker-compose.yml` runs
Redis, Postgres and an optional LiteLLM gateway next to it.

### Deploy from GitHub

Deploy to your own Render or Fly.io account, on its smallest plan. Fork the repository first, so the deploy follows
your copy. State is in memory until you set `DATABASE_URL` (and
`REDIS_URL`): without them, saved bots go when the app restarts. The console asks for `KEELCHAT_API_KEY` to sign in.

**Render.** Open `https://render.com/deploy?repo=<your fork's URL>` and sign in to Render. It reads
[`render.yaml`](../render.yaml), asks for `OPENROUTER_API_KEY` (that key alone: Claude Haiku 5.5 for both
model tiers), and generates `KEELCHAT_API_KEY` (on the service's **Environment** page). For another provider, add its
key there (`ANTHROPIC_API_KEY` alone means Anthropic directly), or `KEELCHAT_LLM` and the two `KEELCHAT_MODEL_*`, as in
`.env.example`. The free plan sleeps when idle. The Blueprint turns auto-deploy off, as Render advises for Deploy
buttons, so a push to this repository never redeploys your service; to redeploy when CI passes on your fork, set
**Auto-Deploy** to "After CI checks pass" in the service's **Settings**.

**Fly.io.** In your fork, with [`flyctl`](https://fly.io/docs/flyctl/install/) signed in to your account:

```bash
fly apps create <your-app>
fly secrets set -a <your-app> KEELCHAT_API_KEY=$(openssl rand -hex 24) OPENROUTER_API_KEY=...
fly deploy -c deploy/fly.toml -a <your-app> .          # the first deploy
fly tokens create deploy -a <your-app> | gh secret set FLY_API_TOKEN
gh variable set FLY_APP --body <your-app>
```

From then on [`.github/workflows/deploy.yml`](../.github/workflows/deploy.yml) deploys
[`deploy/fly.toml`](../deploy/fly.toml) to that app after CI passes on `main`; **Actions → Deploy → Run workflow**
deploys by hand. Without `FLY_API_TOKEN` it does nothing, and it refuses an app without `KEELCHAT_API_KEY`.
`deploy/fly.toml` sets `KEELCHAT_CLIENT_IP_HEADER=Fly-Client-IP`, so the widget's rate limits are per visitor. The
`FLY_CONFIG` variable picks another config (`deploy/demo/fly.toml` is the public demo's).

Elsewhere (Railway, Koyeb, Cloud Run, a VM): build the `Dockerfile`, serve port 8080, check `/health`, and set the
same variables.

## Local development

### Set up

Needs macOS, Linux or WSL 2, and a model provider key. `./setup.sh` checks for git, curl,
[uv](https://docs.astral.sh/uv/) and Node 20+ (and Docker with `--docker`), offers to install what's missing with
Homebrew, apt, dnf or pacman, writes `.env` with your key, and installs the Python and console dependencies.

```bash
./setup.sh                        # asks before each install; --yes to skip asking, --check to only report
./run.sh                          # console, API, Knowledge and Analytics Services
```

To set up by hand: `cp .env.example .env` (set `KEELCHAT_LLM` and the matching `*_API_KEY`), then
`uv sync --all-extras`. Docker is optional: it runs the whole stack (`scripts/local.sh up`), Redis/Postgres on their
own (`scripts/db.sh up`), and the local code sandbox.

There is no fake model. Tests, simulations and evals call the provider in `.env`, so a key is needed even for
`pytest`.

### Run modes

`cd frontend && npm run e2e` runs the Playwright suite (`frontend/e2e/`) against the built console on its own API
(port 8050, fake tools, in-memory stores, the model from `.env`): load, build, chat, switch template, and the live landing page.


| Command | What runs | Use it for |
|---|---|---|
| `./run.sh` | console (Vite, hot reload), API, Knowledge (indexes `examples/knowledge`), Analytics (registers `examples/data` as `sales`) | everyday development |
| `./run.sh --sandbox` | the same, plus statistics code in a local Docker sandbox (builds `keelchat-sandbox:latest` on first use) | analytics questions that need Python |
| `./run.sh --build` | the same services, with the console built into `frontend/dist` and served by the API at `http://127.0.0.1:8000/console/` (no Vite) | checking the production bundle |
| `./run.sh --fake-tools` | API and console only; every tool uses its in-memory fake | runtime work that does not touch the services |
| `scripts/try.sh` | built console and API, all in memory (ignores `DATABASE_URL` and `REDIS_URL`), with `support-assistant` saved and three tests; the next free port from 8000; `--judge` adds the judged checks | trying the Tests, Rate and Judge tabs |
| `scripts/local.sh up` | the API with the built console, Redis and Postgres, all in Docker (`docker compose --profile app`); data kept in volumes; the next free ports from 8000, 6379 and 5432; `logs`, `down`, `reset` | trying it the way it deploys, with saved data |
| `scripts/dev.sh --knowledge` / `--analytics` | one data service; fakes for the other tools | working on one service |
| `scripts/knowledge.sh`, `scripts/analytics.sh` | one service on its own | service-only work, with `curl` |

Compiled policies live in the API's memory. **Saved versions** (**Save version** in the console, or
`POST /v1/tenants/{tenant}/agents`) are stored in Postgres when `DATABASE_URL` is set, and each agent's active version
is rebuilt from its YAML when the API starts. Sessions are in memory unless `REDIS_URL` is set. So without those,
**restarting the API (including the hot reload after any edit under `keelchat/`) loses policies and sessions**.
The console says so: build the policy again and start a new session.

## Troubleshooting

| Symptom | Fix |
|---|---|
| A reply says it can't do something "right now" ("I can't look that up right now…") | the tool's service is down or its URL is unset: start it (`./run.sh` starts Knowledge and Analytics), or use fake tools (`./run.sh --fake-tools`, or `KEELCHAT_TOOLS=fake`) |
| "The API no longer has this policy" or "This session is no longer on the server" | the API restarted with in-memory state: **Build & try** again and start a new session, or set `DATABASE_URL` and `REDIS_URL` |
| API exits at start with a database error | `DATABASE_URL` names a missing database: `scripts/db.sh up`, or leave it empty |
| **Save version** is disabled | the editor found problems; only valid builds are saved. Fix the marked lines |
| Console shows "API offline" | the API process is down: check the terminal running `./run.sh` |
| `./setup.sh` stops on a missing tool | it lists what's missing and the command it would run: rerun with `--yes`, or install those yourself. On Windows, run it inside WSL 2 |
| `scripts/local.sh up` says Docker is not running | start Docker Desktop (macOS, Windows) or `sudo systemctl start docker` (Linux) |
| `scripts/local.sh up`: the API container exits | `scripts/local.sh logs`; usually no model key in `.env` |
| Build fails with `unregistered dataset 'sales' (known: [...])` | the dataset is not registered for that tenant: register it first (step 1); the error suggests close names |
| Registration returns 422 | the source is outside `KEELCHAT_DATA_ROOT`, missing, empty, or unreadable: the message names the reason |
| Log line "saved version no longer builds" at start | a saved version names a capability or dataset that is gone: fix the YAML, save a new version and activate it |
| Analysis `partial`, figures dropped | the model cited numbers the data does not contain (each must match a value, or a difference, ratio or percentage change of two, to its shown rounding), or a provider rate limit: read *Limitations*; retry when the limit clears |
| Analysis `partial` with "did not pass verification" | the verifier found problems it could not get fixed within `repairs.verify` rounds: read the problems under *Limitations* and the *Verification* section in the Analysis tab |
| "I couldn't confirm an answer to that from our documents." | the knowledge answer never passed verification against the passages: check the passages the search returned; the Analysis tab shows the verifier's problems |
| Statistics questions answered with SQL only | `KEELCHAT_SANDBOX` is unset: `./run.sh --sandbox`, or `KEELCHAT_SANDBOX=agentcore` |
| Bubblewrap sandbox fails inside Docker | the container blocks user namespaces: run it with `--security-opt systempaths=unconfined --security-opt seccomp=unconfined` |

Start with the console's Inspector (**This reply**: *Why* lists each stage of the last turn, *State* the stored session,
*Analysis* the SQL, checks and verifier problems). Then the logs: every line carries `session_id`, `turn_id`,
`policy_hash` and `stage`, so `grep <session_id>` follows one conversation; look for `routing`, `tool failed`,
`analysis done`.

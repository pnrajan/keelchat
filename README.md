# keelchat ── Customer-facing chatbots that follow your rules

<p align="center">
  <a href="https://github.com/pnrajan/keelchat/actions/workflows/ci.yml"><img src="https://github.com/pnrajan/keelchat/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://pypi.org/project/keelchat/"><img src="https://img.shields.io/badge/python-3.12%2B-3776ab?logo=python&logoColor=white" alt="Python 3.12+"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="License: Apache-2.0"></a>
  <a href="#status"><img src="https://img.shields.io/badge/status-alpha-orange" alt="Status: alpha"></a>
  <br />
  <br />
  <a href="https://keelchat-demo.fly.dev">
    <img src="https://img.shields.io/badge/Try%20it-in%20your%20browser-2ea44f?style=for-the-badge" alt="Try it in your browser" />
  </a>
  <br />
  <a href="#get-started">Get started</a> · <a href="#deploy-to-render">Deploy to Render</a> · <a href="#docs">Docs</a> · <a href="https://pnrajan.github.io/keelchat/">Website</a>
</p>

keelchat is an open-source Python framework for developers who ship chatbots that talk to customers: bookings,
support requests, intake forms, surveys. A bot is **one YAML policy** you can diff and review. One shared runtime runs
every bot and enforces its steps, limits and handover to a person **in code**. The model reads and phrases; code
decides.

## Why keelchat

A customer-facing bot has a job to finish: take the booking, collect the claim, run the survey, answer from the
manual. Three ways to build one, and each fails the same way.

- **A prompt.** "Ask for the order number, then what went wrong, then offer a replacement." The model skips a
  question when the customer rambles, loops when an answer is odd, and promises a person it cannot fetch. Nothing
  stops it, because nothing but the prompt knows the rules.
- **An agent framework.** The model plans, picks tools and decides when it is done. Powerful for research; wrong for a
  returns desk, where "decided it was done" means a refund went out twice or never.
- **A classic flow builder.** Every branch drawn by hand. Predictable, and brittle the moment a customer says two
  things at once or asks a side question.

keelchat keeps the one thing the model is good at, reading and phrasing, and moves everything else into code you can
read and test:

| Decision | Who makes it |
|---|---|
| What to ask next, and whether an answer counts | code, from the policy's steps and `expect` |
| How many re-asks, digressions, tool retries before giving up | code, counted |
| Whether to call a tool, and whether a write may happen at all | code; writes run once, after the person confirms |
| When the chat ends or goes to a person | code, from `handoff` and the step's exit |
| How the question or answer is worded | the model, then checked: every fact in the plain version must survive |

What that buys you:

- **One file per bot.** The YAML is the bot. Diff it, review it, pin a conversation to the version it started on.
- **Boring failures.** A tool is down: the step says so and offers a person. A reply invents a figure: the plain
  version is sent instead. The model is down: the plain version still goes out.
- **Side effects you can audit.** Every tool call, every decision and every handoff is logged with the session, the
  turn and the policy hash. "Why did it say that" has an answer.
- **Swap anything.** Any model provider, any channel, tools from Python, HTTP or MCP servers, without touching a bot.

It is the wrong tool for a free-form assistant or a multi-agent research workflow. If the model should be in charge,
use an agent framework. If it should follow your rules and you need to prove it did, use keelchat.

<p align="center">
  <img src="https://raw.githubusercontent.com/pnrajan/keelchat/main/docs/assets/make-a-bot.gif" width="900" alt="In the keelchat console: a time-zone bot is described in one sentence, keelchat drafts it as two tool steps over a public MCP server, a test chat looks up the time in Tokyo and converts it to London, then the sales analyst answers a revenue question with a bar chart" />
</p>

The difference in one exchange. A patient mid-booking writes *"I just knocked a tooth out playing football"*. Replies
from the dental example bot, before and after [#31](https://github.com/pnrajan/keelchat/pull/31):

| Where the rule lives | What happens |
|---|---|
| **In the prompt** | "No problem. Which dental treatment are you looking for? I need to connect you with a staff member right away." Nobody gets the chat. |
| **In code** (`handoff: true`) | "That sounds urgent, and I'm sorry you've been through that. I've passed this to a person on our team." A person gets the chat. |

## How it works

Every message goes through three stages. The model reads and phrases; the decisions in between are code.

```mermaid
flowchart LR
  U[User message] --> A["Understand<br>language, intent, input guardrails"]
  A --> B["Decide<br>the policy's current step, rules,<br>counters, tool gateway"]
  B --> C["Respond<br>phrase the reply, check it,<br>output guardrails, channel limits"]
  C --> R[Reply]
```

- **One policy per bot.** The YAML is compiled and checked before it runs; errors name the YAML path.
- **One runtime for all bots.** Behaviour comes only from the compiled policy, never from code written for one bot.
- **Pinned conversations.** Each chat stays on the policy version it started on, so a change never alters a chat in
  progress.

[Architecture](docs/ARCHITECTURE.md) has the detail.

## Get started

```bash
pip install keelchat                      # Python 3.12+
export OPENROUTER_API_KEY=...             # or ANTHROPIC_API_KEY
keelchat build my_bot.yaml && keelchat serve       # the API on http://localhost:8000; the console ships with the repo (below)
```

| Path | Time | You need |
|---|---|---|
| [Run it locally](#run-it-locally) | 5 minutes | macOS, Linux or WSL 2, and a model key |
| [Try it in your browser](#try-it-in-your-browser) | 1 minute | Nothing |
| [Deploy to Render](#deploy-to-render) | 10 minutes | GitHub and Render accounts, and a model key |

Extras: `pip install "keelchat[api]"` adds Postgres, Redis, S3 and PDF uploads; `knowledge` adds LanceDB, or pick
`qdrant` or `chroma`.

### Try it in your browser

In the [demo](https://keelchat-demo.fly.dev), with no sign-in, describe a bot, click through a few questions about
what your description leaves open (emergencies, what to collect, languages), and get its YAML. Press **Try this bot**
to chat with it (its tools answer with sample data), and see what it needs connecting before real people use it. A
link can start a draft:
[`?describe=Book haircuts and ask for a phone number`](https://keelchat-demo.fly.dev/?describe=Book+haircuts+and+ask+for+a+phone+number).

<p align="center"><img src="https://raw.githubusercontent.com/pnrajan/keelchat/main/docs/assets/demo-ask.jpg" width="560" alt="The demo after a description: what it understood (a dental clinic bot that collects the treatment, preferred day and phone number and passes emergencies to staff), then five questions with options to click, each with a line on what it decides, and Build my bot or Skip" /></p>

<p align="center"><img src="https://raw.githubusercontent.com/pnrajan/keelchat/main/docs/assets/demo-make.jpg" width="560" alt="The demo: the drafted dental booking bot's YAML with Try this bot, Copy and Download, and what it needs connecting: a booking request notifier and a practice calendar suggested for this bot, a model key, somewhere for handed-over chats, and where people talk to it" /></p>

### Run it locally

```bash
git clone https://github.com/pnrajan/keelchat && cd keelchat
./setup.sh        # checks for git, uv, Node 20+; offers to install what's missing; asks for a model key
scripts/try.sh    # opens the console with a sample bot, everything in memory
```

In the console, open **Compose**, describe a bot, press **Create my bot**, then **Try it**.

<p align="center"><img src="https://raw.githubusercontent.com/pnrajan/keelchat/main/docs/assets/console.jpg" width="900" alt="The console after Try it: the drafted YAML, a test chat where a knocked-out tooth is handed to a person by the emergency rule, and the launch checklist" /></p>

- **Whole stack in Docker** (API, console, Redis, Postgres; data kept between restarts): `scripts/local.sh up`
- **From Claude Code:** see [Build bots from Claude Code](#build-bots-from-claude-code).

### Deploy to Render

Run keelchat in your own Render account, on the free plan.

1. **Fork** this repository, so the deploy follows your copy.
2. Open `https://render.com/deploy?repo=https://github.com/<you>/keelchat`. The button below deploys this repository
   as is, without your changes.

   [![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/pnrajan/keelchat)

3. Sign in to Render, review the service it will create, enter your `OPENROUTER_API_KEY` when asked, and approve.
   The first build takes a few minutes.
4. On the service's **Environment** page, copy `KEELCHAT_API_KEY`. Render generated it; it locks the console and API.
5. Open `https://<service>.onrender.com`. The console asks for the key once.

> [!IMPORTANT]
> Saved bots need a database. Without `DATABASE_URL` (and `REDIS_URL`), everything is in memory and is lost when the
> service restarts or sleeps. Add a Postgres URL on the **Environment** page.

<details>
<summary><b>Good to know:</b> other model providers, updates, sleeping</summary>

- **Another model provider:** on the **Environment** page, add its key. `ANTHROPIC_API_KEY` alone means Anthropic
  directly on its own models; for anything else set `KEELCHAT_LLM=litellm`, `KEELCHAT_MODEL_GENERATE` and
  `KEELCHAT_MODEL_CLASSIFY` too, as in [`.env.example`](.env.example). Knowledge-base embeddings need
  `KNOWLEDGE_EMBED_MODEL` or a `SILICONFLOW_API_KEY` / `OPENAI_API_KEY`; OpenRouter has no embeddings.
- **Updates are not automatic.** Auto-deploy is off in [`render.yaml`](render.yaml). To redeploy each time CI passes
  on your fork, set **Auto-Deploy** to "After CI checks pass" in the service's **Settings**, or press
  **Manual Deploy**.
- **The free plan sleeps** when idle, so the first request after that is slow. A paid plan stays awake.
- For **Fly.io** and other hosts, see [Deploy from GitHub](docs/REFERENCE.md#deploy-from-github).

</details>

## Your first bot

The smallest bot is two lines. Everything else has a default.

```
agent: shop-helper
charter: Help customers with orders and returns.
```

Save it as `my_bot.yaml` and build it:

```bash
uv run keelchat build my_bot.yaml   # validate and compile; errors name the YAML path
```

It chats within its charter, with the default limits and guardrails (prompt injection and SQL injection blocked, personal details and
profanity removed from replies).

### When you want more

Add steps, guardrails, limits and handover as you need them. This bot asks for consent, collects an order number,
answers side questions from your documents, and hands over to a person when asked or stuck:

```yaml
agent: support-assistant
charter: >
  Help customers with orders and returns. Friendly, concise.
  Out of scope: legal or medical advice.
languages: [en, es]
tools: [knowledge_search]
flow:
  - greet_consent
  - form_fill:
      fields:
        - {name: order_number, ask: "What is your order number?", expect: "An order number in any format, such as ORD-12345 or #98765"}
        - {name: issue, ask: "What went wrong?", expect: "A short description", optional: true}
guardrails: {input: [prompt_injection, sql_injection], output: [pii, profanity, no_legal_advice, no_medical_advice]}
limits: {reasks: 3, digressions: 3}
handoff: {when: [user_request, max_reasks]}
```

Paste either one into the console's editor and press **Build & try**, or send it to the API with `POST /v1/agents`
([what happens to each message](docs/ARCHITECTURE.md#3-life-of-a-message)). You never have to write this by hand: Compose
and the demo write it from plain English. [The policy language](docs/POLICY_LANGUAGE.md) lists every key;
[examples](examples) has bots for bookings, surveys, hiring and data questions.

## Answer from your documents

Give a bot a **knowledge base** (your help pages, manuals, FAQs) and it answers only from them. When they don't cover a
question, it says so instead of guessing. Several bots can share one.

- **In the console:** Compose → **Knowledge base**. Upload files (PDF, text, Markdown, CSV, HTML) and add web pages,
  press **Create knowledge base**, and apply the change it proposes. Publish → *Create a chatbot from your content*
  makes a new bot from documents in one go.
- **Indexing is picked for you** from the documents, and you're told why: small sets are read whole (full context),
  long manuals get layered summaries (RAPTOR), many pages get passages with context (contextual retrieval). You can
  choose the method and how many passages each answer gets.
- **Nothing extra to run:** the server indexes and searches knowledge bases itself, so a Render or Fly.io deploy
  answers from documents. For large sets, run the separate Knowledge Service.
- **Passages and embeddings:** documents are split with [chonkie](https://github.com/chonkie-inc/chonkie)'s semantic
  chunker and embedded with any provider's model through litellm (OpenAI, Voyage, Cohere, Gemini, Bedrock, Ollama),
  or a small local model with no key.
- **Your vector store:** in memory, LanceDB, Qdrant, Chroma or Postgres with pgvector, set with
  `KNOWLEDGE_VECTOR_STORE`.
- **From the API or YAML:** `POST /v1/tenants/{t}/documents`, or register documents already in a folder or S3 with
  `PUT /v1/tenants/{t}/datasets/{name}`, then:

  ```yaml
  flow:
    - knowledge: {dataset: help_centre}
  ```

Every part (embedding model, chunker, indexing method, vector store) can be replaced with your own: subclass the
interface, register it, and pick it with a setting. `keelchat.testing.check_vector_store` checks a store of your own
against the rules search relies on.

```python
from keelchat import VectorIndex, VectorStoreConfig, vector_store


@vector_store("mystore")  # KNOWLEDGE_VECTOR_STORE=mystore
class MyStore(VectorIndex):
    def __init__(self, cfg: VectorStoreConfig): ...

    # upsert, search, delete_doc, count
```

[Answer from documents](docs/FEATURES.md#answer-from-documents) and
[Knowledge search parts](docs/ADDING_A_CAPABILITY.md#knowledge-search-parts) have the detail.

## Add a tool

```python
from keelchat import tool


@tool("slot_search", timeout_s=3.0, retries=1)
async def slot_search(service: str, day: str = "") -> dict[str, list[str]]:
    """Open appointment slots for a service, optionally on one day."""
    return {"slots": await my_booking_api.free_slots(service, day)}
```

Type hints become the schema; the docstring is what the model reads. Load its package (`KEELCHAT_CAPABILITY_PACKAGES=my_caps`), then allow it with `tools: [slot_search]`.
`uv run keelchat new package my_caps` writes a starter package with a tool, a step, a guardrail and a passing test.
[Adding a capability](docs/ADDING_A_CAPABILITY.md) has the detail.

### Or plug in an MCP server

`KEELCHAT_MCP_SERVERS="time=uvx mcp-server-time"` registers every tool the server exposes as `time.<tool>`: allow one
with `tools:`, or make it a step with `- now: {node: tool_step, tool: time.get_current_time, ask: [timezone]}`.
Keys and public servers: [Adding a capability](docs/ADDING_A_CAPABILITY.md#mcp-server).

## Test it

```bash
uv run keelchat evals generate my_bot.yaml           # a test set from the policy, in evals/<agent>/
uv run keelchat evals run evals/support_assistant    # replay its conversations, score them against thresholds.yaml
uv run keelchat evals check evals/support_assistant  # the checks every conversation must pass; judged ones with EVALS_JUDGE_MODEL
uv run keelchat simulate my_bot.yaml script.yaml     # play scripted users against a policy and read the transcripts
```

In the console, **Test → Simulate** plays pretend users against your bot and **Test → Judge** has a stronger model
review a chat and propose fixes. [Evals](docs/EVALS.md) has the detail.

## Where a stronger model helps

keelchat runs well on a small, cheap model for everyday turns. A stronger model pays off in a few places, each one
setting:

| Job | Why a stronger model helps | Setting |
|---|---|---|
| Writing a bot from English | Cleaner YAML on the first try, fewer build repairs | `KEELCHAT_MODEL_GENERATE` |
| Reviewing trial chats | Spots what went wrong on which turn and proposes fixes | `KEELCHAT_MODEL_CRITIC` |
| Hard or risky steps | `high_stakes: true` steps use the large model and are always checked | the policy |
| Checking replies and answers | A separate model checks each reply, and answers from documents or data, before they are sent | `KEELCHAT_MODEL_VERIFY` |
| Judging test results | Scores scope and rule-following in evals | `EVALS_JUDGE_MODEL` |

Classification and routine replies stay on `KEELCHAT_MODEL_CLASSIFY`. [Model routing](docs/REFERENCE.md#model-routing)
has the detail.

## Build bots from Claude Code

The [keelchat plugin](plugins/keelchat) connects Claude Code to your keelchat server. Ask for a bot in plain words;
Claude drafts the policy, tries a few conversations and shows you the result before it saves anything.

```text
/plugin marketplace add pnrajan/keelchat
/plugin install keelchat@keelchat
```

[Use with Claude](docs/FEATURES.md#use-with-claude) has the setup.

## Docs

| To… | Read |
|---|---|
| start from zero, with diagrams and recipes | [Building agents with keelchat: a plain guide (PDF)](docs/guide/building-agents.pdf) |
| write and tune a bot | [Writing an agent](docs/WRITING_AN_AGENT.md) |
| look up a policy key | [The policy language](docs/POLICY_LANGUAGE.md) |
| use the console, channels, memory, handoff, documents, Claude Code | [Features](docs/FEATURES.md) |
| add a tool, step, guardrail, channel, or knowledge search part | [Adding a capability](docs/ADDING_A_CAPABILITY.md) |
| test and measure quality | [Evals](docs/EVALS.md) |
| look up the CLI, API, settings, deployment | [Reference](docs/REFERENCE.md) |
| understand the runtime | [Architecture](docs/ARCHITECTURE.md) |
| see how it compares with Parlant, Rasa, LangGraph, Botpress | [Comparison](docs/COMPARISON.md) |

## Contributing

- **Questions, and bots to show:** [Discussions](https://github.com/pnrajan/keelchat/discussions)
- **Bugs:** [issues](https://github.com/pnrajan/keelchat/issues/new/choose); vulnerabilities: [SECURITY.md](SECURITY.md)
- **Code:** start with a
  [good first issue](https://github.com/pnrajan/keelchat/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22),
  and see [CONTRIBUTING.md](CONTRIBUTING.md) and the [code of conduct](CODE_OF_CONDUCT.md).

## Status

Alpha (0.x). What holds across upgrades is written down in [What stays stable](docs/POLICY_LANGUAGE.md#what-stays-stable):
saved policies keep their hash, documented keys keep their meaning, deliberate changes are announced in
[CHANGELOG.md](CHANGELOG.md). The HTTP and Python APIs may still change between minor versions.

**Self-hosted, by design.** keelchat is a framework you run: on your laptop, in Docker, on Render or Fly, in your own
cloud. There is no hosted keelchat service and none is planned; the [demo](https://keelchat-demo.fly.dev) exists to
try the idea, not to run your bots. If you need one, open an issue and say what for.

## License

keelchat is licensed under [Apache-2.0](LICENSE).

<p align="center"><b>If keelchat is useful to you, a ⭐ helps others find it.</b></p>

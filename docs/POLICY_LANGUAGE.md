# The policy language

Every keelchat bot is one YAML file, the **policy**. This page defines every key the build accepts: what it means, what
values it takes and its default. The build rejects anything else, and names the place (`flow[1].form_fill.fields[0].expect`).
How to choose good values is in [Writing an agent](WRITING_AN_AGENT.md).

## Start here

You don't need to write YAML: in the console's **Compose** or the [demo](https://keelchat-demo.fly.dev), describe the
bot in plain English and keelchat writes it. When you do write it, two keys make a working bot; everything else has a
default:

```
agent: shop-helper
charter: "Help customers with orders and returns. Out of scope: legal advice."
```

Most bots add only a few more:

| To | Add |
|---|---|
| ask for consent, then collect answers | `flow: [greet_consent, {form_fill: {fields: [...]}}]` |
| answer from your documents | a `knowledge` step with `dataset: <knowledge base>` ([how](FEATURES.md#answer-from-documents)) |
| always handle a situation the same way | `rules: [{name, when, then}]`, with `handoff: true` to pass it to a person (needs the top-level `handoff`) |
| let people ask for a person | `handoff: {when: [user_request]}` |
| speak more languages | `languages: [en, es]` |

The rest of this page is the reference: every key, its values and its default.

## Where to edit it

| Where | How |
|---|---|
| Console, **Compose** → **Show YAML** | The file behind the bot you are composing. Changes show in the plain-words summary above it. |
| Console, **Editor · test chat** | The full editor: completion for keys, step names, tools and guardrails, docs on hover, errors marked on their line as you type. **Build & try** runs it in the chat beside it. |
| Your own editor | Keep policies in git (`examples/` has samples). `uv run keelchat build my_bot.yaml` checks a file; `uv run keelchat schema > policy.schema.json` writes the JSON Schema, so VS Code (with the YAML extension) completes and checks keys: put `# yaml-language-server: $schema=./policy.schema.json` on the first line. |
| The API | `POST /v1/agents/validate {yaml}` returns the errors and a plain-words summary; `POST /v1/tenants/{t}/agents {yaml}` saves a version. |

Comments (`# ...`) are kept when the console edits a file.

## A fuller policy

[`examples/support_assistant.yaml`](../examples/support_assistant.yaml): knowledge, a form, rules, handoff and memory in
one file, built by the test suite.

## Top-level keys

| Key | Value | Default | Meaning |
|---|---|---|---|
| `agent` | lowercase letters, digits, dashes | required | The bot's id. Saved versions, tests and ratings belong to it. |
| `charter` | text | required | What the bot helps with, its tone, and what is out of scope ("Out of scope: ..."). Scope and tone live only here. |
| `languages` | list of language codes | `[en]` | Languages it speaks; the first is the fallback. |
| `tools` | list of tool names | none | Extra tools for side questions at any point. Steps bring their own tools. |
| `flow` | list of steps | none | The steps, in order. No flow: an open conversation (see `mode`). |
| `rules` | list of rules | none | Plain-language rules used on any turn where their condition holds. |
| `guardrails` | `{input, output}` | platform defaults | Named checks on what users send and what the bot replies. |
| `limits` | mapping | platform defaults | How many re-asks and detours before the bot stops. |
| `memory` | list of items | none | What it remembers about a person between conversations. |
| `handoff` | mapping | none (never) | When the conversation passes to a person. |
| `small_talk` | `off`, `brief`, `warm` | `off` | How it answers chit-chat. |
| `mode` | `flow`, `planner`, `adaptive` | `flow` with a flow, `planner` without | How each turn is routed. |

## `flow`: the steps

A step is either its name (`- greet_consent`) or its name with settings (`- form_fill: {fields: [...]}`). Each step runs
until its job is done, then the next ready one starts.

| Step | Does | Settings |
|---|---|---|
| `greet_consent` | Greets the person and asks consent to use and remember their answers. Put it first when `memory` is set. | none |
| `form_fill` | Asks one field at a time and checks each answer against `expect`. | `fields`, `review`, `curious`, `closing` |
| `survey` | Asks fixed questions in order and records how each answer was captured. | `questions`, `closing` |
| `conversation_survey` | Learns what you list as objectives in a natural conversation, skipping what was already said. | `objectives`, `max_questions`, `closing` |
| `knowledge` | Answers questions from your documents, and says so when they don't cover one. | `dataset` |
| `analytics` | Answers questions about a structured dataset with checked figures. | `dataset` (required) |
| `job_search` | Searches jobs and lets the person pick one. | none |
| `tool_step` | Collects what one tool needs, calls it, shows the result. Any registered tool, MCP included; name the step and set `node: tool_step` to use it more than once. | `tool`, `ask`, `args`, `confirm`, `produces`, `show`, `closing` |
| `handoff` | Passes the conversation to a person. Runs from the top-level `handoff` key and rules with `handoff: true`; don't list it in `flow`. | none |
| `exit` | Ends the conversation. It runs by itself when the flow is done. | none |

Your own steps (registered in Python, see [Adding a capability](ADDING_A_CAPABILITY.md)) appear here too.

### Options on any step

| Key | Value | Default | Meaning |
|---|---|---|---|
| `node` | a step name | the entry's name | The step this entry runs: `- find: {node: tool_step, ...}`, so a flow can use one step several times. |
| `requires` | list of step names | the step before | Steps that must finish before this one starts. |
| `mode` | `flow`, `planner`, `adaptive` | the policy's | `adaptive` lets a question that needs several lookups use the planner inside this step. |
| `rules` | list of rules | none | Rules that apply only while this step is asking. |
| `think` | `true`/`false` | `false` | Plan each reply before writing it (what they need, what is unknown, which rules apply). One more model call. |
| `high_stakes` | `true`/`false` | `false` | Write this step's replies with the large model and always check them. |
| `model` | `small`, `large` | each job's usual | Run all of this step's work on one model size. |
| `verify` | `true`/`false` | the step's own | Check replies before they are sent. `false` saves a model call per turn. |
| `repairs` | number, or `{stage: number}` | the step's own maxima | Retries when a step's own check fails. It can only lower the step's maxima: `analytics` sql 3, code 3, interpret 2, verify 2; `knowledge` verify 2; other steps 2. |

### `form_fill` settings

| Key | Value | Default | Meaning |
|---|---|---|---|
| `fields` | list of fields | none (the step only says `closing`) | What to ask, in order. |
| `review` | `true`/`false` | `true` | When the step can submit (a job picked earlier and the `submit_application` action), show the answers and wait for "submit". Otherwise the form simply ends. |
| `curious` | `true`/`false` | `false` | After a valid but vague answer ("it's broken"), ask one follow-up for the detail that matters. |
| `closing` | text | "That's everything I need." | Said once every field is answered: what happens next ("We'll email you a return label within a day."). |

A field:

| Key | Value | Default | Meaning |
|---|---|---|---|
| `name` | lowercase with `_` | required | The answer's name, e.g. `order_number`. |
| `ask` | text | required | A sample question; the bot words it to fit the conversation. |
| `expect` | text | required | What counts as a valid answer, in plain words. Answers are checked against it. |
| `optional` | `true`/`false` | `false` | Skipped, rather than ending the conversation, when no valid answer comes. |
| `max_reasks` | number ≥ 1 | `limits.reasks` | Re-asks for this field only. |

### `survey` settings

| Key | Value | Default | Meaning |
|---|---|---|---|
| `questions` | list of questions | none (the step only says `closing`) | Asked in order. |
| `closing` | text | "That's everything." | Said at the end. |

A question:

| Key | Value | Default | Meaning |
|---|---|---|---|
| `key` | lowercase with `_` | required | The answer's name in results. A `scale` question from 0 to 10 whose key contains `nps` (or whose prompt asks about recommending) is scored as NPS. |
| `prompt` | text | required | The question. |
| `kind` | `open`, `single_choice`, `multi_choice`, `scale`, `rank`, `allocation`, `number` | `open` | What kind of answer. Closed kinds are read in code. |
| `expectation` | text | none | For `open`: what a complete answer covers. |
| `max_probes` | number, 0-5 | 2 | For `open`: follow-ups until the answer covers `expectation`. |
| `ask_why` | `true`/`false` | `false` | One "why?" after a closed answer. |
| `optional` | `true`/`false` | `false` | May be skipped. |
| `ask_if` | `{question, op, value, values}` | always | Ask only when an earlier answer meets the condition. `op`: `answered`, `equals`, `any_of`, `gte`, `lte`. |
| `options` | list of `{key, label}`, or plain labels | none | Choices for `single_choice`, `multi_choice`, `rank`, `allocation`. A plain label gets a key made from it. |
| `max_select` | number | 0 (no limit) | For `multi_choice`. |
| `top_n` | number | 3 | For `rank`: how many to rank. |
| `scale_min`, `scale_max` | numbers | 1, 10 | For `scale`. |
| `min_label`, `max_label` | text | none | For `scale`: what the ends mean. |
| `total_points` | number | 100 | For `allocation`. |
| `unit`, `min_value`, `max_value` | text, numbers | none | For `number`. |

`ask_if` takes:

| Key | Value | Default | Meaning |
|---|---|---|---|
| `question` | an earlier question's `key` | required | The answer the condition reads. |
| `op` | `answered`, `equals`, `any_of`, `gte`, `lte` | `equals` | How it compares. |
| `value` | text or number | none | For `equals`, `gte`, `lte`. |
| `values` | list | none | For `any_of`. |

An option (in `options`) is `{key, label}`: `key` is the answer's value in results, `label` is what the person sees.

### `conversation_survey` settings

| Key | Value | Default | Meaning |
|---|---|---|---|
| `objectives` | list of objectives (at most 12) | none (the step only says `closing`) | What you want to learn. |
| `max_questions` | number, 1-30 | 10 | Questions asked at most, follow-ups included. |
| `closing` | text | "That's really helpful." | Said at the end. |

An objective:

| Key | Value | Default | Meaning |
|---|---|---|---|
| `key` | lowercase with `_` | required | The answer's name in results. |
| `learn` | text | required | What a good answer tells you. |
| `measure` | `none`, `nps`, `scale`, `choice` | `none` | Make the answer a number or a choice. |
| `scale_min`, `scale_max` | numbers | 1, 5 | For `measure: scale`. |
| `options` | list of `{key, label}` | none | For `measure: choice`. |
| `ask` | text | written from `learn` | A sample question. |
| `max_probes` | number, 0-3 | 1 | Follow-ups when an answer is thin. |

### `tool_step` settings

```yaml
- find: {node: tool_step, tool: crm.lookup_customer, ask: [name], produces: customer}
```

| Key | Value | Default | Meaning |
|---|---|---|---|
| `tool` | tool name | required | The tool to call. Joins the allow list. |
| `ask` | names, or `{name, ask, expect}` | none | Arguments asked of the user, one per turn. `expect` defaults to the tool's description of the argument. |
| `args` | mapping | none | Fixed arguments. `$customer.id` reads an earlier output or answer. An unresolved `$` ends the step as `tool_unavailable`. |
| `confirm` | `true`/`false` | `false` | Show the call; run once on yes. Always on for a write tool. "No" completes with `{declined: true}`. |
| `produces` | output name | the tool's name | Where the result is kept. Later steps read it as `$<name>`. |
| `show` | `true`/`false` | `true` | Also give a list result to channels as a table or list item. |
| `closing` | sentence | tell them the result | What the reply does with the result. |

Example over a public MCP server: [`examples/time_steps.yaml`](../examples/time_steps.yaml).

### `knowledge` and `analytics` settings

| Key | Value | Default | Meaning |
|---|---|---|---|
| `dataset` | a dataset name | the shared knowledge base (`knowledge`); required (`analytics`) | The documents (`knowledge`) or table data (`analytics`) to answer from. Register datasets first. |

## `rules`

| Key | Value | Default | Meaning |
|---|---|---|---|
| `name` | lowercase with `_` | required | The rule's name, shown in traces and tests. |
| `when` | text | required | The situation, in the customer's words ("asks for a refund over $100"). |
| `then` | text | required | What the reply must do ("say a person will review it today"). |
| `overrides` | list of rule names | none | When both match, this one wins. |
| `high_stakes` | `true`/`false` | `false` | A turn this rule matches is written with the large model and always checked. |
| `handoff` | `true`/`false` | `false` | When it matches, the conversation passes to a person, in code: the reply says so and asks nothing more. Needs the top-level `handoff`; the handoff's reason is `rule:<name>`. |

## `guardrails`

| Key | Value | Default | Meaning |
|---|---|---|---|
| `input` | list from `prompt_injection`, `sql_injection` | `prompt_injection`, `sql_injection` | Checks on what users send. |
| `output` | list from `pii`, `profanity`, `no_legal_advice`, `no_medical_advice` | `pii`, `profanity` | Checks on what the bot replies. |

Listing a stage replaces its defaults, so list the defaults you want to keep
(`output: [pii, profanity, no_medical_advice]`). `prompt_injection` and `pii` always run, listed or not. Your own
registered guardrails can be named here too.

## `limits`

| Key | Value | Default | Meaning |
|---|---|---|---|
| `reasks` | number ≥ 1 | 3 | Re-asks of one question before the bot stops (or hands off on `max_reasks`). |
| `digressions` | number ≥ 1 | 3 | Off-topic turns in a row before it steers back once, then stops. |
| `reopens` | number ≥ 0 | 2 | Times a finished step can be reopened by an edit. |
| `planner_calls` | number ≥ 1 | 6 | Tool calls the planner may make in one turn. |
| `on_step_enquiries` | number ≥ 1 | 3 | Questions about the current step (e.g. the jobs shown) before it asks the person to choose. |
| `repairs` | number ≥ 0 | none (each step's maxima) | Lowers every step's retries of its own checks; a step's `repairs` wins. |

These are counted in code; the model never decides to stop.

## `memory`

An item is a name (`- preferred_contact`) or a mapping:

| Key | Value | Default | Meaning |
|---|---|---|---|
| `field` | lowercase with `_` | required | What it remembers. |
| `extract` | text | "The user's ..., when they state it" | How to find it in the conversation. Give `extract` or `from`, not both. |
| `from` | `step.field` | none | Copy a checked answer instead, e.g. `form_fill.address`. |
| `type` | `string`, `integer`, `number`, `boolean`, `a\|b\|c`, `list[...]`, or a mapping | `string` | The value's shape. Values that don't fit are not kept. |
| `half_life` | duration | 180d | How fast it fades; a faded value is asked again. |
| `sensitive` | `true`/`false` | `true` for `gender`, else `false` | Kept only with explicit consent, never sent to tools. |
| `confirm_on_reuse` | `true`/`false` | `true` | Ask "is it still ...?" before using it again. |

Memory needs consent: put `greet_consent` first in the flow. The build doesn't check this.

## `handoff`

| Key | Value | Default | Meaning |
|---|---|---|---|
| `when` | list from `user_request`, `max_reasks`, `disengaged`, `tool_unavailable`, each once | `[user_request]` | When it passes to a person: they ask for one, an answer fails too often, they keep wandering off, or a tool is down. |
| `notify` | a write tool, e.g. `handoff_webhook` | none | Also send each handoff to your helpdesk. |
| `timeout` | duration | none (it waits) | With no reply from a person by then, the bot takes the conversation back. |

## `small_talk`

| Value | Meaning |
|---|---|
| `off` | Chit-chat counts as an off-topic turn (`limits.digressions`). |
| `brief` | One short friendly line, then back to the open question. |
| `warm` | One or two sentences that pick up what they mentioned, then back. |

Small talk is never taken as an answer. Two such turns in a row are answered; the third counts as off-topic.

## `mode`

| Value | Meaning |
|---|---|
| `flow` | Each turn goes to the next step in `flow`. The default when there is a flow. |
| `planner` | No fixed steps: each turn the planner picks read-only tools to answer. The default without a flow. |
| `adaptive` | A flow, where a question that needs several lookups may use the planner for one turn. |

`planner` with a `flow`, or `flow`/`adaptive` without one, is rejected by the build.

## Value formats

- **Durations**: a number and a unit, `s`, `m`, `h`, `d` or `w`: `90d`, `12h`, `1.5h`.
- **Names** (`agent`): lowercase letters, digits and dashes. **Names** of fields, rules, memory items and keys:
  lowercase letters, digits and `_`, starting with a letter.
- **Text** can span lines with `>` (folded) or `|` (kept as written).
- Text YAML would read as true/false/null (`yes`, `no`, `on`, `off`) needs quotes: `"yes"`.

## What stays stable

keelchat is 0.x, but a saved bot is a promise. Three things hold across upgrades:

- **Saved policies keep their hash.** A session pins the policy it started on by content hash, and saved versions are
  addressed by it. An upgrade must not move the hash of a policy whose YAML did not change. A default added later goes
  in `HASH_SINCE_ADDED` (`keelchat/policy/compiler.py`) so it enters the hash only when a policy sets it, and
  `tests/test_policy.py` pins the hash of every example policy; a change that moves one fails CI.
- **Keys on this page are the language.** A key documented here is read the same way in every later 0.x release. A
  key is removed only after a release in which it still works and the build warns, with the replacement named in
  [CHANGELOG.md](../CHANGELOG.md) under "Changed".
- **A deliberate hash change is announced.** When a policy key, a capability version or a default must change what a
  policy compiles to, the CHANGELOG entry says which policies are affected and what happens to their open sessions
  (they finish on the old build if it is still saved; otherwise they end with a clear message, and the user can start
  again).

Outside this promise: the HTTP API and the Python API may still change between minor versions; each change is in the
CHANGELOG.


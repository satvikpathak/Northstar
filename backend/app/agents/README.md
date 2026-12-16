# backend/app/agents - Claude agents

Five agents (`AGENT_KEYS` in `seed.py`): `mentor`, `scope`, `datasets`, `planner`, `reviewer`. The mentor hands work to the others with `delegate`.

## Files

- `runtime.py` - `AgentRuntime.run()`: one manual tool-use loop, saved to the database and streamed as SSE events.
- `llm.py` - `get_client()` builds the Anthropic client; `message_stream()` is the one way to open a model stream (it adds the server-side refusal fallback beta for `FALLBACK_MODELS`).
- `pricing.py` - `PRICES` (USD per 1M tokens) and `ALLOWED_MODELS`, the models the Admin page may pick. Cache writes cost 1.25x input.
- `../services/spend_ledger.py` - every model call `reserve()`s its worst-case cost before it is sent and `settle()`s to the real cost after (daily caps from `config.py`).
- `seed.py` - loads `seeds/agents.yaml` (`ensure_agent_configs`, `reset_agent`). `schema.py` - table upgrades. `fake_llm.py` - scripted model for `LLM_FAKE=1`. `tools/` - see `tools/README.md`.

## The loop (`AgentRuntime._loop`)

1. Load the agent row (`AgentConfig`), keep only tools that exist in the registry. At depth `agent_max_delegation_depth` the `delegate` tool is removed.
2. Each turn: reserve spend, stream one model call (`agent_max_tokens`, adaptive thinking, the agent's `effort`), yield `text` and `thinking` events, settle spend.
3. `stop_reason == "tool_use"`: run every tool call (`_execute_tool`), send all results back in ONE user message (each cut to `agent_tool_result_chars`), loop again.
4. `end_turn` finishes the run; `refusal`, `max_tokens` and reaching `max_steps` stop it with a clear error.

## Seeds: where an agent's prompt, model, tools and max_steps live

`seeds/agents.yaml` is copied into the `agentconfig` table on first start (`ensure_agent_configs`). After that the database row wins
(start-up only upgrades rows nobody edited). On a running app, change an agent on Admin > Agents, or edit the YAML and press "Reset to default" there (`POST /api/admin/agents/{key}/reset`).

## How to add a tool

1. In a module in `tools/`, write `async def my_tool(ctx, args) -> ToolOutput` and decorate it with `@tool("my_tool", "description", obj({...}))` from `tools/registry.py`.
2. If it is a new module, add it to `BUILTIN_TOOL_MODULES` in `tools/registry.py`.
3. Add `my_tool` to the agent's `tools:` list in `seeds/agents.yaml`, then "Reset to default" (or tick it on Admin > Agents).
4. Raise `ToolError("...")` in the handler for a failure the model should see and recover from.

# CLI Reference

The `agentmesh` command is a [Typer](https://typer.tiangolo.com/) application defined in [`src/agentmesh/cli/__init__.py`](../../src/agentmesh/cli/__init__.py).

## Invocation

Three equivalent entry points:

```bash
agentmesh <command>            # console script from pyproject [project.scripts]
am <command>                   # short alias
python -m agentmesh.cli.main   # module form, no install step needed
```

The console scripts appear after `pip install -e .`. Verify:

```bash
agentmesh --help
```

```
Usage: agentmesh [OPTIONS] COMMAND [ARGS]...

  AgentMesh CLI — Enterprise Multi-Agent Platform

Commands:
  agent      Manage AI agents
  config     Show current configuration
  init       Initialize a new AgentMesh project
  message    Send and receive messages
  peers      Discover peer agents
  serve      Start the AgentMesh API server
  workflow   Manage workflows
```

Shell completion is disabled (`add_completion=False`).

## Command map

```
agentmesh
├── serve                  start the API server
├── init                   scaffold a project directory
├── config                 print the resolved configuration
├── agent
│   ├── create             define an agent and save it to data/agents/
│   └── list               table of locally saved agents
├── workflow
│   ├── run                start a workflow
│   └── status             check an execution
├── message
│   └── send               build and send a message
└── peers
    └── list               discover reachable peers
```

---

## `agentmesh serve`

Start the FastAPI server.

```bash
agentmesh serve [--host TEXT] [--port INTEGER] [--reload]
```

| Option | Short | Default | Description |
|--------|-------|---------|-------------|
| `--host` | `-h` | `0.0.0.0` | Bind address |
| `--port` | `-p` | `8000` | Bind port |
| `--reload` | | off | Auto-reload on source change (development only) |

The options are exported as `AGENTMESH_HOST`, `AGENTMESH_PORT` and `AGENTMESH_RELOAD` before delegating to `agentmesh.api.server:main`, which runs `uvicorn.run("agentmesh.api:app", ...)`. Worker count is read from `AGENTMESH_WORKERS` (default `1`) and is not exposed as a flag.

```bash
# Development
agentmesh serve --port 8080 --reload

# Production-ish, four workers
AGENTMESH_WORKERS=4 agentmesh serve --host 0.0.0.0 --port 8000

# Equivalent without the CLI — this is the container ENTRYPOINT
python -m agentmesh.api.server
```

`--reload` and `AGENTMESH_WORKERS > 1` are mutually incompatible in uvicorn; pick one.

Once up:

```
http://localhost:8000/health     health check
http://localhost:8000/docs       Swagger UI
http://localhost:8000/redoc      ReDoc
http://localhost:8000/metrics    metrics snapshot
```

---

## `agentmesh init`

Scaffold a project workspace.

```bash
agentmesh init [--path TEXT]
```

| Option | Default | Description |
|--------|---------|-------------|
| `--path` | `.` | Target directory, created if missing |

Creates `agents/`, `workflows/`, `tools/` and `config/` under the target path and prints next steps.

```bash
agentmesh init --path ./my-mesh
cd my-mesh
```

```
my-mesh/
├── agents/
├── workflows/
├── tools/
└── config/
```

The directories are empty — `init` does not write a starter `config/default.yaml`. Copy one from the repository if you want to override defaults locally.

---

## `agentmesh config`

Print the fully resolved configuration as syntax-highlighted JSON.

```bash
agentmesh config
```

Calls `load_config()`, so the output reflects the complete precedence chain:

1. `config/default.yaml`
2. `config/{AGENTMESH_ENV}.yaml`, when `AGENTMESH_ENV` is set
3. `${VAR}` interpolation from the environment
4. `AGENTMESH_*` environment variables (nested with `__`)

```bash
AGENTMESH_ENV=staging agentmesh config
AGENTMESH_SERVER__PORT=9000 agentmesh config
```

> The output includes `security.jwt.secret_key` and every `providers.*.api_key` in plaintext. Never paste it into an issue or a shared log.

```bash
# Redact before sharing
agentmesh config | sed -E 's/(api_key|secret_key)": ".*"/\1": "***"/'
```

---

## `agentmesh agent`

### `agent create`

```bash
agentmesh agent create --name TEXT [--role TEXT] [--model TEXT] [--provider TEXT] [--prompt TEXT]
```

| Option | Short | Default | Description |
|--------|-------|---------|-------------|
| `--name` | `-n` | *required* | Agent name |
| `--role` | `-r` | `worker` | `orchestrator` \| `worker` \| `reviewer` \| `observer` |
| `--model` | `-m` | `gpt-5.6-luna` | Model identifier |
| `--provider` | `-p` | `openai` | Provider key from the `providers:` config |
| `--prompt` | | `""` | System prompt |

Builds an `AgentConfig`, prints a summary panel, and writes `data/agents/<agent_id>.json` relative to the current directory.

```bash
agentmesh agent create \
  --name researcher \
  --role worker \
  --provider anthropic \
  --model claude-sonnet-5 \
  --prompt "You research topics and return structured findings."
```

```
╭─────────── AgentMesh ────────────╮
│ Agent Created                    │
│                                  │
│ ID: agent-7f3a19c02b41           │
│ Name: researcher                 │
│ Role: worker                     │
│ Model: anthropic/claude-sonnet-5 │
╰──────────────────────────────────╯
```

This is a **local** definition. It does not call the API and does not register the agent with a running server. To register it:

```bash
curl -X POST http://localhost:8000/api/v1/agents \
  -H "Content-Type: application/json" \
  -d @data/agents/agent-7f3a19c02b41.json
```

An invalid `--role` raises a `ValueError` from the enum constructor rather than a friendly message — use one of the four listed values.

### `agent list`

```bash
agentmesh agent list
```

Renders a table of every `data/agents/*.json` file in the current directory. Prints `No agents found` when `data/agents` does not exist. IDs are truncated to 12 characters for display.

```
              Registered Agents
┏━━━━━━━━━━━━━━┳━━━━━━━━━━━━┳━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ ID           ┃ Name       ┃ Role   ┃ Provider/Model          ┃
┡━━━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ agent-7f3a19 │ researcher │ worker │ anthropic/claude-sonnet…│
└──────────────┴────────────┴────────┴─────────────────────────┘
```

For agents registered on a live server use the API instead:

```bash
curl -s http://localhost:8000/api/v1/agents | python -m json.tool
```

---

## `agentmesh workflow`

### `workflow run`

```bash
agentmesh workflow run --name TEXT [--topology TEXT] [--agents TEXT] [--desc TEXT]
```

| Option | Short | Default | Description |
|--------|-------|---------|-------------|
| `--name` | `-n` | *required* | Workflow name |
| `--topology` | `-t` | `sequential` | `sequential` \| `parallel` \| `dag` \| `router` \| `swarm` |
| `--agents` | `-a` | `""` | Comma-separated agent IDs |
| `--desc` | `-d` | `""` | Description; becomes the task text sent to agents |

```bash
agentmesh workflow run \
  --name "Content Pipeline" \
  --topology sequential \
  --agents agent-7f3a19c02b41,agent-9b02cd47e1f8 \
  --desc "Research multi-agent orchestration and write a brief"
```

Echoes the parsed parameters and prints a confirmation panel. Actual execution happens through the API — this command does not yet POST to `/api/v1/workflows/{id}/execute`. To run a workflow end to end today, use the [Python SDK](sdk-python.md#workflows) or:

```bash
curl -X POST http://localhost:8000/api/v1/workflows/wf-8c21ab04f7d3/execute \
  -H "Content-Type: application/json" \
  -d '{
        "workflow_id": "wf-8c21ab04f7d3",
        "name": "Content Pipeline",
        "topology": "sequential",
        "description": "Research and write",
        "agents": [ ... ]
      }'
```

Topology semantics are documented in [workflows.md](workflows.md) and [data-model.md](../architecture/data-model.md#workflowdefinition).

### `workflow status`

```bash
agentmesh workflow status --id TEXT
```

| Option | Default | Description |
|--------|---------|-------------|
| `--id` | *required* | Execution ID (`exec-…`) |

Prints the ID being checked and directs you to the API. Live status:

```bash
curl -s http://localhost:8000/api/v1/workflows/executions/exec-11c9e0a4bb52 | python -m json.tool
```

Note that completed executions are removed from the active map and return 404 — see [data-model.md](../architecture/data-model.md#workflowexecution).

---

## `agentmesh message send`

```bash
agentmesh message send --to TEXT --content TEXT [--priority TEXT]
```

| Option | Short | Default | Description |
|--------|-------|---------|-------------|
| `--to` | | *required* | Recipient agent or session ID |
| `--content` | `-c` | *required* | Message body |
| `--priority` | `-p` | `normal` | `low` \| `normal` \| `high` \| `critical` |

Builds an `AgentMessage` with `message_type=task` and `sender_id="cli"`, then prints the generated `message_id` and a truncated preview.

```bash
agentmesh message send --to agent-7f3a19c02b41 --content "Summarise Q3 revenue" --priority high
```

```
Message prepared: msg-4d90e7c1a83b62f5
To: agent-7f3a19c02b41 | Priority: high
Content: Summarise Q3 revenue...
```

The message is constructed locally and not yet dispatched to a running bus. To actually send it:

```bash
curl -X POST http://localhost:8000/api/v1/messages \
  -H "Content-Type: application/json" \
  -d '{"message_type":"task","priority":"high","sender_id":"cli",
       "receiver_id":"agent-7f3a19c02b41","content":"Summarise Q3 revenue"}'
```

---

## `agentmesh peers list`

```bash
agentmesh peers list
```

Prints discovery guidance. Live peer discovery requires the API:

```bash
curl -s http://localhost:8000/api/v1/sessions | python -m json.tool
curl -s http://localhost:8000/api/v1/sessions/sess-6b0f4ad91e27/peers | python -m json.tool
```

Peers exclude the calling session and any session not in `idle`, `running` or `waiting`.

---

## Configuration via environment

Every command loads configuration through `agentmesh.core.config.load_config()`. Overrides use the `AGENTMESH_` prefix with `__` for nesting:

```bash
export AGENTMESH_ENV=staging
export AGENTMESH_APP__LOG_LEVEL=DEBUG
export AGENTMESH_SERVER__PORT=9000
export AGENTMESH_REDIS__URL=redis://redis:6379/0
export AGENTMESH_MESSAGE_BUS__BACKEND=memory
export AGENTMESH_JWT_SECRET="$(openssl rand -base64 48)"
export OPENAI_API_KEY=sk-...
```

Full list: [.env.example](../../.env.example).

## Exit codes

| Code | Meaning |
|------|---------|
| `0` | Success |
| `1` | Unhandled exception (Typer prints the traceback) |
| `2` | Usage error — missing required option or unknown command |

## Recipes

**Bootstrap a workspace and register three agents on a running server**

```bash
agentmesh init --path ./mesh && cd mesh

for spec in "researcher:worker" "writer:worker" "reviewer:reviewer"; do
  name="${spec%%:*}"; role="${spec##*:}"
  agentmesh agent create --name "$name" --role "$role"
done

for f in data/agents/*.json; do
  curl -sS -X POST http://localhost:8000/api/v1/agents \
    -H "Content-Type: application/json" --data-binary "@$f" | python -m json.tool
done
```

**Run the server with a memory-only bus (no Redis, no Postgres)**

```bash
AGENTMESH_MESSAGE_BUS__BACKEND=memory agentmesh serve --reload
```

**Diff effective configuration between environments**

```bash
AGENTMESH_ENV=staging   agentmesh config > /tmp/staging.json
AGENTMESH_ENV=production agentmesh config > /tmp/prod.json
diff /tmp/staging.json /tmp/prod.json
```

## Known limitations

| Command | Limitation |
|---------|-----------|
| `agent create` / `agent list` | Operate on local JSON files, not the server registry |
| `workflow run` / `workflow status` | Print intent only; no HTTP call is made |
| `message send` | Builds the message but does not dispatch it |
| `peers list` | No `--server` flag is implemented despite the hint in its output |
| `config` | Emits secrets in plaintext |

Wiring these to the API is tracked in [roadmap.md](../roadmap.md).

## Related

- [Quick Start](quickstart.md)
- [Workflows](workflows.md)
- [REST API Reference](../api/reference.md)
- [Python SDK Guide](sdk-python.md)

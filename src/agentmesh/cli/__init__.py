"""
AgentMesh CLI — Command-line interface for managing agents and workflows.

Usage:
    agentmesh serve              Start the API server
    agentmesh agent create       Create a new agent
    agentmesh agent list         List all agents
    agentmesh workflow run       Run a workflow
    agentmesh workflow status    Check workflow status
    agentmesh message send       Send a message to an agent
    agentmesh peers list         List reachable peer agents
    agentmesh config show        Show current configuration
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.syntax import Syntax
from rich import print as rprint

from agentmesh.core.config import load_config
from agentmesh.core.models import (
    AgentConfig,
    AgentRole,
    AgentMessage,
    MessageType,
    MessagePriority,
    WorkflowDefinition,
    WorkflowTopology,
)

app = typer.Typer(
    name="agentmesh",
    help="AgentMesh CLI — Enterprise Multi-Agent Platform",
    add_completion=False,
)
console = Console()


@app.command()
def serve(
    host: str = typer.Option("0.0.0.0", "--host", "-h", help="Bind host"),
    port: int = typer.Option(8000, "--port", "-p", help="Bind port"),
    reload: bool = typer.Option(False, "--reload", help="Enable auto-reload"),
):
    """Start the AgentMesh API server."""
    os.environ["AGENTMESH_HOST"] = host
    os.environ["AGENTMESH_PORT"] = str(port)
    os.environ["AGENTMESH_RELOAD"] = "1" if reload else "0"

    from agentmesh.api.server import main
    main()


# --- Agent Commands ---

agent_app = typer.Typer(help="Manage AI agents")
app.add_typer(agent_app, name="agent")


@agent_app.command("create")
def agent_create(
    name: str = typer.Option(..., "--name", "-n", help="Agent name"),
    role: str = typer.Option("worker", "--role", "-r", help="Agent role (orchestrator/worker/reviewer/observer)"),
    model: str = typer.Option("gpt-5.6-luna", "--model", "-m", help="Model name"),
    provider: str = typer.Option("openai", "--provider", "-p", help="LLM provider"),
    system_prompt: str = typer.Option("", "--prompt", help="System prompt"),
):
    """Create a new agent."""
    config = AgentConfig(
        name=name,
        role=AgentRole(role),
        model=model,
        provider=provider,
        system_prompt=system_prompt,
    )

    console.print(Panel.fit(
        f"[bold green]Agent Created[/bold green]\n\n"
        f"ID: {config.agent_id}\n"
        f"Name: {config.name}\n"
        f"Role: {config.role.value}\n"
        f"Model: {config.provider}/{config.model}",
        title="AgentMesh"
    ))

    # Save to file
    agents_dir = Path("data/agents")
    agents_dir.mkdir(parents=True, exist_ok=True)
    with open(agents_dir / f"{config.agent_id}.json", "w") as f:
        json.dump(config.model_dump(), f, indent=2, default=str)


@agent_app.command("list")
def agent_list():
    """List all agents."""
    agents_dir = Path("data/agents")
    if not agents_dir.exists():
        console.print("[yellow]No agents found[/yellow]")
        return

    table = Table(title="Registered Agents")
    table.add_column("ID", style="cyan")
    table.add_column("Name", style="green")
    table.add_column("Role", style="yellow")
    table.add_column("Provider/Model", style="blue")

    for agent_file in agents_dir.glob("*.json"):
        with open(agent_file) as f:
            data = json.load(f)
        table.add_row(
            data["agent_id"][:12],
            data["name"],
            data["role"],
            f"{data['provider']}/{data['model']}",
        )

    console.print(table)


# --- Workflow Commands ---

workflow_app = typer.Typer(help="Manage workflows")
app.add_typer(workflow_app, name="workflow")


@workflow_app.command("run")
def workflow_run(
    name: str = typer.Option(..., "--name", "-n", help="Workflow name"),
    topology: str = typer.Option("sequential", "--topology", "-t", help="Topology (sequential/parallel/dag/router/swarm)"),
    agents: str = typer.Option("", "--agents", "-a", help="Comma-separated agent IDs"),
    description: str = typer.Option("", "--desc", "-d", help="Workflow description"),
):
    """Run a workflow."""
    agent_ids = [a.strip() for a in agents.split(",") if a.strip()]

    console.print(f"[bold]Running workflow:[/bold] {name}")
    console.print(f"Topology: {topology}")
    console.print(f"Agents: {agent_ids}")

    console.print(Panel.fit(
        "Workflow execution started. Use the API or dashboard to monitor progress.",
        title="AgentMesh Workflow"
    ))


@workflow_app.command("status")
def workflow_status(
    execution_id: str = typer.Option(..., "--id", help="Execution ID"),
):
    """Check workflow execution status."""
    console.print(f"[bold]Checking status for:[/bold] {execution_id}")
    console.print("[yellow]Connect to the API server to get real-time status[/yellow]")


# --- Message Commands ---

message_app = typer.Typer(help="Send and receive messages")
app.add_typer(message_app, name="message")


@message_app.command("send")
def message_send(
    to: str = typer.Option(..., "--to", help="Recipient agent ID"),
    content: str = typer.Option(..., "--content", "-c", help="Message content"),
    priority: str = typer.Option("normal", "--priority", "-p", help="Message priority"),
):
    """Send a message to an agent."""
    msg = AgentMessage(
        message_type=MessageType.TASK,
        priority=MessagePriority(priority),
        sender_id="cli",
        receiver_id=to,
        content=content,
    )
    console.print(f"[green]Message prepared:[/green] {msg.message_id}")
    console.print(f"To: {to} | Priority: {priority}")
    console.print(f"Content: {content[:100]}...")


# --- Peers Command ---

peers_app = typer.Typer(help="Discover peer agents")
app.add_typer(peers_app, name="peers")


@peers_app.command("list")
def peers_list():
    """List reachable peer agents (ListAgents pattern)."""
    console.print("[bold]Discovering peer agents...[/bold]")
    console.print("[yellow]Connect to the API server for live peer discovery[/yellow]")
    console.print("\nUse: agentmesh peers list --server http://localhost:8000")


# --- Config Command ---

@app.command("config")
def config_show():
    """Show current configuration."""
    config = load_config()
    yaml_str = json.dumps(config.model_dump(), indent=2, default=str)
    syntax = Syntax(yaml_str, "json", theme="monokai", line_numbers=True)
    console.print(Panel(syntax, title="AgentMesh Configuration"))


# --- Init Command ---

@app.command("init")
def init_project(
    path: str = typer.Option(".", "--path", help="Project path"),
):
    """Initialize a new AgentMesh project."""
    project_dir = Path(path)
    project_dir.mkdir(parents=True, exist_ok=True)

    # Create directory structure
    dirs = ["agents", "workflows", "tools", "config"]
    for d in dirs:
        (project_dir / d).mkdir(exist_ok=True)

    console.print(Panel.fit(
        f"[bold green]AgentMesh project initialized[/bold green]\n\n"
        f"Path: {project_dir.absolute()}\n\n"
        f"Next steps:\n"
        f"  1. Configure providers: edit config/default.yaml\n"
        f"  2. Create agents: agentmesh agent create --name my-agent\n"
        f"  3. Start server: agentmesh serve\n"
        f"  4. Open dashboard: http://localhost:8000",
        title="AgentMesh"
    ))


def main():
    """CLI entry point."""
    app()


if __name__ == "__main__":
    main()

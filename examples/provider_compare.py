#!/usr/bin/env python3
"""
Provider comparison example — run one prompt across multiple LLM providers.

AgentMesh normalises every provider behind a single chat interface
(``POST /api/v1/providers/{provider}/chat``), so comparing them is just a loop.
This example:

1. Asks the server which providers are wired up.
2. Sends the *same* prompt to OpenAI, Google Gemini and Alibaba Qwen.
3. Records latency and the first line of each reply.
4. Renders a comparison table. Providers without a configured API key (or
   unreachable) are reported as failures rather than crashing — so the script
   is runnable everywhere, even on a fresh checkout.

Run it against a live server::

    python -m agentmesh.api.server
    python examples/provider_compare.py

To actually compare answers, set the provider keys in ``config/default.yaml``
(or the matching environment variables) before starting the server.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time

from agentmesh_sdk import (
    AgentMeshClient,
    AgentMeshError,
    ConnectionError as AgentMeshConnectionError,
)

# Providers we want to benchmark. Order = display order.
PROVIDERS = ["openai", "gemini", "qwen"]

PROMPT = (
    "In one sentence, what is the single most important practice for "
    "operating reliable multi-agent systems?"
)

SYSTEM = "You are a concise senior engineer. Answer in at most one sentence."


def _banner(title: str) -> None:
    print(f"\n{'=' * 68}\n{title}\n{'=' * 68}")


async def compare_one(client: AgentMeshClient, provider: str) -> dict:
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": PROMPT},
    ]
    started = time.perf_counter()
    try:
        result = await client.provider_chat(provider, messages, temperature=0.2, max_tokens=128)
        latency = time.perf_counter() - started
        content = str(result.get("content", "")).strip()
        first_line = content.splitlines()[0] if content else ""
        return {
            "provider": provider,
            "model": result.get("model", "?"),
            "latency": latency,
            "status": "ok",
            "answer": first_line,
            "error": "",
        }
    except AgentMeshError as exc:
        latency = time.perf_counter() - started
        return {
            "provider": provider,
            "model": "-",
            "latency": latency,
            "status": "failed",
            "answer": "",
            "error": str(exc)[:160],
        }


async def main() -> int:
    parser = argparse.ArgumentParser(description="Compare LLM providers")
    parser.add_argument("--base-url", default=None, help="API base URL (env AGENTMESH_BASE_URL)")
    parser.add_argument("--api-key", default=None, help="API key (env AGENTMESH_API_KEY)")
    parser.add_argument(
        "--providers", default=",".join(PROVIDERS),
        help="Comma-separated provider list to benchmark",
    )
    args = parser.parse_args()

    providers = [p.strip() for p in args.providers.split(",") if p.strip()]

    async with AgentMeshClient(args.base_url, api_key=args.api_key) as client:
        try:
            await client.health()
        except AgentMeshConnectionError as exc:
            print(f"\nCannot reach AgentMesh server: {exc}\n", file=sys.stderr)
            print("Start it with:  python -m agentmesh.api.server", file=sys.stderr)
            return 2

        configured = await client.list_providers()
        print(f"Server reports {len(configured)} provider(s) configured.")

        _banner("Prompt")
        print(f"  {PROMPT}")

        _banner("Running the same prompt across providers")
        results = await asyncio.gather(*(compare_one(client, p) for p in providers))

        _banner("Comparison")
        header = f"  {'provider':<10} {'status':<7} {'latency':>8}  model / answer"
        print(header)
        print("  " + "-" * (len(header) - 2))
        for row in results:
            if row["status"] == "ok":
                detail = f"{row['model']}: {row['answer']}"
            else:
                detail = f"ERROR: {row['error']}"
            print(f"  {row['provider']:<10} {row['status']:<7} {row['latency']:>7.2f}s  {detail}")

        ok = [r for r in results if r["status"] == "ok"]
        print(f"\n  {len(ok)}/{len(results)} provider(s) answered successfully.")
        if not ok:
            print("  Tip: configure provider API keys in config/default.yaml, then restart the server.")
        return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except AgentMeshError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

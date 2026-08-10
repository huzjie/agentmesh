"""
Example: Using AgentMesh Python SDK to interact with the API.

Prerequisites:
    1. Start AgentMesh API server: agentmesh serve
    2. Run this script
"""

import asyncio
from agentmesh_sdk import AgentMeshClient


async def main():
    async with AgentMeshClient(base_url="http://localhost:8000") as client:
        # Check health
        health = await client.health()
        print(f"Server: {health['status']} v{health['version']}")

        # Create agents
        print("\nCreating agents...")
        agents = []

        for name, role in [("Analyzer", "worker"), ("Builder", "worker"), ("Tester", "reviewer")]:
            agent = await client.agents.create(name=name, role=role)
            agents.append(agent)
            print(f"  Created: {agent['agent_id'][:12]} ({name})")

        # List agents
        all_agents = await client.agents.list()
        print(f"\nTotal agents: {all_agents['total']}")

        # List tools
        tools = await client.tools.list()
        print(f"Available tools: {tools['total']}")

        # List providers
        providers = await client.providers.list()
        print(f"Connected providers: {providers['providers']}")

        # Execute a tool
        result = await client.tools.execute("get_current_time", {})
        print(f"\nCurrent time: {result['result']}")


if __name__ == "__main__":
    asyncio.run(main())

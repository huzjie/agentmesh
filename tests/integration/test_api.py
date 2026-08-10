"""
AgentMesh Tests — API integration tests.

Exercise the real FastAPI app through ``TestClient``: agent lifecycle,
workflow execution (with a pre-loaded result so the orchestrator completes
deterministically), messaging, health, and the authentication / RBAC gates.
"""

from __future__ import annotations

from agentmesh.core.models import (
    AgentConfig,
    AgentMessage,
    AgentRole,
    MessageType,
    WorkflowDefinition,
    WorkflowTopology,
)


def _agent_payload(name: str = "researcher", provider: str = "mock") -> dict:
    return AgentConfig(name=name, role=AgentRole.WORKER, provider=provider).model_dump(mode="json")


def _preserve_queues_on(bus) -> None:
    """
    Keep a session's mailbox queue when it is re-registered.

    ``WorkflowOrchestrator.execute`` re-registers agent sessions at workflow
    start, and ``MessageBus.register_session`` replaces the queue — which
    would discard results pre-loaded for the run. Patching ``register_session``
    to restore the existing queue lets the orchestrator's real send/receive
    flow see the canned RESULT (FIFO) instead of its own dispatched TASK.
    """

    original = bus.register_session

    async def _register(session):
        had_queue = session.session_id in bus._message_queues
        saved = bus._message_queues.get(session.session_id)
        await original(session)
        if had_queue and saved is not None:
            bus._message_queues[session.session_id] = saved

    bus.register_session = _register  # type: ignore[method-assign]


class TestHealth:
    def test_health_endpoint(self, api_client):
        response = api_client.get("/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "healthy"
        assert body["version"] == "1.0.0"
        assert "timestamp" in body

    def test_readiness_endpoint(self, api_client):
        response = api_client.get("/health/ready")
        assert response.status_code == 200
        body = response.json()
        assert body["ready"] is True
        assert body["checks"]["message_bus"] is True


class TestAgents:
    def test_create_agent(self, api_client):
        response = api_client.post("/api/v1/agents", json=_agent_payload(name="planner"))
        assert response.status_code == 201
        body = response.json()
        assert body["name"] == "planner"
        assert body["status"] == "registered"
        assert body["agent_id"].startswith("agent-")

    def test_list_agents(self, api_client):
        api_client.post("/api/v1/agents", json=_agent_payload(name="alpha"))
        api_client.post("/api/v1/agents", json=_agent_payload(name="beta"))

        response = api_client.get("/api/v1/agents")
        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 2
        names = {agent["name"] for agent in body["agents"]}
        assert names == {"alpha", "beta"}
        assert all("agent_id" in agent and "role" in agent for agent in body["agents"])

    def test_get_agent(self, api_client):
        created = api_client.post("/api/v1/agents", json=_agent_payload(name="gamma")).json()
        agent_id = created["agent_id"]

        response = api_client.get(f"/api/v1/agents/{agent_id}")
        assert response.status_code == 200
        body = response.json()
        assert body["agent_id"] == agent_id
        assert body["name"] == "gamma"
        assert body["provider"] == "mock"

    def test_get_missing_agent_404(self, api_client):
        response = api_client.get("/api/v1/agents/agent-does-not-exist")
        assert response.status_code == 404


class TestWorkflows:
    def test_run_workflow_completes(self, api_client):
        """Create a stored workflow, pre-load the worker's result, run it."""
        from fastapi.testclient import TestClient

        assert isinstance(api_client, TestClient)

        # Register a worker the workflow will dispatch to.
        created = api_client.post("/api/v1/agents", json=_agent_payload(name="worker-a")).json()
        agent_id = created["agent_id"]

        # Store a workflow definition server-side.
        workflow = WorkflowDefinition(
            name="research-pipeline",
            topology=WorkflowTopology.SEQUENTIAL,
            agents=[AgentConfig(agent_id=agent_id, name="worker-a", provider="mock")],
            timeout=30,
        )
        stored = api_client.post("/api/v1/workflows", json=workflow.model_dump(mode="json"))
        assert stored.status_code == 201
        workflow_id = stored.json()["workflow_id"]

        # Pre-load the agent's result on the app's event loop so the
        # orchestrator's receive() returns immediately. The queue-preserving
        # patch keeps that result alive across the orchestrator's re-registration.
        async def _seed_result() -> None:
            from agentmesh.core.models import SessionInfo

            bus = api_client.app.state.message_bus
            _preserve_queues_on(bus)
            session = SessionInfo(session_id=agent_id, agent_id=agent_id)
            await bus.register_session(session)
            await bus.send(
                AgentMessage(
                    message_type=MessageType.RESULT,
                    sender_id=agent_id,
                    receiver_id=agent_id,
                    content={"summary": "research complete"},
                )
            )

        api_client.portal.call(_seed_result)

        response = api_client.post(f"/workflows/{workflow_id}/run", json={"timeout": 30})
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "completed"
        assert body["results"][agent_id] == {"summary": "research complete"}
        assert body["errors"] == []

    def test_execute_workflow_legacy_route(self, api_client):
        """The SDK contract route POST /api/v1/workflows/{id}/execute works."""
        from fastapi.testclient import TestClient

        assert isinstance(api_client, TestClient)

        created = api_client.post("/api/v1/agents", json=_agent_payload(name="worker-b")).json()
        agent_id = created["agent_id"]

        async def _seed() -> None:
            from agentmesh.core.models import SessionInfo

            bus = api_client.app.state.message_bus
            _preserve_queues_on(bus)
            await bus.register_session(SessionInfo(session_id=agent_id, agent_id=agent_id))
            await bus.send(
                AgentMessage(
                    message_type=MessageType.RESULT,
                    sender_id=agent_id,
                    receiver_id=agent_id,
                    content={"draft": "written"},
                )
            )

        api_client.portal.call(_seed)

        workflow = WorkflowDefinition(
            name="sdk-execute",
            topology=WorkflowTopology.SEQUENTIAL,
            agents=[AgentConfig(agent_id=agent_id, name="worker-b", provider="mock")],
            timeout=30,
        )
        payload = workflow.model_dump(mode="json")
        response = api_client.post(
            f"/api/v1/workflows/{workflow.workflow_id}/execute", json=payload
        )
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "completed"
        assert body["results"][agent_id] == {"draft": "written"}


class TestMessages:
    def test_send_and_list_messages(self, api_client):
        send = api_client.post(
            "/api/v1/messages",
            json={
                "message_type": "task",
                "sender_id": "agent-1",
                "receiver_id": "agent-2",
                "content": "hello from the test",
            },
        )
        assert send.status_code == 200
        message_id = send.json()["message_id"]
        assert message_id.startswith("msg-")

        listed = api_client.get("/messages")
        assert listed.status_code == 200
        body = listed.json()
        assert any(
            m["message_id"] == message_id and m["content"] == "hello from the test"
            for m in body["messages"]
        )


class TestAuth:
    def test_protected_route_rejects_invalid_bearer_token(self, api_client):
        response = api_client.get(
            "/api/v1/agents", headers={"Authorization": "Bearer definitely-not-a-token"}
        )
        assert response.status_code == 401
        assert response.headers.get("www-authenticate") == "Bearer"

    def test_protected_route_rejects_unknown_api_key(self, api_client):
        response = api_client.get("/api/v1/agents", headers={"X-API-Key": "bogus-key"})
        assert response.status_code == 401

    def test_viewer_role_cannot_create_agent(self, api_client, registered_api_key):
        viewer_key = registered_api_key("viewer")
        response = api_client.post(
            "/api/v1/agents",
            json=_agent_payload(name="nope"),
            headers={"X-API-Key": viewer_key},
        )
        assert response.status_code == 403
        assert "Missing required permission" in response.json()["detail"]

    def test_viewer_role_can_read_agents(self, api_client, registered_api_key):
        viewer_key = registered_api_key("viewer")
        response = api_client.get("/api/v1/agents", headers={"X-API-Key": viewer_key})
        assert response.status_code == 200

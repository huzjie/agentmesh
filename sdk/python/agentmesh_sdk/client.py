"""
Async HTTP/WebSocket client for the AgentMesh API.

Every method maps onto a real route exposed by ``agentmesh.api``:

======================================  ==========================================
SDK method                              Endpoint
======================================  ==========================================
``health()``                            ``GET  /health``
``ready()``                             ``GET  /health/ready``
``get_metrics()``                       ``GET  /metrics``
``create_agent()``                      ``POST /api/v1/agents``
``list_agents()``                       ``GET  /api/v1/agents``
``get_agent()``                         ``GET  /api/v1/agents/{agent_id}``
``delete_agent()``                      ``DELETE /api/v1/agents/{agent_id}``
``run_agent()``                         ``POST /api/v1/workflows/{wf}/execute``
``create_workflow()``                   ``POST /api/v1/workflows``
``run_workflow()``                      ``POST /api/v1/workflows/{wf}/execute``
``list_workflows()``                    ``GET  /api/v1/workflows/executions``
``get_execution()``                     ``GET  /api/v1/workflows/executions/{id}``
``cancel_execution()``                  ``POST /api/v1/workflows/executions/{id}/cancel``
``send_message()``                      ``POST /api/v1/messages``
``handoff()``                           ``POST /api/v1/messages/handoff``
``list_messages()`` / ``stream_...()``  ``WS   /ws/{session_id}``
``list_sessions()``                     ``GET  /api/v1/sessions``
``list_peers()``                        ``GET  /api/v1/sessions/{id}/peers``
``list_tools()``                        ``GET  /api/v1/tools``
``execute_tool()``                      ``POST /api/v1/tools/{tool_name}/execute``
``list_providers()``                    ``GET  /api/v1/providers``
``provider_chat()``                     ``POST /api/v1/providers/{name}/chat``
``list_audit()``                        ``GET  /api/v1/audit``
======================================  ==========================================

The server has no dedicated "run one agent" or "list workflow definitions"
route, so :meth:`AgentMeshClient.run_agent` wraps the agent in a one-step
sequential workflow and :meth:`AgentMeshClient.list_workflows` returns the
execution registry. See the SDK README for the full mapping table.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from types import TracebackType
from typing import Any, AsyncIterator, Dict, List, Mapping, Optional, Sequence, Type

import httpx

from .agent import Agent, AgentBuilder, AgentSummary, AgentRole
from .config import ClientConfig, load_config
from .exceptions import (
    AgentMeshAPIError,
    AgentMeshError,
    ConnectionError as AgentMeshConnectionError,
    NotFoundError,
    TimeoutError as AgentMeshTimeoutError,
    ToolExecutionError,
    ValidationError,
    raise_for_response,
)
from .message import Message, MessagePriority, MessageType, StreamedMessage
from .workflow import (
    ExecutionSummary,
    Workflow,
    WorkflowRunResult,
    WorkflowTopology,
)

__all__ = ["AgentMeshClient", "main"]

_RETRYABLE_STATUS = frozenset({502, 503, 504})


class AgentMeshClient:
    """
    Async client for an AgentMesh deployment.

    >>> import asyncio
    >>> async def demo() -> None:
    ...     async with AgentMeshClient("http://localhost:8000", api_key="dev-key") as client:
    ...         print(await client.health())
    ...         print(await client.list_agents())

    The client is safe to share between coroutines; it holds a single pooled
    :class:`httpx.AsyncClient`.
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        *,
        token: Optional[str] = None,
        timeout: Optional[float] = None,
        max_retries: Optional[int] = None,
        retry_backoff: Optional[float] = None,
        verify_ssl: Optional[bool] = None,
        headers: Optional[Mapping[str, str]] = None,
        config: Optional[ClientConfig] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        base = config or load_config()
        self.config = base.merge(
            base_url=base_url,
            api_key=api_key,
            token=token,
            timeout=timeout,
            max_retries=max_retries,
            retry_backoff=retry_backoff,
            verify_ssl=verify_ssl,
            headers=dict(headers) if headers else None,
        )

        client_kwargs: Dict[str, Any] = {
            "base_url": self.config.base_url,
            "timeout": httpx.Timeout(self.config.timeout),
            "headers": self.config.build_headers(),
        }
        if transport is not None:
            client_kwargs["transport"] = transport
        else:
            client_kwargs["verify"] = self.config.verify_ssl

        self._http = httpx.AsyncClient(**client_kwargs)
        self._closed = False

    # --- lifecycle ------------------------------------------------------------

    @property
    def base_url(self) -> str:
        return self.config.base_url

    @property
    def http(self) -> httpx.AsyncClient:
        """The underlying httpx client (for endpoints not yet wrapped)."""
        return self._http

    async def close(self) -> None:
        if not self._closed:
            self._closed = True
            await self._http.aclose()

    async def __aenter__(self) -> "AgentMeshClient":
        return self

    async def __aexit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        await self.close()

    def __repr__(self) -> str:
        return f"AgentMeshClient(base_url={self.config.base_url!r})"

    # --- transport ------------------------------------------------------------

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        params: Optional[Mapping[str, Any]] = None,
    ) -> Any:
        """Perform one API call, decode JSON and translate errors."""
        if self._closed:
            raise AgentMeshError("Client is closed", code="CLIENT_CLOSED")

        clean_params = (
            {k: v for k, v in params.items() if v is not None} if params else None
        )
        attempts = self.config.max_retries + 1
        last_error: Optional[Exception] = None

        for attempt in range(attempts):
            try:
                response = await self._http.request(
                    method, path, json=json_body, params=clean_params
                )
            except httpx.TimeoutException:
                last_error = AgentMeshTimeoutError(
                    f"{method} {path} timed out after {self.config.timeout}s",
                    details={"method": method, "path": path},
                )
            except httpx.TransportError as exc:
                last_error = AgentMeshConnectionError(
                    f"Cannot reach AgentMesh at {self.config.base_url} ({exc}). "
                    "Is the API server running? Start it with: agentmesh serve",
                    details={"method": method, "path": path, "cause": str(exc)},
                )
            else:
                if response.status_code in _RETRYABLE_STATUS and attempt < attempts - 1:
                    await self._sleep_backoff(attempt)
                    continue
                return self._decode(response, method, path)

            if attempt < attempts - 1:
                await self._sleep_backoff(attempt)

        assert last_error is not None  # loop always sets it before falling through
        raise last_error

    async def _sleep_backoff(self, attempt: int) -> None:
        if self.config.retry_backoff > 0:
            await asyncio.sleep(self.config.retry_backoff * (2**attempt))

    def _decode(self, response: httpx.Response, method: str, path: str) -> Any:
        try:
            payload: Any = response.json()
        except ValueError:
            payload = response.text

        raise_for_response(
            response.status_code,
            payload,
            method=method.upper(),
            url=f"{self.config.base_url}{path}",
        )
        return payload

    @staticmethod
    def _as_mapping(payload: Any, endpoint: str) -> Dict[str, Any]:
        if not isinstance(payload, Mapping):
            raise AgentMeshError(
                f"{endpoint} returned {type(payload).__name__}, expected a JSON object",
                code="UNEXPECTED_RESPONSE",
                details={"payload": payload},
            )
        return dict(payload)

    # --- health & metrics -----------------------------------------------------

    async def health(self) -> Dict[str, Any]:
        """``GET /health`` -> ``{status, version, timestamp, message_bus}``."""
        return self._as_mapping(await self._request("GET", "/health"), "/health")

    async def ready(self) -> Dict[str, Any]:
        """``GET /health/ready`` -> ``{ready, checks}``."""
        return self._as_mapping(await self._request("GET", "/health/ready"), "/health/ready")

    async def get_metrics(self) -> Dict[str, Any]:
        """
        ``GET /metrics`` -> ``{agentmesh_sessions_active, agentmesh_agents_registered,
        agentmesh_workflows_active, agentmesh_messages_stored, timestamp}``.
        """
        return self._as_mapping(await self._request("GET", "/metrics"), "/metrics")

    # --- agents ---------------------------------------------------------------

    async def create_agent(
        self,
        agent: Optional[Agent] = None,
        *,
        name: Optional[str] = None,
        role: AgentRole | str = AgentRole.WORKER,
        provider: str = "openai",
        model: str = "",
        system_prompt: str = "",
        **extra: Any,
    ) -> Agent:
        """
        ``POST /api/v1/agents`` — register an agent.

        Pass a prepared :class:`~agentmesh_sdk.agent.Agent`, or the individual
        fields. The server echoes ``{agent_id, name, status}``; the returned
        :class:`Agent` is the definition that was accepted (with the id the
        server confirmed).
        """
        if agent is None:
            if not name:
                raise ValidationError("create_agent() needs either an Agent or a name")
            builder = (
                AgentBuilder(name)
                .role(role)
                .provider(provider, model)
                .prompt(system_prompt)
            )
            agent = builder.build()
            if extra:
                agent = agent.model_copy(update=extra)

        payload = self._as_mapping(
            await self._request("POST", "/api/v1/agents", json_body=agent.to_payload()),
            "POST /api/v1/agents",
        )
        confirmed_id = str(payload.get("agent_id") or agent.agent_id)
        return agent.model_copy(update={"agent_id": confirmed_id})

    async def list_agents(self) -> List[AgentSummary]:
        """``GET /api/v1/agents`` -> the registered agents."""
        payload = self._as_mapping(await self._request("GET", "/api/v1/agents"), "GET /api/v1/agents")
        return [AgentSummary.model_validate(item) for item in payload.get("agents", [])]

    async def get_agent(self, agent_id: str) -> Agent:
        """``GET /api/v1/agents/{agent_id}`` -> the full agent definition."""
        payload = self._as_mapping(
            await self._request("GET", f"/api/v1/agents/{agent_id}"),
            f"GET /api/v1/agents/{agent_id}",
        )
        return Agent.from_api(payload)

    async def delete_agent(self, agent_id: str) -> bool:
        """``DELETE /api/v1/agents/{agent_id}`` -> ``True`` when unregistered."""
        payload = self._as_mapping(
            await self._request("DELETE", f"/api/v1/agents/{agent_id}"),
            f"DELETE /api/v1/agents/{agent_id}",
        )
        return payload.get("status") == "deleted"

    async def run_agent(
        self,
        agent: Agent | str,
        task: str,
        *,
        timeout: int = 300,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> WorkflowRunResult:
        """
        Run a single agent on ``task``.

        The API has no standalone "run agent" route, so the agent is submitted
        as a one-step ``sequential`` workflow — exactly what the orchestrator
        does internally for a single-agent pipeline. ``task`` becomes the
        workflow ``description``, which the orchestrator forwards to the agent
        as ``content.task``.
        """
        definition = await self.get_agent(agent) if isinstance(agent, str) else agent

        workflow = Workflow(
            name=f"run-{definition.name}",
            description=task,
            topology=WorkflowTopology.SEQUENTIAL,
            agents=[definition],
            timeout=timeout,
            metadata={"single_agent": True, **(metadata or {})},
        )
        return await self.run_workflow(workflow)

    # --- workflows ------------------------------------------------------------

    async def create_workflow(self, workflow: Workflow) -> Workflow:
        """``POST /api/v1/workflows`` -> ``{workflow_id, name, topology}``."""
        payload = self._as_mapping(
            await self._request("POST", "/api/v1/workflows", json_body=workflow.to_payload()),
            "POST /api/v1/workflows",
        )
        confirmed_id = str(payload.get("workflow_id") or workflow.workflow_id)
        return workflow.model_copy(update={"workflow_id": confirmed_id})

    async def run_workflow(
        self,
        workflow: Workflow,
        *,
        raise_on_failure: bool = False,
    ) -> WorkflowRunResult:
        """
        ``POST /api/v1/workflows/{workflow_id}/execute``.

        The endpoint takes the full definition in the body (the server keeps no
        workflow catalogue), runs it synchronously, and returns
        ``{execution_id, status, results, errors, duration}``.
        """
        payload = self._as_mapping(
            await self._request(
                "POST",
                f"/api/v1/workflows/{workflow.workflow_id}/execute",
                json_body=workflow.to_payload(),
            ),
            "POST /api/v1/workflows/{id}/execute",
        )
        result = WorkflowRunResult.model_validate(payload)
        return result.raise_for_status() if raise_on_failure else result

    async def list_workflows(self) -> List[ExecutionSummary]:
        """
        ``GET /api/v1/workflows/executions`` — every *in-flight* workflow.

        The server does not persist workflow definitions, so this is the
        closest thing to "list workflows": the live execution registry.
        """
        payload = self._as_mapping(
            await self._request("GET", "/api/v1/workflows/executions"),
            "GET /api/v1/workflows/executions",
        )
        return [ExecutionSummary.model_validate(item) for item in payload.get("executions", [])]

    async def get_execution(self, execution_id: str) -> Dict[str, Any]:
        """``GET /api/v1/workflows/executions/{execution_id}`` -> WorkflowExecution."""
        return self._as_mapping(
            await self._request("GET", f"/api/v1/workflows/executions/{execution_id}"),
            "GET /api/v1/workflows/executions/{id}",
        )

    async def cancel_execution(self, execution_id: str) -> bool:
        """``POST /api/v1/workflows/executions/{execution_id}/cancel``."""
        payload = self._as_mapping(
            await self._request(
                "POST", f"/api/v1/workflows/executions/{execution_id}/cancel"
            ),
            "POST /api/v1/workflows/executions/{id}/cancel",
        )
        return payload.get("status") == "cancelled"

    # --- messaging ------------------------------------------------------------

    async def send_message(
        self,
        message: Optional[Message] = None,
        *,
        to: Optional[str] = None,
        content: Any = None,
        sender_id: str = "sdk",
        message_type: MessageType | str = MessageType.TASK,
        priority: MessagePriority | str = MessagePriority.NORMAL,
        session_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        context_summary: Optional[str] = None,
        correlation_id: Optional[str] = None,
    ) -> str:
        """
        ``POST /api/v1/messages`` -> the ``message_id`` assigned by the bus.

        ``to`` is the receiver's **session id** (``receiver_id`` in the payload);
        leave it ``None`` to broadcast to every registered session.
        """
        if message is None:
            message = Message(
                message_type=MessageType(message_type),
                priority=MessagePriority(priority),
                sender_id=sender_id,
                receiver_id=to,
                content=content,
                session_id=session_id,
                workflow_id=workflow_id,
                context_summary=context_summary,
                correlation_id=correlation_id,
            )

        payload = self._as_mapping(
            await self._request("POST", "/api/v1/messages", json_body=message.to_payload()),
            "POST /api/v1/messages",
        )
        return str(payload.get("message_id", message.message_id))

    async def handoff(
        self,
        from_session: str,
        to_session: str,
        content: Dict[str, Any],
        context_summary: str = "",
    ) -> str:
        """
        ``POST /api/v1/messages/handoff`` -> the handoff ``message_id``.

        FastAPI binds ``from_session`` / ``to_session`` / ``context_summary`` as
        **query** parameters and ``content`` as the JSON body, so they are sent
        that way here.
        """
        payload = self._as_mapping(
            await self._request(
                "POST",
                "/api/v1/messages/handoff",
                params={
                    "from_session": from_session,
                    "to_session": to_session,
                    "context_summary": context_summary,
                },
                json_body=content,
            ),
            "POST /api/v1/messages/handoff",
        )
        return str(payload["message_id"])

    async def stream_messages(
        self,
        session_id: str,
        *,
        idle_timeout: Optional[float] = None,
    ) -> AsyncIterator[StreamedMessage]:
        """
        Consume ``WS /ws/{session_id}`` as an async iterator.

        Connecting registers a temporary session on the bus, so other agents can
        immediately address this ``session_id``. ``idle_timeout`` stops the
        iterator after that many seconds without a frame (``None`` = forever).
        """
        connect = _load_ws_connect()
        url = f"{self.config.ws_base_url}/ws/{session_id}"

        async with connect(url, additional_headers=self._ws_headers()) as socket:
            while True:
                try:
                    if idle_timeout is None:
                        raw = await socket.recv()
                    else:
                        raw = await asyncio.wait_for(socket.recv(), timeout=idle_timeout)
                except asyncio.TimeoutError:
                    return
                except Exception as exc:  # connection closed by peer
                    if _is_ws_closed(exc):
                        return
                    raise AgentMeshConnectionError(
                        f"WebSocket stream for {session_id} failed: {exc}"
                    ) from exc

                text = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else str(raw)
                try:
                    frame = json.loads(text)
                except json.JSONDecodeError as exc:
                    raise AgentMeshError(
                        f"Malformed WebSocket frame: {text[:200]}", code="BAD_WS_FRAME"
                    ) from exc
                yield StreamedMessage.from_frame(frame)

    async def list_messages(
        self,
        session_id: str,
        *,
        limit: int = 50,
        timeout: float = 2.0,
    ) -> List[StreamedMessage]:
        """
        Drain up to ``limit`` messages queued for ``session_id``.

        The REST API has no message history route — messages live in the bus
        queues — so this connects to ``WS /ws/{session_id}`` and collects frames
        until ``limit`` is reached or ``timeout`` seconds pass without traffic.
        """
        if limit <= 0:
            raise ValidationError(f"limit must be > 0, got {limit}")

        collected: List[StreamedMessage] = []
        async for message in self.stream_messages(session_id, idle_timeout=timeout):
            collected.append(message)
            if len(collected) >= limit:
                break
        return collected

    def _ws_headers(self) -> List[tuple[str, str]]:
        headers = self.config.build_headers()
        # Content-Type/Accept are meaningless for a WS handshake.
        return [
            (key, value)
            for key, value in headers.items()
            if key.lower() not in {"content-type", "accept"}
        ]

    # --- sessions -------------------------------------------------------------

    async def list_sessions(self) -> List[Dict[str, Any]]:
        """``GET /api/v1/sessions`` -> ``[{session_id, agent_id, status, created_at, last_active}]``."""
        payload = self._as_mapping(
            await self._request("GET", "/api/v1/sessions"), "GET /api/v1/sessions"
        )
        return list(payload.get("sessions", []))

    async def list_peers(self, session_id: str) -> List[Dict[str, Any]]:
        """``GET /api/v1/sessions/{session_id}/peers`` — the ListAgents pattern."""
        payload = self._as_mapping(
            await self._request("GET", f"/api/v1/sessions/{session_id}/peers"),
            "GET /api/v1/sessions/{id}/peers",
        )
        return list(payload.get("peers", []))

    # --- tools ----------------------------------------------------------------

    async def list_tools(self) -> List[Dict[str, str]]:
        """``GET /api/v1/tools`` -> ``[{name, description}]``."""
        payload = self._as_mapping(await self._request("GET", "/api/v1/tools"), "GET /api/v1/tools")
        return [
            {"name": str(item.get("name", "")), "description": str(item.get("description", ""))}
            for item in payload.get("tools", [])
        ]

    async def execute_tool(self, tool_name: str, params: Optional[Dict[str, Any]] = None) -> Any:
        """
        ``POST /api/v1/tools/{tool_name}/execute`` -> the tool's ``result``.

        The endpoint takes the parameter object as the raw JSON body and answers
        ``{"tool": ..., "result": ...}``; only ``result`` is returned here.
        """
        try:
            payload = self._as_mapping(
                await self._request(
                    "POST", f"/api/v1/tools/{tool_name}/execute", json_body=params or {}
                ),
                "POST /api/v1/tools/{name}/execute",
            )
        except AgentMeshAPIError as exc:
            if exc.code == "TOOL_EXECUTION_ERROR" or isinstance(exc, NotFoundError):
                raise ToolExecutionError(exc.message, tool_name=tool_name, details=exc.details) from exc
            raise
        return payload.get("result")

    # --- providers ------------------------------------------------------------

    async def list_providers(self) -> List[str]:
        """``GET /api/v1/providers`` -> the configured provider names."""
        payload = self._as_mapping(
            await self._request("GET", "/api/v1/providers"), "GET /api/v1/providers"
        )
        return [str(name) for name in payload.get("providers", [])]

    async def provider_chat(
        self,
        provider: str,
        messages: Sequence[Mapping[str, str]],
        *,
        model: str = "",
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> Dict[str, Any]:
        """
        ``POST /api/v1/providers/{provider}/chat`` -> ``{content, model, provider,
        usage, finish_reason}``.

        ``messages`` is the JSON body (a bare array); ``model``, ``temperature``
        and ``max_tokens`` are query parameters, matching the route signature.
        """
        body = [dict(m) for m in messages]
        return self._as_mapping(
            await self._request(
                "POST",
                f"/api/v1/providers/{provider}/chat",
                json_body=body,
                params={"model": model, "temperature": temperature, "max_tokens": max_tokens},
            ),
            "POST /api/v1/providers/{name}/chat",
        )

    # --- audit ----------------------------------------------------------------

    async def list_audit(
        self,
        *,
        subject: Optional[str] = None,
        action: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """``GET /api/v1/audit`` -> audit entries (max 1000 per the route)."""
        payload = self._as_mapping(
            await self._request(
                "GET",
                "/api/v1/audit",
                params={"subject": subject, "action": action, "limit": limit},
            ),
            "GET /api/v1/audit",
        )
        return list(payload.get("entries", []))

    # --- namespaced facades (client.agents.list(), client.tools.execute(), ...) --

    @property
    def agents(self) -> "_AgentsNamespace":
        return _AgentsNamespace(self)

    @property
    def workflows(self) -> "_WorkflowsNamespace":
        return _WorkflowsNamespace(self)

    @property
    def messages(self) -> "_MessagesNamespace":
        return _MessagesNamespace(self)

    @property
    def sessions(self) -> "_SessionsNamespace":
        return _SessionsNamespace(self)

    @property
    def tools(self) -> "_ToolsNamespace":
        return _ToolsNamespace(self)

    @property
    def providers(self) -> "_ProvidersNamespace":
        return _ProvidersNamespace(self)


# --- namespaces ---------------------------------------------------------------


class _Namespace:
    def __init__(self, client: AgentMeshClient) -> None:
        self._client = client


class _AgentsNamespace(_Namespace):
    async def create(self, name: str, **kwargs: Any) -> Agent:
        return await self._client.create_agent(name=name, **kwargs)

    async def list(self) -> List[AgentSummary]:
        return await self._client.list_agents()

    async def get(self, agent_id: str) -> Agent:
        return await self._client.get_agent(agent_id)

    async def delete(self, agent_id: str) -> bool:
        return await self._client.delete_agent(agent_id)

    async def run(self, agent: Agent | str, task: str, **kwargs: Any) -> WorkflowRunResult:
        return await self._client.run_agent(agent, task, **kwargs)


class _WorkflowsNamespace(_Namespace):
    async def create(self, workflow: Workflow) -> Workflow:
        return await self._client.create_workflow(workflow)

    async def execute(self, workflow: Workflow, **kwargs: Any) -> WorkflowRunResult:
        return await self._client.run_workflow(workflow, **kwargs)

    async def list_executions(self) -> List[ExecutionSummary]:
        return await self._client.list_workflows()

    async def get_execution(self, execution_id: str) -> Dict[str, Any]:
        return await self._client.get_execution(execution_id)

    async def cancel(self, execution_id: str) -> bool:
        return await self._client.cancel_execution(execution_id)


class _MessagesNamespace(_Namespace):
    async def send(self, to: Optional[str], content: Any, **kwargs: Any) -> str:
        return await self._client.send_message(to=to, content=content, **kwargs)

    async def handoff(
        self,
        from_session: str,
        to_session: str,
        content: Dict[str, Any],
        context_summary: str = "",
    ) -> str:
        return await self._client.handoff(from_session, to_session, content, context_summary)

    async def list(self, session_id: str, **kwargs: Any) -> List[StreamedMessage]:
        return await self._client.list_messages(session_id, **kwargs)

    def stream(self, session_id: str, **kwargs: Any) -> AsyncIterator[StreamedMessage]:
        return self._client.stream_messages(session_id, **kwargs)


class _SessionsNamespace(_Namespace):
    async def list(self) -> List[Dict[str, Any]]:
        return await self._client.list_sessions()

    async def list_peers(self, session_id: str) -> List[Dict[str, Any]]:
        return await self._client.list_peers(session_id)


class _ToolsNamespace(_Namespace):
    async def list(self) -> List[Dict[str, str]]:
        return await self._client.list_tools()

    async def execute(self, tool_name: str, params: Optional[Dict[str, Any]] = None) -> Any:
        return await self._client.execute_tool(tool_name, params)


class _ProvidersNamespace(_Namespace):
    async def list(self) -> List[str]:
        return await self._client.list_providers()

    async def chat(self, provider: str, messages: Sequence[Mapping[str, str]], **kwargs: Any) -> Dict[str, Any]:
        return await self._client.provider_chat(provider, messages, **kwargs)


# --- WebSocket helpers ---------------------------------------------------------


def _load_ws_connect():
    """Import ``websockets`` lazily and return its asyncio ``connect``."""
    try:
        from websockets.asyncio.client import connect  # websockets >= 13
    except ImportError as exc:  # pragma: no cover - depends on the install
        raise AgentMeshError(
            "WebSocket support needs websockets>=13. Install it with: "
            "pip install 'agentmesh-sdk[ws]'",
            code="MISSING_DEPENDENCY",
        ) from exc
    return connect


def _is_ws_closed(exc: BaseException) -> bool:
    """True when the exception simply means "the peer closed the socket"."""
    return type(exc).__name__ in {
        "ConnectionClosed",
        "ConnectionClosedOK",
        "ConnectionClosedError",
    }


# --- CLI -----------------------------------------------------------------------


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False, default=str))


async def _run_cli(args: argparse.Namespace) -> int:
    async with AgentMeshClient(args.base_url, api_key=args.api_key, timeout=args.timeout) as client:
        if args.command == "health":
            _print_json(await client.health())
        elif args.command == "metrics":
            _print_json(await client.get_metrics())
        elif args.command == "agents":
            _print_json([a.model_dump() for a in await client.list_agents()])
        elif args.command == "create-agent":
            agent = await client.create_agent(
                name=args.name, role=args.role, provider=args.provider, model=args.model
            )
            _print_json(agent.to_payload())
        elif args.command == "run-agent":
            result = await client.run_agent(args.agent_id, args.task)
            _print_json(result.model_dump(mode="json"))
        elif args.command == "executions":
            _print_json([e.model_dump(mode="json") for e in await client.list_workflows()])
        elif args.command == "sessions":
            _print_json(await client.list_sessions())
        elif args.command == "tools":
            _print_json(await client.list_tools())
        elif args.command == "run-tool":
            params = json.loads(args.params) if args.params else {}
            if not isinstance(params, dict):
                raise ValidationError("--params must be a JSON object")
            _print_json(await client.execute_tool(args.tool_name, params))
        elif args.command == "providers":
            _print_json(await client.list_providers())
        elif args.command == "send":
            message_id = await client.send_message(
                to=args.to, content=args.content, sender_id=args.sender
            )
            _print_json({"message_id": message_id, "status": "sent"})
        elif args.command == "listen":
            async for message in client.stream_messages(args.session_id, idle_timeout=args.timeout):
                print(str(message), flush=True)
        else:  # pragma: no cover - argparse rejects unknown commands first
            raise ValidationError(f"Unknown command: {args.command}")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agentmesh-cli",
        description="Command line client for the AgentMesh API (agentmesh-sdk).",
    )
    parser.add_argument("--base-url", default=None, help="API base URL (env: AGENTMESH_BASE_URL)")
    parser.add_argument("--api-key", default=None, help="API key (env: AGENTMESH_API_KEY)")
    parser.add_argument("--timeout", type=float, default=None, help="request timeout in seconds")

    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("health", help="server health check")
    sub.add_parser("metrics", help="platform metrics")
    sub.add_parser("agents", help="list registered agents")
    sub.add_parser("executions", help="list active workflow executions")
    sub.add_parser("sessions", help="list active sessions")
    sub.add_parser("tools", help="list available tools")
    sub.add_parser("providers", help="list configured LLM providers")

    create = sub.add_parser("create-agent", help="register a new agent")
    create.add_argument("name")
    create.add_argument("--role", default="worker", choices=[r.value for r in AgentRole])
    create.add_argument("--provider", default="openai")
    create.add_argument("--model", default="")

    run_agent = sub.add_parser("run-agent", help="run one agent as a single-step workflow")
    run_agent.add_argument("agent_id")
    run_agent.add_argument("task")

    run_tool = sub.add_parser("run-tool", help="execute a tool")
    run_tool.add_argument("tool_name")
    run_tool.add_argument("--params", default="", help='JSON object, e.g. \'{"path": "."}\'')

    send = sub.add_parser("send", help="send a message on the bus")
    send.add_argument("to", help="receiver session id")
    send.add_argument("content")
    send.add_argument("--sender", default="cli")

    listen = sub.add_parser("listen", help="stream messages for a session over WebSocket")
    listen.add_argument("session_id")

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Entry point for the ``agentmesh-cli`` console script."""
    args = _build_parser().parse_args(argv)
    if args.command == "listen" and args.timeout is None:
        args.timeout = 30.0
    try:
        return asyncio.run(_run_cli(args))
    except AgentMeshError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:  # pragma: no cover - interactive only
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

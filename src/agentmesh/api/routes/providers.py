"""
AgentMesh API — LLM provider routes (legacy SDK contract).

Exposes the configured provider registry: list providers and proxy chat
requests to any registered provider.
"""

from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Query

from agentmesh.providers import ProviderRegistry
from agentmesh.security import TokenPayload
from agentmesh.api.deps import get_current_user, get_provider_registry

router = APIRouter(tags=["providers"])


@router.get("/api/v1/providers")
async def list_providers(
    provider_registry: ProviderRegistry = Depends(get_provider_registry),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """List available LLM providers."""
    return {
        "providers": provider_registry.available_providers,
        "total": len(provider_registry.available_providers),
    }


@router.post("/api/v1/providers/{provider_name}/chat")
async def provider_chat(
    provider_name: str,
    messages: List[Dict[str, str]],
    model: str = Query(default=""),
    temperature: float = Query(default=0.7),
    max_tokens: int = Query(default=4096),
    provider_registry: ProviderRegistry = Depends(get_provider_registry),
    token: TokenPayload = Depends(get_current_user),
) -> Dict[str, Any]:
    """Send a chat request to a provider."""
    try:
        response = await provider_registry.chat(
            provider_name,
            messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
        )
    except Exception as exc:  # noqa: BLE001 - surfaced as a 502 upstream error
        raise HTTPException(status_code=502, detail=str(exc))

    return {
        "content": response.content,
        "model": response.model,
        "provider": response.provider,
        "usage": response.usage,
        "finish_reason": response.finish_reason,
    }


__all__ = ["router"]

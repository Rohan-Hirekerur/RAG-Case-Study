"""Model providers: status, discovered models, quotas and a connectivity test."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import ServicesDep
from app.llm.service import ProviderStatus, ProviderTestRequest, ProviderTestResult

router = APIRouter(prefix="/providers", tags=["providers"])


@router.get("", response_model=list[ProviderStatus])
async def list_providers(services: ServicesDep, refresh: bool = False) -> list[ProviderStatus]:
    return await services.providers.statuses(refresh)


@router.get("/{provider_id}", response_model=ProviderStatus)
async def get_provider(
    provider_id: str, services: ServicesDep, refresh: bool = False
) -> ProviderStatus:
    return await services.providers.status(provider_id, refresh)


@router.post("/{provider_id}/test", response_model=ProviderTestResult)
async def test_provider(
    provider_id: str, request: ProviderTestRequest, services: ServicesDep
) -> ProviderTestResult:
    """Send a tiny prompt to check the key and model work. Counts against the provider's quota."""
    return await services.providers.test(provider_id, request)

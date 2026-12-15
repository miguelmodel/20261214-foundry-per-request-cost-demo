"""Foundry client: the OpenAI SDK pointed at the Foundry project endpoint, authenticated with Entra ID."""

from __future__ import annotations

import time
from functools import lru_cache

from azure.identity import AzureCliCredential, ChainedTokenCredential, DefaultAzureCredential
from openai import OpenAI

from .config import settings

FOUNDRY_SCOPE = "https://ai.azure.com/.default"
ARM_SCOPE = "https://management.azure.com/.default"
LOGS_SCOPE = "https://api.loganalytics.io/.default"


@lru_cache(maxsize=1)
def credential():
    # The Azure CLI is asked for tokens with --subscription, so it uses the tenant of the subscription in .env
    # even when your default az tenant is a different one. Other environments fall back to DefaultAzureCredential.
    if settings.subscription_id:
        return ChainedTokenCredential(
            AzureCliCredential(subscription=settings.subscription_id, process_timeout=30),
            DefaultAzureCredential(exclude_cli_credential=True),
        )
    return DefaultAzureCredential()


_token_cache: dict[str, object] = {}


def get_token(scope: str) -> str:
    cached = _token_cache.get(scope)
    if cached is None or cached.expires_on - 300 < time.time():
        cached = credential().get_token(scope)
        _token_cache[scope] = cached
    return cached.token


@lru_cache(maxsize=1)
def openai_client() -> OpenAI:
    if not settings.project_endpoint:
        raise RuntimeError("FOUNDRY_PROJECT_ENDPOINT is not set. Run scripts/deploy.ps1 (or deploy.sh) first.")
    return OpenAI(
        base_url=settings.project_endpoint.rstrip("/") + "/openai/v1",
        api_key=lambda: get_token(FOUNDRY_SCOPE),
    )

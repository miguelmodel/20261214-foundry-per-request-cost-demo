"""Settings loaded from .env (written by scripts/deploy.ps1 or scripts/deploy.sh)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    subscription_id: str = os.getenv("AZURE_SUBSCRIPTION_ID", "")
    tenant_id: str = os.getenv("AZURE_TENANT_ID", "")
    resource_group: str = os.getenv("AZURE_RESOURCE_GROUP", "")
    account_name: str = os.getenv("FOUNDRY_ACCOUNT_NAME", "")
    account_id: str = os.getenv("FOUNDRY_ACCOUNT_RESOURCE_ID", "")
    project_name: str = os.getenv("FOUNDRY_PROJECT_NAME", "")
    project_id: str = os.getenv("FOUNDRY_PROJECT_RESOURCE_ID", "")
    project_endpoint: str = os.getenv("FOUNDRY_PROJECT_ENDPOINT", "")
    sol_deployment: str = os.getenv("SOL_DEPLOYMENT", "gpt-6.1-sol")
    terra_deployment: str = os.getenv("TERRA_DEPLOYMENT", "gpt-6.1-terra")
    appinsights_id: str = os.getenv("APPINSIGHTS_RESOURCE_ID", "")
    log_analytics_workspace_id: str = os.getenv("LOG_ANALYTICS_WORKSPACE_ID", "")
    cost_control_name: str = os.getenv("COST_CONTROL_NAME", "")
    max_output_tokens: int = int(os.getenv("MAX_OUTPUT_TOKENS", "6000"))
    ledger_path: Path = ROOT / "runs" / "ledger.jsonl"

    @property
    def deployments(self) -> dict[str, dict]:
        """Deployment name -> display info. The model name keys the price table."""
        return {
            self.sol_deployment: {"model": "gpt-6.1-sol", "label": "GPT-6.1 Sol", "tagline": "Frontier reasoning"},
            self.terra_deployment: {"model": "gpt-6.1-terra", "label": "GPT-6.1 Terra", "tagline": "Fast and economical"},
        }

    def foundry_portal_links(self) -> dict[str, str]:
        if not self.subscription_id:
            return {}
        rid = f"/subscriptions/{self.subscription_id}/resourceGroups/{self.resource_group}/providers/Microsoft.CognitiveServices/accounts/{self.account_name}"
        return {
            "foundry_portal": "https://ai.azure.com/",
            "azure_portal_resource": f"https://portal.azure.com/#@{self.tenant_id}/resource{rid}/overview",
            "azure_portal_metrics": f"https://portal.azure.com/#@{self.tenant_id}/resource{rid}/metrics",
            "azure_cost_analysis": f"https://portal.azure.com/#@{self.tenant_id}/resource/subscriptions/{self.subscription_id}/resourceGroups/{self.resource_group}/costanalysis",
        }


settings = Settings()

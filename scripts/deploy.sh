#!/usr/bin/env bash
# Deploys the Caldova per-request cost demo and writes .env.
# Usage: ./scripts/deploy.sh <subscription-id> [resource-group] [location]
set -euo pipefail

SUBSCRIPTION_ID="${1:?Usage: deploy.sh <subscription-id> [resource-group] [location]}"
RESOURCE_GROUP="${2:-rg-caldova-cost-demo-ncus}"
LOCATION="${3:-northcentralus}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

az account show --subscription "$SUBSCRIPTION_ID" --query name -o tsv >/dev/null
# Object ID of the signed-in identity, read from a token for the target subscription's tenant.
PRINCIPAL_ID="$(az account get-access-token --subscription "$SUBSCRIPTION_ID" --query accessToken -o tsv \
  | python3 -c 'import sys,json,base64; p=sys.stdin.read().split(".")[1]; p+="="*(-len(p)%4); print(json.loads(base64.urlsafe_b64decode(p))["oid"])')"
DEPLOYMENT_NAME="caldova-cost-demo-$(date +%Y%m%d%H%M%S)"

echo "Deploying $DEPLOYMENT_NAME to $LOCATION (resource group $RESOURCE_GROUP)..."
OUTPUTS="$(az deployment sub create \
  --subscription "$SUBSCRIPTION_ID" \
  --location "$LOCATION" \
  --name "$DEPLOYMENT_NAME" \
  --parameters "$ROOT/infra/main.bicepparam" \
  --parameters principalId="$PRINCIPAL_ID" resourceGroupName="$RESOURCE_GROUP" location="$LOCATION" \
  --query properties.outputs -o json)"

{
  echo "AZURE_SUBSCRIPTION_ID=$SUBSCRIPTION_ID"
  echo "AZURE_TENANT_ID=$(az account show --subscription "$SUBSCRIPTION_ID" --query tenantId -o tsv)"
  echo "$OUTPUTS" | python3 -c 'import json,sys; [print(f"{k.upper()}={v[\"value\"]}") for k,v in json.load(sys.stdin).items()]'
} > "$ROOT/.env"

echo "Wrote $ROOT/.env"
echo "Done. The cost control takes up to 15 minutes to start counting usage."

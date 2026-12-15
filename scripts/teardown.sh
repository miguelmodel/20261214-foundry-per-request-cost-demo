#!/usr/bin/env bash
# Deletes the demo resource group and purges the soft-deleted Foundry resource.
# Usage: ./scripts/teardown.sh <subscription-id> [resource-group] [location]
set -euo pipefail
SUBSCRIPTION_ID="${1:?Usage: teardown.sh <subscription-id> [resource-group] [location]}"
RESOURCE_GROUP="${2:-rg-caldova-cost-demo-ncus}"
LOCATION="${3:-northcentralus}"

ACCOUNTS="$(az cognitiveservices account list --subscription "$SUBSCRIPTION_ID" -g "$RESOURCE_GROUP" --query "[].name" -o tsv)"
az group delete --subscription "$SUBSCRIPTION_ID" -n "$RESOURCE_GROUP" --yes
for a in $ACCOUNTS; do
  az cognitiveservices account purge --subscription "$SUBSCRIPTION_ID" -g "$RESOURCE_GROUP" -n "$a" -l "$LOCATION"
done
echo "Teardown complete."

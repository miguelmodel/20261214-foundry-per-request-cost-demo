<#
.SYNOPSIS
  Deploys the Caldova per-request cost demo (Foundry resource, project, gpt-6.1-sol + gpt-6.1-terra
  Global Standard deployments, Application Insights and a track-only cost control) and writes .env.

.EXAMPLE
  ./scripts/deploy.ps1 -SubscriptionId <your-subscription-id>
#>
param(
    [Parameter(Mandatory = $true)][string]$SubscriptionId,
    [string]$ResourceGroupName = 'rg-caldova-cost-demo-ncus',
    [string]$Location = 'northcentralus'
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

Write-Host "Checking Azure CLI sign-in..."
az account show --subscription $SubscriptionId --query name -o tsv | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Run 'az login' first, with access to subscription $SubscriptionId." }

# Object ID of the signed-in identity, read from a token for the target subscription's tenant.
$token = az account get-access-token --subscription $SubscriptionId --query accessToken -o tsv
$payload = $token.Split('.')[1].Replace('-', '+').Replace('_', '/')
$payload = $payload.PadRight($payload.Length + (4 - $payload.Length % 4) % 4, '=')
$principalId = ([System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($payload)) | ConvertFrom-Json).oid
if (-not $principalId) { throw 'Could not resolve the signed-in user object ID.' }

$deploymentName = "caldova-cost-demo-$(Get-Date -Format 'yyyyMMddHHmmss')"
Write-Host "Deploying '$deploymentName' to $Location (resource group $ResourceGroupName)..."
$outputsJson = az deployment sub create `
    --subscription $SubscriptionId `
    --location $Location `
    --name $deploymentName `
    --parameters (Join-Path $root 'infra/main.bicepparam') `
    --parameters principalId=$principalId resourceGroupName=$ResourceGroupName location=$Location `
    --query properties.outputs -o json
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Failed operations:'
    az deployment operation group list --subscription $SubscriptionId -g $ResourceGroupName -n caldova-cost-demo-resources `
        --query "[?properties.provisioningState=='Failed'].{resource:properties.targetResource.resourceName, error:properties.statusMessage.error.message}" -o table
    throw 'Deployment failed.'
}
$outputs = $outputsJson | ConvertFrom-Json
$tenantId = az account show --subscription $SubscriptionId --query tenantId -o tsv

$lines = @("AZURE_SUBSCRIPTION_ID=$SubscriptionId", "AZURE_TENANT_ID=$tenantId")
foreach ($p in $outputs.PSObject.Properties) { $lines += "$($p.Name.ToUpperInvariant())=$($p.Value.value)" }
$envPath = Join-Path $root '.env'
Set-Content -Path $envPath -Value $lines -Encoding utf8
Write-Host "Wrote $envPath"
Write-Host 'Done. The cost control takes up to 15 minutes to start counting usage.'

<#
.SYNOPSIS
  Deletes the demo resource group and purges the soft-deleted Foundry resource.
.EXAMPLE
  ./scripts/teardown.ps1 -SubscriptionId <your-subscription-id>
#>
param(
    [Parameter(Mandatory = $true)][string]$SubscriptionId,
    [string]$ResourceGroupName = 'rg-caldova-cost-demo-ncus',
    [string]$Location = 'northcentralus'
)
$ErrorActionPreference = 'Stop'

$accounts = az cognitiveservices account list --subscription $SubscriptionId -g $ResourceGroupName --query "[].name" -o tsv
Write-Host "Deleting resource group $ResourceGroupName..."
az group delete --subscription $SubscriptionId -n $ResourceGroupName --yes
foreach ($a in $accounts) {
    if ($a) {
        Write-Host "Purging soft-deleted Foundry resource $a..."
        az cognitiveservices account purge --subscription $SubscriptionId -g $ResourceGroupName -n $a -l $Location
    }
}
Write-Host 'Teardown complete.'

// Caldova per-request cost demo: Microsoft Foundry only (no API Management).
// Deploys at subscription scope so that it can create the resource group.
targetScope = 'subscription'

@description('Name of the resource group to create.')
param resourceGroupName string = 'rg-caldova-cost-demo'

@description('Azure region for all resources. gpt-6.1-sol and gpt-6.1-terra must be available as Global Standard in this region.')
param location string = 'northcentralus'

@description('Short prefix used in resource names.')
@maxLength(12)
param namePrefix string = 'caldova'

@description('Object ID of the user (or service principal) that runs the demo app. Gets Foundry User, Monitoring Reader and Cost Management Reader. Leave empty to skip role assignments.')
param principalId string = ''

@description('Type of the principal in principalId.')
@allowed([
  'User'
  'ServicePrincipal'
  'Group'
])
param principalType string = 'User'

@description('Global Standard capacity for gpt-6.1-sol, in thousands of tokens per minute.')
param solCapacity int = 50

@description('Global Standard capacity for gpt-6.1-terra, in thousands of tokens per minute.')
param terraCapacity int = 50

@description('Create a track-only Foundry cost control (preview) that keeps a real-time spending total for both deployments.')
param deployCostControl bool = true

@description('Monthly budget (USD) of the track-only cost control. It has no threshold actions, so it never blocks requests.')
param costControlBudgetUsd int = 25

@description('Start of the cost control period (UTC). Defaults to the start of today.')
param costControlStartDate string = '${substring(utcNow('u'), 0, 10)}T00:00:00Z'

@description('End of the cost control period (UTC). Defaults to one year from now.')
param costControlEndDate string = dateTimeAdd(utcNow('u'), 'P1Y', 'yyyy-MM-ddT00:00:00Z')

var tags = {
  demo: 'caldova-per-request-cost'
}

resource rg 'Microsoft.Resources/resourceGroups@2024-11-01' = {
  name: resourceGroupName
  location: location
  tags: tags
}

module resources 'resources.bicep' = {
  name: 'caldova-cost-demo-resources'
  scope: rg
  params: {
    location: location
    namePrefix: namePrefix
    principalId: principalId
    principalType: principalType
    solCapacity: solCapacity
    terraCapacity: terraCapacity
    deployCostControl: deployCostControl
    costControlBudgetUsd: costControlBudgetUsd
    costControlStartDate: costControlStartDate
    costControlEndDate: costControlEndDate
    tags: tags
  }
}

output AZURE_RESOURCE_GROUP string = rg.name
output AZURE_LOCATION string = location
output FOUNDRY_ACCOUNT_NAME string = resources.outputs.accountName
output FOUNDRY_ACCOUNT_RESOURCE_ID string = resources.outputs.accountId
output FOUNDRY_PROJECT_NAME string = resources.outputs.projectName
output FOUNDRY_PROJECT_RESOURCE_ID string = resources.outputs.projectId
output FOUNDRY_PROJECT_ENDPOINT string = resources.outputs.projectEndpoint
output SOL_DEPLOYMENT string = resources.outputs.solDeploymentName
output TERRA_DEPLOYMENT string = resources.outputs.terraDeploymentName
output APPINSIGHTS_RESOURCE_ID string = resources.outputs.appInsightsId
output LOG_ANALYTICS_WORKSPACE_ID string = resources.outputs.logAnalyticsCustomerId
output COST_CONTROL_NAME string = resources.outputs.costControlName

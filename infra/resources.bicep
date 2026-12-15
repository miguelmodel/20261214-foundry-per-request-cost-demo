// Resources for the Caldova per-request cost demo (resource group scope).
param location string
param namePrefix string
param principalId string
param principalType string
param solCapacity int
param terraCapacity int
param deployCostControl bool
param costControlBudgetUsd int
param costControlStartDate string
param costControlEndDate string
param tags object

var suffix = uniqueString(resourceGroup().id)
var accountName = toLower('${namePrefix}-foundry-${suffix}')
var projectName = '${namePrefix}-supply-chain'
var solDeploymentName = 'gpt-6.1-sol'
var terraDeploymentName = 'gpt-6.1-terra'
var costControlName = 'caldova-demo-tracking'

// Built-in role definition IDs
var foundryUserRoleId = '53ca6127-db72-4b80-b1b0-d745d6d5456d' // Foundry User (formerly Azure AI User)
var monitoringReaderRoleId = '43d0d8ad-25c7-4714-9337-8ba259a9fe05'
var costManagementReaderRoleId = '72fafb9e-0641-4937-9268-a91bfd8191a3'

resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2025-02-01' = {
  name: '${namePrefix}-logs-${suffix}'
  location: location
  tags: tags
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 30
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: '${namePrefix}-appi-${suffix}'
  location: location
  tags: tags
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logAnalytics.id
  }
}

// Foundry resource. Public network access is enabled for the demo; local (key) auth is disabled, so callers use Entra ID.
var accountProperties = {
  allowProjectManagement: true
  customSubDomainName: accountName
  publicNetworkAccess: 'Enabled'
  disableLocalAuth: true
  networkAcls: {
    defaultAction: 'Allow'
  }
}

resource account 'Microsoft.CognitiveServices/accounts@2026-09-01' = {
  name: accountName
  location: location
  tags: tags
  kind: 'AIServices'
  sku: {
    name: 'S0'
  }
  identity: {
    type: 'SystemAssigned'
  }
  properties: accountProperties
}

resource project 'Microsoft.CognitiveServices/accounts/projects@2026-09-01' = {
  parent: account
  name: projectName
  location: location
  tags: tags
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    displayName: 'Caldova supply chain'
    description: 'Demo project: per-request cost estimation for Foundry model calls.'
  }
}

resource solDeployment 'Microsoft.CognitiveServices/accounts/deployments@2026-09-01' = {
  parent: account
  name: solDeploymentName
  sku: {
    name: 'GlobalStandard'
    capacity: solCapacity
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: 'gpt-6.1-sol'
      version: '2026-09-29'
    }
    versionUpgradeOption: 'NoAutoUpgrade'
  }
  dependsOn: [
    project
  ]
}

// Deployments on the same account are created one at a time.
resource terraDeployment 'Microsoft.CognitiveServices/accounts/deployments@2026-09-01' = {
  parent: account
  name: terraDeploymentName
  sku: {
    name: 'GlobalStandard'
    capacity: terraCapacity
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: 'gpt-6.1-terra'
      version: '2026-10-26'
    }
    versionUpgradeOption: 'NoAutoUpgrade'
  }
  dependsOn: [
    solDeployment
  ]
}

// Application Insights connection on the Foundry resource (tracing and cost-control usage data).
resource appInsightsConnection 'Microsoft.CognitiveServices/accounts/connections@2026-09-01' = {
  parent: account
  name: 'appinsights'
  properties: {
    category: 'AppInsights'
    target: appInsights.id
    authType: 'ApiKey'
    isSharedToAll: true
    credentials: {
      key: appInsights.properties.ConnectionString
    }
    metadata: {
      ApiType: 'Azure'
      ResourceId: appInsights.id
    }
  }
  dependsOn: [
    terraDeployment
  ]
}

// Track-only cost control (preview): a real-time spending total for both deployments, with no threshold actions.
// It needs Application Insights linked as "Usage data", which the module sets on the account first.
module costControl 'cost-control.bicep' = if (deployCostControl) {
  name: 'caldova-cost-control'
  params: {
    accountName: account.name
    location: location
    tags: tags
    accountProperties: accountProperties
    appInsightsConnectionName: appInsightsConnection.name
    costControlName: costControlName
    deploymentNames: [
      solDeployment.name
      terraDeployment.name
    ]
    budgetUsd: costControlBudgetUsd
    startDate: costControlStartDate
    endDate: costControlEndDate
  }
}

resource foundryUserAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(principalId)) {
  name: guid(account.id, principalId, foundryUserRoleId)
  scope: account
  properties: {
    principalId: principalId
    principalType: principalType
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', foundryUserRoleId)
  }
}

resource monitoringReaderAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(principalId)) {
  name: guid(resourceGroup().id, principalId, monitoringReaderRoleId)
  properties: {
    principalId: principalId
    principalType: principalType
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', monitoringReaderRoleId)
  }
}

resource costReaderAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(principalId)) {
  name: guid(resourceGroup().id, principalId, costManagementReaderRoleId)
  properties: {
    principalId: principalId
    principalType: principalType
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', costManagementReaderRoleId)
  }
}

output accountName string = account.name
output accountId string = account.id
output projectName string = project.name
output projectId string = project.id
output projectEndpoint string = 'https://${accountName}.services.ai.azure.com/api/projects/${projectName}'
output solDeploymentName string = solDeployment.name
output terraDeploymentName string = terraDeployment.name
output appInsightsId string = appInsights.id
output logAnalyticsCustomerId string = logAnalytics.properties.customerId
output costControlName string = deployCostControl ? costControlName : ''

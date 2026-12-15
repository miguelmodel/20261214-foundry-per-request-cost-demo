// Links Application Insights to the Foundry resource as cost-control "Usage data", then creates a
// track-only cost control (preview). The API accepts costControlConnections only when updating an
// existing account, so this module re-applies the account settings after the account is created.
param accountName string
param location string
param tags object
param accountProperties object
param appInsightsConnectionName string
param costControlName string
param deploymentNames array
param budgetUsd int
param startDate string
param endDate string

#disable-next-line BCP081 // preview API version; Bicep has no type definitions for it yet
resource account 'Microsoft.CognitiveServices/accounts@2026-11-15-preview' = {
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
  properties: union(accountProperties, {
    costControlConnections: {
      appInsightsConnectionId: resourceId('Microsoft.CognitiveServices/accounts/connections', accountName, appInsightsConnectionName)
    }
  })
}

// No threshold actions: the cost control only keeps a real-time spending total and never blocks requests.
#disable-next-line BCP081 // preview API version; Bicep has no type definitions for it yet
resource costControl 'Microsoft.CognitiveServices/accounts/costControls@2026-11-15-preview' = {
  parent: account
  name: costControlName
  properties: {
    category: 'Cost'
    amount: budgetUsd
    timeGrain: 'Monthly'
    timePeriod: {
      startDate: startDate
      endDate: endDate
    }
    filter: {
      additionalInfo: {
        name: 'deployment'
        operator: 'In'
        values: deploymentNames
      }
    }
  }
}

output costControlName string = costControl.name

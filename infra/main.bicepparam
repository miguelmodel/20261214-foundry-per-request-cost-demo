using 'main.bicep'

// Generic defaults. No subscription, tenant or user IDs here:
// the deploy script passes principalId (the signed-in user) at deploy time.
param resourceGroupName = 'rg-caldova-cost-demo-ncus'
param location = 'northcentralus'
param namePrefix = 'caldova'
param solCapacity = 50
param terraCapacity = 50
param deployCostControl = true
param costControlBudgetUsd = 25

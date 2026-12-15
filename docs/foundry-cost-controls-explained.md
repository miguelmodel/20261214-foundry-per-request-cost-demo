# Foundry cost controls (preview), explained simply

This page explains **Microsoft Foundry cost controls (preview)**: where to find them, what they show, whether they give you the **cost of each request**, how to use them **from code**, and whether they need **Application Insights**. It also compares them with the other places where Foundry and Azure show cost.

It's based on the official Microsoft documentation as of December 15, 2026, plus what we saw in this demo's live deployment. Each fact is labeled:

- A link after a sentence means it's **documented** on that page.
- *(Observed in this demo, not documented)* means we saw it in our deployment, but no official page describes it. It might change.

> Cost controls are in public preview: "This preview is provided without a service-level agreement, and Microsoft doesn't recommend it for production workloads." ([Cost controls overview](https://learn.microsoft.com/azure/foundry/concepts/cost-controls))

## Contents

1. [Short answer](#1-short-answer)
2. [What a cost control is](#2-what-a-cost-control-is)
3. [Do cost controls need Application Insights?](#3-do-cost-controls-need-application-insights)
4. [Where to find cost controls in the Foundry portal](#4-where-to-find-cost-controls-in-the-foundry-portal)
5. [Cost per request: what is and isn't available](#5-cost-per-request-what-is-and-isnt-available)
6. [Cost controls from code](#6-cost-controls-from-code)
7. [Other cost views, compared](#7-other-cost-views-compared)
8. [Permissions and prerequisites](#8-permissions-and-prerequisites)
9. [Preview limitations, and how spending is priced](#9-preview-limitations-and-how-spending-is-priced)
10. [Open questions and contradictions in the docs](#10-open-questions-and-contradictions-in-the-docs)
11. [References](#11-references)

## 1. Short answer

- **Where (Foundry resource):** in the new Foundry portal, select **Manage** (upper right) > **Cost** > **Cost Control** tab. Select the **Subscription** and **Resource**. ([Create and manage cost controls](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#create-a-cost-control-for-a-foundry-resource))
- **Where (project):** select **Build** (upper right), pick your project, then **Monitor** > **Cost Control** tab. It lists the project's own cost controls *and* the Foundry resource's cost controls that apply to the project (read-only there). ([Create and manage cost controls](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#create-a-cost-control-for-a-project))
- **Cost per request in the portal:** **no**. The cost control pages show totals for the current period, such as **Closest to limit (estimated)** and usage this period. ([Monitor your cost controls](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#monitor-your-cost-controls))
- **Cost per request anywhere else:**
  - **Documented:** each **Send alert** event (Azure Event Grid) carries `data.callCost`, "the cost and tokens of the request that triggered the event". But alerts are sent only when usage is at or above the alert threshold. ([Receive alerts](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#receive-alerts))
  - **Observed in this demo, not documented:** every request that a cost control covered wrote a `costControl.audit` event to Application Insights (table `AppEvents`), with `callCost`, token counts and the running total. You can query it with KQL.
  - The cost control resource itself (`GET .../costControls/<name>`) returns only the definition, never spending. The API schema has no usage fields. ([CostControl.tsp](https://raw.githubusercontent.com/Azure/azure-rest-api-specs/main/specification/cognitiveservices/resource-manager/Microsoft.CognitiveServices/CognitiveServices/CostControl.tsp))
- **UI and code:** yes, both. Cost controls are Azure Resource Manager resources. You can manage them with the REST API (`2026-11-15-preview`), the Azure CLI (`az cognitiveservices account costcontrol`, preview), Bicep/ARM/Terraform and preview SDKs. Usage is read from Application Insights with KQL, or received through Event Grid alerts. See [section 6](#6-cost-controls-from-code).
- **Do you need Application Insights?** To **block** or **alert**, no: "Alerts and blocks don't depend on it." To **see usage** against each budget, yes. And in this demo, a **track-only** cost control (no alert, no block) couldn't be created until Application Insights was connected. See [section 3](#3-do-cost-controls-need-application-insights).
- **Other cost views** differ in speed and detail: cost controls count in real time; Azure Monitor token and estimated-cost metrics arrive within minutes, per minute and per deployment; the Foundry cost pages and Azure Cost Management show **billed** cost 8 to 24 hours later, per day, meter, project, agent or deployment. See [section 7](#7-other-cost-views-compared).
- **Pricing:** a **Spending** budget is priced "with a snapshot of your negotiated prices, and with retail prices for models that don't have a negotiated price", and "During public preview, this running total isn't reconciled with your bill." ([How cost controls price usage](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#how-cost-controls-price-usage))
- **Roles:** all Foundry roles and Reader can **view** cost controls. Foundry Account Owner, Foundry Owner, Owner and Contributor can manage the Foundry resource's cost controls; Foundry Project Manager can also manage a project's. Seeing usage needs **Monitoring Reader** or **Log Analytics Reader** on the Application Insights resource. ([Permissions for cost data and cost controls](https://learn.microsoft.com/azure/foundry/concepts/cost-management-permissions))

## 2. What a cost control is

A cost control is a budget that Foundry checks **as requests run**. "A cost control is a policy in Microsoft Foundry that tracks the spending or token usage of the projects, model deployments, agents, or hosted agent sessions that you choose. When usage reaches thresholds that you set, a cost control sends an alert or blocks new requests." ([Cost controls overview](https://learn.microsoft.com/azure/foundry/concepts/cost-controls))

Each cost control has five parts ([How cost controls work](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#how-cost-controls-work)):

| Part | What it means | Example |
|---|---|---|
| Budget | US dollars (**Spending**) or a number of tokens (**Tokens**) | $25 |
| Applies to | All usage, or only some projects, deployments, agents or sessions (filters) | Deployments `gpt-6.1-sol` and `gpt-6.1-terra` |
| Budget sharing | One budget for everything, or a budget per agent, session or project | One budget |
| Reset period and dates | Daily, weekly or monthly, between a start and an end date (UTC) | Monthly, for one year |
| Threshold actions | **Send alert** (Event Grid) and/or **Block usage** (HTTP 429), or none | None: track only |

A blocked request returns HTTP `429` with the header `x-ms-budget-cause: budget_exceeded`. Changes take effect within 15 minutes. ([How cost controls work](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#how-cost-controls-work))

This demo uses a **track-only** cost control, `caldova-demo-tracking`: a $25 monthly **Spending** budget on both model deployments, with no alert and no block. "A cost control without threshold actions tracks usage in Application Insights without affecting requests. Use this setup to watch spending before you enforce a limit." ([Cost controls overview](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#how-cost-controls-work))

## 3. Do cost controls need Application Insights?

**The question:** is the Foundry resource alone enough, or do you need Application Insights (and Log Analytics) connected to Foundry?

**Short answer:** the Foundry resource alone is enough to **enforce** a budget (block, or alert through Event Grid). You need Application Insights to **see** how much of the budget is used, to get **per-request records**, and, in our test, to create a **track-only** cost control.

The overview page says it in one line: "Alerts and blocks don't depend on it. You need it to see how close each cost control is to its limit." ([Cost controls overview](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#how-cost-controls-work))

### Without vs. with Application Insights

| Capability | Without Application Insights | With Application Insights ("Usage data") |
|---|---|---|
| Create a **track-only** cost control (no alert, no block) | **No.** In this demo, the REST/Bicep create failed with *"Add a threshold action or connect Application Insights to create this rule."* *(Observed in this demo, not documented. The docs imply it: a cost control without threshold actions "tracks usage in Application Insights".)* | **Yes** (this demo's `caldova-demo-tracking`) |
| Create a cost control with **Send alert** and/or **Block usage** | **Yes**: "Alerts and blocks work without it." ([Prerequisites](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#prerequisites)) The error message above says the same ("Add a threshold action **or** connect Application Insights"). *(Not tested in this demo.)* | Yes |
| **Alerts** (Azure Event Grid) | Yes. "**Send alert** and **Block usage** work without it." ([Limitations](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#limitations)) You need an Event Grid topic. | Yes |
| **Blocks** (HTTP 429) | Yes ([Limitations](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#limitations)) | Yes |
| Portal usage: **Closest to limit (estimated)**, usage this period, states like **On track** or **Near threshold** | **No.** Shows **Usage unavailable** or **Application Insights isn't connected** ([Troubleshoot](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#troubleshoot-cost-controls)). The state can be **Active** with **Usage unknown** ([Cost control states](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#cost-control-states)). | **Yes**, if you can read it (Monitoring Reader or Log Analytics Reader). Otherwise **Permission required**. |
| Per-request records with `callCost` | **No.** Only alert events carry `callCost`, and only at or above the threshold ([Receive alerts](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#receive-alerts)). | **Yes:** a `costControl.audit` event for every covered request *(Observed in this demo, not documented)* |
| Query usage with **KQL from code** | No | Yes, through the Log Analytics query API *(event schema observed, not documented)* |
| Create, list, update, delete definitions (REST, CLI, Bicep, SDK) | Yes | Yes |

### What each piece does

- **Enforcement runs inside Foundry.** Foundry keeps its own running total "as requests run" and checks it before each request. Application Insights isn't in that path. ([How cost controls work](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#how-cost-controls-work))
- **Visibility comes from Application Insights.** "Most states come from usage in Application Insights. That usage is an estimate that can trail enforcement by a few minutes, so these states are tagged **Estimated**." ([Cost control states](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#cost-control-states))
- **Reading it needs a role on Application Insights.** "To see usage against each budget, an Application Insights resource for the cost controls on the Foundry resource, and read access to it, for example through Monitoring Reader or Log Analytics Reader." ([Prerequisites](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#prerequisites))

### Application Insights vs. Log Analytics: which one do you connect?

You connect **Application Insights**. You don't connect Log Analytics to Foundry separately.

```text
Foundry resource ──"Usage data"──► Application Insights ──stores its data in──► Log Analytics workspace
                  (one shared setting)                                         (table AppEvents)
```

- Application Insights is the resource that Foundry points to. Today, every Application Insights resource is **workspace-based**: it stores its data in a Log Analytics workspace. "Application Insights requires a connection to a Log Analytics workspace to store and analyze telemetry data." If you don't pick a workspace, Azure creates a managed one. ([Managed workspaces in Application Insights](https://learn.microsoft.com/azure/azure-monitor/app/managed-workspaces))
- **Classic** (non-workspace) Application Insights is retired: "Classic Application Insights resources have been retired and don't ingest new data." ([Managed workspaces in Application Insights](https://learn.microsoft.com/azure/azure-monitor/app/managed-workspaces#automatically-migrated-classic-resources), [Create and configure Application Insights resources](https://learn.microsoft.com/azure/azure-monitor/app/create-workspace-resource))
- The same events have two table names: `customEvents` in Application Insights, and `AppEvents` in the Log Analytics workspace. ([Application Insights telemetry data model](https://learn.microsoft.com/azure/azure-monitor/app/data-model-complete#types-of-telemetry), [AppEvents table](https://learn.microsoft.com/azure/azure-monitor/reference/tables/appevents))
- In this demo, `infra/resources.bicep` creates a Log Analytics workspace, a workspace-based Application Insights resource on top of it, and a Foundry connection to Application Insights.

### How it's connected

There's **one** Application Insights setting per Foundry resource, shared by all its cost controls.

- **Portal:** when you create a cost control, the **Usage data** section shows or lets you select the Application Insights resource. "It's shared by every cost control on the resource, so changing it affects all of them." If it's missing, usage shows **Application Insights isn't connected**, and an admin can select **Connect**. ([Create a cost control for a Foundry resource](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#create-a-cost-control-for-a-foundry-resource), [Troubleshoot](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#troubleshoot-cost-controls))
- **Who can change it:** "Foundry Project Managers can see it, but only an admin of the Foundry resource can change it." In a project's form, **Usage data** is read-only for a Foundry Project Manager. ([Cost controls overview](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#how-cost-controls-work), [Create a cost control for a project](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#create-a-cost-control-for-a-project))
- **API:** it's a property of the Foundry resource (API version `2026-11-15-preview`): `properties.costControlConnections.appInsightsConnectionId`. Its value is the resource ID of a Foundry connection (`Microsoft.CognitiveServices/accounts/connections`) whose category is `AppInsights`. Set it to `null` in an update to remove it. ([Bicep reference: accounts 2026-11-15-preview](https://learn.microsoft.com/azure/templates/microsoft.cognitiveservices/2026-11-15-preview/accounts), [models.tsp](https://raw.githubusercontent.com/Azure/azure-rest-api-specs/main/specification/cognitiveservices/resource-manager/Microsoft.CognitiveServices/CognitiveServices/models.tsp))
- **Update only:** in the API spec the property has `@visibility(Lifecycle.Read, Lifecycle.Update)`, so it isn't accepted when the Foundry resource is **created**. Set it on an existing resource. ([models.tsp](https://raw.githubusercontent.com/Azure/azure-rest-api-specs/main/specification/cognitiveservices/resource-manager/Microsoft.CognitiveServices/CognitiveServices/models.tsp)) In this demo, `infra/cost-control.bicep` deploys the Foundry resource a second time, with this property, after it exists. *(The two-step pattern is ours; the Learn how-to page doesn't mention this property.)*

See the code in [section 6.4](#64-bicep-what-this-demo-deploys) and [section 6.2](#62-rest-api-with-az-rest).

### What Application Insights costs

Application Insights isn't free, but for this use it's usually small.

- "Application Insights is billed through the Log Analytics workspace into which its log data ingested. The default Pay-as-you-go Log Analytics pricing tier includes 5 GB per month of free data allowance per billing account." ([Application Insights FAQ](https://learn.microsoft.com/azure/azure-monitor/app/application-insights-faq#what-is-the-application-insights-pricing-model))
- Azure Monitor Logs charge for data ingestion, retention and export; prices depend on the region and plan. ([Azure Monitor pricing](https://azure.microsoft.com/pricing/details/monitor/))
- One small event per covered request *(observed)* means the volume grows with your request count. The size of each event isn't documented. You can measure it yourself with the documented `_BilledSize` column ([AppEvents table](https://learn.microsoft.com/azure/azure-monitor/reference/tables/appevents)):

```kusto
AppEvents
| where Name == "costControl.audit"
| summarize events = count(), MB = sum(_BilledSize) / 1e6 by bin(TimeGenerated, 1d)
```

## 4. Where to find cost controls in the Foundry portal

All steps use the **new Foundry** experience: "Make sure the **New Foundry** toggle is on." ([Create and manage cost controls](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls))

### At the Foundry resource level

1. Sign in to [Microsoft Foundry](https://ai.azure.com).
2. Select **Manage** in the upper-right navigation.
3. In the left pane, select **Cost**, then the **Cost Control** tab.
4. Select the **Subscription** and **Resource**.
5. To add one, select **Create**.

([Create a cost control for a Foundry resource](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#create-a-cost-control-for-a-foundry-resource), [Monitor your cost controls](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#monitor-your-cost-controls))

The **Cost** page has two tabs: **Overview** (spending, from Azure Cost Management) and **Cost Control**. On **Overview**, the **Cost controls** card shows "How many of the cost controls that apply to the selected projects need attention", checked "over its current reset period, not the selected date range". Select **View cost controls** to open the list. ([View subscription costs](https://learn.microsoft.com/azure/foundry/how-to/view-subscription-costs#read-the-summary-cards))

### At the project level

1. Select **Build** in the upper-right navigation, then pick your project in the project selector.
2. In the left pane, select **Monitor**, then the **Cost Control** tab.

The tab lists the project's own cost controls and the Foundry resource's cost controls that apply to the project, "marked with a badge. You can view them there, but you edit them on **Manage** > **Cost**." ([Monitor your cost controls](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#monitor-your-cost-controls))

On the **Monitor** > **Cost** tab, the **Project budget** card shows the cost control that's closest to its limit, with a **Manage cost controls** link. Two things to know ([View project costs](https://learn.microsoft.com/azure/foundry/how-to/view-project-costs#check-the-limits-that-apply-to-your-project), [Cost controls overview](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#where-you-create-cost-controls)):

- The card's percentage is "the project's billed cost this month from Azure Cost Management", not the cost control's own usage. The cost control's usage is on the **Cost Control** tab.
- "Resource-wide budgets, budgets filtered to model deployments, and token budgets aren't used as the project budget." So this demo's cost control, which filters by deployment, doesn't feed that card.

### What the list columns mean

| Column | What it shows |
|---|---|
| **Policy name** | The name of the cost control. |
| **Applies to** | What it covers: the resource, or the projects, agents, deployments or sessions in its filters. |
| **Budget** | Amount, reset period, and sharing, such as **One total** or **Per agent**. |
| **Resource** | The owning Foundry resource (on **Manage** > **Cost** only). |
| **Start date** / **End date** | When it starts and ends. |
| **Closest to limit (estimated)** | Estimated usage vs. the budget. For a budget per agent, session or project, the one closest to its limit. |
| **State** | For example **On track** or **Limit reached**. |

Source: [Monitor your cost controls](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#monitor-your-cost-controls).

**States**, in short ([Cost control states](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#cost-control-states)):

| State | Meaning |
|---|---|
| **Scheduled** | Starts in the future. |
| **On track** | Below the **Near threshold** point. |
| **Near threshold** | Reached the lowest alert threshold, or 80% if it has no alert. |
| **Limit reached** | Reached the budget or the block threshold. Tagged **Over budget** if it doesn't block. |
| **Expired** | The end date has passed. |
| **Active** | In effect, but its usage can't be read (**Usage unknown**). Doesn't mean requests are blocked. |
| **Needs setup** | Doesn't cover any usage yet. |

### The details pane

Select a cost control's name. "The details pane shows the scope, the budget and period, when it resets, and each threshold action, such as **100% · Block**. Usage can take about 15 minutes to reflect the latest requests." The pane also has **Edit** and **Delete**. ([Monitor your cost controls](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#monitor-your-cost-controls), [Edit or delete a cost control](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#edit-or-delete-a-cost-control))

### What we saw in this demo

*(Observed in this demo, not documented. The labels might change.)*

| Where | What it showed |
|---|---|
| Project > **Monitor** > **Cost Control**, tab header | The linked Application Insights resource |
| The list | `caldova-demo-tracking`, labeled **Inherited from resource** (the "badge") |
| **Closest to limit (estimated)** | **~1% · $0.28 of $25** |
| Details pane | **Usage this month: Resource total $0.28 / $25**, **Budget per Resource**, and a **Last evaluated** time |

## 5. Cost per request: what is and isn't available

| Where | Cost of each request? | Status |
|---|---|---|
| Portal **Cost Control** tabs and details pane | **No.** Totals for the current period only. | Documented ([Monitor your cost controls](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#monitor-your-cost-controls)) |
| Portal deployment **Monitor** > **Cost** view | **Average** only: **Average cost / request**, a **Cost per request** chart, and a **Cost/request** column. From Azure Cost Management, 8 to 24 hours after usage, not from cost controls. | Documented ([View costs for a model deployment](https://learn.microsoft.com/azure/foundry/how-to/view-project-costs#view-costs-for-a-model-deployment)) |
| ARM API `GET .../costControls/<name>` | **No.** Definition only. The schema has no spending or usage fields. | Documented by the spec ([CostControl.tsp](https://raw.githubusercontent.com/Azure/azure-rest-api-specs/main/specification/cognitiveservices/resource-manager/Microsoft.CognitiveServices/CognitiveServices/CostControl.tsp), [get.json example](https://raw.githubusercontent.com/Azure/azure-rest-api-specs/main/specification/cognitiveservices/resource-manager/Microsoft.CognitiveServices/CognitiveServices/examples/2026-11-15-preview/AccountCostControl/get.json)); also observed |
| **Send alert** events (Event Grid, type `costControl.alert`) | **Yes**, `data.callCost` and token counts, but only for requests at or above the alert threshold. | Documented ([Receive alerts](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#receive-alerts)) |
| Response headers on a covered request | `x-ms-budget-state`, `x-ms-applicable-policy-id`, `x-ms-available-pre-call-budget` exist. The docs don't describe a per-request cost in them. | Documented that they exist ([Troubleshoot](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#troubleshoot-cost-controls)); values not documented; not tested here |
| Application Insights, `AppEvents` where `Name == "costControl.audit"` | **Yes**, for **every** covered request: `callCost`, tokens and running total. | *Observed in this demo, not documented* |
| Your own app: `usage` × price list | Yes. This is what this demo's app does. | See [README](../README.md) |

### The per-request events we found in Application Insights

*(Observed in this demo, not documented.)* Every request covered by `caldova-demo-tracking` wrote one event to Application Insights, in about a minute:

| Part | Fields we saw |
|---|---|
| `Name` | `costControl.audit` |
| `Properties` (text) | `costControlId` (full resource ID of the cost control), `deploymentName`, `model`, `projectName`, `deploymentType` (`GlobalStandard`), `costBasis` (`estimate`), `action` (`audit`), `threshold` (`notApplicable`), `unit` (`usd`), `startDate`, `endDate`, `windowEnd`, `region`, `schemaVersion` (`2.0`), `sourceEventId`, `counterId` |
| `Measurements` (numbers) | `callCost`, `inputTokens`, `cachedTokens`, `outputTokens`, `reasoningTokens`, `totalConsumed`, `remaining`, `limit` |

These fields look like the documented **alert** event (`callCost`, `totalConsumed`, `limit`, `remaining`, `costBasis`, `windowEnd`), with `action` set to `audit` instead of `alert`. The documented alert event has no cost control name; this audit event has `costControlId`, so you can filter by cost control.

```kusto
AppEvents
| where Name == "costControl.audit"
| where tostring(Properties.costControlId) endswith "/costControls/caldova-demo-tracking"
| project TimeGenerated,
          deployment   = tostring(Properties.deploymentName),
          callCost     = todouble(Measurements.callCost),
          inputTokens  = toint(Measurements.inputTokens),
          cachedTokens = toint(Measurements.cachedTokens),
          outputTokens = toint(Measurements.outputTokens),
          totalConsumed = todouble(Measurements.totalConsumed)
| order by TimeGenerated asc
```

### How well it matched this demo's own numbers

*(Observed in this demo, not documented.)*

- For **25 of 26** requests, `callCost` matched the app's cost at **public list prices** exactly.
- The exception was a request with a **12-hour cache write**. The cost control priced those tokens at the **ordinary input rate** ($1.00 per 1M for `gpt-6.1-terra`) instead of the 12-hour cache-write list price ($2.50 per 1M). See [prompt-caching-explained.md](prompt-caching-explained.md).
- Requests that failed with HTTP 400 had no cost event.

Matching list prices fits the documented rule that cost controls use "retail prices for models that don't have a negotiated price". We can't tell from the data whether this subscription has negotiated prices for these models. ([How cost controls price usage](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#how-cost-controls-price-usage))

## 6. Cost controls from code

### 6.1 What you can do, and with which tool

| Task | Tool | Status |
|---|---|---|
| Create, list, get, update, delete cost controls | REST API `2026-11-15-preview` | Documented ([Create cost controls programmatically](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#create-cost-controls-programmatically)) |
| Same | Azure CLI `az cognitiveservices account costcontrol` and `az cognitiveservices account project costcontrol` (preview) | Documented in the CLI reference ([account](https://learn.microsoft.com/cli/azure/cognitiveservices/account/costcontrol), [project](https://learn.microsoft.com/cli/azure/cognitiveservices/account/project/costcontrol)); not tested here |
| Same, declaratively | Bicep, ARM, Terraform (AzAPI) | Documented in the template reference ([account](https://learn.microsoft.com/azure/templates/microsoft.cognitiveservices/2026-11-15-preview/accounts/costcontrols), [project](https://learn.microsoft.com/azure/templates/microsoft.cognitiveservices/2026-11-15-preview/accounts/projects/costcontrols)); Bicep used in this demo |
| Same | SDKs (preview): Python `azure-mgmt-cognitiveservices` 15.1.0b1, Java 1.6.0-beta.1, JavaScript 9.1.0-beta.1, Go v4.1.0-beta.1, .NET 1.8.0-beta.1 | Documented ([Create cost controls programmatically](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#create-cost-controls-programmatically)) |
| Link Application Insights ("Usage data") | Update the Foundry resource: `properties.costControlConnections` | Documented in the template reference and spec; not on the how-to page |
| Read **usage and spending** | KQL on Application Insights / Log Analytics | *Observed in this demo, not documented* |
| Receive alerts | Event Grid subscription on `costControl.alert` | Documented ([Receive alerts](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#receive-alerts)) |
| Detect a block in your app | `x-ms-budget-cause: budget_exceeded` header on a 429 | Documented ([Respond when requests are blocked](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#respond-when-requests-are-blocked)) |

There's **no API that returns a cost control's spending**. The resource has only its definition ([CostControl.tsp](https://raw.githubusercontent.com/Azure/azure-rest-api-specs/main/specification/cognitiveservices/resource-manager/Microsoft.CognitiveServices/CognitiveServices/CostControl.tsp)).

Resource types and URLs ([Create cost controls programmatically](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#create-cost-controls-programmatically)):

| Owner | Resource type | URL path |
|---|---|---|
| Foundry resource | `Microsoft.CognitiveServices/accounts/costControls` | `.../accounts/<foundry-resource>/costControls/<name>` |
| Project | `Microsoft.CognitiveServices/accounts/projects/costControls` | `.../accounts/<foundry-resource>/projects/<project>/costControls/<name>` |

### 6.2 REST API with `az rest`

Bash syntax. Set the base URL once:

```bash
BASE="https://management.azure.com/subscriptions/<subscription-id>/resourceGroups/<resource-group>/providers/Microsoft.CognitiveServices/accounts/<foundry-resource>"
API="api-version=2026-11-15-preview"
```

**List and get** (definitions only):

```bash
az rest --method get --url "$BASE/costControls?$API"
az rest --method get --url "$BASE/costControls/caldova-demo-tracking?$API"
az rest --method get --url "$BASE/projects/<project>/costControls?$API"
```

**Create or replace** with `PUT`. This one blocks at 100% of $100 a month, so it doesn't need Application Insights:

```bash
cat > monthly-cap.json <<'EOF'
{
  "properties": {
    "category": "Cost",
    "amount": 100,
    "timeGrain": "Monthly",
    "timePeriod": { "startDate": "2027-01-01T00:00:00Z", "endDate": "2028-01-01T00:00:00Z" },
    "filter": { "additionalInfo": { "name": "deployment", "operator": "In", "values": ["gpt-6.1-sol"] } },
    "providerProperties": {
      "actions": {
        "Block_100": { "type": "Block", "thresholdType": "Percentage", "threshold": 100, "operator": "GreaterThanOrEqualTo" }
      }
    }
  }
}
EOF
az rest --method put --url "$BASE/costControls/monthly-cap?$API" --body @monthly-cap.json --headers "If-None-Match=*"
```

`If-None-Match=*` creates it only if it doesn't exist yet. ([Create cost controls programmatically](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#create-cost-controls-programmatically))

**Change** only some fields with `PATCH`, and **delete**:

```bash
az rest --method patch --url "$BASE/costControls/monthly-cap?$API" --body '{"properties":{"amount":150}}'
az rest --method delete --url "$BASE/costControls/monthly-cap?$API"
```

"Changing how the budget is shared, or the reset period, starts a new usage count." ([Limitations](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#limitations))

**Link Application Insights** ("Usage data") on an existing Foundry resource. The property and the `null`-to-remove rule are in the spec; the `PATCH` form wasn't tested in this demo (we used Bicep):

```bash
az rest --method patch --url "$BASE?$API" --body '{
  "properties": { "costControlConnections": {
    "appInsightsConnectionId": "/subscriptions/<subscription-id>/resourceGroups/<resource-group>/providers/Microsoft.CognitiveServices/accounts/<foundry-resource>/connections/<appinsights-connection>"
  } } }'
```

Rules from the docs and spec:

- Names: "1 to 63 letters, numbers, hyphens, or underscores"; you can't rename later. ([Create cost controls programmatically](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#create-cost-controls-programmatically))
- Filter values are names (deployment, project, agent), "not resource IDs". To filter by agent, also add a `project` filter with exactly one project. (Same page.)
- At most **one** notification and **one** Block action per cost control; more returns HTTP 400. ([CostControl.tsp](https://raw.githubusercontent.com/Azure/azure-rest-api-specs/main/specification/cognitiveservices/resource-manager/Microsoft.CognitiveServices/CognitiveServices/CostControl.tsp))
- "Create cost controls one at a time." Overlapping creates on the same Foundry resource can fail with `409 RequestConflict`. ([Create cost controls programmatically](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#create-cost-controls-programmatically))
- An alert needs the `eventGridConnectionId` of the Event Grid connection that the **portal** creates. A connection that you create yourself is skipped "without an error". ([Troubleshoot](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#troubleshoot-cost-controls))

### 6.3 Azure CLI (preview commands)

From the Azure CLI reference. Not tested in this demo.

```bash
az cognitiveservices account costcontrol list -g <resource-group> --account-name <foundry-resource> -o table
az cognitiveservices account costcontrol show -g <resource-group> --account-name <foundry-resource> -n caldova-demo-tracking

az cognitiveservices account costcontrol create -g <resource-group> --account-name <foundry-resource> \
  -n monthly-cap --category Cost --amount 100 --time-grain Monthly \
  --time-period "{start-date:'2027-01-01T00:00:00Z',end-date:'2028-01-01T00:00:00Z'}" \
  --provider-properties "{actions:{block-at-100:{type:Block,threshold-type:Percentage,threshold:100,operator:GreaterThanOrEqualTo}}}"

az cognitiveservices account costcontrol update -g <resource-group> --account-name <foundry-resource> -n monthly-cap --amount 150
az cognitiveservices account costcontrol delete -g <resource-group> --account-name <foundry-resource> -n monthly-cap --yes

# Project-owned cost controls
az cognitiveservices account project costcontrol list -g <resource-group> --account-name <foundry-resource> --project-name <project>
```

Sources: [az cognitiveservices account costcontrol](https://learn.microsoft.com/cli/azure/cognitiveservices/account/costcontrol), [az cognitiveservices account project costcontrol](https://learn.microsoft.com/cli/azure/cognitiveservices/account/project/costcontrol).

### 6.4 Bicep: what this demo deploys

Simplified from `infra/resources.bicep` and `infra/cost-control.bicep`. Three steps:

1. A Foundry connection to Application Insights (category `AppInsights`).
2. The Foundry resource again, now with `costControlConnections` (an update, because the resource already exists).
3. The track-only cost control.

The demo puts steps 2 and 3 in a module (`infra/cost-control.bicep`), so the Foundry resource isn't declared twice in the same template.

```bicep
// 1. Connection from the Foundry resource to Application Insights
resource appInsightsConnection 'Microsoft.CognitiveServices/accounts/connections@2026-09-01' = {
  parent: account
  name: 'appinsights'
  properties: {
    category: 'AppInsights'
    target: appInsights.id
    authType: 'ApiKey'
    isSharedToAll: true
    credentials: { key: appInsights.properties.ConnectionString }
    metadata: { ApiType: 'Azure', ResourceId: appInsights.id }
  }
}

// 2. Same Foundry resource, redeployed with "Usage data" (update-only property)
resource accountWithUsageData 'Microsoft.CognitiveServices/accounts@2026-11-15-preview' = {
  name: accountName
  location: location
  kind: 'AIServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  properties: union(accountProperties, {
    costControlConnections: {
      appInsightsConnectionId: resourceId('Microsoft.CognitiveServices/accounts/connections', accountName, 'appinsights')
    }
  })
}

// 3. Track-only cost control: no notifications, no providerProperties.actions
resource costControl 'Microsoft.CognitiveServices/accounts/costControls@2026-11-15-preview' = {
  parent: accountWithUsageData
  name: 'caldova-demo-tracking'
  properties: {
    category: 'Cost'
    amount: 25
    timeGrain: 'Monthly'
    timePeriod: { startDate: startDate, endDate: endDate }
    filter: {
      additionalInfo: { name: 'deployment', operator: 'In', values: [ 'gpt-6.1-sol', 'gpt-6.1-terra' ] }
    }
  }
}
```

Tips:

- An Application Insights connection accepts `ApiKey` with the full connection string, or `ProjectManagedIdentity`. ([Configure Microsoft Entra authentication for trace ingestion](https://learn.microsoft.com/azure/foundry/observability/how-to/trace-ingestion-entra-authentication#connect-application-insights-to-your-foundry-project))
- For several cost controls in a loop, add `@batchSize(1)`, because "ARM templates and Bicep files create resources in parallel". ([Create cost controls programmatically](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#create-cost-controls-programmatically))
- Bicep shows a `BCP081` warning for `2026-11-15-preview` if your Bicep version has no types for it yet; the demo suppresses it. *(Observed in this demo.)*

### 6.5 Python SDK (preview)

Needs `azure-mgmt-cognitiveservices` 15.1.0b1 or later ([Create cost controls programmatically](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#create-cost-controls-programmatically)). The client has `account_cost_controls` and `project_cost_controls` ([AccountCostControlsOperations](https://learn.microsoft.com/python/api/azure-mgmt-cognitiveservices/azure.mgmt.cognitiveservices.operations.accountcostcontrolsoperations?view=azure-python-preview), [ProjectCostControlsOperations](https://learn.microsoft.com/python/api/azure-mgmt-cognitiveservices/azure.mgmt.cognitiveservices.operations.projectcostcontrolsoperations?view=azure-python-preview)).

```python
from datetime import datetime, timezone
from azure.identity import DefaultAzureCredential
from azure.mgmt.cognitiveservices import CognitiveServicesManagementClient
from azure.mgmt.cognitiveservices.models import (
    AccountCostControl, CostControlProperties, CostControlTimePeriod,
    CostControlFilter, CostControlAdditionalInfoFilter,
)

client = CognitiveServicesManagementClient(DefaultAzureCredential(), "<subscription-id>")

# List definitions (no spending numbers)
for cc in client.account_cost_controls.list("<resource-group>", "<foundry-resource>"):
    print(cc.name, cc.properties.category, cc.properties.amount, cc.properties.time_grain)

# Create a track-only cost control (needs Application Insights linked first)
client.account_cost_controls.create_or_update(
    "<resource-group>", "<foundry-resource>", "caldova-demo-tracking",
    AccountCostControl(properties=CostControlProperties(
        category="Cost", amount=25, time_grain="Monthly",
        time_period=CostControlTimePeriod(
            start_date=datetime(2027, 1, 1, tzinfo=timezone.utc),
            end_date=datetime(2028, 1, 1, tzinfo=timezone.utc)),
        filter=CostControlFilter(additional_info=CostControlAdditionalInfoFilter(
            name="deployment", operator="In", values_property=["gpt-6.1-sol", "gpt-6.1-terra"])),
    )),
)
```

Note `values_property` (not `values`) for the filter's `values` field. We checked these model names offline against version 15.1.0b1; we didn't call Azure with this snippet.

### 6.6 Read usage and per-request cost with KQL

*(The event name and fields are observed in this demo, not documented. The query tools are documented.)*

Azure CLI, using the Log Analytics **workspace ID** (a GUID, not the resource ID) ([az monitor log-analytics query](https://learn.microsoft.com/cli/azure/monitor/log-analytics#az-monitor-log-analytics-query)):

```bash
az monitor log-analytics query --workspace <log-analytics-workspace-id> --timespan P1D \
  --analytics-query "AppEvents | where Name == 'costControl.audit' | project TimeGenerated, deployment = tostring(Properties.deploymentName), callCost = todouble(Measurements.callCost), totalConsumed = todouble(Measurements.totalConsumed) | order by TimeGenerated asc"
```

REST, with a Microsoft Entra token ([Access the Azure Monitor Log Analytics API](https://learn.microsoft.com/azure/azure-monitor/logs/api/access-api)):

```http
POST https://api.loganalytics.azure.com/v1/workspaces/<log-analytics-workspace-id>/query
Authorization: Bearer <token>
Content-Type: application/json

{ "query": "AppEvents | where Name == 'costControl.audit' | summarize spend = sum(todouble(Measurements.callCost)) by tostring(Properties.deploymentName)" }
```

This demo's app does the same in Python: see `cost_control_events()` in `app/foundry_check.py`.

### 6.7 Handle a block in your app

When a cost control blocks, check the header before retrying. A cost control block "doesn't clear until the budget allows usage again", and client libraries that retry 429s automatically still retry a block. ([Respond when requests are blocked](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#respond-when-requests-are-blocked))

```python
import openai

try:
    response = client.with_options(max_retries=0).responses.create(model="gpt-6.1-sol", input="...")
except openai.RateLimitError as e:
    if e.response.headers.get("x-ms-budget-cause") == "budget_exceeded":
        print("Blocked by a cost control until", e.response.headers.get("x-ms-budget-window-reset"))
    else:
        raise  # quota or rate limit: retry with backoff
```

Adapted from the docs' example on the same page.

## 7. Other cost views, compared

Each source answers a different question, at a different speed. "Check usage to see what's happening now, cost to see what you spend, and cost controls to act before spending runs over." ([Cost and FinOps in Microsoft Foundry](https://learn.microsoft.com/azure/foundry/concepts/manage-costs#where-cost-numbers-come-from))

| Source | Where | What it shows | Finest detail | Delay | Prices |
|---|---|---|---|---|---|
| **Cost control** totals | **Cost Control** tabs | Running total vs. budget, state | Per cost control (per agent, session or project if shared that way); current period | Real time for enforcement; the portal's usage "can take about 15 minutes" | Negotiated-price snapshot, retail fallback, not reconciled ([source](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#how-cost-controls-price-usage)) |
| Cost control **audit events** | Application Insights / Log Analytics (`AppEvents`) | `callCost`, tokens, running total | **Per request** | About a minute | Same as above *(observed, not documented)* |
| Cost control **alert events** | Your Event Grid topic | `callCost`, tokens, running total | Per request, only at or above the alert threshold | Real time | Same as above ([source](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#receive-alerts)) |
| Azure Monitor **token metrics** `AgentModelUncachedInputTokens`, `AgentModelCacheReadTokens`, `AgentModelCacheWriteTokens`, `AgentModelOutputTokens` | Metrics on the Foundry **project** | Tokens by type | Per minute, by agent, agent version, deployment | Minutes | No cost ([source](https://learn.microsoft.com/azure/foundry/how-to/view-project-costs#view-token-metrics-in-azure-monitor)) |
| Azure Monitor **`AgentModelEstimatedCost`** | Metrics on the Foundry **project** | "Estimated USD cost of model usage for this project. This value is an estimate and is not an invoice or billed charge." | Per minute, by agent, agent version, deployment | Minutes | Not documented ([source](https://learn.microsoft.com/azure/azure-monitor/reference/supported-metrics/microsoft-cognitiveservices-accounts-projects-metrics)) |
| **Manage** > **Operations** | Foundry portal | Runs, requests, tool calls, tokens; no cost | By asset, over time | Minutes | No cost ([source](https://learn.microsoft.com/azure/foundry/how-to/view-subscription-costs#find-the-usage-behind-a-cost-change-on-operations)) |
| Project **Monitor** > **Cost** tab | Foundry portal | Latest billed cost, month-end forecast, cost by agent, project budget card | Project, agent, deployment; average cost per run or request | 8 to 24 hours; "updated daily" | Prices you pay, incl. negotiated ([source](https://learn.microsoft.com/azure/foundry/how-to/view-project-costs)) |
| **Manage** > **Cost** > **Overview** | Foundry portal | Spend, forecast, highest spend assets, cost by project, agent or model (CSV) | Per day; project, agent, model | 8 to 24 hours | Prices you pay, before credits and taxes ([source](https://learn.microsoft.com/azure/foundry/how-to/view-subscription-costs#understand-the-cost-data)) |
| **Azure Cost Management** | Azure portal, or Cost Management APIs and exports | Billed cost by meter, resource, tag (`project`, `deployment`, `agent.name`) | Per day, per meter | 8 to 24 hours | The source of record ([source](https://learn.microsoft.com/azure/foundry/how-to/analyze-costs-cost-management)) |

Notes:

- The Foundry cost pages and Azure Cost Management use the **same data**. ([Choose between the Foundry portal and Azure Cost Management](https://learn.microsoft.com/azure/foundry/concepts/manage-costs#choose-between-the-foundry-portal-and-azure-cost-management))
- "A cost control's spending doesn't match the cost in the Foundry portal" is expected: "No fix is needed." ([Troubleshoot](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#troubleshoot-cost-controls))
- Only cost controls can **block**. Azure Cost Management budgets "send alerts, but don't block requests". ([Compare cost controls](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#compare-cost-controls-with-other-ways-to-manage-spending))
- *(Observed in this demo, not documented.)* `AgentModelEstimatedCost` matched the app's list-price cost for `gpt-6.1-sol`, but reported **$0** for `gpt-6.1-terra` during the test, even though its token metrics arrived. The docs say only that metrics for a newly released model "might not include its token usage for some time".

Query a metric from the command line ([az monitor metrics list](https://learn.microsoft.com/cli/azure/monitor/metrics#az-monitor-metrics-list)):

```bash
az monitor metrics list \
  --resource "/subscriptions/<subscription-id>/resourceGroups/<resource-group>/providers/Microsoft.CognitiveServices/accounts/<foundry-resource>/projects/<project>" \
  --metric AgentModelEstimatedCost --aggregation Total --interval PT1H \
  --filter "ModelDeploymentName eq '*'"
```

## 8. Permissions and prerequisites

### Roles

| Task | Foundry roles | Azure roles |
|---|---|---|
| **View** cost controls (both levels) | All Foundry roles | Reader |
| **Create, edit, delete** a Foundry resource's cost controls | Foundry Account Owner, Foundry Owner | Owner, Contributor |
| **Create, edit, delete** a project's cost controls | Foundry Account Owner, Foundry Owner, Foundry Project Manager | Owner, Contributor |
| See **usage against each cost control** | None | Monitoring Reader or Log Analytics Reader on the Application Insights resource |
| Connect a cost control to an **Event Grid** topic | None | EventGrid Contributor on the topic |
| See **billed cost** in the Foundry portal | None | Cost Management Reader (or Reader) on the resource group or subscription |

Sources: [Where you create cost controls](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#where-you-create-cost-controls), [Permissions for cost data and cost controls](https://learn.microsoft.com/azure/foundry/concepts/cost-management-permissions).

The underlying permissions are `Microsoft.CognitiveServices/accounts/costControls/read|write|delete` and `Microsoft.CognitiveServices/accounts/projects/costControls/read|write|delete`. The permissions page has a least-privilege "Foundry Cost Reader" custom role. ([Permissions](https://learn.microsoft.com/azure/foundry/concepts/cost-management-permissions#create-a-least-privilege-custom-role))

"The Foundry RBAC roles were recently renamed": Foundry User, Owner, Account Owner and Project Manager were previously Azure AI User, Owner, Account Owner and Project Manager. ([Permissions](https://learn.microsoft.com/azure/foundry/concepts/cost-management-permissions#foundry-roles))

### Prerequisites

From [Prerequisites](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#prerequisites), unless noted:

- A Foundry resource with at least one project with deployed models or agents.
- Supported models: "GPT models, such as gpt-5.4-mini, and OpenAI o-series models". ([What's supported](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#whats-supported-in-this-preview))
- **Application Insights** under **Usage data** to see usage (and, in our test, to create a track-only control). See [section 3](#3-do-cost-controls-need-application-insights).
- **For alerts:** an Event Grid topic in the subscription that uses the **CloudEvents v1.0** input schema and allows key-based authentication.
- **From code:** API version `2026-11-15-preview`, or the preview SDKs/CLI in [section 6](#6-cost-controls-from-code).

## 9. Preview limitations, and how spending is priced

### How a Spending budget is priced

From [How cost controls price usage](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#how-cost-controls-price-usage):

- Foundry keeps "its own running total for each cost control", because it must act "hours before cost reaches Azure Cost Management".
- A **Spending** budget "prices those tokens with a snapshot of your negotiated prices, and with retail prices for models that don't have a negotiated price". Negotiated prices are those in your Enterprise Agreement or Microsoft Customer Agreement.
- "During public preview, this running total isn't reconciled with your bill." Your bill can apply pricing that the snapshot doesn't, such as tiered pricing. "So a cost control's total tends to be slightly higher than your billed cost, and the cost control reaches its thresholds a little early."
- "Use cost controls as guardrails that act as requests run, and use the cost pages and Azure Cost Management to track and reconcile what you spend."
- *(Observed in this demo, not documented.)* 12-hour cache writes were priced at the ordinary input rate. See [section 5](#how-well-it-matched-this-demos-own-numbers).

### Main limitations

From [What's supported](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#whats-supported-in-this-preview) and [Limitations](https://learn.microsoft.com/azure/foundry/concepts/cost-controls#limitations):

- **Models:** GPT and o-series only; not Claude or DeepSeek. A new GPT model counts toward **Spending** budgets only once its price is available, "usually about a week after its release", and earlier usage "isn't added later". **Tokens** budgets count it.
- **Not counted:** provisioned throughput (PTU) deployments, agent tool charges (such as web search), hosted agent compute.
- **Partly supported:** model router. **No target** for instant access usage on its own.
- **No per-user or per-Entra-group budgets.**
- **Timing:** changes take up to 15 minutes. "If Foundry can't check a request against its cost controls in time, the request runs." The request that crosses a threshold can still complete.
- **Fixed after creation:** name and budget type (token types too, in the portal). Every cost control has an end date.
- **Known issue:** a project's cost controls count chat completions requests to the project "but don't block them". Use a Foundry resource cost control to block them.
- **Deleting a project** that has its own cost controls fails with `409 CostControlInUse`.
- **Alerts:** one event for every counted request while usage is at or above the threshold, so remove duplicates. The event doesn't include the cost control's name. ([Receive alerts](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls#receive-alerts))

## 10. Open questions and contradictions in the docs

1. **Per-request audit events aren't documented.** Learn says usage "is recorded in one Application Insights resource", but doesn't name the `costControl.audit` event or its fields. Treat the schema (`schemaVersion` `2.0`) as subject to change.
2. **Track-only rule isn't stated explicitly.** The docs say "Alerts and blocks don't depend on" Application Insights and that a control without actions "tracks usage in Application Insights". The create error we hit ("Add a threshold action or connect Application Insights to create this rule.") isn't documented. Also, the spec says Application Insights "may be removed while controls exist"; what then happens to a track-only control isn't documented.
3. **Linking Application Insights from code isn't on the how-to page.** `costControlConnections` appears only in the template reference and the API spec, and the update-only rule appears only in the spec's visibility annotation.
4. **"REST reference doesn't include cost controls yet"**, says the how-to page. Yet the Bicep/ARM/Terraform template reference, the Azure CLI reference (`az cognitiveservices account costcontrol`) and the Python SDK reference do. The how-to page doesn't mention the CLI.
5. **Amount type.** The portal accepts dollars "with up to two decimal places", the spec and the Python SDK use a float, but the Bicep/ARM template reference shows `amount` and `threshold` as `int`.
6. **Name rules differ slightly.** The how-to says 1 to 63 letters, numbers, hyphens or underscores; the spec pattern also allows dots and a max length of 64.
7. **Feature registration.** The spec mentions a `Microsoft.CognitiveServices/CostControls` subscription registration (and `CostControlsByIdentity` for identity selections, with `403 FeatureNotRegistered`). The Learn prerequisites don't mention any registration. We didn't need to do anything extra in this demo, as far as we know.
8. **Pricing basis of `AgentModelEstimatedCost`** isn't documented (list, retail or negotiated). The project cost page lists only the four token metrics as what "the Foundry cost views use".
9. **12-hour cache writes** were priced at the input rate by the cost control in our test. Whether that's a preview gap or the billed rate is open until Azure Cost Management shows the billed amount.
10. **Same Application Insights for tracing and usage data?** Tracing connects Application Insights to a **project**; cost controls use one connection on the **Foundry resource**. Whether they should be the same resource isn't documented. In this demo, one account-level connection served both.
11. **Sampling or daily caps.** It isn't documented whether audit events can be sampled, or what happens if the workspace hits a daily cap. Either would make per-request records incomplete.

## 11. References

Foundry (cost controls and cost):

- [Cost controls overview (preview)](https://learn.microsoft.com/azure/foundry/concepts/cost-controls)
- [Create and manage cost controls (preview)](https://learn.microsoft.com/azure/foundry/how-to/create-cost-controls)
- [View project, agent, and model costs (preview)](https://learn.microsoft.com/azure/foundry/how-to/view-project-costs)
- [View subscription costs in the Foundry portal (preview)](https://learn.microsoft.com/azure/foundry/how-to/view-subscription-costs)
- [Cost and FinOps in Microsoft Foundry](https://learn.microsoft.com/azure/foundry/concepts/manage-costs)
- [Permissions for cost data and cost controls](https://learn.microsoft.com/azure/foundry/concepts/cost-management-permissions)
- [Analyze Microsoft Foundry costs in Azure Cost Management](https://learn.microsoft.com/azure/foundry/how-to/analyze-costs-cost-management)
- [Project-level monitoring (preview)](https://learn.microsoft.com/azure/foundry/observability/how-to/monitor-project)
- [Set up tracing in Microsoft Foundry](https://learn.microsoft.com/azure/foundry/observability/how-to/trace-agent-setup)
- [Configure Microsoft Entra authentication for Foundry agent trace ingestion](https://learn.microsoft.com/azure/foundry/observability/how-to/trace-ingestion-entra-authentication)

API, templates, CLI and SDK:

- [CostControl.tsp (API spec)](https://raw.githubusercontent.com/Azure/azure-rest-api-specs/main/specification/cognitiveservices/resource-manager/Microsoft.CognitiveServices/CognitiveServices/CostControl.tsp) and [models.tsp](https://raw.githubusercontent.com/Azure/azure-rest-api-specs/main/specification/cognitiveservices/resource-manager/Microsoft.CognitiveServices/CognitiveServices/models.tsp)
- API examples: [AccountCostControl/get.json](https://raw.githubusercontent.com/Azure/azure-rest-api-specs/main/specification/cognitiveservices/resource-manager/Microsoft.CognitiveServices/CognitiveServices/examples/2026-11-15-preview/AccountCostControl/get.json), [AccountCostControl/update.json](https://raw.githubusercontent.com/Azure/azure-rest-api-specs/main/specification/cognitiveservices/resource-manager/Microsoft.CognitiveServices/CognitiveServices/examples/2026-11-15-preview/AccountCostControl/update.json), [ProjectCostControl/createOrUpdate.json](https://raw.githubusercontent.com/Azure/azure-rest-api-specs/main/specification/cognitiveservices/resource-manager/Microsoft.CognitiveServices/CognitiveServices/examples/2026-11-15-preview/ProjectCostControl/createOrUpdate.json)
- [Bicep/ARM/Terraform: accounts/costControls 2026-11-15-preview](https://learn.microsoft.com/azure/templates/microsoft.cognitiveservices/2026-11-15-preview/accounts/costcontrols)
- [Bicep/ARM/Terraform: accounts/projects/costControls 2026-11-15-preview](https://learn.microsoft.com/azure/templates/microsoft.cognitiveservices/2026-11-15-preview/accounts/projects/costcontrols)
- [Bicep/ARM/Terraform: accounts 2026-11-15-preview](https://learn.microsoft.com/azure/templates/microsoft.cognitiveservices/2026-11-15-preview/accounts)
- [az cognitiveservices account costcontrol](https://learn.microsoft.com/cli/azure/cognitiveservices/account/costcontrol) and [az cognitiveservices account project costcontrol](https://learn.microsoft.com/cli/azure/cognitiveservices/account/project/costcontrol)
- [Python: AccountCostControlsOperations](https://learn.microsoft.com/python/api/azure-mgmt-cognitiveservices/azure.mgmt.cognitiveservices.operations.accountcostcontrolsoperations?view=azure-python-preview) and [ProjectCostControlsOperations](https://learn.microsoft.com/python/api/azure-mgmt-cognitiveservices/azure.mgmt.cognitiveservices.operations.projectcostcontrolsoperations?view=azure-python-preview)

Azure Monitor, Application Insights and Cost Management:

- [Supported metrics for Microsoft.CognitiveServices/accounts/projects](https://learn.microsoft.com/azure/azure-monitor/reference/supported-metrics/microsoft-cognitiveservices-accounts-projects-metrics)
- [az monitor metrics list](https://learn.microsoft.com/cli/azure/monitor/metrics#az-monitor-metrics-list)
- [AppEvents table](https://learn.microsoft.com/azure/azure-monitor/reference/tables/appevents)
- [Application Insights telemetry data model](https://learn.microsoft.com/azure/azure-monitor/app/data-model-complete#types-of-telemetry)
- [Create and configure Application Insights resources](https://learn.microsoft.com/azure/azure-monitor/app/create-workspace-resource)
- [Managed workspaces in Application Insights](https://learn.microsoft.com/azure/azure-monitor/app/managed-workspaces)
- [Application Insights FAQ: pricing model](https://learn.microsoft.com/azure/azure-monitor/app/application-insights-faq#what-is-the-application-insights-pricing-model)
- [Azure Monitor pricing](https://azure.microsoft.com/pricing/details/monitor/)
- [Access the Azure Monitor Log Analytics API](https://learn.microsoft.com/azure/azure-monitor/logs/api/access-api)
- [az monitor log-analytics query](https://learn.microsoft.com/cli/azure/monitor/log-analytics#az-monitor-log-analytics-query)
- [Microsoft Cost Management REST API](https://learn.microsoft.com/rest/api/cost-management/)
- [Supplemental Terms of Use for Microsoft Azure Previews](https://azure.microsoft.com/support/legal/preview-supplemental-terms/)

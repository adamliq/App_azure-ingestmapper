# Azure Resource Inventory (App_Azure_Resource_Inventory) 1.0.0

Builds an **observed inventory** of Azure tenants, subscriptions, resource
groups, resources and child resources from Azure data already indexed in
Splunk (Event Hub feeds: activity logs, diagnostic/resource logs, Entra ID
sign-in and audit logs, Defender alerts).

* No Azure credentials, no outbound network calls, no modular inputs.
* Pure SPL, KV Store and Simple XML (version 1.1). No scripts, no custom
  JavaScript, no Python, no binaries, no custom search commands.
* Splunk Cloud Platform (Victoria) compatible.
* Every scheduled search ships **disabled**.

The inventory is "observed": an entity exists here because an indexed event
named it. Absence from the inventory is not proof that a resource does not
exist. The Coverage dashboard says which areas are observed, stale, never
observed or unknown.

## Quick start

1. Assign roles: `azinv_admin` to administrators, `azinv_operator` to
   operators, `azinv_reader` to readers, and `azinv_collector` to the
   service account that will own the scheduled searches.
2. As an `azinv_admin` user, open **Configuration** and run the generated
   searches to add a feed, validate feeds, enable the feed and set
   `collection_enabled` to `1`. Each is a validated macro; free-form SPL is
   never accepted.
3. Run **AzInv - Self-test - Parser** and confirm every row is `pass`.
4. Reassign the AzInv saved searches to the service account and enable
   their schedules.

Detailed setup, operations runbook and permissions matrix are in the
project repository `docs/` folder.

## Dashboards

Overview, Explorer, Resource detail, Relationships, Types and ingestion,
Coverage, Lifecycle, Health (operator and above) and Configuration (admin).

## Support

Report problems to your Splunk administrators. The app makes no outbound
connections and sends no telemetry.

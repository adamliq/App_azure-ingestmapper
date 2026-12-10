# App_azure-ingestmapper

Source for the Splunk app **Azure Resource Inventory**
(`App_Azure_Resource_Inventory` 1.0.0). It builds an observed inventory of
Azure tenants, subscriptions, resource groups, resources and child
resources. It uses only Azure data that Splunk has already indexed from
Event Hub: no Azure credentials, no outbound calls.

* Pure SPL + KV Store + Simple XML 1.1. No scripts, JavaScript, Python or binaries.
* Splunk Cloud (Victoria) compatible. AppInspect precert with the `cloud`
  and `private_victoria` tags: 0 failures, 0 errors.
* Every schedule ships disabled.

| Path | Contents |
|---|---|
| `App_Azure_Resource_Inventory/` | The app |
| `dist/App_Azure_Resource_Inventory-1.0.0.spl` | Installable package |
| `docs/setup.md` | Install, roles, feed configuration, schedules |
| `docs/operations.md` | How collection works, daily checks, recovery runbook |
| `docs/security.md` | Permissions matrix, input handling, Cloud and Defender notes |
| `docs/limitations.md` | Known limitations and untested conditions |
| `docs/appinspect/` | AppInspect reports for the shipped package |
| `tests/` | Dashboard, end-to-end collector and access-control tests |
| `tools/` | Deterministic package builder and fixture generator |

Build: `python3 tools/build_spl.py`

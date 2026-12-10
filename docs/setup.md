# Setup guide

App: `App_Azure_Resource_Inventory` 1.0.0. Pure SPL, KV Store and Simple XML.
It runs on Splunk Cloud Platform (Victoria) and Splunk Enterprise 9.x.

## 1. Install

* **Splunk Cloud:** install the `.spl` through the Apps page (private app
  upload, which runs AppInspect). No restart is required for search-time
  content. KV Store collections are created automatically.
* **Enterprise:** `splunk install app App_Azure_Resource_Inventory-1.0.0.spl`
  or extract the package into `$SPLUNK_HOME/etc/apps/`. In a search head
  cluster, deploy it from the deployer.

The app does not define indexes, inputs or props. Your Azure Event Hub
add-on (for example the Microsoft Cloud Services add-on or the Splunk Add-on
for Microsoft Azure) must already be indexing the data.

## 2. Roles

| Role | Imports | Purpose |
|---|---|---|
| `azinv_reader` | `user` | Read the dashboards and the inventory collections |
| `azinv_operator` | `azinv_reader` | Plus the Health dashboard, and repair requests (writes `azure_runs`) |
| `azinv_admin` | `azinv_operator` | Plus Configuration: feeds, settings, baseline, promotion and rollback |
| `azinv_collector` | `user`, `schedule_search` | Service account that owns the scheduled searches and writes the collections |

The collector account also needs search access to the Azure feed indexes:
set `srchIndexesAllowed` on that role, or on a role it already imports. Readers do **not** need
access to the raw indexes.

See [security.md](security.md) for the full permissions matrix.

## 3. Configure feeds (Configuration dashboard, `azinv_admin`)

The Configuration dashboard turns form inputs into links to validated
macro searches. Free-form SPL is never accepted. Every value is checked
against an allowlist pattern twice: in the macro `validation`, and again
whenever a feed is read.

```
| `azinv_cfg_add_feed("eh_activity", "azure_activity", "mscs:azure:eventhub", "corp")`
| `azinv_cfg_validate_feeds`
| `azinv_cfg_set_feed_enabled("eh_activity", "1")`
| `azinv_cfg_set("collection_enabled", "1")`
```

* `feed_id` and `boundary`: letters, digits, `_`, `-` (1 to 64 characters).
* `feed_index`: a lower-case index name. Wildcards are not allowed.
* `feed_sourcetype`: a sourcetype name, or `*` to take every sourcetype in that index.
* A **boundary** separates inventories that must never merge (for example
  two unrelated Entra tenants that you onboard separately). Entity keys
  include the boundary.
* `azinv_cfg_validate_feeds` rejects overlapping selections: two feeds
  with the same index and sourcetype, or a `*` feed that shares an index
  with any other feed. Only feeds with `validation=valid` and `enabled=1`
  are scanned.

Optional:

```
| `azinv_cfg_import_baseline`                       (loads lookups/azinv_baseline_template.csv)
| `azinv_cfg_map_subscription("<sub guid>", "<tenant guid>")`
| `azinv_cfg_label("<64-hex entity key>", "owner", "platform team")`
```

### Settings (`azinv_cfg_set`)

| Setting | Default | Meaning |
|---|---|---|
| `collection_enabled` | 0 | Master switch. Workers do nothing while this is 0 |
| `ingest_delay_seconds` | 300 | How far behind real time the incremental lane stays |
| `incremental_max_units` | 4 | Maximum 900-second units per incremental run |
| `backfill_units_per_run` | 4 | Maximum units per backfill run |
| `backfill_days` | 30 | How far back the backfill lane starts |
| `late_tolerance_seconds` | 604800 | How far `_time` may be before `_indextime` (late data). Older events are not scanned |
| `future_tolerance_seconds` | 86400 | How far `_time` may be after `_indextime`. Later events are not scanned |
| `observation_retention_days` | 35 | How long observations are kept before the prune removes them |
| `reporting_horizon_days` | 30 | Window used by the dashboards |
| `default_stale_seconds` | 604800 | Time without a direct observation before coverage becomes `stale` |

## 4. Verify the parser

Run **AzInv - Self-test - Parser** (or `` | `azinv_selftest_parser` ``). It
parses the synthetic fixtures shipped in `lookups/` and compares the result
with the expected output. Every row must be `pass`.

**AzInv - Profile - Feed envelopes** shows envelope sizes and record counts
for the configured feeds. Use it to check that `TRUNCATE` on your source
sourcetype does not cut envelopes. A truncated envelope is counted as
invalid and is never parsed.

## 5. Enable the schedules

Every saved search ships with `enableSched = 0`. Before you enable them:

1. Change the **owner** of every `AzInv - *` saved search to the collector
   service account. Saved searches run with `dispatchAs = owner`.
2. Enable the schedules. The minutes are staggered so that searches do
   not overlap:

| Search | Schedule |
|---|---|
| AzInv - Planner | every 5 minutes, from minute 1 |
| AzInv - Worker - Incremental | :03 :18 :33 :48 |
| AzInv - Worker - Backfill | :08 :13 :23 :28 :38 :43 :53 :58 |
| AzInv - Worker - Repair | :10 :25 :40 :55 |
| AzInv - Summary refresh | :06 :21 :36 :51 |
| AzInv - Coverage refresh | hourly :37 |
| AzInv - Unresolved refresh | hourly :39 |
| AzInv - Lifecycle refresh | daily 02:47 |
| AzInv - Maintenance lock / prune observations / prune history / prune runs / unlock | daily 03:12 / 03:27 / 03:35 / 03:42 / 03:59 |

The **Health - Event window check** search is optional. It shows the event
time range seen in each batch window.

## 6. First run

* The backfill lane starts at `backfill_days` before now and moves forward.
  The incremental lane starts at the cutover point. The two lanes never
  overlap.
* The Health dashboard shows lane positions, failed batches, lock state and
  the last publication.
* Data appears on the dashboards only after the Summary refresh has run once.

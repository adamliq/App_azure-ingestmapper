#!/usr/bin/env python3
"""End-to-end collector test against a disposable Splunk instance.

DESTRUCTIVE: empties every collection of App_Azure_Resource_Inventory.
Never point this at a shared or production stack.

Prerequisites (see tests/README.md):
  * the app installed, an index azure_eh_test, sourcetype azinv:test:eventhub
  * tests/fixtures/envelopes.ndjson indexed once into azure_eh_test
  * AZINV_SPLUNK_PASS set, AZINV_E2E_CONFIRM=yes
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import splunk_rest as sr  # noqa: E402

COLLECTIONS = ["azure_entities", "azure_relationships", "azure_observations", "azure_history",
               "azure_baseline", "azure_coverage", "azure_runs", "azure_unresolved", "azure_config"]
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


def one(q):
    rows = sr.search(q)
    return rows[0] if rows else {}


def active_totals():
    return one("| `azinv_active_observations` | stats sum(records) AS records sum(envelopes) AS envelopes "
               "dc(batch_id) AS batches")


def indexed_window():
    r = one("search index=azure_eh_test earliest=0 latest=+10y | stats min(_indextime) AS lo max(_indextime) AS hi count")
    lo, hi = int(r["lo"]), int(r["hi"])
    return lo - lo % 900, hi - hi % 900 + 900, int(r["count"])


def run_lane(lane):
    sr.search("| `azinv_planner`")
    sr.search(f"`azinv_worker({lane})`")


def main():
    if os.environ.get("AZINV_E2E_CONFIRM") != "yes":
        sys.exit("Set AZINV_E2E_CONFIRM=yes to confirm this is a disposable test instance.")
    sr.wait_kvstore()
    sr.reload_app()
    for c in COLLECTIONS:
        sr.search(f"| makeresults | where false() | outputlookup {c}_lookup")

    # Configuration through the validated macros
    sr.search('| `azinv_cfg_add_feed("eh_test", "azure_eh_test", "*", "default")`')
    sr.search('| `azinv_cfg_set_feed_enabled("eh_test", "1")`')
    sr.search('| `azinv_cfg_set("collection_enabled", 1)`')
    sr.search('| `azinv_cfg_set("backfill_days", 1)`')
    sr.search("| `azinv_cfg_import_baseline`")
    feeds = sr.search('| inputlookup azure_config_lookup where config_type="feed"')
    check("feed approved and valid", feeds and feeds[0]["enabled"] == "1" and feeds[0]["validation"] == "valid")
    try:
        sr.search('| `azinv_cfg_add_feed("x", "abc\\" OR index=*", "*", "d")`')
        check("injection rejected by macro validation", False)
    except sr.SearchError:
        check("injection rejected by macro validation", True)
    sr.search('| `azinv_cfg_add_feed("dup", "azure_eh_test", "azinv:test:eventhub", "default")`')
    v = {r["feed_id"]: r["validation"] for r in sr.search('| inputlookup azure_config_lookup where config_type="feed"')}
    check("overlapping feed selection rejected", v.get("dup", "").startswith("overlap") and v.get("eh_test", "").startswith("overlap"), str(v))
    terms = one("| `azinv_feed_terms`")["search"]
    check("overlapping feeds excluded from collection", "azinv_no_feed_configured" in terms, terms)
    sr.search('| inputlookup azure_config_lookup where config_type="feed" feed_id="dup" | eval enabled="0", validation="removed" | outputlookup append=true key_field=_key azure_config_lookup')
    sr.search('| inputlookup azure_config_lookup where _key="feed:dup" | eval config_type="removed" | outputlookup append=true key_field=_key azure_config_lookup')
    sr.search("| makeresults | `azinv_cfg_validate_feeds_body`")
    terms = one("| `azinv_feed_terms`")["search"]
    check("valid feed restored after overlap removed", "azure_eh_test" in terms, terms)

    # Parser self-test
    res = sr.search("| `azinv_selftest_parser` | stats count BY result")
    counts = {r["result"]: int(r["count"]) for r in res}
    check("parser self-test all pass", counts.get("FAIL", 0) == 0 and counts.get("pass", 0) >= 31, str(counts))

    lo, hi, n_env = indexed_window()

    # 1. First publication through the repair lane
    sr.search(f'| `azinv_cfg_request_repair({lo}, {hi}, "replace")`')
    run_lane("repair")
    t1 = active_totals()
    check("all indexed envelopes published once", int(t1.get("envelopes", 0)) == n_env, str(t1))
    runs = sr.search('| inputlookup azure_runs_lookup where record_type="run" | where batches>0')
    rec_ok = all(r["records"] == r["records_expected"] and r["envelopes"] == r["envelopes_expected"] for r in runs)
    check("expanded records reconcile with classified + unresolved", rec_ok and runs and
          int(runs[0]["records"]) == int(runs[0]["classified"]) + int(runs[0]["unresolved"]),
          str([(r["records"], r["classified"], r["unresolved"]) for r in runs]))

    # 2. Replay of the same interval: counts unchanged
    sr.search(f'| `azinv_cfg_request_repair({lo}, {hi}, "replace")`')
    run_lane("repair")
    t2 = active_totals()
    check("replay does not add to totals", t1 == t2, f"{t1} vs {t2}")
    gens = one('| inputlookup azure_runs_lookup where record_type="batch" | stats values(previous_generation) AS p values(active_generation) AS a')
    check("replay switched generation and kept previous for rollback", gens.get("p") and gens.get("a") and gens["p"] != gens["a"])

    # 3. Crash after staging: stage a generation without publishing
    sr.search(f'| `azinv_cfg_request_repair({lo}, {hi}, "replace")`')
    sr.search("| `azinv_planner`")
    staged = ("search [| `azinv_feed_terms`] [| `azinv_plan_terms(repair)`] "
              "| eval azinv_ps=[| `azinv_plan_value(repair, plan_start)`], azinv_pe=[| `azinv_plan_value(repair, plan_end)`] "
              "| where _indextime>=azinv_ps AND _indextime<azinv_pe | `azinv_assign_feed` "
              "| eval azinv_unit=floor(_indextime / 900) * 900 "
              "| eval azinv_batch_id=sha256(\"[\" . `azinv_json_str(boundary)` . \",\" . `azinv_json_str(feed_id)` . \",\" . azinv_unit . \",\" . (azinv_unit + 900) . \"]\") "
              "| `azinv_envelope_prepare` | eventstats count AS azinv_env_total sum(azinv_rec_n) AS azinv_rec_expected BY azinv_batch_id "
              "| `azinv_envelope_expand` | `azinv_parse_records` | addinfo | eval azinv_generation=substr(sha256(info_sid), 1, 16) "
              "| eval azinv_target_key=if(isnotnull(azinv_target_c), `azinv_entity_key(boundary, azinv_target_kind, azinv_target_c)`, \"-\") "
              "| `azinv_stage_observations` | stats count")
    sr.search(staged)
    t3 = active_totals()
    check("crash after staging leaves previous data visible and unchanged", t3 == t1, f"{t3}")
    sr.search("`azinv_worker(repair)`")
    t4 = active_totals()
    check("recovery replay converges to clean-run totals", t4 == t1, f"{t4}")

    # 4. Shadow rebuild, promotion and rollback
    sr.search(f'| `azinv_cfg_request_repair({lo}, {hi}, "shadow")`')
    run_lane("repair")
    before = one('| inputlookup azure_runs_lookup where record_type="batch" | stats values(active_generation) AS a values(shadow_generation) AS s')
    check("rebuild stages a shadow generation without switching readers", before.get("s") and before["s"] != before.get("a"))
    check("readers unaffected by shadow rebuild", active_totals() == t1)
    sr.search("| `azinv_cfg_promote_shadow`")
    after = one('| inputlookup azure_runs_lookup where record_type="batch" | stats values(active_generation) AS a')
    check("promotion switches readers to shadow generation", after.get("a") == before.get("s"))
    check("totals equal after promotion", active_totals() == t1)
    sr.search("| `azinv_cfg_rollback_generation`")
    rb = one('| inputlookup azure_runs_lookup where record_type="batch" | stats values(active_generation) AS a')
    check("rollback restores previous generation", rb.get("a") == before.get("a"))
    check("totals equal after rollback", active_totals() == t1)

    # 5. Summary, coverage, unresolved and lifecycle
    sr.search("| `azinv_summary_refresh`")
    ents = sr.search("| inputlookup azure_entities_lookup | table kind canonical_id type primary_role direct id_spellings")
    by_id = {e["canonical_id"]: e for e in ents}
    sub1 = "/subscriptions/11111111-1111-4111-8111-111111111111"
    db = sub1 + "/resourcegroups/rg-data/providers/microsoft.sql/servers/sql01/databases/orders"
    server = sub1 + "/resourcegroups/rg-data/providers/microsoft.sql/servers/sql01"
    kv1 = sub1 + "/resourcegroups/rg-data/providers/microsoft.keyvault/vaults/kv1"
    kv1b = "/subscriptions/22222222-2222-4222-8222-222222222222/resourcegroups/rg-data/providers/microsoft.keyvault/vaults/kv1"
    ext = server + "/providers/microsoft.insights/diagnosticsettings/ds1"
    vm1 = sub1 + "/resourcegroups/rg-app/providers/microsoft.compute/virtualmachines/vm1"
    web1 = sub1 + "/resourcegroups/rg-app/providers/microsoft.web/sites/web1"
    check("SQL database is a direct emitter with full type", by_id.get(db, {}).get("type") == "Microsoft.Sql/servers/databases" and by_id[db]["primary_role"] == "emitter")
    check("SQL server exists as inferred ancestor", by_id.get(server, {}).get("primary_role") == "inferred" and by_id[server]["direct"] == "0")
    dbc = one(f'| `azinv_active_observations` | where target_id="{db}" AND evidence_role="emitter" | stats sum(records) AS n')
    check("one database diagnostic increments the database count once", dbc.get("n") == "1", str(dbc))
    srv = one(f'| `azinv_active_observations` | where target_id="{server}" | stats sum(records) AS n')
    check("server has no direct count from the database record", not srv.get("n"), str(srv))
    check("extension resource parsed with its own type", by_id.get(ext, {}).get("type") == "Microsoft.Insights/diagnosticSettings")
    edge = one(f'| inputlookup azure_relationships_lookup where predicate="extension_of" source_id="{ext}" | table target_id')
    check("extension_of edge points at the scope resource", edge.get("target_id") == server)
    check("case variants reconcile to one entity", int(by_id.get(kv1, {}).get("id_spellings", "0")) >= 2)
    check("identical names in other subscriptions stay distinct", kv1b in by_id and kv1 in by_id)
    check("Defender reference is discoverable with zero direct diagnostics", by_id.get(vm1, {}).get("primary_role") == "referenced")
    act = one(f'| `azinv_active_observations` | where target_id="{web1}" | stats values(evidence_role) AS roles')
    check("Activity target discoverable separately from diagnostics", "activity_target" in str(act.get("roles")))
    owned = sr.search('| inputlookup azure_relationships_lookup where predicate="owned_by"')
    cand = sr.search('| inputlookup azure_relationships_lookup where predicate="candidate_owner"')
    check("no ownership edge without curated mapping", not owned)
    check("conflicting tenant candidates both retained", len(cand) == 2)
    guest = sr.search('| inputlookup azure_entities_lookup where kind="tenant"')
    check("guest home tenant is not merged into the directory tenant", len(guest) == 1, str([g["canonical_id"] for g in guest]))

    sr.search("| `azinv_unresolved_refresh`")
    un = one("| inputlookup azure_unresolved_lookup | stats sum(records) AS n dc(reason) AS reasons")
    run = one('| inputlookup azure_runs_lookup where record_type="run" | where batches>0 | head 1')
    check("unresolved reasons reconcile with run counts", int(un.get("n", 0)) == int(run.get("unresolved", -1)) + int(run.get("envelope_failures", -1)), f"{un} {run.get('unresolved')} {run.get('envelope_failures')}")

    sr.search("| `azinv_lifecycle_refresh`")
    nsg = one('| inputlookup azure_history_lookup where record_type="state" | where like(target_id, "%networksecuritygroups/nsg1") | table lifecycle_state failed_deletes deleted_at')
    check("failed delete keeps asset, successful delete tombstones it", nsg.get("lifecycle_state") == "deleted" and nsg.get("failed_deletes") == "1", str(nsg))
    check("late pre-delete write does not revive", nsg.get("lifecycle_state") != "reappeared_after_delete")

    sr.search("| `azinv_coverage_refresh`")
    cov = sr.search("| inputlookup azure_coverage_lookup | stats count BY state reason")
    states = {(c["state"], c["reason"]) for c in cov}
    check("missing baseline reported as unknown", ("unknown", "missing_baseline") in states)
    check("no never_observed claim while scan history is incomplete", not any(s == "never_observed" for s, _ in states), str(states))
    fut = one(f'| inputlookup azure_coverage_lookup where canonical_id="{kv1}" category="AuditEvent" | table state last_direct')
    check("future-dated record does not count as recent evidence", fut.get("last_direct") and int(fut["last_direct"]) < time.time() + 86400 * 2, str(fut))

    # 6. Maintenance lock blocks lane advance
    sr.search("| `azinv_maintenance_lock`")
    sr.search(f'| `azinv_cfg_request_repair({lo}, {hi}, "replace")`')
    sr.search("| `azinv_planner`")
    lane_before = one('| inputlookup azure_runs_lookup where _key="lane:repair"')
    sr.search("`azinv_worker(repair)`")
    lane_after = one('| inputlookup azure_runs_lookup where _key="lane:repair"')
    check("locked worker does not advance or publish", lane_after.get("updated_at") == lane_before.get("updated_at") and active_totals() == t1)
    po = one("| `azinv_maintenance_prune_observations`")
    ph = one("| `azinv_maintenance_prune_history`")
    pr = one("| `azinv_maintenance_prune_runs`")
    check("prune keeps active rows and releases the lock", int(po.get("observations_kept", 0)) > 0 and
          int(ph.get("history_kept", 0)) > 0 and int(pr.get("runs_kept", 0)) > 0 and
          one('| inputlookup azure_runs_lookup where _key="lane:maintenance"').get("status") == "unlocked", f"{po} {ph} {pr}")
    stale = one("| inputlookup azure_observations_lookup | lookup azure_runs_lookup _key AS batch_id OUTPUT active_generation "
                "previous_generation shadow_generation | where generation!=active_generation AND generation!=previous_generation "
                "AND (isnull(shadow_generation) OR generation!=shadow_generation) AND staged_at < time() - 86400 | stats count")
    check("prune leaves no expired unpublished generations", stale.get("count") == "0", str(stale))
    check("totals unchanged after prune", active_totals() == t1)

    # 7. Incremental lane picks up the same units without double counting
    sr.search('| `azinv_cfg_set("ingest_delay_seconds", 0)`')
    for _ in range(4):
        run_lane("incremental")
    check("incremental replay of published units keeps totals", active_totals() == t1)

    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

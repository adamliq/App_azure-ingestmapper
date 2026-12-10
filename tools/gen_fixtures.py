#!/usr/bin/env python3
"""Generate synthetic Event Hub envelopes and expected parser results.

All identifiers are synthetic. Output:
  App_Azure_Resource_Inventory/lookups/azinv_fixture_envelopes.csv
  App_Azure_Resource_Inventory/lookups/azinv_fixture_expected.csv
  tests/fixtures/envelopes.ndjson   (one envelope per line, for indexing)

Run from the repository root:  python3 tools/gen_fixtures.py
"""
import csv
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "App_Azure_Resource_Inventory")

SUB1 = "11111111-1111-4111-8111-111111111111"
SUB2 = "22222222-2222-4222-8222-222222222222"
TEN1 = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
TEN2 = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
TEN3 = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"

T0 = "2026-11-02T10:00:00.1234567Z"
T1 = "2026-11-02T10:05:00Z"
T2 = "2026-11-02T10:10:00.000+00:00"
T_LATE = "2026-11-01T09:00:00Z"

RG_DATA = f"/subscriptions/{SUB1}/resourceGroups/rg-data"
RG_APP = f"/subscriptions/{SUB1}/resourceGroups/rg-app"
KV1 = f"{RG_DATA}/providers/Microsoft.KeyVault/vaults/kv1"
NSG1 = f"{RG_DATA}/providers/Microsoft.Network/networkSecurityGroups/nsg1"
SQL = f"{RG_DATA}/providers/Microsoft.Sql/servers/sql01"
DB = f"{SQL}/databases/orders"
WEB1 = f"{RG_APP}/providers/Microsoft.Web/sites/web1"
VM1 = f"{RG_APP}/providers/Microsoft.Compute/virtualMachines/vm1"
STG_BLOB = f"{RG_APP}/providers/Microsoft.Storage/storageAccounts/stg1/blobServices/default"


def diag(rid, category, t=T0, op="Microsoft.Generic/operation/read", **extra):
    rec = {"time": t, "resourceId": rid, "category": category, "operationName": op}
    rec.update(extra)
    return rec


def activity(rid, op, result, t=T1, corr="corr-1", **extra):
    rec = {"time": t, "resourceId": rid, "operationName": op, "category": "Administrative",
           "resultType": result, "resultSignature": "Succeeded.OK" if result == "Success" else "Failed",
           "correlationId": corr, "level": "Information", "location": "global"}
    rec.update(extra)
    return rec


# Each fixture: id, test case, raw envelope (string), expected rows
# Expected row: (rec_ord, outcome, reason, family, role, target_canonical, target_type)
FIXTURES = []


def add(fid, case, raw, expected):
    FIXTURES.append((fid, case, raw if isinstance(raw, str) else json.dumps(raw, separators=(",", ":")), expected))


low = str.lower

# 1. One envelope with two resources and different categories
add("F01", "two_resources_one_envelope",
    {"records": [diag(KV1, "AuditEvent", location="East US"), diag(NSG1, "NetworkSecurityGroupEvent")]},
    [(1, "classified", "-", "diagnostic", "emitter", low(KV1), "Microsoft.KeyVault/vaults"),
     (2, "classified", "-", "diagnostic", "emitter", low(NSG1), "Microsoft.Network/networkSecurityGroups")])

# 2. SQL child and extension resource
add("F02", "sql_child_and_extension",
    {"records": [diag(DB, "SQLSecurityAuditEvents"),
                 activity(SQL + "/providers/Microsoft.Insights/diagnosticSettings/ds1",
                          "Microsoft.Insights/diagnosticSettings/write", "Success")]},
    [(1, "classified", "-", "diagnostic", "emitter", low(DB), "Microsoft.Sql/servers/databases"),
     (2, "classified", "-", "activity", "activity_target",
      low(SQL + "/providers/Microsoft.Insights/diagnosticSettings/ds1"), "Microsoft.Insights/diagnosticSettings")])

# 3. Case variants and identical names across subscriptions
add("F03", "case_variants_and_same_names",
    {"records": [diag(KV1.upper().replace(SUB1.upper(), SUB1), "AuditEvent", t=T1),
                 diag(f"/subscriptions/{SUB2}/resourceGroups/rg-data/providers/Microsoft.KeyVault/vaults/kv1/", "AuditEvent")]},
    [(1, "classified", "-", "diagnostic", "emitter", low(KV1), "MICROSOFT.KEYVAULT/VAULTS"),
     (2, "classified", "-", "diagnostic", "emitter",
      low(f"/subscriptions/{SUB2}/resourceGroups/rg-data/providers/Microsoft.KeyVault/vaults/kv1"), "Microsoft.KeyVault/vaults")])

# 4. Guest sign-in, missing tenant and conflicting tenant candidates
add("F04", "guest_signin_missing_tenant_conflict",
    {"records": [
        {"time": T0, "resourceId": f"/tenants/{TEN1}/providers/Microsoft.aadiam", "category": "SignInLogs",
         "operationName": "Sign-in activity", "tenantId": TEN1,
         "properties": {"homeTenantId": TEN2, "resourceTenantId": TEN1, "appId": "00000003-0000-0000-c000-000000000000"}},
        {"time": T0, "category": "AuditLogs", "operationName": "Add member to group"},
        diag(KV1, "AuditEvent", tenantId=TEN1),
        diag(KV1, "AuditEvent", tenantId=TEN3)]},
    [(1, "classified", "-", "entra", "directory", f"/tenants/{TEN1}", "Microsoft.Directory/tenants"),
     (2, "unresolved", "directory_no_tenant", "entra", "directory", "", ""),
     (3, "classified", "-", "diagnostic", "emitter", low(KV1), "Microsoft.KeyVault/vaults"),
     (4, "classified", "-", "diagnostic", "emitter", low(KV1), "Microsoft.KeyVault/vaults")])

# 5. Activity-only target (resource and group scope) and Defender reference
add("F05", "activity_only_and_defender_reference",
    {"records": [activity(WEB1, "Microsoft.Web/sites/write", "Success", corr="corr-web"),
                 activity(RG_APP, "Microsoft.Resources/subscriptions/resourceGroups/write", "Success", corr="corr-rg"),
                 {"id": VM1 + "/providers/Microsoft.Security/assessments/4fb67663-9ab9-475d-b026-8c544cced439",
                  "name": "4fb67663-9ab9-475d-b026-8c544cced439", "type": "Microsoft.Security/assessments",
                  "properties": {"status": {"code": "Unhealthy"}, "timeGenerated": T0}}]},
    [(1, "classified", "-", "activity", "activity_target", low(WEB1), "Microsoft.Web/sites"),
     (2, "classified", "-", "activity", "activity_target", low(RG_APP), "Microsoft.Resources/resourceGroups"),
     (3, "classified", "-", "defender", "referenced", low(VM1), "Microsoft.Compute/virtualMachines")])

# 6. Empty array, malformed ARM path and malformed JSON
add("F06a", "empty_array", {"records": []}, [(1, "envelope_failure", "envelope_empty_array", "none", "-", "", "")])
add("F06b", "malformed_arm",
    {"records": [diag(SQL.rsplit("/", 1)[0], "Errors"),
                 diag(f"/subscriptions/not-a-guid/resourceGroups/rg/providers/Microsoft.Web/sites/x", "AppServiceHTTPLogs"),
                 "just a string",
                 diag("subscriptions/" + SUB1, "Errors"),
                 {"time": T0, "category": "Errors", "operationName": "x"},
                 diag(KV1, "AuditEvent")]},
    [(1, "unresolved", "incomplete_tail", "diagnostic", "emitter", "", ""),
     (2, "unresolved", "invalid_subscription_guid", "diagnostic", "emitter", "", ""),
     (3, "unresolved", "invalid_record", "none", "-", "", ""),
     (4, "unresolved", "not_arm", "diagnostic", "emitter", "", ""),
     (5, "unresolved", "no_arm_candidate", "unknown", "candidate", "", ""),
     (6, "classified", "-", "diagnostic", "emitter", low(KV1), "Microsoft.KeyVault/vaults")])
add("F06c", "malformed_json", '{"records":[{"time":"' + T0 + '","resourceId":"' + KV1 + '"', [(1, "envelope_failure", "envelope_invalid_json", "none", "-", "", "")])
add("F06d", "unsupported_wrapper", {"body": json.dumps({"records": [diag(KV1, "AuditEvent")]})},
    [(1, "envelope_failure", "envelope_unsupported_wrapper", "none", "-", "", "")])

# 7. Metrics, Log Analytics export, single record and top-level array envelopes
add("F07", "metrics_and_single_record",
    {"count": 4, "total": 10.0, "minimum": 1.0, "maximum": 5.0, "average": 2.5, "resourceId": STG_BLOB,
     "time": T0, "metricName": "Transactions", "timeGrain": "PT1M"},
    [(1, "classified", "-", "diagnostic", "emitter", low(STG_BLOB), "Microsoft.Storage/storageAccounts/blobServices")])
add("F08", "la_export_top_array",
    [{"TimeGenerated": T2, "_ResourceId": low(WEB1), "Type": "AppServiceHTTPLogs", "TenantId": TEN1}],
    [(1, "classified", "-", "diagnostic", "emitter", low(WEB1), "microsoft.web/sites")])

# 9. Lifecycle: failed delete, successful delete and a late historical write
add("F09", "lifecycle_delete",
    {"records": [activity(NSG1, "Microsoft.Network/networkSecurityGroups/delete", "Failure", t="2026-11-02T11:00:00Z", corr="corr-del1"),
                 activity(NSG1, "Microsoft.Network/networkSecurityGroups/delete", "Success", t="2026-11-02T11:30:00Z", corr="corr-del2"),
                 activity(NSG1, "Microsoft.Network/networkSecurityGroups/write", "Success", t=T_LATE, corr="corr-old")]},
    [(1, "classified", "-", "activity", "activity_target", low(NSG1), "Microsoft.Network/networkSecurityGroups"),
     (2, "classified", "-", "activity", "activity_target", low(NSG1), "Microsoft.Network/networkSecurityGroups"),
     (3, "classified", "-", "activity", "activity_target", low(NSG1), "Microsoft.Network/networkSecurityGroups")])

# 10. Management group, subscription scope activity and timestamps
add("F10", "scopes_and_timestamps",
    {"records": [activity("/providers/Microsoft.Management/managementGroups/mg-root", "Microsoft.Management/managementGroups/write", "Success"),
                 activity(f"/subscriptions/{SUB2}", "Microsoft.Resources/subscriptions/write", "Success"),
                 diag(KV1, "AuditEvent", t="2099-01-01T00:00:00Z"),
                 diag(KV1, "AuditEvent", t="not a time")]},
    [(1, "classified", "-", "activity", "activity_target", "/providers/microsoft.management/managementgroups/mg-root", "Microsoft.Management/managementGroups"),
     (2, "classified", "-", "activity", "activity_target", f"/subscriptions/{SUB2}", "Microsoft.Resources/subscriptions"),
     (3, "classified", "-", "diagnostic", "emitter", low(KV1), "Microsoft.KeyVault/vaults"),
     (4, "classified", "-", "diagnostic", "emitter", low(KV1), "Microsoft.KeyVault/vaults")])


def main():
    os.makedirs(os.path.join(ROOT, "tests", "fixtures"), exist_ok=True)
    env_path = os.path.join(APP, "lookups", "azinv_fixture_envelopes.csv")
    exp_path = os.path.join(APP, "lookups", "azinv_fixture_expected.csv")
    with open(env_path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["fixture_id", "test_case", "raw"])
        for fid, case, raw, _ in FIXTURES:
            w.writerow([fid, case, raw])
    with open(exp_path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["fixture_id", "rec_ord", "outcome", "reason", "family", "role", "target_id", "target_type"])
        for fid, _, _, exp in FIXTURES:
            for row in exp:
                w.writerow([fid] + list(row))
    with open(os.path.join(ROOT, "tests", "fixtures", "envelopes.ndjson"), "w") as f:
        for fid, case, raw, _ in FIXTURES:
            f.write(raw.replace("\n", " ") + "\n")
    print(f"wrote {len(FIXTURES)} fixtures")


if __name__ == "__main__":
    main()

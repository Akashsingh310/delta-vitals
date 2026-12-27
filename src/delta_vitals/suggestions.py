"""Suggested SQL for findings. Returned as text and never executed."""
from typing import Dict, List, Set


def suggest_sql(codes: Set[str], quoted: str) -> List[Dict[str, str]]:
    """SQL to review for the given finding codes. `quoted` is a backtick-quoted table name."""
    out = []
    if codes & {"SMALL_FILE_SIGNAL", "CLUSTERING_NOT_MAINTAINED"}:
        out.append({"sql": f"OPTIMIZE {quoted};",
                    "note": "Uses compute. Check whether predictive optimization already runs."})
    if "FREQUENT_SMALL_WRITES" in codes:
        out.append({"sql": f"ALTER TABLE {quoted} SET TBLPROPERTIES "
                           "('delta.autoOptimize.optimizeWrite' = 'true');",
                    "note": "Changes a table property. Test write latency first."})
    if "VACUUM_RECOMMENDED" in codes:
        out.append({"sql": f"VACUUM {quoted} DRY RUN;",
                    "note": "Only lists files. Without DRY RUN, VACUUM deletes them permanently "
                            "and older versions can no longer be read."})
    if "SHORT_VACUUM_RETENTION" in codes:
        out.append({"sql": f"ALTER TABLE {quoted} SET TBLPROPERTIES "
                           "('delta.deletedFileRetentionDuration' = 'interval 7 days');",
                    "note": "Skip this if the short retention is intended."})
    if "LIQUID_CLUSTERING_CANDIDATE" in codes:
        out.append({"sql": f"ALTER TABLE {quoted} CLUSTER BY (<columns>);",
                    "note": "Replace <columns> with columns your queries filter on. Check that "
                            "every client supports liquid clustering."})
    if "DELETION_VECTORS_OFF" in codes:
        out.append({"sql": f"ALTER TABLE {quoted} SET TBLPROPERTIES "
                           "('delta.enableDeletionVectors' = 'true');",
                    "note": "Upgrades the table protocol. Check that every client supports it."})
    return out

ORDER = {"HIGH": 0, "WARNING": 1, "INFO": 2}


def human_bytes(value):
    if value is None:
        return "unknown"
    amount = float(value)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if amount < 1024:
            return f"{amount:.1f} {unit}"
        amount /= 1024
    return f"{amount:.1f} TiB"


def _liquid(table):
    if table.clustering_columns:
        return f"Yes ({', '.join(table.clustering_columns)})"
    return {"no": "No", "enabled_no_keys": "Enabled, but no clustering columns are set"}.get(
        table.liquid_clustering, "unknown (not reported by this runtime)")


def _maintenance(table):
    """Z-order, OPTIMIZE and VACUUM rows. Absence only covers the commits that were inspected."""
    if table.commits_inspected is None:
        missing = "unknown (table history not available)"
    else:
        missing = f"Not found in the last {table.commits_inspected} commits"
    zorder = optimize = missing
    if table.zorder_columns:
        zorder = f"Yes ({', '.join(table.zorder_columns)}), last run {table.last_zorder}"
    if table.last_optimize:
        optimize = table.last_optimize["timestamp"]
        if table.last_optimize["auto"]:
            optimize += " (auto compaction)"
    return [("Z-order", zorder), ("Last OPTIMIZE", optimize),
            ("Last VACUUM", table.last_vacuum or missing)]


def metrics(table):
    rows = [("Format", table.format), ("Size", human_bytes(table.table_size_bytes)),
            ("Files", "unknown" if table.num_files is None else f"{table.num_files:,}"),
            ("Average file", human_bytes(table.average_file_size_bytes)),
            ("Partitioned by", ", ".join(table.partition_columns) or "(none)"),
            ("Liquid clustering", _liquid(table)), *_maintenance(table)]
    dist = table.file_distribution
    if dist:
        sizes = " / ".join(human_bytes(dist[k]) for k in
                           ("minFileSize", "p25FileSize", "p50FileSize", "p75FileSize",
                            "maxFileSize"))
        rows.append((f"min/p25/p50/p75/max (OPTIMIZE {dist['as_of']})", sizes))
    return rows


def ordered(findings):
    return sorted(findings, key=lambda f: ORDER.get(f.severity, 3))

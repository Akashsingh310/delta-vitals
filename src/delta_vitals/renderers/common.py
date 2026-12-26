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


def metrics(table):
    rows = [("Format", table.format), ("Size", human_bytes(table.table_size_bytes)),
            ("Files", "unknown" if table.num_files is None else f"{table.num_files:,}"),
            ("Average file", human_bytes(table.average_file_size_bytes)),
            ("Partitioned by", ", ".join(table.partition_columns) or "(none)"),
            ("Clustered by", ", ".join(table.clustering_columns) or "(none)")]
    dist = table.file_distribution
    if dist:
        sizes = " / ".join(human_bytes(dist[k]) for k in
                           ("minFileSize", "p25FileSize", "p50FileSize", "p75FileSize",
                            "maxFileSize"))
        rows.append((f"min/p25/p50/p75/max (OPTIMIZE {dist['as_of']})", sizes))
    return rows


def ordered(findings):
    return sorted(findings, key=lambda f: ORDER.get(f.severity, 3))

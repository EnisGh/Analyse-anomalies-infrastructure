from state import PipelineState

# Paliers de chaque métrique, du plus grave au moins grave.
SEVERITY_THRESHOLDS = {
    "cpu_usage": [(90, "high"), (80, "medium"), (70, "low")],
    "memory_usage": [(90, "high"), (85, "medium"), (75, "low")],
    "latency_ms": [(300, "high"), (250, "medium"), (200, "low")],
    "error_rate": [(0.10, "high"), (0.08, "medium"), (0.05, "low")],
    "disk_usage": [(90, "high"), (85, "medium"), (75, "low")],
    "io_wait": [(10, "high"), (8, "medium"), (5, "low")],
    "temperature_celsius": [(85, "high"), (80, "medium"), (70, "low")],
}


# Rassemble les anomalies des métriques et des services.
def detect_anomalies(state: PipelineState) -> PipelineState:
    records = state["records"]
    anomalies = _detect_metric_anomalies(records)
    anomalies += _detect_service_outages(records)
    return {"anomalies": anomalies}


# Signale chaque métrique dont le pic dépasse un palier.
def _detect_metric_anomalies(records: list[dict]) -> list[dict]:
    anomalies = []
    for metric, thresholds in SEVERITY_THRESHOLDS.items():
        values = [record[metric] for record in records]
        peak = max(values)
        for threshold, severity in thresholds:
            if peak > threshold:
                exceeding_count = sum(value > threshold for value in values)
                anomalies.append({
                    "metric": metric,
                    "value": peak,
                    "threshold": threshold,
                    "severity": severity,
                    "description": (
                        f"Pic de {metric} à {peak} (seuil {threshold}) ; "
                        f"{exceeding_count} mesures sur {len(records)} "
                        f"au-dessus du seuil."
                    ),
                })
                break
    return anomalies


# Signale chaque service passé hors ligne ou dégradé au moins une fois.
def _detect_service_outages(records: list[dict]) -> list[dict]:
    anomalies = []
    for service_name in records[-1]["service_status"]:
        statuses = [record["service_status"][service_name]
                    for record in records]
        offline_count = statuses.count("offline")
        degraded_count = statuses.count("degraded")
        if offline_count + degraded_count == 0:
            continue
        anomalies.append({
            "metric": f"{service_name}_status",
            "value": offline_count + degraded_count,
            "threshold": 0,
            "severity": "high" if offline_count else "medium",
            "description": (
                f"{service_name} : {offline_count} mesures hors ligne et "
                f"{degraded_count} dégradées sur {len(records)}."
            ),
        })
    return anomalies

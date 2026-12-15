from statistics import mean

from state import PipelineState


# Calcule les indicateurs globaux et le statut courant des services.
def analyze_records(state: PipelineState) -> PipelineState:
    records = state["records"]
    last_record = records[-1]

    insights = {
        "average_latency_ms": round(
            mean(record["latency_ms"] for record in records), 2
        ),
        "max_cpu_usage": max(record["cpu_usage"] for record in records),
        "max_memory_usage": max(record["memory_usage"] for record in records),
        "error_rate": round(
            mean(record["error_rate"] for record in records), 4
        ),
        "uptime_seconds": last_record["uptime_seconds"],
    }

    service_status_summary = {"online": [], "degraded": [], "offline": []}
    for service_name, status in last_record["service_status"].items():
        service_status_summary[status].append(service_name)

    return {
        "insights": insights,
        "service_status_summary": service_status_summary,
    }

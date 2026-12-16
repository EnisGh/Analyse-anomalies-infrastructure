from typing import TypedDict


# Données qui circulent d'un nœud à l'autre du graphe.
class PipelineState(TypedDict, total=False):
    log_file_path: str
    report_file_path: str
    records: list[dict]
    insights: dict
    service_status_summary: dict[str, list[str]]
    anomalies: list[dict]
    recommendations: list[dict]
    report: dict

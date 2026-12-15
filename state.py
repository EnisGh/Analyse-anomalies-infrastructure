from typing import TypedDict


# Données qui circulent d'un nœud à l'autre du graphe.
class PipelineState(TypedDict, total=False):
    log_file_path: str  # fichier de logs JSON à analyser (entrée)
    report_file_path: str  # fichier où écrire le rapport (entrée)
    records: list[dict]  # mesures triées, produites par l'ingestion
    insights: dict  # indicateurs globaux, produits par l'analyse
    service_status_summary: dict[str, list[str]]  # statut courant
    anomalies: list[dict]  # dépassements de seuils et pannes de services
    recommendations: list[dict]  # actions proposées pour les anomalies
    report: dict  # rapport final validé, produit par la génération

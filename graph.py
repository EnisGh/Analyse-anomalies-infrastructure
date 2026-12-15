# LangGraph rend l'enchaînement des étapes explicite : chaque nœud est une
# fonction qui lit l'état et renvoie ce qu'elle produit.
# ingestion → analyse → detection_anomalies → recommandation →
# generation_rapport.

from langgraph.graph import END, START, StateGraph

from nodes.analysis import analyze_records
from nodes.anomaly_detection import detect_anomalies
from nodes.ingestion import ingest_logs
from nodes.recommendation import recommend_actions
from nodes.report_generation import generate_report
from state import PipelineState


# Assemble le graphe ; appel :
# invoke({"log_file_path": ..., "report_file_path": ...}).
def build_graph():
    graph_builder = StateGraph(PipelineState)
    graph_builder.add_node("ingestion", ingest_logs)
    graph_builder.add_node("analyse", analyze_records)
    graph_builder.add_node("detection_anomalies", detect_anomalies)
    graph_builder.add_node("recommandation", recommend_actions)
    graph_builder.add_node("generation_rapport", generate_report)
    graph_builder.add_edge(START, "ingestion")
    graph_builder.add_edge("ingestion", "analyse")
    graph_builder.add_edge("analyse", "detection_anomalies")
    graph_builder.add_edge("detection_anomalies", "recommandation")
    graph_builder.add_edge("recommandation", "generation_rapport")
    graph_builder.add_edge("generation_rapport", END)
    return graph_builder.compile()

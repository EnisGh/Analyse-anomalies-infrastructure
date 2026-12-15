import json
from datetime import datetime, timezone

from state import PipelineState


# Assemble le rapport final et l'écrit en JSON.
def generate_report(state: PipelineState) -> PipelineState:
    report = {
        "timestamp": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        "insights": state["insights"],
        "anomalies": state["anomalies"],
        "recommendations": state["recommendations"],
        "service_status_summary": state["service_status_summary"],
    }
    with open(state["report_file_path"], "w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)
    return {"report": report}

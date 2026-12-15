import json

from state import PipelineState


def ingest_logs(state: PipelineState) -> PipelineState:

    with open(state["log_file_path"], encoding="utf-8") as log_file:
        records = json.load(log_file)
    records.sort(key=lambda record: record["timestamp"])
    return {"records": records}

from dotenv import load_dotenv

from graph import build_graph

LOG_FILE_PATH = "data/rapport.json"
REPORT_FILE_PATH = "rapport_recommandations.json"


# Charge le .env, lance le pipeline et résume le rapport produit.
def main() -> None:
    load_dotenv()
    report = build_graph().invoke({
        "log_file_path": LOG_FILE_PATH,
        "report_file_path": REPORT_FILE_PATH,
    })["report"]
    print(
        f"Rapport écrit dans {REPORT_FILE_PATH} : "
        f"{len(report['anomalies'])} anomalies, "
        f"{len(report['recommendations'])} recommandations."
    )


if __name__ == "__main__":
    main()

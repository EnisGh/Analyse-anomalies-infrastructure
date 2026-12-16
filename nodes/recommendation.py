import json
import logging
from pathlib import Path
from typing import Any

from langchain_core.prompts import PromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel

from state import PipelineState

logger = logging.getLogger(__name__)


PROMPT_PATH = Path(__file__).parent.parent / "prompts" / "recommendation.txt"

PRIMARY_MODEL = "gemini-3.5-flash-lite"
BACKUP_MODEL = "gemini-3.1-flash-lite"


RECOMMENDATION_RULES = {
    "cpu_usage": {
        "action": "Activer la mise à l'échelle horizontale automatique",
        "target": "server",
        "parameters": {
            "scale_out_cpu_threshold_percent": 70,
            "min_instances": 2,
            "max_instances": 4,
        },
        "benefit_estimate": (
            "Pics de CPU ramenés sous 70 % pendant les épisodes de charge"
        ),
    },
    "memory_usage": {
        "action": "Augmenter la mémoire allouée au serveur",
        "target": "server",
        "parameters": {"memory_increase_percent": 25},
        "benefit_estimate": (
            "Utilisation mémoire maintenue sous 75 %, sans recours au swap"
        ),
    },
    "latency_ms": {
        "action": "Répartir les requêtes entre les instances",
        "target": "load_balancer",
        "parameters": {
            "algorithm": "least_connections",
            "target_latency_ms": 200,
        },
        "benefit_estimate": (
            "Latence de pointe réduite d'environ 40 %, sous 200 ms"
        ),
    },
    "error_rate": {
        "action": "Ajouter des nouvelles tentatives et un disjoncteur",
        "target": "api_gateway",
        "parameters": {
            "max_retries": 3,
            "backoff": "exponential",
            "circuit_breaker_error_rate": 0.05,
        },
        "benefit_estimate": (
            "Taux d'erreur ramené vers 0,02, le niveau habituel"
        ),
    },
    "disk_usage": {
        "action": "Purger les logs anciens et agrandir le volume",
        "target": "server",
        "parameters": {
            "log_retention_days": 7,
            "volume_increase_percent": 20,
        },
        "benefit_estimate": "Occupation du disque maintenue sous 75 %",
    },
    "io_wait": {
        "action": "Passer le stockage sur SSD à IOPS provisionnées",
        "target": "storage",
        "parameters": {"storage_type": "ssd", "provisioned_iops": 3000},
        "benefit_estimate": "Attente d'entrées-sorties ramenée sous 5 %",
    },
    "temperature_celsius": {
        "action": "Contrôler le refroidissement du serveur",
        "target": "server_hardware",
        "parameters": {"max_temperature_celsius": 80},
        "benefit_estimate": (
            "Pas de réduction de fréquence du processeur par surchauffe"
        ),
    },
    "database_status": {
        "action": "Déployer un réplica avec bascule automatique",
        "target": "database",
        "parameters": {
            "replicas": 1,
            "automatic_failover": True,
            "health_check_interval_seconds": 30,
        },
        "benefit_estimate": (
            "Interruption limitée à la durée de bascule, moins d'une minute"
        ),
    },
    "api_gateway_status": {
        "action": "Ajouter une instance de passerelle d'API",
        "target": "api_gateway",
        "parameters": {
            "instances": 2,
            "health_check_interval_seconds": 30,
        },
        "benefit_estimate": (
            "Le trafic bascule sur l'instance saine en cas de dégradation"
        ),
    },
    "cache_status": {
        "action": "Augmenter la mémoire du cache et régler l'éviction",
        "target": "cache",
        "parameters": {
            "memory_increase_percent": 25,
            "eviction_policy": "allkeys-lru",
        },
        "benefit_estimate": (
            "Moins de dégradations du cache et moins de requêtes reportées "
            "sur la base de données"
        ),
    },
}


class Recommendation(BaseModel):
    id: str
    action: str
    target: str
    parameters: dict[str, Any]
    benefit_estimate: str


class RecommendationList(BaseModel):
    recommendations: list[Recommendation]


def recommend_actions(state: PipelineState) -> PipelineState:
    try:
        recommendations = _recommend_with_llm(state)
    # Toute erreur (clé, quota, réseau, réponse invalide) mène au repli.
    except Exception as error:
        logger.warning("Gemini indisponible, règles appliquées : %r", error)
        recommendations = _recommend_with_rules(state["anomalies"])
    return {"recommendations": recommendations}


def _recommend_with_llm(state: PipelineState) -> list[dict]:
    prompt = PromptTemplate.from_file(PROMPT_PATH, encoding="utf-8")
    model = _structured_model(PRIMARY_MODEL).with_fallbacks(
        [_structured_model(BACKUP_MODEL)]
    )
    result = (prompt | model).invoke({
        "insights": json.dumps(state["insights"]),
        "service_status_summary": json.dumps(state["service_status_summary"]),
        "anomalies": json.dumps(state["anomalies"], ensure_ascii=False),
        "examples": json.dumps(
            list(RECOMMENDATION_RULES.values())[:2], ensure_ascii=False
        ),
    })
    return [
        recommendation.model_dump()
        for recommendation in result.recommendations
    ]


def _structured_model(model_name: str):
    return ChatGoogleGenerativeAI(
        model=model_name,
        max_retries=3,
        timeout=30,
    ).with_structured_output(RecommendationList)


def _recommend_with_rules(anomalies: list[dict]) -> list[dict]:
    recommendations = []
    for anomaly in anomalies:
        rule = RECOMMENDATION_RULES.get(anomaly["metric"])
        if rule is None:
            continue
        recommendation_id = f"REC-{len(recommendations) + 1:03d}"
        recommendations.append({"id": recommendation_id, **rule})
    return recommendations

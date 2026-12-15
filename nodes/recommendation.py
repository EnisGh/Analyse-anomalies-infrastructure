import json
import logging
from typing import Any

from google import genai
from google.genai import types
from pydantic import BaseModel, TypeAdapter

from state import PipelineState

logger = logging.getLogger(__name__)

# Modèles essayés dans l'ordre : les Lite restent disponibles quand les
# Flash complets sont surchargés sur l'offre gratuite.
GEMINI_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]

# 3 tentatives par modèle sur les erreurs temporaires (429, 503...),
# 30 secondes maximum chacune.
GEMINI_HTTP_OPTIONS = types.HttpOptions(
    timeout=30_000,
    retry_options=types.HttpRetryOptions(attempts=3),
)

# Recommandation proposée pour chaque type d'anomalie : sert d'exemples
# au LLM et de repli s'il est indisponible.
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


# Format d'une recommandation renvoyée par le LLM, vérifié par Pydantic.
class Recommendation(BaseModel):
    id: str
    action: str
    target: str
    parameters: dict[str, Any]
    benefit_estimate: str


# Demande les recommandations à Gemini, ou applique les règles en repli.
def recommend_actions(state: PipelineState) -> PipelineState:
    try:
        recommendations = _recommend_with_llm(state)
    # Toute erreur (clé, quota, réseau, réponse invalide) mène au repli.
    except Exception as error:
        logger.warning("Gemini indisponible, règles appliquées : %r", error)
        recommendations = _recommend_with_rules(state["anomalies"])
    return {"recommendations": recommendations}


# Envoie le diagnostic à Gemini et valide sa réponse JSON.
def _recommend_with_llm(state: PipelineState) -> list[dict]:
    prompt = f"""Tu es un expert en exploitation d'infrastructure.
Voici le diagnostic d'une infrastructure sur 10 jours de mesures.

Indicateurs : {json.dumps(state["insights"])}
Statut actuel des services : {json.dumps(state["service_status_summary"])}
Anomalies : {json.dumps(state["anomalies"], ensure_ascii=False)}

Propose des actions concrètes pour optimiser la performance.
- Chaque anomalie doit être traitée par au moins une action. Cite dans
  benefit_estimate le nom exact (champ metric) des anomalies traitées.
- Ne regroupe des anomalies que si une même action les traite
  directement. N'affirme aucun lien de cause à effet entre métriques ou
  services que les données ne montrent pas.
- Une panne de service (champ metric en *_status) se traite par une
  action sur ce service lui-même.
- Classe les actions de la plus urgente à la moins urgente.
- Donne des paramètres chiffrés réalistes.
- Fonde benefit_estimate sur les valeurs observées (pic, nombre de
  mesures) et présente-le comme une estimation : ne promets jamais de
  supprimer un incident.
- Rédige en français.

Réponds uniquement par un tableau JSON d'objets avec les clés id
("REC-001", "REC-002"...), action, target, parameters (objet) et
benefit_estimate. Exemples du format attendu :
{json.dumps(list(RECOMMENDATION_RULES.values())[:2], ensure_ascii=False)}
"""
    recommendations = TypeAdapter(list[Recommendation]).validate_json(
        _ask_gemini(prompt)
    )
    return [recommendation.model_dump() for recommendation in recommendations]


# Interroge les modèles de la chaîne jusqu'au premier qui répond.
def _ask_gemini(prompt: str) -> str:
    # Le client doit rester référencé, sinon le SDK le ferme avant l'appel.
    client = genai.Client(http_options=GEMINI_HTTP_OPTIONS)
    for model in GEMINI_MODELS:
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0,
                ),
            )
            return response.text
        except Exception as error:
            logger.warning("%s indisponible : %s", model, error)
    raise RuntimeError("Aucun modèle Gemini n'a répondu")


# Associe une recommandation à chaque anomalie couverte par les règles.
def _recommend_with_rules(anomalies: list[dict]) -> list[dict]:
    recommendations = []
    for anomaly in anomalies:
        rule = RECOMMENDATION_RULES.get(anomaly["metric"])
        if rule is None:
            continue
        recommendation_id = f"REC-{len(recommendations) + 1:03d}"
        recommendations.append({"id": recommendation_id, **rule})
    return recommendations

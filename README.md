# Analyse de logs d'infrastructure et recommandations

Ce pipeline lit un fichier de logs d'infrastructure au format JSON. Il en
calcule les indicateurs clés, détecte les anomalies (CPU, latence,
erreurs, pannes de services…), puis produit un **rapport JSON de
recommandations** pour optimiser la performance.

## Démarrage rapide

Le projet demande Python 3.10 ou plus récent. Il s'installe dans un
environnement virtuel, car `langchain-google-genai` impose
`langchain-core` 1.x.

1. Créer l'environnement virtuel et installer les dépendances :

   ```powershell
   python -m venv .venv
   ```

   ```powershell
   .venv\Scripts\python -m pip install -r requirements.txt
   ```

2. Créer à la racine un fichier `.env`. Il contient la clé Google Gemini,
   à obtenir sur [Google AI Studio](https://aistudio.google.com) (rubrique
   « Get API key »), et les deux modèles à utiliser :

   ```
   GEMINI_API_KEY=votre-cle
   GEMINI_PRIMARY_MODEL=gemini-3.5-flash-lite
   GEMINI_BACKUP_MODEL=gemini-3.1-flash-lite
   ```

   Sans clé, le pipeline fonctionne quand même : les recommandations
   viennent alors d'une table de règles (voir
   [Recommandation](#4-recommandation)).

3. Lancer le pipeline :

   ```powershell
   .venv\Scripts\python app.py
   ```

   ```
   Rapport écrit dans rapport_recommandations.json : 10 anomalies, 10 recommandations.
   ```

Le pipeline lit `data/rapport.json` et écrit le rapport dans
`rapport_recommandations.json`. Ces deux chemins sont définis en tête
d'`app.py`.

## Architecture

Le traitement est un graphe [LangGraph](https://langchain-ai.github.io/langgraph/)
de cinq nœuds en chaîne. Chaque nœud est une fonction qui lit un état
partagé et renvoie seulement les clés qu'elle produit.

```
data/rapport.json
       │
       ▼
┌─────────────┐   records    ┌─────────┐  insights, service_status_summary
│  ingestion  │ ───────────► │ analyse │ ──────────────────────────────────┐
└─────────────┘              └─────────┘                                   │
                                                                           ▼
┌────────────────────┐  recommendations  ┌────────────────┐  anomalies  ┌─────────────────────┐
│ generation_rapport │ ◄──────────────── │ recommandation │ ◄────────── │ detection_anomalies │
└────────────────────┘                   └────────────────┘             └─────────────────────┘
       │
       ▼
rapport_recommandations.json
```

L'état partagé est déclaré dans [state.py](state.py) : LangGraph ignore
toute clé qui n'y figure pas.

### 1. Ingestion

Fichier : [nodes/ingestion.py](nodes/ingestion.py).

Ce nœud charge le fichier de logs et trie les mesures par horodatage. Le
fichier fourni est déjà trié (vérifié dans
[data/explore.ipynb](data/explore.ipynb)), mais le tri garantit que la
dernière mesure reflète l'état courant.

### 2. Analyse

Fichier : [nodes/analysis.py](nodes/analysis.py).

Ce nœud résume les 500 mesures en indicateurs :

| Indicateur | Calcul |
|---|---|
| `average_latency_ms` | moyenne des latences |
| `max_cpu_usage`, `max_memory_usage` | pics observés |
| `error_rate` | taux d'erreur moyen |
| `uptime_seconds` | valeur de la dernière mesure (compteur cumulé) |

Le résumé de statut (`service_status_summary`) reprend le statut de
chaque service dans la **dernière mesure**.

### 3. Détection d'anomalies

Fichier : [nodes/anomaly_detection.py](nodes/anomaly_detection.py).

Chaque métrique a trois paliers de seuils. Le pic observé reçoit la
sévérité du plus haut palier dépassé, et la description indique combien
de mesures dépassent ce palier.

| Métrique | low | medium | high |
|---|---|---|---|
| `cpu_usage` (%) | 70 | 80 | 90 |
| `memory_usage` (%) | 75 | 85 | 90 |
| `latency_ms` | 200 | 250 | 300 |
| `error_rate` | 0,05 | 0,08 | 0,10 |
| `disk_usage` (%) | 75 | 85 | 90 |
| `io_wait` (%) | 5 | 8 | 10 |
| `temperature_celsius` | 70 | 80 | 85 |

Ces seuils combinent des repères courants en supervision et la
distribution des données. Ceux de la latence et du taux d'erreur, faute
de SLA, sont les plus arbitraires.

Un service hors ligne au moins une fois produit une anomalie `high`. Un
service seulement dégradé produit une anomalie `medium`.

### 4. Recommandation

Fichier : [nodes/recommendation.py](nodes/recommendation.py).

Ce nœud envoie à Gemini les indicateurs, les anomalies et le statut des
services. Gemini regroupe les anomalies liées, les classe par urgence et
propose des actions chiffrées.

L'appel est une chaîne LangChain :

```python
prompt | primary_model.with_fallbacks([backup_model])
```

- **`PromptTemplate.from_file`** charge le prompt depuis
  [prompts/recommendation.txt](prompts/recommendation.txt). On peut le
  modifier sans toucher au code. Ses champs `{insights}`,
  `{service_status_summary}`, `{anomalies}` et `{examples}` sont remplis à
  l'exécution, et les autres accolades y sont interdites.
- **`ChatGoogleGenerativeAI`** appelle chaque modèle, avec 3 tentatives de
  30 secondes maximum. Les noms des modèles viennent du `.env`
  (`GEMINI_PRIMARY_MODEL`, `GEMINI_BACKUP_MODEL`) : on en change sans
  toucher au code.
- **`with_fallbacks`** passe au second modèle si le premier échoue.
- **`with_structured_output`** contraint la réponse au schéma Pydantic
  `RecommendationList`, grâce au schéma JSON natif de Gemini.

```
gemini-3.5-flash-lite   (3 tentatives, 30 s max chacune)
   └─ en cas d'échec → gemini-3.1-flash-lite   (3 tentatives)
          └─ en cas d'échec → table de règles RECOMMENDATION_RULES
```

La console signale seulement le dernier cas :

| Sortie console | Source des recommandations |
|---|---|
| aucun avertissement | un des deux modèles Gemini |
| `Gemini indisponible, règles appliquées : ...` | table de règles |

### 5. Génération du rapport

Fichier : [nodes/report_generation.py](nodes/report_generation.py).

Ce nœud assemble le rapport, ajoute la date de génération (UTC) et
l'écrit en JSON.

## Format du rapport

```json
{
  "timestamp": "2026-12-15T11:17:02Z",
  "insights": {
    "average_latency_ms": 156.02,
    "max_cpu_usage": 99,
    "max_memory_usage": 92,
    "error_rate": 0.0316,
    "uptime_seconds": 1258200
  },
  "anomalies": [
    {
      "metric": "cpu_usage",
      "value": 99,
      "threshold": 90,
      "severity": "high",
      "description": "Pic de cpu_usage à 99 (seuil 90) ; 47 mesures sur 500 au-dessus du seuil."
    }
  ],
  "recommendations": [
    {
      "id": "REC-001",
      "action": "Déployer une réplication avec basculement automatique",
      "target": "database",
      "parameters": { "replica_count": 2, "failover_timeout_seconds": 10 },
      "benefit_estimate": "Estimation de réduction des 59 mesures hors ligne observées pour database_status."
    }
  ],
  "service_status_summary": {
    "online": ["database", "api_gateway", "cache"],
    "degraded": [],
    "offline": []
  }
}
```

## Choix techniques

| Choix | Raison |
|---|---|
| **Python** | Le langage de référence pour l'analyse de données et les LLM. La bibliothèque standard suffit pour charger le JSON et calculer les indicateurs. |
| **LangGraph** | Il rend l'enchaînement des étapes explicite. Chaque nœud se teste isolément, et ajouter une branche, par exemple pour sauter la recommandation en l'absence d'anomalie, ne touche qu'aux arêtes du graphe. |
| **Seuils fixes** pour la détection | Simples à expliquer et à ajuster. Un calcul n'a pas besoin d'un LLM. |
| **Gemini** pour les recommandations. Un LLM relie les anomalies entre elles, ce qu'une table de règles ne fait pas. |
| **LangChain** (`langchain-google-genai`) pour l'appel au LLM | Cohérent avec LangGraph. Les réessais, le repli entre modèles et la sortie structurée sont déclarés au lieu d'être codés à la main. |
| **Modèles Flash-Lite** | les modèles Flash complets sont souvent saturés (erreurs 503 et 504). Les Lite répondent en quelques secondes. |
| **Table de règles en repli** | Le rapport est toujours produit, même hors ligne, sans clé ou quota épuisé. |
| **Pydantic** | Il décrit le format attendu de la réponse du LLM, la seule donnée non maîtrisée du pipeline. |
| **python-dotenv** | Il garde la clé d'API hors du code, dans un `.env` exclu du versionnement. |

## Limites connues

- **Recommandations variables** : sur les mêmes logs, Gemini peut produire
  un nombre et un découpage de recommandations différents d'une exécution
  à l'autre.
- **Sévérité fondée sur le pic** : un pic isolé suffit à classer une
  métrique en `high`. La fréquence n'apparaît que dans la description.
- **Seules les valeurs hautes sont détectées** : les pannes silencieuses
  (CPU ou trafic proches de zéro) et le surdimensionnement ne sont pas
  couverts. Ils n'apparaissent pas dans les données fournies.
- **Statut des services** : le résumé ne montre que l'état courant. Les
  pannes passées apparaissent dans les anomalies.
- ** Gemini** : aucune disponibilité n'est garantie, et les
  requêtes peuvent servir à entraîner les modèles de Google. Elle convient
  à des données simulées, pas à des données réelles.
- **Entrée non validée** : le fichier de logs est supposé bien formé.

## Structure du projet

```
├── app.py                    point d'entrée
├── graph.py                  assemblage du graphe LangGraph
├── state.py                  état partagé entre les nœuds
├── nodes/
│   ├── ingestion.py
│   ├── analysis.py
│   ├── anomaly_detection.py
│   ├── recommendation.py
│   └── report_generation.py
├── prompts/
│   └── recommendation.txt    prompt envoyé à Gemini
├── data/
│   ├── rapport.json          logs simulés (entrée)
│   └── explore.ipynb         exploration des données
├── requirements.txt
├── .venv/                    environnement virtuel (à créer, non versionné)
├── .env                      clé Gemini (à créer, non versionné)
└── rapport_recommandations.json   rapport produit (sortie)
```

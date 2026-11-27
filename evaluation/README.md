# Reproducir la evaluación de MOVIQ (ronda 2)

Pasos exactos para reproducir desde cero la evaluación de `evaluation/round2/`. El historial de cambios está en `CHANGELOG_ROUND2.md` y los resultados en `evaluation/round2/RESULTS.md`.

> **Determinismo.** Todo lo que no es LLM es determinista: datos, puente, SPARQL, scoring, MMR, métricas y verificador. El LLM (`openai/gpt-oss-120b` en Groq) se llama con `seed=42`, pero Groq no garantiza respuestas idénticas. Por eso MOVIQ se evalúa con 3 repeticiones por escenario. Si Groq retira el modelo, no se podrá reproducir esa parte (ver CHANGELOG, Fase 3).

## 1. Versiones usadas

| Componente | Versión |
|---|---|
| Código | este repositorio. Cada registro de `results/*.jsonl` guarda en `git_commit` el commit con el que se ejecutó; esos commits pertenecen al repositorio de desarrollo, que es privado (el público se creó con un único commit a partir del árbol final) |
| Python | 3.14.6 (el proyecto requiere ≥ 3.11) |
| Paquetes | `groq` 1.5.0, `rdflib` 7.6.0, `networkx` 3.6.1, `pydantic` 2.13.4, `fastapi` 0.139.0, `openpyxl` 3.1.5 (lista completa: `results/infrastructure.json`) |
| Apache Jena Fuseki | 5.1.0, imagen Docker `stain/jena-fuseki` (la evaluada se descargó como `latest` y reporta 5.1.0; conviene fijar la versión al reproducir); dataset `/Cine` en TDB2 |
| ROBOT | 1.9.11 (SHA-256 del jar: `53cd275c8e4c0dad1fc2c1c34174876795cd7d6b6926e1444adcbb0cb3c7ab26`), con Java 17 o superior (se usó 26.0.2) |
| LLM | Groq, `openai/gpt-oss-120b`, `reasoning_effort=low`, `seed=42` (parámetros por etapa: `round2/prompts/parameters.json`) |
| Datos | MovieLens *ml-latest-small* (9/2018, se descarga, §4); `movies_data.ttl` (versión reducida, sin contenido textual de TMDb), `bridge_data.ttl` y `network_metrics.nt` del repositorio |

## 2. Variables de entorno

Copia `movie-graph-rag-backend-fastapi/.env.example` a `.env` y rellena los valores (nunca los subas al repositorio):

| Variable | Uso |
|---|---|
| `GROQ_API_KEY` | Clave de Groq (obligatoria para la evaluación) |
| `GROQ_MODEL`, `GROQ_REASONING_EFFORT`, `GROQ_SEED` | Ya fijadas en `config.py`: `openai/gpt-oss-120b`, `low`, `42` |
| `LLM_TEMPERATURE_EXTRACTION`, `LLM_TEMPERATURE_NARRATIVE`, `LLM_TEMPERATURE_JUDGE` | 0,1 / 0,2 / 0,1 |
| `LLM_STRICT` | Lo activa el runner (`true`): un fallo del LLM invalida la consulta |
| `LLM_MAX_RETRIES` | 3 reintentos propios tras un 429 o un 5xx, todos registrados |
| `FUSEKI_URL`, `FUSEKI_DATASET` | `http://localhost:3030`, `Cine` |
| `FUSEKI_ADMIN_USER`, `FUSEKI_ADMIN_PASSWORD` | Solo para la recarga de datos y el respaldo (las escrituras en Fuseki requieren autenticación) |
| `JWT_SECRET`, `MONGO_URI` | Las exige la configuración del backend. La evaluación no usa MongoDB, pero `JWT_SECRET` debe existir |
| `MOVIELENS_RATINGS_CSV` | Opcional: ruta de `ratings.csv` (por defecto, `movie-graph-rag-ontologies/data/dataset/raw/ratings.csv`) |
| `EVAL_CALL_BUDGET`, `EVAL_MIN_INTERVAL_S`, `EVAL_SCENARIOS`, `EVAL_MODE` | Opciones del runner (§6) |

## 3. Entorno Python

```bash
cd movie-graph-rag-backend-fastapi
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[dev,eval]"     # Windows; en Linux/macOS: .venv/bin/python
JWT_SECRET=solo-para-pruebas .venv/Scripts/python.exe -m pytest tests --ignore=tests/test_recommendation_adaptive_weights.py
# 164 pasan; 27 fallan por causas previas a la ronda 2 (MongoDB no conectado, adaptador Gemini).
# test_recommendation_adaptive_weights.py importa un módulo eliminado antes de la ronda 2 y detiene la recolección.
```

## 4. Datos

1. **MovieLens.** Los CSV no se distribuyen (ver `DATA_LICENSES.md`). Descárgalos; el script verifica sus SHA-256 (tras normalizar a LF) y se detiene si no coinciden con los usados:
   ```bash
   cd movie-graph-rag-ontologies/data/scripts/etl
   ../../../../movie-graph-rag-backend-fastapi/.venv/Scripts/python.exe download_movielens.py
   ```
2. **Grafo de películas (`movies_data.ttl`).** Usa el del repositorio. Es una **versión reducida** del grafo de la evaluación: 65.877 de 561.953 tripletas, sin sinopsis, *taglines*, imágenes ni otros datos de TMDb que el sistema no lee (`movie-graph-rag-ontologies/data/scripts/rdf/reduce_movies_data.py`).
   - **Qué conserva:** todas las propiedades que lee el código son idénticas a las del grafo completo, así que la recuperación, el scorer, el MMR, las métricas, las líneas base y el verificador dan los mismos resultados.
   - **Qué no se puede recalcular:** la narrativa de la Etapa 5 (la ficha incluye la sinopsis), la verificación de trama (`plot_check.py`) y las cifras de `GRAPH_STATS.md` (Tabla 2 del artículo).
   - **Grafo completo:** para regenerarlo hace falta el ETL (`data/scripts/pipeline.py`) con claves propias de TMDb y OMDb. El resultado no será idéntico: TMDb cambia con el tiempo y las sinopsis evaluadas se tradujeron automáticamente.
3. **Puente (`bridge_data.ttl`).** Es determinista a partir de `movies_data.ttl`:
   ```bash
   cd movie-graph-rag-ontologies/data/scripts/rdf
   python regenerate_bridge_data.py --movies ../../ontologies/instances/movies_data.ttl --output ../../ontologies/instances/bridge_data.ttl
   ```
   Opciones: `--no-genre-aliases --legacy-kid-rule` reproduce el puente de la tesis para las 1.000 películas originales.
4. **Métricas de red (`network_metrics.nt`).** Se exportaron de Fuseki en julio de 2026 y **no se regeneran** (dependen de Louvain y de etiquetas generadas por un LLM).

## 5. Ontologías (validación OWL 2 DL)

Comandos y resultados en `evaluation/round2/ontology_validation/README.md`. Resumen, desde `movie-graph-rag-ontologies/data/ontologies/`:

```bash
java -jar robot.jar validate-profile --profile DL --input base/movie-ontology.ttl --output movie_DL.txt
java -jar robot.jar --catalog bridge/catalog-v001.xml reason --reasoner HermiT --input bridge/bridge-ontology.ttl --output /dev/null
java -jar robot.jar measure --input base/movie-ontology.ttl --metrics extended --format tsv --output movie_metrics.tsv
```

## 6. Fuseki: carga en orden

```bash
docker run -d --name fuseki-dev -p 3030:3030 -e ADMIN_PASSWORD=<elige-una> stain/jena-fuseki
# crear el dataset TDB2 "Cine"
curl -u admin:<pwd> -X POST "http://localhost:3030/\$/datasets?dbName=Cine&dbType=tdb2"
# cargar los archivos en el grafo por defecto, EN ESTE ORDEN, y verificar
cd movie-graph-rag-backend-fastapi
FUSEKI_ADMIN_USER=admin FUSEKI_ADMIN_PASSWORD=<pwd> .venv/Scripts/python.exe scripts/round2_reload_fuseki.py \
    --fuseki http://localhost:3030 --dataset Cine --report ../evaluation/round2/fuseki_reload_verification.json
```

Orden que aplica el script: `PUT` de `base/movie-ontology.ttl` (reemplaza el grafo por defecto) y luego `POST` de `base/context-ontology.ttl`, `bridge/bridge-ontology.ttl`, `instances/movies_data.ttl`, `instances/bridge_data.ttl` e `instances/network_metrics.nt`.

Verificación esperada (el script termina con código 0 si todo cuadra):
- **204.486 tripletas** en el grafo por defecto con el `movies_data.ttl` reducido de este repositorio, igual a la unión de los archivos (700.562 con el grafo completo de la evaluación);
- 4.973 `FeatureFilm` + 27 `ShortFilm`;
- 5.000 películas con puente y 489 aptas para niños;
- 0 películas con más de un título;
- rating en [0,75; 5,0].

**Antes de recargar un Fuseki con datos, haz un respaldo:** `curl -u admin:<pwd> -X POST "http://localhost:3030/\$/backup/Cine"` y copia el `.nq.gz` desde `/fuseki/backups/` del contenedor.

## 7. Evaluación

Desde la raíz del repositorio y con el `.venv` del backend. Cada comando escribe en `evaluation/round2/`:

```bash
PY=movie-graph-rag-backend-fastapi/.venv/Scripts/python.exe

# 7.1 Evaluación completa: MOVIQ (10 escenarios × 3 repeticiones, λ = 0,7, cold-start), sensibilidad de λ,
#     líneas base (popularidad, contenido sin ontología, solo LLM × 3). Reanudable; tope de llamadas con EVAL_CALL_BUDGET.
#     Espaciado de 65 s entre unidades con LLM (EVAL_MIN_INTERVAL_S) para no superar 8.000 tokens/min en el nivel gratuito.
#     Coste: unas 4 llamadas por consulta de MOVIQ + 1 por consulta del solo LLM, unas 150 en total; duración: unas 1,5 h con el espaciado.
$PY evaluation/round2/run_evaluation.py

# 7.2 Corrida dedicada de latencia (1 repetición de los 10 escenarios, solo MOVIQ, unas 35 llamadas)
EVAL_MODE=latency $PY evaluation/round2/run_evaluation.py

# 7.3 Infraestructura, cifras del grafo, prompts, resumen
FUSEKI_ADMIN_USER=admin FUSEKI_ADMIN_PASSWORD=<pwd> $PY evaluation/round2/collect_infrastructure.py
$PY evaluation/round2/graph_stats.py        # -> GRAPH_STATS.md (con el grafo reducido da otras cifras; ver §4)
$PY evaluation/round2/export_prompts.py     # -> prompts/ (el ejemplo de la Etapa 5 incluiría sinopsis si el grafo las tiene)
$PY evaluation/round2/summarize.py          # -> RESULTS.md, results/summary.json (solo lee results/*.jsonl; no necesita Fuseki ni LLM)

# 7.4 Verificación de la trama de las narrativas (juez qwen/qwen3.8-27b; necesita el grafo completo con sinopsis)
$PY evaluation/round2/plot_check.py
$PY evaluation/round2/plot_check.py --summary
```

**Modo de prueba sin LLM** (no válido para resultados): `EVAL_FAKE_LLM=1 EVAL_RESULTS_DIR=<carpeta temporal> $PY evaluation/round2/run_evaluation.py`.

**Utilidades:**
- `evaluation/round2/reverify_narratives.py <archivo>`: vuelve a aplicar el verificador de fidelidad a resultados guardados, sin LLM.
- `evaluation/round2/inspect_judge.py Q6 1`: vuelve a juzgar una narrativa guardada (1 llamada).

## 8. Estructura de `evaluation/`

| Ruta | Contenido |
|---|---|
| `baselines/` | Líneas base y tabla de restricciones duras por sistema |
| `round2/evaluate.py` | Métricas por lista, comunes a todos los sistemas |
| `round2/results/*.jsonl` | Salida cruda: una línea por consulta y sistema. Archivos aparte: `superseded_q3`, `duplicate_reruns`, `invalid_attempts`, `judge_inspection` y `latency_run` |
| `round2/RESULTS.md`, `round2/GRAPH_STATS.md` | Resultados y cifras del grafo |
| `round2/ontology_validation/` | Salidas de ROBOT |
| `round2/prompts/` | Prompts finales de las Etapas 1 y 5, del juez y de la línea base solo LLM; parámetros por etapa |
| `round2/smoke/` | Pruebas de humo y comprobaciones de los puntos de control (sinopsis y pósters de TMDb sustituidos por un marcador) |
| `round2/figures/pipeline.mmd` | Diagrama Mermaid del pipeline tal como está en el código |
| `round2/results/plot_check.jsonl` | Verificación de la trama: frases, etiquetas y salida cruda del juez (las sinopsis del prompt se sustituyeron por un marcador; `prompt_sha256` corresponde al prompt original) |

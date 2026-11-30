# MOVIQ: recomendación cinematográfica contextual con ontologías, GraphRAG y LLM

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24688641.svg)](https://doi.org/10.5281/zenodo.24688641)

Código, ontologías, datos derivados y resultados de evaluación de **MOVIQ**, material del artículo:

> Hernández Solís, L. F., y Triana Madrid, J. D. [PENDIENTE: título del artículo]. *Investigación e Innovación en Ingenierías*. [PENDIENTE: volumen, páginas y DOI].

- **Autores:** Luis Fernando Hernández Solís ([ORCID 0009-0003-1040-5247](https://orcid.org/0009-0003-1040-5247)) y Joshua David Triana Madrid ([ORCID 0000-0002-3558-4056](https://orcid.org/0000-0002-3558-4056)), Universidad del Valle, Cali, Colombia.
- **Repositorio:** <https://github.com/lfhernandez03/Moviq_Zenodo>. **Archivo en Zenodo:** [10.5281/zenodo.24688641](https://doi.org/10.5281/zenodo.24688641) (todas las versiones; la versión 1.0.0, usada en el artículo, es [10.5281/zenodo.24688642](https://doi.org/10.5281/zenodo.24688642)).
- **Cómo citar este material:** ver `CITATION.cff`.

**Qué hace.** MOVIQ recibe una petición en lenguaje natural (*"Psychological horror, something disturbing and tense"*) y devuelve 5 películas con una explicación anclada en el grafo de conocimiento. El proceso tiene cinco etapas:

1. **Extracción del contexto** (LLM): ánimo, compañía, energía, momento del día, géneros, exclusiones, duración y años.
2. **Recuperación en el grafo:** consultas SPARQL sobre tres ontologías OWL 2 DL (película, contexto y puente), con una cascada de estrategias y restricciones duras en todas ellas.
3. **Puntuación:** compatibilidad contextual, rating bayesiano, vigencia y novedad.
4. **Diversificación** con MMR.
5. **Narrativa anclada** en fichas de hechos del grafo, con un juez LLM y un verificador determinista de fidelidad.

El diagrama está en [`evaluation/round2/figures/pipeline.mmd`](evaluation/round2/figures/pipeline.mmd) y los cambios respecto a la versión del trabajo de grado, en [`CHANGELOG_ROUND2.md`](CHANGELOG_ROUND2.md).

---

## Contenido del repositorio

| Ruta | Contenido |
|---|---|
| `movie-graph-rag-backend-fastapi/` | API FastAPI con el pipeline de recomendación (`app/`), pruebas (`tests/`) y scripts (`scripts/round2_reload_fuseki.py` carga Fuseki) |
| `movie-graph-rag-ontologies/data/ontologies/` | Ontologías (TBox): `base/movie-ontology.ttl`, `base/context-ontology.ttl` y `bridge/bridge-ontology.ttl`. Instancias: `instances/movies_data.ttl` (**versión reducida**, ver *Datos*), `instances/bridge_data.ttl` e `instances/network_metrics.nt` |
| `movie-graph-rag-ontologies/data/scripts/` | ETL: descarga de MovieLens, enriquecimiento con TMDb, generación del RDF y del puente, reducción del grafo |
| `movie-graph-rag-frontend/` | Interfaz web (Next.js) |
| `evaluation/` | Evaluación de la ronda 2: ejecución, líneas base, métricas, resultados crudos (`round2/results/*.jsonl`), `RESULTS.md`, `GRAPH_STATS.md`, prompts y validación de ontologías. Guía detallada en [`evaluation/README.md`](evaluation/README.md) |
| `data/usability/` | Respuestas anonimizadas del cuestionario de usabilidad (n = 38) |
| `ONTOLOGIAS/` | Notas Markdown de las ontologías (vault de Obsidian) |
| `DATA_LICENSES.md` | Licencias, atribución y qué datos se distribuyen |

### Correspondencia con el artículo

| Elemento del artículo | Dónde está | ¿Se recalcula desde este repositorio? |
|---|---|---|
| Tabla 1: métricas de las ontologías (OWL API) | `evaluation/round2/ontology_validation/*_metrics.tsv` | **Sí**, con ROBOT 1.9.11 sobre la TBox (`evaluation/round2/ontology_validation/README.md`) |
| Tabla 2: tripletas por archivo fuente (700.562) | `evaluation/round2/GRAPH_STATS.md` | **No.** Es una medida sobre el grafo completo de la evaluación, que no se distribuye; con el `movies_data.ttl` reducido el total es 204.486 |
| Tabla 3: pesos de la función de puntuación por rama | `BRANCH_WEIGHTS` en `movie-graph-rag-backend-fastapi/app/core/scorer.py` | Sí (es código) |
| Tabla 4: resultados por sistema | `evaluation/round2/RESULTS.md` §2 | **Sí, exacto**: `summarize.py` a partir de `results/*.jsonl` |
| Tabla 5: gana / empata / pierde | `RESULTS.md` §4 | **Sí, exacto** (ídem) |
| Tabla 6: sensibilidad de λ | `RESULTS.md` §3; `results/moviq_lambda.jsonl` | **Sí, exacto** (ídem); el MMR se puede repetir sin LLM sobre los contextos guardados |
| Tabla 7: usabilidad por dimensión (n = 38) | `data/usability/respuestas_anonimizadas.csv` | Sí, a partir del CSV |
| Anexo A1: consultas de los 10 escenarios | `SCENARIOS` en `evaluation/round2/run_evaluation.py`; campo `query` de cada registro | Sí |
| Anexo B1: preguntas del cuestionario | Cabecera de `data/usability/respuestas_anonimizadas.csv` | Sí |
| Fidelidad de la narrativa (30/30) | `RESULTS.md` §5.2; `results/moviq.jsonl` (`verification`) | Sí, sin LLM: `reverify_narratives.py` con Fuseki cargado |
| Latencia | `RESULTS.md` §5.3–5.4; `results/latency_run.jsonl` | Los registros, sí; una nueva medición depende del hardware y del proveedor |

**Qué no es reproducible de forma exacta:**
- **Lo que pasa por el LLM** (extracción, narrativa, juez y línea base solo LLM): Groq no garantiza respuestas idénticas, aunque se use `seed=42`, y el modelo `openai/gpt-oss-120b` puede retirarse.
- **La narrativa de la Etapa 5 y la verificación de trama:** además del LLM, necesitan las sinopsis de TMDb, que no se distribuyen.

Lo que sí se puede volver a ejecutar sin LLM (recuperación, puntuación, MMR, métricas, líneas base no LLM y verificador) da los mismos resultados con el grafo reducido.

**Hashes de commit.** Los commits que citan `RESULTS.md` y `CHANGELOG_ROUND2.md`, y el campo `git_commit` de cada registro JSONL, pertenecen al **repositorio de desarrollo, que es privado**. Este repositorio se creó con un único commit a partir del árbol final.

---

## Requisitos

- **Python** 3.11 o superior (la evaluación usó 3.14.6) y **Docker**, para Apache Jena Fuseki 5.1.0.
- **Para volver a ejecutar las etapas con LLM:** una clave de [Groq](https://console.groq.com/).
- **Para validar las ontologías:** [ROBOT](https://robot.obolibrary.org/) 1.9.11 y Java 17 o superior.
- **Para regenerar el grafo completo:** claves de TMDb y OMDb (opcional).
- **Para la interfaz web:** Node.js 18 o superior (opcional).

## Reproducción paso a paso

Comandos para Windows (`.venv/Scripts/python.exe`); en Linux/macOS usa `.venv/bin/python`. Desde la raíz del repositorio.

### 1. Resultados del artículo desde los registros (sin dependencias)

```bash
python evaluation/round2/summarize.py      # regenera evaluation/round2/RESULTS.md y results/summary.json
```

### 2. Entorno y pruebas

```bash
cd movie-graph-rag-backend-fastapi
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[dev,eval]"
JWT_SECRET=solo-para-pruebas .venv/Scripts/python.exe -m pytest tests --ignore=tests/test_recommendation_adaptive_weights.py
```

**Sobre las pruebas:**
- No necesitan red ni claves reales, pero la configuración exige que exista `JWT_SECRET` (cualquier valor).
- `tests/test_recommendation_adaptive_weights.py` importa un módulo que se eliminó antes de la ronda 2 y se excluye.
- **Resultado esperado:** 164 pasan y 27 fallan. Los fallos son anteriores a la ronda 2 (MongoDB no conectado y claves de prompt del antiguo adaptador Gemini).
- Las 124 pruebas de `test_round2.py`, `test_eval_metrics.py` y `test_query_strategy.py` pasan todas.

### 3. Descargar MovieLens y verificar sus SHA-256

Los datos son MovieLens *ml-latest-small*, versión del 26 de septiembre de 2018. No se incluyen en el repositorio.

```bash
cd movie-graph-rag-ontologies/data/scripts/etl
../../../../movie-graph-rag-backend-fastapi/.venv/Scripts/python.exe download_movielens.py
```

El script descarga `https://files.grouplens.org/datasets/movielens/ml-latest-small.zip`, verifica los SHA-256 (tras normalizar los finales de línea a LF; el zip usa CRLF) y se detiene si no coinciden:

| Archivo | SHA-256 (LF) |
|---|---|
| `ratings.csv` | `80da8b3393dae325bbba5a31f291a6ba55d8d4f4396de3c456f2c1635b1b70e8` |
| `movies.csv` | `c47b783f23eb304413307e1bb05335e427737da20ec8d3c0e96335567dd5f3dc` |
| `links.csv` | `028a4a1d17751ca9276e0e0718cfc22356350f224a996e1ec348c23274b9209d` |

Si el certificado de GroupLens no es de confianza en tu sistema, descarga el zip manualmente y usa `--zip RUTA`.

### 4. Levantar Fuseki y cargar el grafo

```bash
docker run -d --name fuseki-dev -p 3030:3030 -e ADMIN_PASSWORD=<elige-una> stain/jena-fuseki   # la evaluación usó Fuseki 5.1.0
curl -u admin:<elige-una> -X POST "http://localhost:3030/\$/datasets?dbName=Cine&dbType=tdb2"
cd movie-graph-rag-backend-fastapi
FUSEKI_ADMIN_USER=admin FUSEKI_ADMIN_PASSWORD=<elige-una> .venv/Scripts/python.exe scripts/round2_reload_fuseki.py \
    --fuseki http://localhost:3030 --dataset Cine --report ../fuseki_reload_check.json
```

El script carga las tres ontologías, `movies_data.ttl`, `bridge_data.ttl` y `network_metrics.nt` en el grafo por defecto, **reemplazando** su contenido. Después verifica los conteos: 204.486 tripletas con el grafo reducido, 4.973 largometrajes y 27 cortometrajes, 489 películas aptas para niños.

### 5. Volver a ejecutar la evaluación

- **Configuración:** copia `movie-graph-rag-backend-fastapi/.env.example` a `.env` y rellena `GROQ_API_KEY` y `JWT_SECRET`.
- **Ejecución:** los comandos están en `evaluation/README.md` §7: evaluación completa (unas 150 llamadas a Groq), corrida de latencia, líneas base y utilidades.
- **Partes sin LLM:** `reverify_narratives.py` (verificador sobre narrativas guardadas) y la repetición del MMR. No necesitan clave de Groq.

### 6. Regenerar el grafo completo con TMDb (opcional)

```bash
cp movie-graph-rag-ontologies/.env.example movie-graph-rag-ontologies/.env   # TMDB_API_KEY y OMDB_API_KEY
cd movie-graph-rag-ontologies/data/scripts
python pipeline.py --max-movies 5000 --no-incremental --skip-import
```

El catálogo son las 5.000 películas con más calificaciones de *ml-latest-small*, con los empates por `movieId` ascendente (`etl/data_loader.py`). El grafo resultante **no será idéntico** al de la evaluación: TMDb cambia con el tiempo, y las sinopsis evaluadas se tradujeron automáticamente del español (`movie-graph-rag-backend-fastapi/scripts/translate_plot_summaries.py`). `regenerate_bridge_data.py` reconstruye el puente a partir del grafo.

---

## Datos y licencias

| Parte | Licencia |
|---|---|
| Código | **MIT** (`LICENSE`) |
| Ontologías (TBox), prompts, `bridge_data.ttl`, `network_metrics.nt`, resultados de la evaluación y respuestas anonimizadas de usabilidad | **CC BY 4.0** (`LICENSES/CC-BY-4.0.txt`) |
| `movies_data.ttl` (65.877 tripletas: títulos, géneros, rating y votos de MovieLens; duración, fecha, director y clasificación de TMDb) | **Fuera de CC BY.** Sujeto a la licencia de uso de MovieLens y a los términos de TMDb; solo uso no comercial y de investigación |
| CSV de MovieLens; sinopsis, imágenes y demás contenido de TMDb | **No se distribuyen** |

Detalle y texto literal de las cláusulas en [`DATA_LICENSES.md`](DATA_LICENSES.md).

**Atribuciones:**
- **TMDb:** This product uses the TMDB API but is not endorsed or certified by TMDB.
- **MovieLens:** F. Maxwell Harper and Joseph A. Konstan. 2015. The MovieLens Datasets: History and Context. *ACM Transactions on Interactive Intelligent Systems (TiiS)* 5, 4: 19:1–19:19. <https://doi.org/10.1145/2827872>. Usado según la licencia de GroupLens Research (Universidad de Minnesota), que no respalda este trabajo.

## Documentación adicional

| Documento | Contenido |
|---|---|
| [`CHANGELOG_ROUND2.md`](CHANGELOG_ROUND2.md) | Todos los cambios de comportamiento de la ronda 2, con su motivo y su efecto esperado |
| [`evaluation/README.md`](evaluation/README.md) | Reproducción detallada de la evaluación |
| [`evaluation/round2/RESULTS.md`](evaluation/round2/RESULTS.md) | Resultados completos |
| [`MANUAL_TECNICO.md`](MANUAL_TECNICO.md), [`MANUAL_DE_USUARIO.md`](MANUAL_DE_USUARIO.md) | Manuales del sistema (versión del trabajo de grado) |
| READMEs de cada módulo | Instalación y estructura del backend, el frontend y las ontologías |

El sistema se desarrolló como trabajo de grado de Ingeniería de Sistemas en la Universidad del Valle (Escuela de Ingeniería de Sistemas y Computación, 2026).

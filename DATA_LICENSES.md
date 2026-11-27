# Licencias y atribución de los datos

MOVIQ usa datos de tres fuentes externas:

- **MovieLens:** calificaciones y catálogo base.
- **TMDb:** metadatos, sinopsis, créditos y clasificación por edades.
- **OMDb:** el ETL lo consulta, pero ningún dato llega al grafo (§3).

Este documento indica qué se distribuye en este repositorio, bajo qué condiciones, y cómo obtener lo que no se distribuye. **No es asesoramiento legal.**

> This product uses the TMDB API but is not endorsed or certified by TMDB.

## 0. Qué licencia cubre cada parte del repositorio

| Contenido | Licencia |
|---|---|
| Código (backend, frontend, scripts del ETL y de la evaluación) | **MIT** (`LICENSE`) |
| Ontologías (TBox: `movie-ontology.ttl`, `context-ontology.ttl`, `bridge-ontology.ttl` y archivos auxiliares), prompts (`evaluation/round2/prompts/`), `bridge_data.ttl`, `network_metrics.nt`, resultados de la evaluación (`evaluation/round2/`) y respuestas anonimizadas del cuestionario (`data/usability/`) | **CC BY 4.0** (`LICENSES/CC-BY-4.0.txt`) |
| `movie-graph-rag-ontologies/data/ontologies/instances/movies_data.ttl` (grafo de instancias reducido, 65.877 tripletas) | **No está bajo CC BY.** Contiene datos derivados de MovieLens (sujetos a la licencia de uso de MovieLens, §1) y hechos obtenidos de la API de TMDb (sujetos a los términos de TMDb, §2). **Solo uso no comercial.** Hay que citar a Harper y Konstan (2015) |
| CSV de MovieLens | **No se distribuyen** (se descargan, §1) |
| Sinopsis, *taglines*, imágenes y demás contenido de TMDb | **No se distribuyen** (§2) |

---

## 1. MovieLens (ml-latest-small)

**Dataset.** MovieLens *ml-latest-small*, generado el 26 de septiembre de 2018. Contiene 100.836 calificaciones y 3.683 etiquetas de 610 usuarios sobre 9.742 películas, entre el 1996-03-29 y el 2018-09-24.

**Descarga:** <https://files.grouplens.org/datasets/movielens/ml-latest-small.zip>, enlazado desde <https://grouplens.org/datasets/movielens/latest/>. Los CSV **no están en el repositorio**; se obtienen con:

```bash
cd movie-graph-rag-ontologies/data/scripts/etl
python download_movielens.py            # descarga el zip, verifica SHA-256 y escribe los CSV y README.txt
python download_movielens.py --zip PATH # con un zip descargado manualmente
```

**Integridad.** La verificación se ejecutó contra el zip oficial el 2026-11-27.
- **El zip:** 978.202 bytes, SHA-256 `696d65a3dfceac7c45750ad32df2c259311949efec81f0f144fdfb91ebc9e436`.
- **Los CSV del zip:** usan finales de línea CRLF. El script compara el SHA-256 **después de normalizarlos a LF**:

| Archivo | Filas | SHA-256 (LF, el que verifica el script) | SHA-256 de los bytes del zip (CRLF) |
|---|---:|---|---|
| `ratings.csv` | 100.836 | `80da8b3393dae325bbba5a31f291a6ba55d8d4f4396de3c456f2c1635b1b70e8` | `aa289ca83157595d0df6aea1be6a4ded676ddc4385472e8313a8ed9805352646` |
| `movies.csv` | 9.742 | `c47b783f23eb304413307e1bb05335e427737da20ec8d3c0e96335567dd5f3dc` | `5a5f32dd9bb3797b8e728a1b98958789d2b13f294a69fdfbc5727f8a9611aa07` |
| `links.csv` | 9.742 | `028a4a1d17751ca9276e0e0718cfc22356350f224a996e1ec348c23274b9209d` | `97ad18e4e56a09363c65676b6cb3482ce3e2cea2372a24620c1599c843325f31` |

**Advertencia de GroupLens** (<https://grouplens.org/datasets/movielens/latest/>):

> "These datasets will change over time, and are not appropriate for reporting research results. We will keep the download links stable for automated downloads. We will not archive or make available previously released versions."

Por eso la versión usada se identifica por los SHA-256 anteriores. Si GroupLens actualiza *ml-latest-small*, el script de descarga se detiene.

### Licencia de uso (texto literal del `README.txt` del zip, sección "Usage License")

> The data set may be used for any research purposes under the following conditions:
>
> * The user may not state or imply any endorsement from the University of Minnesota or the GroupLens Research Group.
> * The user must acknowledge the use of the data set in publications resulting from the use of the data set (see below for citation information).
> * The user may redistribute the data set, including transformations, so long as it is distributed under these same license conditions.
> * The user may not use this information for any commercial or revenue-bearing purposes without first obtaining permission from a faculty member of the GroupLens Research Project at the University of Minnesota.

**Aplicación en este repositorio.** Los datos derivados de MovieLens incluidos en `movies_data.ttl` (títulos, géneros, media y número de calificaciones, identificadores de IMDb y TMDb de `links.csv`) son una transformación del dataset. Se redistribuyen **bajo esas mismas condiciones**:
- uso solo para investigación y no comercial;
- sin sugerir respaldo de la Universidad de Minnesota ni de GroupLens;
- con la cita siguiente.

### Cita (sección "Citation" del README)

> F. Maxwell Harper and Joseph A. Konstan. 2015. The MovieLens Datasets: History and Context. *ACM Transactions on Interactive Intelligent Systems (TiiS)* 5, 4: 19:1–19:19. <https://doi.org/10.1145/2827872>

---

## 2. TMDb (The Movie Database)

> This product uses the TMDB API but is not endorsed or certified by TMDB.

**Qué hace el ETL.** Consulta la API v3 de TMDb (`/movie/{id}` con `language=es-ES`, `/credits`, `/keywords` y `/release_dates`). Las sinopsis se tradujeron automáticamente al inglés.

**Qué se distribuye.** El grafo de la evaluación contenía sinopsis, *taglines*, URL de pósters, reparto, palabras clave, productoras y otros datos de TMDb. **El repositorio solo incluye los hechos que el sistema lee**, en `movies_data.ttl`:
- duración;
- fecha de estreno;
- director (nombre);
- clasificación por edades de EE. UU.;
- identificador de TMDb.

**Qué se quitó.** El script que genera esa versión es `movie-graph-rag-ontologies/data/scripts/rdf/reduce_movies_data.py`. Quitó, entre otras:
- 4.909 sinopsis;
- 3.525 *taglines*;
- 14.920 URL de imágenes;
- el reparto y los personajes;
- las palabras clave.

También se depuraron las sinopsis y las URL de pósters de los artefactos de la evaluación (`results/plot_check.jsonl`, `prompts/stage5_user_prompt_example_Q8.txt` y `smoke/phase2_smoke_v*.json`).

**Términos de uso** (<https://www.themoviedb.org/api-terms-of-use>, "This Agreement was last updated on: October 20, 2023"). Condiciones relevantes:
- **Uso no comercial** (2.A): "The license in Paragraph 1.A above does not permit any commercial use of TMDB, the TMDB APIs, or TMDB Content."
- **Caché de 6 meses** (1.C): prohíbe "Cache, for longer than 6 months, any information obtained through or from TMDB or the TMDB APIs". Quien regenere el grafo debe usar su propia clave y refrescar los datos.
- **Obras derivadas y ML/IA** (1.A y 1.C): restricciones sobre obras derivadas y sobre el uso en aplicaciones de aprendizaje automático o inteligencia artificial. Por eso el repositorio no incluye texto de TMDb, y la narrativa de la Etapa 5 solo se puede regenerar con el grafo completo obtenido por el usuario con su propia clave.
- **Atribución** (párrafo 3): aviso al principio de esta sección; en la aplicación, además, el logo de TMDb, menos prominente que el de la aplicación.

**Regenerar el grafo completo.**
- **Requisitos:** clave de TMDb y de OMDb (`movie-graph-rag-ontologies/.env.example`), MovieLens descargado y `data/scripts/pipeline.py --max-movies 5000`.
- **No será idéntico al de la evaluación:** TMDb cambia con el tiempo, y las sinopsis del grafo evaluado se tradujeron con Google Translate (`movie-graph-rag-backend-fastapi/scripts/translate_plot_summaries.py`).

---

## 3. OMDb (Open Movie Database)

El ETL consulta <http://www.omdbapi.com/> (`i=tt…`, `plot=full`). **Ningún dato de OMDb llega al grafo**:
- **Calificaciones:** `movie:hasRating` y `movie:hasVoteCount` proceden de MovieLens en las 5.000 películas (verificado contra `ratings.csv`).
- **Sinopsis:** procedía del `overview` de TMDb.
- **Otros campos:** no hay propiedades de IMDb, Metascore ni premios.

Los términos de OMDb (<https://www.omdbapi.com/>: "All content licensed under CC BY-NC 4.0"; página legal del 12 de marzo de 2015, con prohibición de obras derivadas) solo serían relevantes si una versión futura del ETL incorporara esos datos.

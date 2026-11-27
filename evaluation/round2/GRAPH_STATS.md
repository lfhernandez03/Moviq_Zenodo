# Cifras del grafo (ronda 2)

> **Tabla 2 del artículo.** Medidas sobre el grafo completo de la evaluación, que no se distribuye; no se pueden recalcular desde este repositorio (ver la nota final).

Calculadas sobre Fuseki (`fuseki-dev`, dataset `/Cine`) después de todas las recargas, el 2026-11-24 17:03 UTC (commit `7547596`), con el script `evaluation/round2/graph_stats.py`. Todas las consultas son SELECT de solo lectura y usan estos prefijos:

```sparql
PREFIX movie: <http://www.semanticweb.org/movierecommendation/ontologies/2025/movie-ontology#>
PREFIX bridge: <http://www.semanticweb.org/movierecommendation/ontologies/2025/bridge-ontology#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
```

## Tripletas por archivo de origen

Los archivos se cargan en el grafo por defecto con `BE/scripts/round2_reload_fuseki.py` (un `PUT` del primero y `POST` del resto). Fuseki no guarda de qué archivo procede cada tripleta, así que el recuento por archivo se hace con rdflib sobre los archivos del repositorio, y su unión se contrasta con el grafo por defecto.

| Archivo | Ruta | Tripletas (rdflib) |
|---|---|---:|
| Ontología de películas (TBox) | `movie-graph-rag-ontologies/data/ontologies/base/movie-ontology.ttl` | 1.580 |
| Ontología de contexto (TBox) | `movie-graph-rag-ontologies/data/ontologies/base/context-ontology.ttl` | 399 |
| Ontología puente (TBox) | `movie-graph-rag-ontologies/data/ontologies/bridge/bridge-ontology.ttl` | 244 |
| Datos de películas (ABox) | `movie-graph-rag-ontologies/data/ontologies/instances/movies_data.ttl` | 561.953 |
| Datos del puente (ABox) | `movie-graph-rag-ontologies/data/ontologies/instances/bridge_data.ttl` | 106.385 |
| Métricas de red de julio de 2026 (ABox) | `movie-graph-rag-ontologies/data/ontologies/instances/network_metrics.nt` | 30.001 |
| **Suma de archivos** | | 700.562 |
| **Unión de archivos** (sin duplicados entre archivos) | | 700.562 |
| **Grafo por defecto en Fuseki** | | 700.562 |

Unión de archivos = grafo por defecto: **sí**. Ninguna tripleta se repite entre archivos.

## Cifras en Fuseki

| Cifra | Valor | Consulta |
|---|---:|---|
| Tripletas del grafo por defecto | 700.562 | `SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }` |
| Grafos nombrados (historial de usuarios) | 39 | `SELECT (COUNT(DISTINCT ?g) AS ?n) WHERE { GRAPH ?g { ?s ?p ?o } }` |
| Tripletas en grafos nombrados | 460 | `SELECT (COUNT(*) AS ?n) WHERE { GRAPH ?g { ?s ?p ?o } }` |
| Películas en el catálogo (FeatureFilm + ShortFilm) | 5.000 | `SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { VALUES ?t { movie:FeatureFilm movie:ShortFilm } ?m a ?t }` |
| Largometrajes (movie:FeatureFilm) | 4.973 | `SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { ?m a movie:FeatureFilm }` |
| Cortometrajes (movie:ShortFilm) | 27 | `SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { ?m a movie:ShortFilm }` |
| Películas con datos del puente | 5.000 | `SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { ?m bridge:compatibilityScore ?c }` |
| Individuos tipados movie:Movie por el puente | 5.000 | `SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { ?m a movie:Movie }` |
| Mapeos bridge:compatibleMood | 26.508 | `SELECT (COUNT(*) AS ?n) WHERE { ?m bridge:compatibleMood ?v }` |
| Mapeos bridge:compatibleCompanion | 16.050 | `SELECT (COUNT(*) AS ?n) WHERE { ?m bridge:compatibleCompanion ?v }` |
| Mapeos bridge:compatibleEnergyLevel | 10.712 | `SELECT (COUNT(*) AS ?n) WHERE { ?m bridge:compatibleEnergyLevel ?v }` |
| Mapeos bridge:compatibleTimeOfDay | 18.115 | `SELECT (COUNT(*) AS ?n) WHERE { ?m bridge:compatibleTimeOfDay ?v }` |
| Películas con bridge:isKidFriendly true | 489 | `SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { ?m bridge:isKidFriendly true }` |
| Tripletas con predicado del puente (bridge:) | 101.385 | `SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o FILTER(STRSTARTS(STR(?p), "http://www.semanticweb.org/movierecommendation/ontologies/2025/bridge-ontology#")) }` |
| Películas con más de un movie:hasTitle | 0 | `SELECT (COUNT(*) AS ?n) WHERE { SELECT ?m WHERE { ?m movie:hasTitle ?t } GROUP BY ?m HAVING (COUNT(?t) > 1) }` |
| Películas con sinopsis (movie:hasPlotSummary) | 4.909 | `SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { ?m movie:hasPlotSummary ?p }` |
| Directores distintos (movie:hasDirector) | 1.950 | `SELECT (COUNT(DISTINCT ?d) AS ?n) WHERE { ?m movie:hasDirector ?d }` |
| Géneros distintos (movie:hasMainGenre) | 20 | `SELECT (COUNT(DISTINCT ?g) AS ?n) WHERE { ?m movie:hasMainGenre ?g }` |
| Asignaciones película–género | 12.231 | `SELECT (COUNT(*) AS ?n) WHERE { ?m movie:hasMainGenre ?g }` |

**Individuos de la TBox** (OWL API, `robot measure`, Fase 1): movie 20 (géneros, tonos, clasificaciones, premios, países, idiomas y periodos de ejemplo), context 9, bridge 0. No están tipados como `owl:NamedIndividual`, así que no se cuentan con SPARQL.

Notas:
- **Catálogo:** 5.000 películas; el catálogo recomendable por defecto son los 4.973 largometrajes (los 27 cortometrajes solo se recomiendan si la consulta los pide, CHANGELOG 2.17).
- **Puente:** cubre las 5.000 películas. Los "mapeos" son las tripletas película → valor de contexto (`bridge:compatible*`). Los individuos `movie:Movie` los tipa el ABox del puente; la TBox del puente no tiene individuos (ROBOT `measure`: 0).
- **Grafos nombrados:** solo contienen historial de usuarios (`http://users/{id}/history`), no forman parte del catálogo y la evaluación no escribe en ellos.
- **Grafo completo y grafo publicado:** estas cifras se midieron sobre el grafo completo de la evaluación (`movies_data.ttl` con 561.953 tripletas). El repositorio público incluye una versión reducida (65.877 tripletas, sin texto ni imágenes de TMDb; ver `DATA_LICENSES.md`): cargada en Fuseki da 204.486 tripletas en el grafo por defecto y estas consultas devuelven otros valores (p. ej., 0 sinopsis).

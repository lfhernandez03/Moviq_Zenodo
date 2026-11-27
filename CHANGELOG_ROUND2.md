# CHANGELOG — Ronda 2 del artículo MOVIQ

Registro de todos los cambios de comportamiento hechos en la rama `fix/article-round2` (creada desde `fix/evaluation-for-statistics`, commit `3a986c6`). Es la fuente para redactar el artículo. **El sistema que se describe aquí difiere del evaluado en la tesis.**

> **Hashes de commit.** Los commits que se citan en este documento y en `evaluation/round2/RESULTS.md` (`3a986c6`, `e227386`, `7547596`, `d8e1c84`…) pertenecen al **repositorio de desarrollo, que es privado**. El repositorio público se creó con un único commit inicial a partir del árbol final (ver §Publicación). Cada registro de `evaluation/round2/results/*.jsonl` guarda en `git_commit` el commit con el que se ejecutó.

Rutas abreviadas: `BE/` = `movie-graph-rag-backend-fastapi/`, `ON/` = `movie-graph-rag-ontologies/`. Los números de línea se refieren al estado del archivo después del cambio.

## 0. Punto de partida

- La rama parte de `3a986c6`, que ya incluye los cambios de `BE/app/core/connection_explorer.py` que una auditoría interna previa describía como "sin commit": separador de comas en `FILTER(?movie NOT IN (...))` y un salto por perfil de mood en el BFS. Se conservan por decisión del autor. El BFS del GDS se rehace en la Fase 4.

---

## Fase 1. Ontologías válidas en OWL 2 DL y consistentes

Validación completa en `evaluation/round2/ontology_validation/` (comandos, salidas de ROBOT y métricas).

| # | Cambio | Por qué | Archivo y líneas | Efecto esperado |
|---|---|---|---|---|
| 1.1a | `rdfs:range xsd:Literal` → `rdfs:range rdfs:Literal` en 11 propiedades de datos (`genreName`, `genreDescription`, `themeDescription`, `toneName`, `toneDescription`, `countryName`, `periodName`, `languageName`, `ratingDescription`, `awardName`, `roleDescription`) | `xsd:Literal` no existe. La OWL API lo trataba como clase y esas 11 propiedades quedaban con *punning* objeto/datos, fuera de OWL 2 DL | `ON/data/ontologies/base/movie-ontology.ttl:1124, 1130, 1184, 1194, 1207, 1217, 1230, 1256, 1273, 1289, 1370` | Ninguno en recomendaciones (Fuseki no razona). Prop. de objeto de movie: 56 → 45 |
| 1.1b | `xsd:gYear` → `xsd:integer` en `periodStartYear`, `periodEndYear` y `awardYear`, y en los 3 literales de ejemplo | `xsd:gYear` no está en el mapa de tipos de OWL 2 | `movie-ontology.ttl:1234-1244, 1311-1315, 2024, 2028-2029` | Ninguno en recomendaciones |
| 1.1c | `xsd:date` → `xsd:dateTime` en `releaseDate`, `hasBirthDate` y `ratingDate` | `xsd:date` no está en el mapa de tipos de OWL 2 | `movie-ontology.ttl:828, 1072, 1114` | Ver 1.2 |
| 1.1d | `xsd:duration` → `xsd:integer` (minutos) en `hasDuration` y `screenTime`, con `rdfs:comment` de la unidad | `xsd:duration` no está en el mapa de tipos de OWL 2. Ninguna de las dos se usa en el ABox (la duración real es `movie:runtime`, ya `xsd:integer`) | `movie-ontology.ttl:834-841, 1354-1361` | Ninguno |
| 1.1e | Declaradas como `owl:Class` las 13 clases externas: `schema:{Movie, Person, Actor, MovieDirector, Genre, Rating}`, `dbo:{Film, Person, Actor, Director, Award}`, `foaf:Person` y `linkedmdb:Genre` (prefijo `movie:` en ese archivo) | OWL 2 DL exige declarar las entidades usadas en `owl:equivalentClass` | `movie-ontology.ttl:66-82` | Ninguno en recomendaciones. Clases de movie: 87 → 86 (sale `xsd:Literal`) |
| 1.1f | `genreName` sigue siendo `owl:FunctionalProperty`. Los 5 géneros de ejemplo (`:Action`, `:Drama`, `:Comedy`, `:SciFi`, `:Horror`) tienen ahora un único `genreName` sin etiqueta de idioma (igual que el ABox, p. ej. `"Action"`), y la traducción pasa a `rdfs:label` con `@en`/`@es` | 4 individuos tenían dos `genreName` (en/es), lo que hacía **inconsistente** la ontología con HermiT | `movie-ontology.ttl:1748-1750` (comentario + axioma), `:1920-1950` (individuos) | movie y bridge pasan a ser consistentes. Sin efecto en recomendaciones: las consultas usan los géneros del ABox (`…/data/genre/…`) |
| 1.1g | Eliminadas las 2 reglas SWRL serializadas en RDF (`urn:swrl:rule:runtime_constraint`, `urn:swrl:rule:children_constraint`, 125 líneas) y los prefijos `swrl:`/`swrlb:`. Su contenido se conserva como dos `rdfs:comment` de la ontología, en sintaxis legible | Las reglas no se reconocían como DL-safe (27 usos de vocabulario `swrl:` como propiedades no declaradas) y ningún componente las ejecutaba | `ON/data/ontologies/bridge/bridge-ontology.ttl:564-580` | Ninguno en recomendaciones (nunca se ejecutaron). Axiomas totales de bridge: 191 → 162 |
| 1.2 | `releaseDate` en el ABox: los 4.974 literales `"AAAA-MM-DD"^^xsd:date` pasan a `"AAAA-MM-DDT00:00:00"^^xsd:dateTime`. El generador usa un nuevo método `_release_datetime` que hace lo mismo | Coherencia con el rango corregido en 1.1c | `ON/data/ontologies/instances/movies_data.ttl` (4.974 líneas); `ON/data/scripts/rdf/rdf_generator.py:140-152, 282-286` | Ninguno: todos los consumidores del backend extraen el año con `str(releaseDate)[:4]` y `ORDER BY ?releaseDate` ordena igual. Tripletas del archivo sin cambios (561.953) |
| 1.3 | `bridge/catalog-v001.xml` con rutas relativas: `movie-ontology` → `../base/movie-ontology.ttl`, `context-ontology` → `../base/context-ontology.ttl`, `bridge-ontology` → `bridge-ontology.ttl` | Apuntaba a `file:/C:/Users/luish/...` y mapeaba `movie-ontology` a `bridge-ontology.ttl` | `ON/data/ontologies/bridge/catalog-v001.xml` | Permite validar el puente con sus importaciones en cualquier máquina |

### Resultado de la validación

| Ontología | Perfil OWL 2 DL | HermiT |
|---|---|---|
| movie | ✔ | ✔ consistente, 0 clases insatisfacibles |
| context | ✔ | ✔ consistente, 0 clases insatisfacibles |
| bridge (+ importaciones) | ✔ | ✔ consistente, 0 clases insatisfacibles |

### Métricas oficiales (OWL API, `robot measure --metrics extended`)

| Ontología | Axiomas totales | Axiomas lógicos | Clases | Prop. de objeto | Prop. de datos | Individuos |
|---|---:|---:|---:|---:|---:|---:|
| movie | 1.226 | 530 | 86 | 45 | 82 | 20 |
| context | 277 | 140 | 6 | 8 | 19 | 9 |
| bridge | 162 | 66 | 6 | 12 | 12 | 0 |
| **Total** | **1.665** | **736** | | | | |

**Para el artículo:** sustituir "876 axiomas" por estas cifras e indicar que son de la OWL API (ROBOT 1.9.11). Las ontologías ya pueden describirse como OWL 2 DL y consistentes (HermiT), siempre que se cite esta versión corregida.

---

## Fase 2. Correcciones del pipeline

Rutas relativas a `BE/` salvo indicación. Pruebas nuevas en `BE/tests/test_round2.py` (45 casos).

| # | Cambio | Por qué | Archivo y líneas | Efecto esperado en métricas |
|---|---|---|---|---|
| 2.1 | **Filtro infantil.** `infer_children_age_hint` reconoce inglés: marcadores explícitos de edad temprana (*young children/kids*, *little ones*, *small kids*, *toddler(s)*, *baby/babies*, *infant(s)*, *preschool(ers)*, *kindergarten*, *grandkids*), adolescentes (*teen(s)*, *teenager(s)*, *teenage*, *tween(s)*) y menciones genéricas (*kid(s)*, *child(ren)*, *niños/as*, *hijos/as*), que se tratan como `"young"`. Orden: edad temprana explícita > adolescente > genérica > adulto. Nueva función `requires_kid_filter(ctx)`: filtro duro si `children_age_hint == "young"` **o** el LLM devuelve `hasChildren=true`, salvo que la consulta diga que son adolescentes o adultos. El filtro `?movie bridge:isKidFriendly true` se aplica en **todas** las estrategias, incluidas `centrality_ranking` y `broad` | Solo reconocía español: Q5 ("young children") nunca aplicaba el filtro duro | `app/core/conversation_context.py:32-93`; `app/core/query_strategy.py:237-398` (`hard_kid_filter = requires_kid_filter(ctx)`) | Q5 (y Q10 si el LLM marca `hasChildren`) solo recuperan películas `isKidFriendly`: pools más pequeños y cumplimiento de la restricción infantil = 1,0 por construcción |
| 2.2 | **Escala del rating.** `_RATING_MAX = 5.0` (antes 10). `check_rating_scale()` lanza `RatingScaleError` si algún rating cae fuera de [0, 5]; se ejecuta en `_norm_rating` y sobre todos los candidatos en `score_candidates`. El generador (`rdf_generator.py`) escribe `hasRating` en 0–5 (antes ×2), coherente con el TTL publicado; IMDb y TMDb (0–10) se dividen entre 2 | Los datos están en 0–5 (mín. 0,75, máx. 5,0) y se dividían entre 10: el componente de rating quedaba ≤0,5 | `app/core/scorer.py:14-35, 185-190, 460`; `ON/data/scripts/rdf/rdf_generator.py:553-565` | El componente de rating se duplica (ahora llega a 1,0) y pesa más frente al semántico y al de género: cambia el orden del top-5 |
| 2.3 | **Títulos.** El puente ya no copia `movie:hasTitle` ni `movie:runtime` (el regex cortaba en el primer apóstrofo). Títulos y duraciones viven solo en `movies_data.ttl`. Verificado en Fuseki tras la recarga: 5.000 `hasTitle` y **0 películas con más de un título** | 50 películas tenían un segundo `hasTitle` truncado ("Howl", "Schindler", "It") que podía acabar en el top-5 y en la narrativa | `ON/data/scripts/rdf/regenerate_bridge_data.py` (`to_ttl`, sin `hasTitle` ni `runtime`); `ON/data/ontologies/instances/bridge_data.ttl` | Desaparecen los títulos truncados de las listas y narrativas, y el GDS por títulos deja de fallar en esos casos |
| 2.4 | **Compañía.** El prompt de extracción ofrece `"alone"` (antes `"solo"`) y `COMPANION_MAP` acepta además `"solo"` como alias de `"alone"` | `"solo"` se descartaba y la compañía se perdía | Prompt: `app/adapters/llm/groq_recommendation_llm_adapter.py:58-112` (enum `companionType` y regla); mapa: `app/core/ontology_query_builder.py:31-37` | Q8 ("alone") activa `ontology_full` con compañía |
| 2.5 | **`year_range`.** `UserContext.year_range` (nuevo) se rellena desde el LLM (validado: 2 enteros entre 1870 y 2100, ordenados). Filtro duro en todas las estrategias: `FILTER(BOUND(?releaseDate) && YEAR(?releaseDate) >= a && YEAR(?releaseDate) <= b)`; las películas sin fecha quedan fuera | El extractor lo devolvía y nadie lo usaba (Q6, "90s") | `app/domain/entities/recommendation_models.py:35`; `app/adapters/llm/groq_recommendation_llm_adapter.py` (`_parse_year_range`, `_context_from_llm:443`); `app/core/ontology_query_builder.py:242-279` (`hard_constraint_filters`) | Q6 solo recupera películas de 1990–1999: cumplimiento del rango = 1,0; pool distinto al de mayo |
| 2.6 | **Compatibilidad contextual dependiente de la consulta.** Sustituye a `bridge:compatibilityScore` en el componente semántico. Fórmula: sea D(q) ⊆ {mood, companion, energy, time} el conjunto de dimensiones **presentes en la consulta** y V_m(d) los valores `bridge:compatible*` de la película m; entonces **C(m, q) = \|{d ∈ D(q) : v_q(d) ∈ V_m(d)}\| / \|D(q)\|**, indefinido si D(q) = ∅. Valores: mood = `translate_mood(ctx.mood)`; companion = `translate_companion(ctx.companion, niños)` (family + niños → `family_with_kids`); energy = `translate_energy(ctx.energy)`; time = `ctx.time_of_day_query`. Para que energía y momento puedan estar presentes, el prompt de la Etapa 1 añade `energy` (low/medium/high) y `time_of_day` (morning/afternoon/evening/night), **solo si la consulta los dice explícitamente**; el reloj del servidor ya no interviene. Ramas: A, B y C cuando D(q) ≠ ∅ (aunque C(m,q) = 0 para esa película); D cuando D(q) = ∅. La serendipia usa C(m,q) como factor de compatibilidad. Pesos sin cambios (`BRANCH_WEIGHTS`; cada rama suma 1,00) | El valor estático era 0,9 en 998 de 1.000 películas e igual para todas las consultas | `app/core/context_compatibility.py` (completo, 65 líneas); `app/core/scorer.py:150-176, 271-352, 422-496`; prompt: `groq…adapter.py:58-112`; `UserContext.time_of_day_query` (`recommendation_models.py:37`) | El componente semántico deja de ser constante entre consultas. **Limitación observada en el humo:** cuando la estrategia ganadora ya filtra en SPARQL por mood o compañía, todos los candidatos coinciden y C = 1,0. Solo discrimina en pools mixtos (agregación cold-start) o en dimensiones no filtradas (momento) |
| 2.7 | **Cobertura del puente: 5.000/5.000.** `regenerate_bridge_data.py` reescrito: genera el puente para todas las `movie:FeatureFilm` a partir de sus géneros y su certificación, con las mismas tablas de reglas que antes y valores en inglés. **Reproducibilidad comprobada:** con `--no-genre-aliases`, las tripletas `bridge:` de las 1.000 películas originales son **idénticas** (20.534/20.534). **Corrección de alias** (decisión del autor): `Sci-Fi`→`Science Fiction`, `Children`→`Family` y `Musical`→`Music` antes de aplicar las tablas; cambia 216 de las 1.000 originales. Parseo con rdflib y salida determinista | Cubría 1.000 de 5.000 películas (20 %), y los 3 géneros nunca coincidían con las tablas | `ON/data/scripts/rdf/regenerate_bridge_data.py` (completo); `ON/data/ontologies/instances/bridge_data.ttl` (106.385 tripletas y 5.000 películas; `family_with_kids` en 510, antes 74; `isKidFriendly true` en 521, antes 109) | Las estrategias `ontology_*` pueden recuperar cualquier película del catálogo; cambian los pools y Onto-Recall (el pool semántico, definido como candidatos con `compatibilityScore > 0`, pasa a incluir todo candidato) |
| 2.8 | **Diversidad del MMR.** `sim(a, b) = \|G_a ∩ G_b\| / \|G_a ∪ G_b\|` (Jaccard sobre el conjunto completo de `hasMainGenre`), 0 si ambos están vacíos. La deduplicación por URI ya no depende de la fila de género: todos los valores por película salen de los atributos del grafo (`graph_attributes.fetch_attributes`), y `_genre_match` usa el conjunto completo (vale 1 si **algún** género pedido está en él). `Movie.genre` queda solo como etiqueta de visualización. `score_candidates` separa el scoring del MMR para el análisis de λ | La deduplicación etiquetaba cada película con el género pedido: la similitud era constante y λ no tenía efecto | `app/core/scorer.py:205-249 (_genre_match), 355-395 (_similarity, _mmr_select), 422-529`; `app/core/graph_attributes.py` (nuevo) | λ pasa a tener efecto; el test `test_lambda_changes_selection` lo demuestra (λ = 1 → dos películas de acción; λ = 0,5 → acción + drama). El ILD con géneros completos es > 0 en general |
| 2.9 | **Narrativa anclada al grafo (Etapa 5).** Por cada película del top-5 el LLM recibe una ficha: título en formato natural ("The Dark Knight Rises"), año, duración, géneros, director o directores, `isKidFriendly`, sinopsis (`hasPlotSummary`, máx. 1.200 caracteres; "not available" si falta) y dimensiones de contexto que coinciden (p. ej. `mood=nervous, companion=alone, time=night (3 of 3)`). El nuevo prompt de sistema tiene 5 reglas: usar **solo** la ficha; no inventar trama, escenas, personajes, actores, premios ni citas; sin sinopsis, no describir la trama; no mencionar otros títulos salvo el que nombre el usuario; copiar año, duración y director tal cual; títulos en negrita. Las instrucciones por tipo ya no piden "describe scenes" ni invitan a marcar favoritos (eso contradecía `FORBIDDEN_PHRASES`). El juez evalúa relevancia, especificidad con los hechos dados y contención. **Temperatura 0,2** (antes 0,5) | El LLM solo recibía título, género y puntajes ≈0,9, y se le pedía describir trama y escenas: todo salía de su conocimiento paramétrico | `groq…adapter.py:114-153 (instrucciones y sistema), 611-662 (_fact_sheet_lines, _build_prompt), 747-808 (generate_grounded_explanation)`; `app/adapters/llm/explanation_evaluator.py:69-91, 129-133`; `app/core/config.py:31-46` (`llm_temperature_narrative = 0.2`); `recommendation_use_case.py:137-145 (narrative_payload)` | La fidelidad pasa a ser medible (2.10). Narrativas algo más secas; el juez puntuó 0,6, 0,7 y 0,8 en el humo |
| 2.10 | **Verificador de fidelidad.** `verify_narrative(text, fact_sheets, catalog, query, allowed_numbers)` devuelve las afirmaciones no respaldadas: `title_not_in_top5` (título del catálogo fuera del top-5, salvo el citado en la consulta; si tiene varias palabras debe coincidir con sus mayúsculas exactas; si tiene una, solo cuenta resaltado o en mayúscula a mitad de frase), `unrecognized_title` (texto en negrita, cursiva o comillas con forma de título que no es del top-5), `year_mismatch`, `runtime_mismatch` (minutos exactos; "N hours" con tolerancia de 15 min) y `director_mismatch` (director del catálogo, o nombre tras "directed by", que no dirige las películas en contexto). Alcance de cada hecho: las películas citadas en la misma frase; si no hay, las de la frase anterior; si tampoco, cualquiera del top-5. Se permiten los números de la consulta (duración máxima y años del rango). Normaliza guiones Unicode (U+2011). **Límites declarados:** no verifica números escritos con palabras ni afirmaciones de trama parafraseadas | No había ninguna comprobación de fidelidad | `app/core/narrative_verifier.py` (nuevo, 344 líneas; `verify_narrative:213`); integración: `recommendation_use_case.py:148-170, 314-318`; reverificación offline: `evaluation/round2/reverify_narratives.py` | Nueva métrica de fidelidad de la narrativa (Fase 4). En el humo, la primera versión del verificador dio falsos positivos: palabras comunes que también son títulos ("Kids", "Together", "Focus") y "BURN‑E" escrito con U+2011. Se corrigieron con tests de regresión y se reverificó sin LLM: 3/3 narrativas respaldadas |
| 2.11 | **Juez LLM.** `parse_judge_score` devuelve `None` si la respuesta no se puede leer (antes 1,0), y `_call_judge` devuelve `None` si la llamada falla (antes 1,0). Con `None`: `judgeStatus="error"`, `approved=False`, el fallo queda en el registro de llamadas y, en modo estricto, la consulta se invalida (`LlmUnavailableError`) | Un fallo del juez aprobaba la narrativa | `app/adapters/llm/explanation_evaluator.py:94-117`; `groq…adapter.py:719-745, 785-795` | Ninguno si el juez responde; los fallos dejan de ocultarse |
| 2.12 | **Registro de llamadas y fin del respaldo silencioso.** Toda llamada a Groq pasa por `_chat()`, que registra etapa, modelo, temperatura, seed, `reasoning_effort`, `max_completion_tokens`, latencia, `finish_reason`, tokens y error (`llm_call_log.py`, contextvar por petición). Cada respuesta incluye: `llm` (modelo, temperaturas por etapa, nº de llamadas y de fallidas, `callLog`); `contextExtracted.confidence` y `extraction_source` (`llm` o `keyword_fallback`); `narrativeQuality` (fuente, juez y regeneraciones); `narrativeVerification`; `strategyAttempts` (nombre, filas y películas únicas); `poolSize`; `mmrLambda`; y `timingsMs` por etapa. En modo estricto (`LLM_STRICT=true`), cualquier fallo del LLM (extracción, narrativa o juez) lanza `LlmUnavailableError`; fuera de él, el respaldo por palabras clave queda marcado en `extraction_source` y en el log. `sparqlQuery` es ahora la consulta de la estrategia ganadora (antes, la primera de la lista) | `confidence` no se exponía y el respaldo por palabras clave podía pasar inadvertido, como ocurrió en la auditoría con el modelo retirado | `app/adapters/llm/llm_call_log.py` (nuevo); `groq…adapter.py:262-322 (_chat), 486-499 (extract_user_context)`; `app/core/config.py:29-46`; `recommendation_use_case.py:225-345, 403-452` | Trazabilidad completa; la evaluación ya no puede degradarse sin que conste |
| 2.13 | **Exclusiones por género** (hallazgo nuevo; decisión del autor). `split_exclusions` separa los géneros del catálogo (con alias: *science fiction*→`sci-fi`, *family*→`children`, *scary*→`horror`…) de las subcadenas de título. Los géneros se excluyen con `FILTER NOT EXISTS { ?movie movie:hasMainGenre/movie:genreName ?_xg . FILTER(LCASE(STR(?_xg)) IN (…)) }`; lo demás (p. ej. títulos de favoritos) sigue con `!CONTAINS` sobre el título. Se aplica en todas las estrategias | "nothing with action" filtraba los títulos que contenían "action", no el género | `app/core/ontology_query_builder.py:198-279` | Ninguno en los 10 escenarios, que no tienen exclusiones; necesario para la métrica de restricciones y las líneas base |
| 2.14 | **`kidFriendly` en la respuesta** (defecto previo). `Movie.from_fuseki_row` hacía `bool("false")`, que en Python vale `True` | `kidFriendly` salía `True` para toda película con puente | `app/domain/entities/recommendation_models.py:160-168` | Solo afecta a la salida y a la ficha de la narrativa |
| 2.15 | **Muestreo cold-start reproducible.** `build_strategy(..., rng=random.Random(seed))`: el muestreo de 4 géneros para consultas sin señal usa el RNG recibido | `random.sample` sin semilla hacía irreproducible Q9 | `app/core/query_strategy.py:237-300` | Ninguno en el método; la evaluación fija la semilla por escenario |

**Ajustes tras el punto de control 1** (decisiones del autor del 2026-11-24):

| # | Cambio | Por qué | Archivo y líneas | Efecto esperado en métricas |
|---|---|---|---|---|
| 2.16 | **Regla `isKidFriendly` endurecida** (sustituye a la de 2.7). (1) Ninguna película con género Horror, War o Thriller es apta. (2) Certificación G → apta. (3) PG → apta solo si tiene Children, Animation o Family. (4) PG-13, R y NC-17 → no apta. (5) Sin certificación, incluida `NR` (*Not Rated*, tratada como "sin certificación") → exige Children o Family; Animation sola ya no basta. La regla anterior se conserva como `_is_kid_friendly_legacy` (`--legacy-kid-rule`), y con ella el generador reproduce byte a byte el `bridge_data.ttl` anterior. **Resultado: 489 películas aptas (antes 521)**: 478 con certificación (220 G y 258 PG) y 11 sin ella (6 sin certificación y 5 `NR`). Por comparación, la regla literal propuesta ("con certificación, solo G o PG", sin filtro de géneros) habría dado 1.098, porque admitía todas las PG, incluidas *Jaws* y *Gremlins* (PG, Horror); se descartó por no endurecer | *Grave of the Fireflies* y *End of Evangelion* (`NR`, Animation) pasaban el filtro infantil, porque bastaba Animation sin certificación | `ON/data/scripts/rdf/regenerate_bridge_data.py:145-182`; `ON/data/ontologies/instances/bridge_data.ttl` | Pool infantil más pequeño y más adecuado. Q5 y Q10: ver "Antes y después" |
| 2.17 | **Cortometrajes.** Las 27 películas con duración conocida < 40 min pasan de `movie:FeatureFilm` a `movie:ShortFilm` (ambas clases son disjuntas en la TBox, `movie-ontology.ttl:1758`), en `movies_data.ttl` (27 líneas) y en el generador (`SHORT_FILM_MAX_MINUTES = 40`). Todas las estrategias consultan `?movie rdf:type movie:FeatureFilm`, así que quedan excluidas por defecto. Solo se incluyen (con `VALUES ?_mtype { movie:FeatureFilm movie:ShortFilm }`) si la consulta las pide explícitamente: "short film(s)", "shorts", "short movie(s)", "cortometraje(s)", "cortos", o `runtime_max < 40`. "Something short" no cuenta como petición explícita. El puente y el índice del verificador cubren ambas clases. 26 películas sin duración siguen como `FeatureFilm` | Los cortos de 6–10 min con pocas calificaciones dominaban el top-5 infantil (Paperman, BURN‑E) | `ON/data/scripts/rdf/rdf_generator.py:26, 227-233`; `ON/data/ontologies/instances/movies_data.ttl`; `app/core/conversation_context.py:84-101`; `app/core/query_strategy.py:73-82, 278, 294, 400`; `app/core/narrative_verifier.py` (`load_catalog_index`) | **Catálogo recomendable por defecto: 4.973 películas** (catálogo total: 5.000). Sirve de denominador para la cobertura de catálogo (Fase 4) |
| 2.18 | **Duración máxima: restricción dura en todas las estrategias**, incluidas `ontology_mood_companion`, `ontology_companion_only`, `community_*`, `centrality_ranking` y `broad`. Ahora forma parte de `hard_constraint_filters(runtime_max=…)`: `FILTER(BOUND(?runtime) && ?runtime <= N)`. **Cambio de semántica:** antes era `!BOUND(?runtime) || …`; ahora las películas sin duración (26) quedan fuera cuando la consulta fija un máximo, igual que las películas sin fecha con `year_range` | Las dos estrategias relajadas podían devolver películas más largas que el máximo pedido | `app/core/ontology_query_builder.py:242-292`; `app/core/query_strategy.py` (`common["runtime_max"]` y filtros de `_genre_filter_sparql`, `_community_sparql` y `hard_filters`) | Cumplimiento de la duración = 1,0 por construcción en MOVIQ; Q7 ("under 90 minutes") puede tener pools más pequeños |
| 2.19 | **Rating bayesiano.** El componente de rating es bayes(R, v)/5 con **bayes = (v·R + m·C)/(v + m)**: v = número de calificaciones de MovieLens (`movie:hasVoteCount`), R = media de la película (`movie:hasRating`), **C = Σv·R/Σv = 3,5196** (media de las 94.834 calificaciones de las 5.000 películas del catálogo) y **m = 8** (mediana de v en el catálogo). Se comprobó que `hasVoteCount` y `hasRating` coinciden exactamente con `ratings.csv` en las 5.000 películas. C y m se calculan del grafo (`rating_prior()`, FeatureFilm + ShortFilm) y se cachean. Si una película no tuviera v se usaría R (no ocurre). El rating bruto queda registrado como `rating_raw` (informativo, sin peso). Las líneas base que ordenan por rating usarán la misma función | Las medias con 2–5 calificaciones (p. ej. *Lamerica*, R = 5,0 con v = 2) dominaban | `app/core/graph_attributes.py:188-245`; `app/core/scorer.py:279-330, 474-481` | Las películas con pocas calificaciones bajan (Lamerica: 5,0 → 3,82); sube el peso de los clásicos muy calificados (Fight Club, Schindler's List) |
| 2.20 | **Estadísticas de C(m,q) en el pool** (sin cambiar el diseño). `context_pool_stats(scored)` registra en cada respuesta (`contextPoolStats`) el tamaño del pool, las dimensiones presentes, cuántos candidatos tienen C < 1, cuántos C = 0 y, por dimensión, cuántos no coinciden. El scoring se separa en `score_candidates` + `select_with_mmr` para conservar la lista puntuada | Hacer visible cuándo C es constante en el pool | `app/core/scorer.py:555-580`; `recommendation_use_case.py:278-281, 474` | Solo trazabilidad. En el humo v2: C < 1 en 0 de 27, 0 de 40 y 0 de 40 candidatos |
| 2.21 | **Escritura en Fuseki.** `archive_context` (historial de contexto del usuario, SPARQL Update) necesita credenciales: en `fuseki-dev` toda escritura exige autenticación, y el `.env` del backend no define `FUSEKI_USER`/`FUSEKI_PASSWORD`, así que en este entorno el historial no se guarda (el fallo queda en el log). Se añade `BE/.env.example` (sin secretos) con `FUSEKI_USER`, `FUSEKI_PASSWORD`, `FUSEKI_ADMIN_USER` y `FUSEKI_ADMIN_PASSWORD`, y la configuración LLM de la Fase 3; `.gitignore` deja de ignorar `.env.example` | Documentar un fallo silencioso de producción | `BE/.env.example`; `BE/.gitignore` | **Ninguno en la evaluación**, que no archiva (`archive=False`) y usa un usuario nuevo por consulta |
| 2.22 | **Verificador: abreviaturas.** El separador de frases ya no corta tras abreviaturas (Mr., Mrs., Dr., St., Jr., vs., …) ni dentro de los títulos del top-5 | Falso positivo en el humo v2: "**Fantastic Mr. Fox** (2009), directed by Wes Anderson" se partía en "Mr." y el año y el director se comparaban con otra película | `app/core/narrative_verifier.py:195-210, 290` | Menos falsos positivos de fidelidad. Test de regresión añadido; reverificadas sin LLM las narrativas del humo v1 y v2 |

### Restricciones duras: comportamiento resultante

Actualizada tras 2.17 y 2.18:

| Restricción | Dónde se aplica | Relajación | Películas sin el dato |
|---|---|---|---|
| `isKidFriendly` (niños: regex "young" o `hasChildren` del LLM, salvo adolescentes o adultos) | Todas las estrategias | Nunca | No aplica (las 5.000 tienen la propiedad) |
| Duración máxima | Todas las estrategias (desde 2.18) | Nunca | Excluidas (26 sin `runtime`) |
| Rango de años | Todas las estrategias | Nunca | Excluidas (26 sin `releaseDate`) |
| Géneros excluidos | Todas las estrategias | Nunca | No aplica |
| Solo largometrajes (`FeatureFilm`) | Todas las estrategias | Se admiten `ShortFilm` solo con petición explícita (2.17) | No aplica |

Restricciones que **no** son filtro duro en MOVIQ: los géneros pedidos (filtran en las estrategias `ontology_*` con géneros y en `genre_filter`, pero `broad` y la agregación cold-start pueden traer otros), el mood, la compañía, la energía y el momento (son señales del puente: filtran en algunas estrategias y puntúan en C(m,q)).

### Datos y Fuseki

- **Respaldo previo a cualquier escritura:** `C:\Users\PC\Documents\MOVIQ_fuseki_backups\Cine_2026-11-23_22-34-47.nq.gz` (616.271 cuádruplas; SHA-256 `d122b6fa984107a7a442049bbacf5ae2df0caa961db4acf242822bb5bb34c8fd`). Hay otra copia en `fuseki-dev:/fuseki/backups/`.
- **Métricas de red de la Fase 6** (30.001 tripletas: `degreeCentrality`, `betweennessCentrality`, `pageRank`, `clusteringCoefficient`, `belongsToCluster`, `clusterLabel` y `communityModularity`): exportadas tal cual desde Fuseki a `ON/data/ontologies/instances/network_metrics.nt` (N-Triples ordenadas). No se recalcularon: dependen solo de directores y géneros, que no cambiaron; además, recalcularlas exigiría llamadas a Groq para las etiquetas, y Louvain no es determinista.
- **Recarga** con `BE/scripts/round2_reload_fuseki.py`: `PUT` de `movie-ontology.ttl` al grafo por defecto (que lo reemplaza), seguido de `POST` de `context-ontology.ttl`, `bridge-ontology.ttl`, `movies_data.ttl`, `bridge_data.ttl` y `network_metrics.nt`. Los grafos nombrados de historial no se tocan. Las escrituras en `fuseki-dev` requieren el usuario admin (variables `FUSEKI_ADMIN_USER` y `FUSEKI_ADMIN_PASSWORD`).
- **Verificación** (`evaluation/round2/fuseki_reload_verification.json`):
  - grafo por defecto: **700.562** tripletas, igual a la unión rdflib de los 6 archivos;
  - 5.000 `FeatureFilm` y 5.000 películas con puente;
  - 0 películas con más de un `hasTitle`;
  - `hasRating` entre 0,75 y 5,0;
  - 4.974 `releaseDate`, todos en `xsd:dateTime`;
  - 521 películas con `isKidFriendly true` y 101.385 tripletas con predicado `bridge:`;
  - los 39 grafos nombrados, conservados.

### Pruebas

- Nuevas: `BE/tests/test_round2.py`, 45 casos (cambios 2.1, 2.2, 2.4, 2.5, 2.6, 2.8, 2.10, 2.11, 2.13 y 2.15). Pasan todos.
- `BE/tests/test_scorer_and_prompt.py`: ratings de prueba pasados a escala 0–5 (la comprobación 2.2 los rechazaba) y atributos del grafo derivados de las filas de prueba.
- Suite completa: **115 pasan, 27 fallan**. Los 27 fallos son anteriores a esta rama y no tienen relación con ella: 22 en `test_recommendation_endpoints.py` (`RuntimeError: MongoDB is not connected`) y 5 en `TestBuildPromptScoreKeys`, que prueban el adaptador Gemini (no se usa) con claves en español. `test_recommendation_adaptive_weights.py` no se puede importar porque el módulo que prueba no existe. Línea base antes de los cambios: 70 pasan y 27 fallan.

### Prueba de humo (punto de control 1)

- `evaluation/round2/run_smoke_phase2.py` → `evaluation/round2/smoke/phase2_smoke.json`. Configuración: modelo `openai/gpt-oss-120b`, `reasoning_effort=low`, `seed=42` (Groq lo acepta), temperaturas 0,1 / 0,2 / 0,1, modo estricto, un usuario nuevo por consulta, sin archivar en Fuseki y con el GDS desactivado (se rehace en la Fase 4).
- **Llamadas a Groq:** 9 en la ejecución guardada (3 por consulta, sin regeneraciones). Un primer intento gastó entre 3 y 5 llamadas en Q5 y su salida se perdió por un error de codificación de la consola al imprimir; el script ahora guarda tras cada consulta.
- Esa ejecución se conserva como `evaluation/round2/smoke/phase2_smoke_v1.json` (commit de código `1b4277b` + cambios de la Fase 2 sin commit).

### Ajustes tras el punto de control 1: datos, Fuseki y humo v2

**Segunda recarga de Fuseki** (tras 2.16 y 2.17):
- **Respaldo previo:** `C:\Users\PC\Documents\MOVIQ_fuseki_backups\Cine_2026-11-24_15-28-35.nq.gz` (701.022 cuádruplas; SHA-256 `b296531bc763a607aa86c0ddf617aaf986e6f85cb575dc3580393fc9fcee1e52`).
- **Misma secuencia** `PUT` + `POST` con `BE/scripts/round2_reload_fuseki.py`.
- **Verificación** (`evaluation/round2/fuseki_reload_verification.json`):
  - 700.562 tripletas, igual a la unión de los archivos;
  - 4.973 `FeatureFilm` y 27 `ShortFilm`; 0 `FeatureFilm` con duración < 40 y 0 `ShortFilm` con duración ≥ 40;
  - 5.000 películas con puente, 489 `isKidFriendly true` (478 certificadas);
  - 0 películas con títulos duplicados y 39 grafos nombrados conservados.

**Antes y después controlado de Q5 y Q10** (`evaluation/round2/kid_rule_before_after.py`, sin LLM, contexto fijo; resultados en `smoke/kid_rule_before.json` y `kid_rule_after.json`). Q5 usa el contexto que extrajo el LLM en el humo v1. Q10 nunca se ejecutó con LLM, así que su contexto es un **supuesto explícito** (familia con niños, género Adventure). "Después" incluye todos los ajustes 2.16 a 2.19, no solo la regla infantil.

| | Q5 antes | Q5 después | Q10 antes | Q10 después |
|---|---|---|---|---|
| 1 | Paperman (7 min) | WALL·E | BURN‑E (10 min) | WALL·E |
| 2 | Anne of Green Gables | Paddington | Howl's Moving Castle | The Wizard of Oz |
| 3 | BURN‑E (10 min) | It's a Wonderful Life | The Wizard of Oz | The Adventures of Milo and Otis |
| 4 | Grave of the Fireflies | Spirited Away | The Adventures of Milo and Otis | Spirited Away |
| 5 | The End of Evangelion | Fantastic Mr. Fox | Wallace & Gromit: The Best of Aardman | Fantastic Mr. Fox |

De Q5 salen los dos cortos (2.17) y las dos películas de animación para adultos (2.16). De Q10 salen el corto BURN‑E (2.17) y *Wallace & Gromit: The Best of Aardman Animation*, que es `NR` y no tiene el género Children, así que deja de ser apta (2.16). *Howl's Moving Castle* (PG, Animation) sigue siendo apta; la desplaza el reordenamiento bayesiano.

**Humo v2** (`smoke/phase2_smoke_v2.json`; mismas 3 consultas, **9 llamadas**, sin regeneraciones). La extracción del LLM fue idéntica a la de v1 en las tres consultas.

| | v1 | v2 |
|---|---|---|
| **Q5** top-5 | Paperman, Anne of Green Gables, BURN‑E, Grave of the Fireflies, End of Evangelion | WALL·E, Paddington, It's a Wonderful Life, Spirited Away, Fantastic Mr. Fox |
| Q5 juez / verificador | 0,6 / respaldada | 0,9 / respaldada (tras 2.22) |
| **Q6** top-5 | Lamerica, End of Evangelion, Man Bites Dog, Afterglow, Schindler's List | Fight Club, Arizona Dream, Schindler's List, End of Evangelion, Lamerica |
| Q6 juez / verificador | 0,7 / respaldada | 0,8 / respaldada |
| **Q8** top-5 | Cabin in the Woods, Audition, Silence of the Lambs, Perfect Blue, Dawn of the Dead | Cabin in the Woods, Audition, Silence of the Lambs, Sweeney Todd, Perfect Blue |
| Q8 juez / verificador | 0,8 / respaldada | 0,8 / respaldada |
| C < 1 en el pool (v2) | — | 0/27, 0/40, 0/40 |

Nota sobre Q6: *Fight Club* (1999, Action·Crime·Drama·Thriller) entra en "historical drama from the 90s" porque el rango de años y el género Drama se cumplen y el promedio bayesiano favorece sus 218 calificaciones. "Historical" no es un género del catálogo, así que el sistema no puede filtrarlo.

**Sinopsis (`movie:hasPlotSummary`).**
- **Cobertura:** 4.909 de 5.000 películas (98,2 %), sin etiqueta de idioma y como máximo una por película.
- **Idioma:** según una heurística de palabras funcionales, las 4.909 están en inglés. TMDb se consultó con `language=es-ES` y `BE/scripts/translate_plot_summaries.py` tradujo los resúmenes al inglés antes de generar el TTL. No queda ninguna en español.
- **Sin sinopsis (91):** la ficha de la narrativa dice "Synopsis: not available" y el prompt prohíbe describir la trama.
- **Una sinopsis en español** se pasaría tal cual. El prompt obliga a responder en inglés y a no añadir hechos, así que el LLM la parafrasearía en inglés. Esa paráfrasis no la comprueba el verificador (no verifica afirmaciones de trama). Con el catálogo actual no ocurre.

**Pruebas:** `tests/test_round2.py` pasa a 67 casos, con regla infantil, cortometrajes, duración dura, promedio bayesiano, estadísticas de C y abreviaturas. Suite completa: 136 pasan; siguen los mismos 27 fallos previos.

---

## Fase 3. Modelo de lenguaje

**Retiro de `llama-3.3-70b-versatile`.** El 2026-11-23 Groq respondió:

```
groq.NotFoundError: Error code: 404 - {'error': {'message': 'The model `llama-3.3-70b-versatile` does not exist or you do not have access to it.', 'type': 'invalid_request_error', 'code': 'model_not_found'}}
```

Lo devolvió en las 10 llamadas de una auditoría interna previa. Evidencia: `evaluation/round2/llm/llama-3.3-70b-versatile_404_2026-11-23.txt`. El listado de modelos del mismo día ya no contiene ningún modelo Llama de chat; solo quedan `meta-llama/llama-prompt-guard-2-*`, que son clasificadores de 512 tokens.

**Modelos disponibles** (`GET https://api.groq.com/openai/v1/models`, 2026-11-23; salida completa en `evaluation/round2/llm/groq_models_2026-11-23.json` y `.txt`):

| Modelo | Propietario | Contexto | Salida máx. | Activo | Tipo |
|---|---|---:|---:|---|---|
| `openai/gpt-oss-120b` | OpenAI | 131.072 | 65.536 | sí | texto, razonamiento |
| `openai/gpt-oss-20b` | OpenAI | 131.072 | 65.536 | sí | texto, razonamiento |
| `openai/gpt-oss-safeguard-20b` | OpenAI | 131.072 | 65.536 | sí | clasificador de seguridad |
| `qwen/qwen3.8-27b` | Alibaba Cloud | 131.072 | 16.384 | sí | texto |
| `allam-2-7b` | SDAIA | 4.096 | 4.096 | sí | texto (árabe/inglés) |
| `meta-llama/llama-prompt-guard-2-22m` / `-86m` | Meta | 512 | 512 | sí | clasificador |
| `whisper-large-v3` / `-turbo` | OpenAI | 448 | 448 | sí | audio |
| `canopylabs/orpheus-v1-english` / `-arabic-saudi` | Canopy Labs | 4.000 | 50.000 | sí | voz |

**Elección: `openai/gpt-oss-120b`** (decisión del autor). Es el modelo de texto de mayor capacidad del catálogo de Groq y tiene pesos abiertos (Apache 2.0), como Llama 3.3 70B. Las alternativas son más pequeñas (gpt-oss-20b, qwen3.8-27b) o especializadas. **Diferencia que el artículo debe declarar:** es un modelo de razonamiento (MoE), no un modelo instruct denso; genera tokens de razonamiento ocultos antes de la respuesta.

**Configuración fija** (`BE/app/core/config.py:29-49`; se puede sobrescribir por variables de entorno, ver `BE/.env.example`):

| Parámetro | Valor | Nota |
|---|---|---|
| `GROQ_MODEL` | `openai/gpt-oss-120b` | |
| `GROQ_REASONING_EFFORT` | `low` | Se envía como `reasoning_effort` |
| `GROQ_SEED` | `42` | Se envía como `seed`; Groq lo acepta con este modelo (verificado en el humo). El determinismo es de "mejor esfuerzo", no garantizado: por eso la evaluación hace 3 repeticiones por escenario |
| `LLM_REASONING_TOKEN_BUDGET` | 1.024 | Se suma a `max_completion_tokens` de cada llamada para que el razonamiento no trunque la salida |
| `LLM_STRICT` | `true` en evaluación | Cualquier fallo del LLM invalida la consulta |

**Parámetros por etapa** (todas las llamadas pasan por `_chat`, `groq_recommendation_llm_adapter.py:262-322`):

| Etapa | Temperatura | `max_completion_tokens` | Formato | Timeout | Llamadas por consulta |
|---|---:|---:|---|---:|---|
| 1. Extracción | 0,1 | 300 + 1.024 | `json_object` | 30 s | 1 |
| 5. Narrativa | 0,2 | 700 + 1.024 (`activity`: 200 + 1.024) | texto | 90 s | 1 + hasta 2 regeneraciones (problemas estáticos; juez < 0,6) |
| Juez | 0,1 | 100 + 1.024 | `json_object` | 30 s | 1 |
| Todas | — | — | `seed=42`, `reasoning_effort=low`, `top_p` por defecto | — | **3 a 5 en total** |

Los timeouts cambian respecto a la tesis (extracción 15 s → 30 s; narrativa y juez pasan a tener uno explícito) porque el modelo de razonamiento tarda más. En el humo las latencias fueron: extracción 0,7–1,1 s, narrativa 1,1–9,9 s y juez 0,5–5,6 s.

---

## Fase 4. Métricas redefinidas

Módulo nuevo `BE/app/core/eval_metrics.py` (funciones puras: no dependen del LLM ni de `compatibilityScore`). `BE/app/core/metrics.py` se reescribió sobre él para las respuestas de la API. Pruebas: `BE/tests/test_eval_metrics.py` (11 casos).

| # | Métrica | Definición exacta | Archivo y líneas | Notas |
|---|---|---|---|---|
| 4.1 | **ILD** | ILD = (1/C(n,2)) · Σ_{i<j} (1 − \|G_i ∩ G_j\| / \|G_i ∪ G_j\|), con G = conjunto completo de `hasMainGenre` (minúsculas). 0 si n < 2; distancia 0 si ambos conjuntos están vacíos | `eval_metrics.py:36-55`; `metrics.py` (`compute_ild`) | Antes era 0/1 sobre la etiqueta de una sola fila de género |
| 4.2 | **Novelty** | Novelty = (1/\|L\|) · Σ_{i∈L} −log2 pop(i), con pop(i) = u_i / U, donde u_i es el número de usuarios distintos que calificaron i en `ratings.csv` de ml-latest-small y U = 610. Unidades: bits; máximo log2(610) = 9,25 bits (película calificada por un solo usuario). También se reporta normalizada (bits / log2 U). **Películas sin calificaciones:** pop = 1/(U + 1). No ocurre en el catálogo: las 5.000 tienen ≥ 2 calificaciones, y u_i coincide con `hasVoteCount` en las 5.000 (verificado). Ruta del CSV: `MOVIELENS_RATINGS_CSV` (por defecto, la ruta del ETL) | `eval_metrics.py:59-104`; `metrics.py` (`default_popularity`) | Antes era 1 − peso de género del perfil: 0,5 constante sin favoritos |
| 4.3 | **Cobertura de catálogo agregada** | \|∪_escenarios top-k\| / \|catálogo\|. Denominador: **4.973** (`FeatureFilm`, el catálogo recomendable por defecto tras 2.17); también se reporta sobre 5.000 | `eval_metrics.py:111-113` | Se calcula por sistema, sobre todos los escenarios (y repeticiones) |
| 4.4 | **Cumplimiento de restricciones explícitas** | Para cada restricción presente en la consulta, fracción de películas recomendadas que la cumplen, **verificada contra los atributos del grafo**: `runtime ≤ máx` (sin duración = incumple), `isKidFriendly = true` cuando hay niños, ningún género excluido, **algún** género pedido presente (con alias: Family→Children, Science Fiction→Sci-Fi…) y año en el rango (sin fecha = incumple). **Agregado** = fracción de películas que cumplen **todas** las restricciones presentes. Se reporta por separado (`hard` / `not_hard`) según las restricciones que cada sistema aplica como filtro duro (tabla de la Fase 5). Fuente de las restricciones: `ConstraintSpec.from_context(ctx)`, el contexto extraído por el LLM | `eval_metrics.py:117-246` | Sustituye a la "Consistencia de Filtrado Ontológico" |
| 4.5 | **GDS** | Grafo bipartito NetworkX construido desde Fuseki: aristas película–director (`hasDirector`, 4.974), película–género (`hasMainGenre`, 12.231) y película–mood (**todos** los `bridge:compatibleMood`, 26.508); 5.000 películas y 6.982 nodos. hops(a, b) = (camino más corto)/2. GDS = (1/C(n,2)) · Σ min(hops, H_max)/H_max con H_max = 3; si no hay camino o hops > 3, se asigna H_max **por convención**. Se reportan siempre el número y el porcentaje de pares por convención. GDS = 1 por convención si n < 2 | `eval_metrics.py:250-322`; `metrics.py` (`default_projected_graph`) | Sustituye al BFS SPARQL de `connection_explorer.py`, cuyo salto por género no devolvía vecinos, el de director solo salía desde la película origen y el de mood usaba un único valor. **Observación:** con género y mood, casi todo par comparte algún valor, así que en el humo v2 los 30 pares están a 1 salto (GDS = 0,333, 0 % por convención). Ver la nota para el artículo más abajo |
| 4.6 | **Onto-Recall** | Definición sin cambios: \|top-k ∩ S\| / \|S\| (máx. 1), S = URIs del pool SPARQL con `compatibilityScore` > 0; 1,0 si S = ∅. Se reporta además \|S\| (`ontoPoolSize`) | `metrics.py` (`semantic_pool`, `compute_onto_recall`) | Con el puente al 100 % (2.7), S = todo el pool |
| 4.7 | **Fidelidad de la narrativa** | Fracción de narrativas cuyo verificador (2.10) no encuentra afirmaciones no respaldadas | `eval_metrics.py:326-329` | Solo narrativas generadas por el LLM |
| 4.8 | **Latencia** | `timingsMs` por etapa (`extraction`, `profile`, `sparql`, `scoring`, `metrics`, `narrative` incluido el juez, `verification`) y `total`, medidos con `perf_counter` dentro del caso de uso | `recommendation_use_case.py:_run` | Ya implementado en 2.12 |
| 4.9 | **Consistencia de Filtrado Ontológico eliminada** | `semantic_precision` sale de `ListMetrics`, de las respuestas de la API (`semanticPrecision`), del esquema de `metrics-report` y de los tests | `metrics.py`; `app/api/schemas/recommendation.py`; `app/api/v1/endpoints/recommendation.py`; `tests/conftest.py`; `tests/test_recommendation_endpoints.py` | Era tautológica (estático = 0,9) |

Otros cambios de la Fase 4:
- **`metrics-report`:** usa un usuario desechable nuevo por consulta (`__metrics_eval_<uuid>`) y no archiva en Fuseki (`archive=False`), así que todas sus consultas son cold-start. La evaluación del artículo no usa este endpoint, sino `evaluation/round2/run_evaluation.py` (Fase 6).
- El chat también usa el nuevo `compute_metrics` (sin `ConnectionExplorer`).

**Nota para el artículo sobre el GDS.** Con la especificación pedida (saltos por director, género y mood), el grafo proyectado es tan denso que el GDS pierde poder discriminante. Las estrategias `ontology_*` exigen un mood común, así que en MOVIQ cualquier par del top-5 está a 1 salto por construcción. Se reporta tal cual, con su porcentaje de pares por convención.

---

## Fase 5. Líneas base

Código en `evaluation/baselines/`: `common.py`, `popularity.py`, `content_no_ontology.py` y `llm_only.py`. Todas usan el mismo catálogo (las 5.000 películas de Fuseki; `FeatureFilm` por defecto y `ShortFilm` solo con petición explícita, como MOVIQ), k = 5 y las mismas métricas (`evaluation/round2/evaluate.py` sobre `app/core/eval_metrics.py`). `MovieAttributes` añade `certification` y `movie_type` (`BE/app/core/graph_attributes.py`).

| Línea base | Definición | Contexto que usa | LLM |
|---|---|---|---|
| **Popularidad** | Top-5 del catálogo por número de usuarios de MovieLens que calificaron la película (`ratings.csv`, ml-latest-small). Antes se aplican **solo** las restricciones duras: duración máxima, niños (regla 2.16), géneros excluidos y rango de años (este último, añadido tras el punto de control 2). Desempates: rating bayesiano y luego URI. **Equivale al filtrado colaborativo en cold-start:** un kNN de usuarios o ítems, o una factorización matricial, no tiene vecinos ni factores latentes para un usuario sin historial, y su respaldo estándar es el ranking no personalizado "más populares", que es exactamente lo que devuelve esta línea base | Contexto extraído por el LLM de MOVIQ (solo sus restricciones duras) | 0 llamadas |
| **Contenido sin ontología** | Candidatas: películas con **algún** género pedido (si la consulta pide géneros) que cumplen las restricciones duras sobre los atributos del grafo: duración, niños, géneros excluidos y rango de años. Orden: rating bayesiano (2.19) descendente, desempate por URI. Sin MMR. Ignora mood, compañía, energía y momento: no usa la ontología puente ni el scorer contextual | El mismo contexto extraído por el LLM | 0 llamadas |
| **Solo LLM** | El mismo modelo (`gpt-oss-120b`, `seed=42`, `reasoning_effort=low`, **temperatura 0,2**, JSON) recibe la consulta en bruto y devuelve 5 títulos con su año, sin acceso al grafo. Prompt: "Recommend exactly 5 real, existing movies that best fit the user's request…" (`llm_only.py`). Los títulos se emparejan con el catálogo y se reporta la **fracción emparejada**; las métricas se calculan solo sobre las emparejadas. Emparejamiento: formas normalizadas del título ("Title, The" ↔ "The Title"), título sin paréntesis y **cada título alternativo entre paréntesis** ("Twelve Monkeys (a.k.a. 12 Monkeys)" acepta "12 Monkeys"), sin acentos ni puntuación, sin distinguir mayúsculas y con artículo inicial opcional. Si varias películas comparten título, se elige la de año más cercano | Solo la consulta | 1 llamada por consulta |

**Filtro infantil en las líneas base:** aplican la misma función `_is_kid_friendly(genres, certification)` del generador del puente (2.16), calculada desde atributos de la ontología de películas, sin leer `bridge:isKidFriendly`. Por construcción da el mismo resultado.

**Restricciones que cada sistema aplica como filtro duro** (`SYSTEM_HARD_CONSTRAINTS`, `evaluation/baselines/common.py`). El cumplimiento (4.4) se reporta separando estas de las restricciones presentes que el sistema no filtra:

| Restricción | MOVIQ | Popularidad | Contenido sin ontología | Solo LLM |
|---|:-:|:-:|:-:|:-:|
| Duración máxima | ✔ | ✔ | ✔ | — |
| Niños (`isKidFriendly`) | ✔ | ✔ | ✔ | — |
| Géneros excluidos | ✔ | ✔ | ✔ | — |
| Rango de años | ✔ | ✔ (añadido tras el punto de control 2) | ✔ | — |
| Género pedido presente | — (filtra en la mayoría de estrategias, pero no en `broad` ni en la agregación cold-start) | — | ✔ | — |
| Solo largometrajes (salvo petición explícita) | ✔ | ✔ | ✔ | — (el LLM puede proponer cortos; se emparejan igualmente) |

**Prueba en 2 escenarios (punto de control 2):** `evaluation/round2/run_baselines_check.py` → `evaluation/round2/smoke/baselines_check.json`.
- Q5 y Q8 con los contextos del humo v2.
- **2 llamadas a Groq** (solo LLM).
- El emparejamiento de títulos se corrigió después (títulos alternativos "a.k.a."), y los títulos ya devueltos se re-emparejaron sin LLM (`--rematch`): *Se7en* pasó de no emparejada a "Seven (a.k.a. Se7en)".

---

## Fase 6. Evaluación completa

**Ajustes previos** (decisiones del autor tras el punto de control 2):
- **GDS retirado de los resultados del artículo.** El código (`eval_metrics.ProjectedGraph`) y la nota de la Fase 4 se conservan. Con el BFS corregido, todos los pares quedan a 1 salto y la métrica no discrimina. No se calculan variantes.
- **Onto-Recall retirado de los resultados.** Con el puente al 100 %, equivale a 5/|pool|. En su lugar se reporta el tamaño del pool (películas distintas) por escenario y repetición.
- **Línea base de popularidad:** el rango de años pasa a ser restricción dura (`SYSTEM_HARD_CONSTRAINTS["popularity"]`, `evaluation/baselines/common.py:27`; tabla de la Fase 5 actualizada).

**Scripts:**

| Script | Qué hace |
|---|---|
| `evaluation/round2/run_evaluation.py` | Ejecuta MOVIQ (3 repeticiones), la sensibilidad de λ y las 3 líneas base, y escribe `results/*.jsonl`. Se puede reanudar (salta los registros existentes). Se detiene si el total de llamadas a Groq superaría 180 (`EVAL_CALL_BUDGET`). Modo de prueba sin LLM: `EVAL_FAKE_LLM=1` con `EVAL_RESULTS_DIR` (nunca usado para los resultados) |
| `evaluation/round2/summarize.py` | Genera `RESULTS.md` y `results/summary.json` a partir de los JSONL |
| `evaluation/round2/collect_infrastructure.py` | Escribe `results/infrastructure.json` (CPU, RAM, SO, Python, Fuseki, Docker y región de Groq) |
| `evaluation/round2/human_judgment/build_sheets.py` | Genera las hojas del juicio humano ciego y `key.json` (no incluido en el repositorio público) |
| `evaluation/round2/human_judgment/score_judgments.py` | Puntúa las hojas rellenas: relevancia media, nDCG@5 graduado y alfa de Krippendorff ordinal (no incluido en el repositorio público) |

**Protocolo:**
- Las 10 consultas de `MetricsReportRequest` (Q1–Q10).
- **Cold-start explícito:** cada consulta de MOVIQ usa un usuario desechable nuevo (`__round2_eval_<uuid>`), sin historial ni favoritos, y con `archive=False` (no se escribe en Fuseki).
- **MOVIQ:** λ = 0,7 explícito (la variante cold-start de la tesis usaba 0,45) y 3 repeticiones. La semilla del muestreo de géneros cold-start es `1000 + índice`, la misma en las 3 repeticiones.
- **Sensibilidad de λ ∈ {0,3; 0,5; 0,7; 0,9}:** se repite solo el MMR sobre la lista puntuada de cada repetición (mismo contexto y mismo pool), sin LLM ni narrativa.
- **Popularidad y contenido:** usan el contexto extraído por MOVIQ en la misma repetición.
- **Solo LLM:** 3 repeticiones independientes.
- **Modo estricto:** un fallo del LLM invalida la consulta.

**Salida cruda** (`evaluation/round2/results/`): `moviq.jsonl`, `moviq_lambda.jsonl`, `popularity.jsonl`, `content_no_ontology.jsonl`, `llm_only.jsonl` y `run.log`. Cada línea registra:
- commit de git, modelo, temperaturas, seed y `reasoning_effort`;
- consulta, contexto extraído y `confidence`;
- estrategias intentadas (filas y películas únicas) y la ganadora;
- tamaño del pool y estadísticas de C(m,q);
- top-5 con URI, géneros, componentes del puntaje y rama del scorer;
- narrativa, calidad (juez, regeneraciones) y resultado del verificador;
- métricas (ILD, novedad, cumplimiento por restricción y agregado) y latencias por etapa;
- registro de llamadas al LLM.

**Material de juicio humano** (`evaluation/round2/human_judgment/`). Se preparó, pero el juicio no se realizó y el artículo no lo usa; **no se incluye en el repositorio público** (las hojas contenían sinopsis de TMDb):
- **Hojas:** `judge_1.xlsx`, `judge_2.xlsx` y `judge_3.xlsx`, con el mismo contenido y distinto orden aleatorio de películas dentro de cada escenario. Semilla del juez j = 20261124 + j; los escenarios van en orden Q1..Q10.
- **Contenido:** películas de la repetición 1 de los 4 sistemas, mezcladas y deduplicadas, sin indicar el sistema. Columnas: título, año, géneros, duración, sinopsis corta (≤ 300 caracteres) y "Relevancia (1-5)" con validación de datos.
- **`key.json`:** mapea cada ítem a su URI y a los sistemas (y posiciones) que lo recomendaron.
- **`score_judgments.py`:**
  - relevancia media por sistema y escenario;
  - nDCG@5 graduado (ganancia = relevancia media − 1; IDCG con los 5 mejores ítems juzgados del escenario; en el solo LLM, los títulos fuera del catálogo conservan su posición con ganancia 0);
  - alfa de Krippendorff ordinal, implementado y validado contra el paquete `krippendorff` 0.9.0 (0,847263 en ambos con datos simulados).

### Ejecución e incidencias (2026-11-24)

- **Primera ejecución** (commit `e227386`, árbol limpio): 15:55–16:07 UTC, **132 llamadas** a Groq.
  - **29/30 consultas de MOVIQ válidas.** Q5, repetición 2, falló en la extracción con **HTTP 429** (límite de 8.000 tokens por minuto del nivel `on_demand` para `gpt-oss-120b`). El modo estricto la marcó como inválida, como estaba previsto, y por eso tampoco tiene líneas base ni λ.
  - El registro del intento fallido se guarda en `results/invalid_attempts.jsonl`.
- **Intento de repetir Q5 rep. 2: dos defectos del script de reanudación** (`run_evaluation.py`, ya corregidos con `done_key` y `SYSTEM_FILES` / `BUDGET_ONLY_FILES`):
  1. Los registros de MOVIQ guardan `lambda = 0.7`, pero se buscaban con `lambda = None`, así que **se volvieron a ejecutar 14 consultas de MOVIQ ya completadas** (Q1–Q5): **45 llamadas** de más.
  2. `invalid_attempts.jsonl` se contaba como "hecho", así que Q5 rep. 2 no se repitió.
- **Resultado:** el tope de presupuesto detuvo la ejecución en **177 llamadas** (límite: 180). **Q5 rep. 2 sigue pendiente**, porque completarla (MOVIQ y solo LLM, unas 4–6 llamadas) superaría las 180. Los 14 duplicados se guardan en `results/duplicate_reruns.jsonl` y **no** entran en el análisis, que usa la primera ejecución de cada (escenario, repetición).
- **Las latencias de las etapas LLM incluyen la espera por el límite de tasa.** El SDK `groq` 1.5.0 reintenta automáticamente los 429 (`DEFAULT_MAX_RETRIES = 2`, con espera exponencial), y esos reintentos no aparecen en el registro de llamadas. Extracción media: 9,9 s (en el humo, sin presión de cuota, 0,7–1,1 s).
- **2.23 Verificador: títulos de una palabra dentro de nombres propios.** "Michael", "Tommy" y "Hitchcock" (títulos del catálogo) se marcaban como títulos fuera del top-5 cuando formaban parte de "Michael Arias", "Tommy Wirkola" o "Alfred Hitchcock". Ahora un título de una sola palabra no cuenta si va junto a otra palabra en mayúscula (`narrative_verifier.py`, `_capitalised_mid_sentence`); se añadió un test de regresión. Las 29 narrativas (y los 14 duplicados) se **reverificaron sin LLM**: cambió el veredicto de 4, y la fidelidad pasó de 25/29 a **29/29**. El resultado inicial se conserva en `verification_initial`. En total se comprobaron 92 años, 97 duraciones y 31 atribuciones de director.
- **Hallazgo, sin corregir:** el extractor admite `mood = anxious`, pero el puente no tiene ese valor. En Q3, `ontology_mood_only` no recupera nada y C(m,q) = 0 en todo el pool. Corregirlo (p. ej. `anxious → nervous`) exigiría repetir Q3.
- **Juicio humano:** 173 ítems en 10 escenarios (repetición 1); semillas 20261125, 20261126 y 20261127.
- **Infraestructura:** `results/infrastructure.json` (Ryzen 9 7900X, 31,1 GB de RAM, Windows 11, Python 3.14.6, Fuseki 5.1.0 TDB2 en Docker 29.6.1, SSD NVMe; cabecera de región de Groq `dls`).

### Ajustes tras el punto de control 3 (2026-11-24)

**2.24 Vocabulario de mood.** Auditoría del enum del extractor frente a `MOOD_MAP` y a los valores de `bridge:compatibleMood` en Fuseki. Solo `anxious` no coincidía; se mapea a `nervous` (`BE/app/core/ontology_query_builder.py`, `MOOD_MAP`). Tests, uno por valor: `test_mood_enum_maps_to_bridge_vocabulary` y `test_every_mood_map_target_exists_in_bridge` (`BE/tests/test_round2.py`).

| Valor del extractor | `MOOD_MAP` antes | `MOOD_MAP` ahora | ¿Existe en `bridge:compatibleMood`? |
|---|---|---|---|
| relaxed | relaxed | relaxed | sí |
| excited | excited | excited | sí |
| sad | sad | sad | sí |
| happy | happy | happy | sí |
| neutral | (ninguno) | (ninguno): sin señal de mood | — |
| stressed | stressed | stressed | sí |
| **anxious** | **anxious** | **nervous** | `anxious` **no**; `nervous` sí |
| bored | bored | bored | sí |
| curious | curious | curious | sí |
| romantic | romantic | romantic | sí |
| nostalgic | nostalgic | nostalgic | sí |
| adventurous | adventurous | adventurous | sí |
| nervous | nervous | nervous | sí |

- Valores del puente: adventurous, bored, curious, excited, **focused**, happy, nervous, nostalgic, relaxed, romantic, sad y stressed. `focused` no lo produce nunca el extractor (no está en su enum).
- La misma auditoría para energía (low/medium/high), compañía (alone, partner, friends, family, family_with_kids) y momento (morning/afternoon/evening/night) no encontró ningún desajuste.
- **Efecto:** solo afecta a consultas con mood `anxious` (Q3 en esta evaluación), que ahora recuperan por `bridge:compatibleMood "nervous"`.

**2.25 Límite de tasa: reintentos propios y registrados.** El cliente de Groq se crea con `max_retries=0`, así que se acaban los reintentos silenciosos del SDK. Ante un HTTP 429 o 5xx, `_chat` reintenta hasta `LLM_MAX_RETRIES = 3` veces. La espera es la que indica el servidor (cabecera `retry-after` o "try again in X") + 0,5 s, con un mínimo de 1 s y un máximo de 65 s; si no hay indicación, 20 s.
- **Cada intento queda registrado como una llamada**, con `http_status`, `attempt` y `retry_wait_s`; el resumen incluye `rateLimited` y `retries`.
- Los registros de llamadas se pueden anidar, así que el runner cuenta también las llamadas de consultas que fallan.
- El runner espacia las unidades que usan el LLM: al menos **65 s** entre el inicio de dos consultas MOVIQ o llamadas del solo LLM (`EVAL_MIN_INTERVAL_S`), para no superar 8.000 tokens/min.
- Nuevo tope de presupuesto: **240 llamadas** (decisión del autor).
- Archivos: `BE/app/adapters/llm/groq_recommendation_llm_adapter.py` (`_retry_wait_seconds`, `_chat`), `BE/app/adapters/llm/llm_call_log.py`, `BE/app/core/config.py` (`llm_max_retries`), `evaluation/round2/run_evaluation.py`. Tests: `TestRetries`.

**2.26 Salida cruda del juez.** `ExplanationResult` guarda `judgeRaw` (el JSON del juez, con su `reason`) y `judgedText` (el texto que se juzgó, que puede diferir del final si una puntuación baja provocó una regeneración). Para los registros anteriores a este cambio, `evaluation/round2/inspect_judge.py` vuelve a juzgar la narrativa final almacenada (1 llamada) y lo deja en `results/judge_inspection.jsonl`.

### Ejecuciones tras el punto de control 3 (2026-11-24, commit `7547596`)

- **Q3 × 3 repeticiones** con la corrección 2.24, con sus líneas base y λ (el solo LLM también se repitió). Los registros anteriores de Q3 (24 líneas de los 5 archivos de sistema) pasan a `results/superseded_q3.jsonl` con `superseded_reason`.
- **Q5 rep. 2:** completada.
- **Sin ningún 429** en estas ejecuciones, espaciadas a 65 s.
- **Reevaluación del juez de Q6 rep. 1** (1 llamada, `results/judge_inspection.jsonl`).
- **Corrida de latencia** (`EVAL_MODE=latency`, `results/latency_run.jsonl`): Q1–Q8 válidas y sin ningún 429. **Q9 y Q10 fallaron** al agotarse el **límite diario de Groq: 200.000 tokens/día** (TPD) del nivel `on_demand`. Los reintentos propios (2.25) esperaron 65 s y volvieron a recibir 429; se registraron 11 llamadas fallidas. No se repitieron, porque el total quedó en 237 de 240 llamadas y el límite diario seguía agotado.
- **Total de llamadas a Groq en la ronda de evaluación: 237** (presupuesto: 240):
  - 135 en los registros analizados;
  - 45 en duplicados por el defecto de reanudación;
  - 18 en la Q3 sustituida;
  - 1 en la reevaluación del juez;
  - 38 en la corrida de latencia.
- **Juicio humano regenerado** con las mismas semillas: 174 ítems; Q3 pasa a tener 17. Se comprobó la puntuación con hojas rellenadas al azar.
- **`run_evaluation.py`:** `git_dirty` excluye ahora `evaluation/round2/results/`, que cambia durante una ejecución. En los registros de `7547596` figura `git_dirty = true` solo por los JSONL de resultados movidos antes de ejecutar; el código no tenía cambios.

---

## Fase 7. Cifras del grafo y reproducibilidad

| Entregable | Contenido |
|---|---|
| `evaluation/round2/GRAPH_STATS.md` (`graph_stats.py`) | Cifras recalculadas sobre Fuseki tras todas las recargas, con las consultas SPARQL usadas. Tripletas por archivo (rdflib): movie TBox 1.580, context 399, bridge TBox 244, `movies_data` 561.953, `bridge_data` 106.385 y `network_metrics` 30.001; la suma (700.562) es igual a la unión y al grafo por defecto de Fuseki. Películas: 5.000 (4.973 `FeatureFilm` + 27 `ShortFilm`), todas con puente. Mapeos del puente: mood 26.508, compañía 16.050, energía 10.712 y momento 18.115; 489 aptas para niños; 101.385 tripletas `bridge:`. Individuos de la TBox (OWL API): movie 20, context 9, bridge 0 |
| `evaluation/README.md` | Reproducción desde cero: versiones, variables de entorno (sin secretos), entorno Python, datos, validación de ontologías, carga de Fuseki en orden, evaluación, juicio humano |
| `DATA_LICENSES.md` | MovieLens: advertencia de GroupLens verificada ("not appropriate for reporting research results"); la cita de Harper y Konstan (2015) y la licencia de uso quedan **POR VERIFICAR** (el README de `files.grouplens.org` no se pudo abrir por un certificado TLS no reconocido). TMDb: aviso de atribución y condiciones verificados (no comercial, caché ≤ 6 meses, sin obras derivadas, restricción ML/IA). OMDb: términos verificados; ningún dato de OMDb llega al grafo actual |
| `movie-graph-rag-ontologies/data/scripts/etl/download_movielens.py` | Descarga *ml-latest-small* con verificación TLS, comprueba el SHA-256 (finales de línea LF) de `ratings.csv`, `movies.csv` y `links.csv` frente a los usados y copia el `README.txt` de la licencia. **Los CSV siguen en el repositorio**, a la espera de que el autor verifique la cláusula de redistribución |
| `evaluation/round2/prompts/` (`export_prompts.py`) | Prompts finales leídos del código: sistema de la Etapa 1, sistema e instrucciones por tipo de la Etapa 5, pistas de regeneración, plantilla del juez, prompt del solo LLM, un prompt de usuario de la Etapa 5 renderizado (Q8) y `parameters.json` por etapa |

---

## Publicación: preparación del repositorio público (2026-11-27)

Cambios hechos en la rama `chore/zenodo-cleanup` del repositorio de desarrollo antes de crear el repositorio público (un único commit inicial, archivado en Zenodo). **Ninguno cambia el código del sistema ni los resultados.**

| Cambio | Detalle | Efecto en la reproducibilidad |
|---|---|---|
| `movies_data.ttl` reducido | 561.953 → 65.877 tripletas con `ON/data/scripts/rdf/reduce_movies_data.py`. Se conservan tipo, título, géneros, rating, número de votos, IDs, duración, fecha, director (tipo y nombre) y clasificación de EE. UU.; se quitan sinopsis, *taglines*, imágenes, reparto, palabras clave, productoras y demás datos de TMDb (`DATA_LICENSES.md`) | Todas las propiedades que lee el código son idénticas a las del grafo completo, y `regenerate_bridge_data.py` sobre el archivo reducido reproduce `bridge_data.ttl` exactamente (106.385 tripletas). Cargado en Fuseki, el grafo por defecto tiene 204.486 tripletas (antes 700.562). No se pueden recalcular desde el repositorio público la Tabla 2 (tripletas por archivo, `GRAPH_STATS.md`), la narrativa de la Etapa 5 ni la verificación de trama E2, que necesitan las sinopsis |
| MovieLens fuera del repositorio | `ratings.csv`, `movies.csv`, `links.csv` y `movies_processed.csv`. Se descargan con `download_movielens.py`, que verifica los SHA-256 (LF). Verificado contra el zip oficial el 2026-11-27. Licencia de uso leída en el `README.txt` del zip (`DATA_LICENSES.md` §1) | Sin efecto: se obtienen idénticos |
| Sinopsis y pósters de TMDb fuera de los artefactos | `results/plot_check.jsonl` (150 sinopsis en `user_prompt`; se conserva `prompt_sha256`), `prompts/stage5_user_prompt_example_Q8.txt` (5) y `smoke/phase2_smoke_v1/v2.json` (`plotSummary` y `posterUrl`, 15 cada uno) | Las etiquetas, justificaciones y salidas crudas se conservan |
| Juicio humano retirado | `evaluation/round2/human_judgment/` | El artículo no lo usa |
| Documentos internos retirados | Auditorías y verificaciones internas, `ARQUITECTURA_COMPLETA.md`, `METRICS_REPORT.md` (cifras de la versión de la tesis) y `MANUAL_USUARIO.pdf` | — |
| Datos de usabilidad | `data/usability/respuestas_anonimizadas.csv` (n = 38; fecha AAAA-MM-DD; respuestas abiertas revisadas) | Tabla 7 recalculable |
| Credenciales | Se dejó de versionar `ON/.env` (claves de TMDb y OMDb, revocadas por el autor); la contraseña por defecto de Fuseki de la documentación pasa a ser un marcador | — |
| Dependencias | Se quitó `googletrans==4.0.0rc1` de los extras `dev` de `BE/pyproject.toml`: ningún archivo lo usa (`translate_plot_summaries.py` usa `deep_translator`) y fija una versión antigua de `httpx` que puede impedir instalar `.[dev,eval]` | Sin efecto en el código |
| Licencias y metadatos | `LICENSE` (MIT, código), `LICENSES/CC-BY-4.0.txt` (ontologías, prompts, puente, métricas de red, resultados y usabilidad), `CITATION.cff`, `.zenodo.json` | — |


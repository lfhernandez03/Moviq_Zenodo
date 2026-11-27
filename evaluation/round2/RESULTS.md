# Resultados de la evaluación — ronda 2 (MOVIQ corregido)

> **Este sistema difiere del evaluado en la tesis.** Todos los cambios están en `CHANGELOG_ROUND2.md`. Los resultados de la tesis no son comparables con estos.

## 1. Configuración y protocolo

- **Commits del código evaluado** (cada registro guarda el suyo; son commits del repositorio de desarrollo, que es privado):
  - `e227386` (árbol limpio): 104 registros; escenarios Q1, Q2, Q4, Q5, Q6, Q7, Q8, Q9, Q10.
  - `7547596` (árbol de código limpio; los únicos archivos modificados eran los JSONL de `evaluation/round2/results/` (traslado de los registros antiguos de Q3)): 16 registros; escenarios Q3, Q5.
  - **Q3 (las 3 repeticiones y sus líneas base) y Q5 rep. 2 se ejecutaron con un commit posterior.** Q3 se repitió tras corregir el mapeo de mood `anxious → nervous` (CHANGELOG 2.24); con el código anterior la estrategia por mood no recuperaba nada. Los registros anteriores de Q3 están en `results/superseded_q3.jsonl` y no entran en el análisis. Q5 rep. 2 faltaba por un 429. Entre ambos commits solo cambian, además de 2.24, los reintentos tras 429 (2.25) y el registro de la salida del juez (2.26), que no alteran las recomendaciones.
- **Modelo:** `openai/gpt-oss-120b`, `reasoning_effort=low`, `seed=42`. Temperaturas: extracción 0,1, narrativa 0,2, juez 0,1, línea base solo LLM 0,2.
- **Fechas de ejecución:** 2026-11-24T15:55:08 → 2026-11-24T17:02:40 (UTC).
- **Protocolo cold-start:** cada consulta de MOVIQ se ejecuta con un usuario desechable nuevo, sin historial ni favoritos, y no se archiva nada en Fuseki; **todas** las consultas son cold-start (30/30 registros con `isColdStart = true`).
- **Escenarios:** las 10 consultas del ejemplo de `MetricsReportRequest` (Q1–Q10). k = 5.
- **MOVIQ:** λ = 0,7 (explícito), 3 repeticiones por escenario. La muestra aleatoria de géneros de cold-start usa la semilla `1000 + índice del escenario`, igual en las 3 repeticiones: entre repeticiones solo varía el LLM.
- **Líneas base:** popularidad y contenido sin ontología usan el contexto que extrajo MOVIQ en la misma repetición (0 llamadas al LLM). Solo LLM: 3 repeticiones independientes por escenario.
- **Llamadas a Groq:** 135 en los registros analizados + 45 (re-ejecuciones duplicadas) + 18 (Q3 sustituida) + 6 (reevaluación del juez) + 44 (corrida de latencia) = **248** (presupuesto aprobado: 240 hasta la Fase 7; las llamadas a gpt-oss de las verificaciones complementarias del 2026-11-26 —latencia de Q9 y Q10 y reevaluaciones del juez— se hicieron sin tope y están incluidas). Desde el commit con la corrección 2.25 cada reintento tras un 429 cuenta como llamada; antes, los reintentos automáticos del SDK no se registraban.
- **Consultas inválidas** (modo estricto): 1 — Q5 rep. 2: LlmUnavailableError: extraction failed: RateLimitError: Error code: 429 - {'error': {'message': 'Rate limit re…. Se repitieron y sus registros se conservan aparte (`results/invalid_attempts.jsonl`).
- **Repeticiones de MOVIQ que faltan:** ninguna (30/30).
- **Re-ejecuciones duplicadas:** 14 consultas de MOVIQ ya completadas se ejecutaron de nuevo por un defecto del script al reanudar (corregido). Se guardan en `results/duplicate_reruns.jsonl` y **no** entran en el análisis; el análisis usa la primera ejecución de cada (escenario, repetición).
- **Rating bayesiano:** C = 3,5196, m = 8.
- **Métricas retiradas de los resultados:** GDS (con el BFS corregido, todos los pares quedan a 1 salto y la métrica no discrimina) y Onto-Recall (con el puente al 100 % equivale a 5/|pool|). En su lugar se reporta el tamaño del pool. Ver `CHANGELOG_ROUND2.md`, Fase 4.
- Salida cruda: `evaluation/round2/results/*.jsonl` (una línea por consulta y sistema).

## 2. Resultados por sistema

Media ± desviación estándar sobre los registros válidos (10 escenarios × 3 repeticiones). Novedad en bits (máximo log2 610 = 9,25). Cumplimiento: fracción de películas recomendadas que cumplen **todas** las restricciones explícitas de la consulta (solo consultas con alguna restricción).

| Sistema | n | ILD | Novedad (bits) | Cumplimiento agregado | Cumpl. restricciones que filtra | Cumpl. restricciones que no filtra | Cobertura de catálogo (/4.973) | Cobertura (/5.000) |
|---|---:|---|---|---|---|---|---:|---:|
| MOVIQ | 30 | 0,756 ± 0,080 | 5,49 ± 1,10 | 1,000 ± 0,000 (n=27) | 1,000 ± 0,000 | 1,000 ± 0,000 | 0,009 (43) | 0,009 |
| Popularidad | 30 | 0,722 ± 0,123 | 1,25 ± 0,36 | 0,563 ± 0,288 (n=27) | 1,000 ± 0,000 | 0,563 ± 0,288 | 0,002 (11) | 0,002 |
| Contenido sin ontología | 30 | 0,597 ± 0,085 | 2,27 ± 0,82 | 1,000 ± 0,000 (n=27) | 1,000 ± 0,000 | — | 0,007 (36) | 0,007 |
| Solo LLM | 30 | 0,547 ± 0,181 | 3,56 ± 0,64 | 0,832 ± 0,316 (n=27) | — | 0,910 ± 0,164 | 0,009 (44) | 0,009 |

**Solo LLM, títulos existentes en el catálogo:** 0,940 ± 0,130 de los 5 títulos devueltos (las métricas de esta línea base se calculan solo sobre los títulos emparejados; n medio de películas por lista = 4,70).

### 2.1 ILD por escenario (media de 3 repeticiones)

| Sistema | Q1 | Q2 | Q3 | Q4 | Q5 | Q6 | Q7 | Q8 | Q9 | Q10 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| MOVIQ | 0,747 | 0,840 | 0,662 | 0,789 | 0,756 | 0,782 | 0,771 | 0,591 | 0,885 | 0,742 |
| Popularidad | 0,795 | 0,795 | 0,795 | 0,795 | 0,490 | 0,795 | 0,674 | 0,795 | 0,795 | 0,490 |
| Contenido sin ontología | 0,682 | 0,752 | 0,578 | 0,470 | 0,608 | 0,533 | 0,676 | 0,528 | 0,550 | 0,595 |
| Solo LLM | 0,682 | 0,167 | 0,833 | 0,552 | 0,432 | 0,563 | 0,590 | 0,425 | 0,737 | 0,488 |

### 2.2 Novedad (bits) por escenario (media de 3 repeticiones)

| Sistema | Q1 | Q2 | Q3 | Q4 | Q5 | Q6 | Q7 | Q8 | Q9 | Q10 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| MOVIQ | 6,49 | 7,08 | 6,29 | 4,23 | 4,22 | 4,96 | 6,09 | 4,84 | 6,50 | 4,19 |
| Popularidad | 1,02 | 1,02 | 1,02 | 1,02 | 1,79 | 1,02 | 1,81 | 1,02 | 1,02 | 1,79 |
| Contenido sin ontología | 1,69 | 1,85 | 2,21 | 1,56 | 3,23 | 1,43 | 3,79 | 1,89 | 1,80 | 3,22 |
| Solo LLM | 3,61 | 4,47 | 3,63 | 3,57 | 3,15 | 2,85 | 3,33 | 3,75 | 4,68 | 2,52 |

### 2.3 Cumplimiento agregado por escenario (media de 3 repeticiones)

| Sistema | Q1 | Q2 | Q3 | Q4 | Q5 | Q6 | Q7 | Q8 | Q9 | Q10 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| MOVIQ | 1,000 | 1,000 | 1,000 | 1,000 | 1,000 | 1,000 | 1,000 | 1,000 | — | 1,000 |
| Popularidad | 0,200 | 0,400 | 0,467 | 0,200 | 1,000 | 0,600 | 0,600 | 0,600 | — | 1,000 |
| Contenido sin ontología | 1,000 | 1,000 | 1,000 | 1,000 | 1,000 | 1,000 | 1,000 | 1,000 | — | 1,000 |
| Solo LLM | 1,000 | 1,000 | 0,889 | 1,000 | 1,000 | 0,800 | 0,000 | 1,000 | — | 0,800 |

### 2.4 Cumplimiento por restricción (media sobre los registros donde la restricción está presente)

✔ = el sistema la aplica como filtro duro.

| Sistema | Duración máx. | Niños | Géneros excluidos | Género pedido | Rango de años |
|---|---|---|---|---|---|
| MOVIQ | 1,000 (n=3) ✔ | 1,000 (n=6) ✔ | — ✔ | 1,000 (n=27) | 1,000 (n=3) ✔ |
| Popularidad | 1,000 (n=3) ✔ | 1,000 (n=6) ✔ | — ✔ | 0,563 (n=27) | 1,000 (n=3) ✔ |
| Contenido sin ontología | 1,000 (n=3) ✔ | 1,000 (n=6) ✔ | — ✔ | 1,000 (n=27) ✔ | 1,000 (n=3) ✔ |
| Solo LLM | 0,000 (n=3) | 0,900 (n=6) | — | 0,965 (n=27) | 1,000 (n=3) |

## 3. Sensibilidad de λ (MOVIQ)

Mismo contexto y mismo pool puntuado de cada repetición; solo se repite el MMR (sin llamadas al LLM ni narrativa). Similitud del MMR: Jaccard sobre los géneros completos.

| λ | ILD | Novedad (bits) | Cumplimiento agregado | Listas distintas de λ = 0,7 | Solapamiento medio con λ = 0,7 |
|---:|---|---|---|---:|---|
| 0,3 | 0,791 ± 0,075 | 5,68 ± 1,13 | 1,000 ± 0,000 | 25/30 | 0,633 |
| 0,5 | 0,772 ± 0,070 | 5,42 ± 1,22 | 1,000 ± 0,000 | 13/30 | 0,820 |
| 0,7 | 0,756 ± 0,080 | 5,49 ± 1,10 | 1,000 ± 0,000 | 0/30 | 1,000 |
| 0,9 | 0,706 ± 0,095 | 5,35 ± 0,99 | 1,000 ± 0,000 | 26/30 | 0,707 |

## 4. MOVIQ frente a cada línea base

Diferencia de medias (MOVIQ − línea base) y número de escenarios en que MOVIQ gana / empata / pierde, sobre la media de las 3 repeticiones por escenario (empate: |diferencia| < 0,005). Con 10 escenarios no se hacen pruebas de significancia: las diferencias son descriptivas.

| Línea base | Métrica | MOVIQ | Línea base | Diferencia | Gana / empata / pierde (escenarios) |
|---|---|---|---|---:|---|
| Popularidad | ILD | 0,756 | 0,722 | 0,035 | 5 / 0 / 5 (de 10) |
| Popularidad | Novedad (bits) | 5,49 | 1,25 | 4,24 | 10 / 0 / 0 (de 10) |
| Popularidad | Cumplimiento | 1,000 | 0,563 | 0,437 | 7 / 2 / 0 (de 9) |
| Contenido sin ontología | ILD | 0,756 | 0,597 | 0,159 | 10 / 0 / 0 (de 10) |
| Contenido sin ontología | Novedad (bits) | 5,49 | 2,27 | 3,22 | 10 / 0 / 0 (de 10) |
| Contenido sin ontología | Cumplimiento | 1,000 | 1,000 | 0,000 | 0 / 9 / 0 (de 9) |
| Solo LLM | ILD | 0,756 | 0,547 | 0,210 | 9 / 0 / 1 (de 10) |
| Solo LLM | Novedad (bits) | 5,49 | 3,56 | 1,93 | 10 / 0 / 0 (de 10) |
| Solo LLM | Cumplimiento | 1,000 | 0,832 | 0,168 | 4 / 5 / 0 (de 9) |

### 4.1 Gana / empata / pierde por escenario

G = MOVIQ mejor, E = empate, P = MOVIQ peor, — = métrica no definida (p. ej. consulta sin restricciones).

| Línea base | Métrica | Q1 | Q2 | Q3 | Q4 | Q5 | Q6 | Q7 | Q8 | Q9 | Q10 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Popularidad | ILD | P | G | P | P | G | P | G | P | G | G |
| Popularidad | Novedad | G | G | G | G | G | G | G | G | G | G |
| Popularidad | Cumplimiento | G | G | G | G | E | G | G | G | — | E |
| Contenido sin ontología | ILD | G | G | G | G | G | G | G | G | G | G |
| Contenido sin ontología | Novedad | G | G | G | G | G | G | G | G | G | G |
| Contenido sin ontología | Cumplimiento | E | E | E | E | E | E | E | E | — | E |
| Solo LLM | ILD | G | G | P | G | G | G | G | G | G | G |
| Solo LLM | Novedad | G | G | G | G | G | G | G | G | G | G |
| Solo LLM | Cumplimiento | E | E | G | E | E | G | G | E | — | G |

## 5. MOVIQ por escenario

### 5.1 Variabilidad entre repeticiones

- Escenarios con el **mismo top-5** (como conjunto) en las 3 repeticiones: **7/10**; con el mismo orden: 7/10.
- **Solapamiento medio** entre pares de repeticiones (|A∩B|/5): **0,893**.
- Escenarios con el **mismo contexto extraído** en las 3 repeticiones: 6/10.

| Escenario | Repeticiones válidas | Mismo contexto | Mismo top-5 (conjunto) | Mismo orden | Solapamiento medio |
|---|---:|---|---|---|---|
| Q1 | 3 | sí | sí | sí | 1,000 |
| Q2 | 3 | sí | sí | sí | 1,000 |
| Q3 | 3 | no | no | no | 0,600 |
| Q4 | 3 | no | sí | sí | 1,000 |
| Q5 | 3 | sí | sí | sí | 1,000 |
| Q6 | 3 | sí | sí | sí | 1,000 |
| Q7 | 3 | no | no | no | 0,600 |
| Q8 | 3 | sí | sí | sí | 1,000 |
| Q9 | 3 | sí | sí | sí | 1,000 |
| Q10 | 3 | no | no | no | 0,733 |

### 5.2 Contexto, pool, compatibilidad contextual, narrativa y latencia

Por escenario (repetición 1 para el contexto; medias de las 3 repeticiones para el resto). Pool = películas distintas recuperadas por SPARQL. C < 1 = fracción de candidatos del pool con compatibilidad contextual C(m,q) < 1. Fidelidad = fracción de narrativas sin afirmaciones no respaldadas.

| Escenario | Contexto (rep. 1) | Estrategia (rep. 1) | Pool por repetición | Fracción C < 1 | Dimensiones sin coincidencia | Fidelidad | Regeneraciones | Juez | Latencia total (s) |
|---|---|---|---|---|---|---|---|---|---|
| Q1 | mood=excited; energy=high; genres=['Action']; time_of_day_query=evening | `ontology_mood_only` | 40, 40, 40 | 0,000 | — | 3/3 | 0 | 0,8, 0,8, 0,8 | 8,3 ± 9,2 |
| Q2 | mood=romantic; companion=partner; genres=['Romance', 'Comedy'] | `ontology_full+ontology_mood_companion+ontology_mood_only+ontology_companion_only` | 45, 45, 45 | 0,378 | mood: 51 | 3/3 | 0 | 0,9, 0,9, 0,8 | 23,1 ± 4,2 |
| Q3 | mood=anxious; genres=['Horror', 'Thriller'] | `ontology_mood_only+genre_filter` | 54, 54, 40 | 0,321 | mood: 52 | 3/3 | 5 | 0,3, 0,4, 0,5 | 5,5 ± 0,8 |
| Q4 | mood=excited; genres=['Science Fiction'] | `ontology_mood_only` | 40, 40, 40 | 0,000 | — | 3/3 | 3 | 0,4, 0,4, 0,4 | 30,8 ± 8,4 |
| Q5 | companion=family; has_children=True; genres=['Animation', 'Family'] | `ontology_companion_only+genre_filter` | 27, 27, 27 | 0,000 | — | 3/3 | 0 | 0,6, 0,9, 0,9 | 13,6 ± 9,6 |
| Q6 | mood=sad; genres=['Drama']; year_range=[1990, 1999] | `ontology_mood_only` | 40, 40, 40 | 0,000 | — | 3/3 | 6 | 0,2, 0,2, 0,2 | 30,9 ± 3,1 |
| Q7 | genres=['Comedy']; runtime_max=90 | `genre_filter` | 40, 40, 40 | 0,000 | — | 3/3 | 0 | 0,8, 0,8, 0,8 | 22,8 ± 6,7 |
| Q8 | mood=nervous; companion=alone; genres=['Thriller']; time_of_day_query=night | `ontology_full+ontology_mood_companion` | 40, 40, 40 | 0,000 | — | 3/3 | 0 | 0,8, 0,8, 0,8 | 20,7 ± 6,3 |
| Q9 | — | `cold_start_children+cold_start_horror+cold_start_romance` | 45, 45, 45 | — (sin dimensiones) | — | 3/3 | 1 | 0,9, 0,8, 0,9 | 24,4 ± 1,9 |
| Q10 | companion=family; has_children=True; genres=['Adventure', 'Family'] | `ontology_companion_only+genre_filter` | 29, 29, 40 | 0,117 | companion: 11 | 3/3 | 0 | 0,9, 0,9, 0,8 | 23,0 ± 7,0 |

**Fidelidad global de la narrativa:** 30/30 = 1,000. Regeneraciones totales: 15. Juez: media 0,68.

Hechos comprobados por el verificador en las 30 narrativas: 103 años, 107 duraciones y 40 atribuciones "directed by", además de todos los títulos.
**Reverificación sin LLM:** 26 de las 30 narrativas (las ejecutadas antes de la corrección; las 4 posteriores ya se verificaron con el verificador corregido) se reverificaron tras corregir un falso positivo del verificador: títulos de una sola palabra, como *Michael* o *Hitchcock*, que aparecían dentro de nombres de directores. Cambió el veredicto de 3. El resultado inicial se conserva en `verification_initial`.

> **Nota sobre el juez:** el juez LLM es el **mismo modelo** (`gpt-oss-120b`) que genera la narrativa; su puntuación no es una evaluación independiente de la calidad. La fidelidad se mide con el verificador automático (determinista, contra el grafo), no con el juez.

### 5.3 Latencia por etapa en la evaluación principal (MOVIQ, ms) — inflada por el límite de tasa

| Etapa | Media ± sd | Mín. | Máx. |
|---|---|---:|---:|
| extraction | 8417 ± 4923 | 851 | 13068 |
| profile | 22 ± 7 | 6 | 32 |
| sparql | 225 ± 141 | 32 | 432 |
| scoring | 14 ± 28 | 0 | 113 |
| metrics | 0 ± 0 | 0 | 0 |
| narrative | 11585 ± 7285 | 1725 | 28130 |
| verification | 39 ± 31 | 17 | 163 |
| total | 20305 ± 9881 | 2968 | 40448 |

`narrative` incluye la generación, el juez y las regeneraciones. `metrics` no incluye GDS (retirado).

> **Las latencias de las etapas LLM no representan la latencia del modelo.** La evaluación se ejecutó en el nivel gratuito de Groq (8.000 tokens por minuto). El SDK de Groq reintenta automáticamente las respuestas 429 con espera exponencial (por defecto, 2 reintentos), y esos reintentos no aparecen en el registro de llamadas. Esto afecta a los registros del commit `e227386`; los de `7547596` (Q3 y Q5 rep. 2) se ejecutaron espaciados y con reintentos propios registrados. En la prueba de humo, sin presión de cuota, la extracción tardó 0,7–1,1 s y la narrativa 1,1–9,9 s. Las etapas no LLM (SPARQL, scoring y verificación) sí son representativas.

### 5.4 Latencia por etapa: corrida dedicada (sin límite de tasa)

Corrida aparte, 1 repetición por escenario, con al menos 65 s entre consultas para no superar 8.000 tokens/min. Commits: `7547596` (Q1, Q2, Q3, Q4, Q5, Q6, Q7, Q8); `d8e1c84` (Q9, Q10) (sin cambios en el código del sistema entre ellos). Consultas válidas: **10/10**, de ellas 10 sin ningún 429. **Q9, Q10:** el primer intento agotó el límite diario de Groq (200.000 tokens/día del nivel `on_demand`); los reintentos propios esperaron y volvieron a recibir 429. Esos intentos (11 llamadas) quedan registrados como inválidos en `results/latency_run.jsonl`; Q9, Q10 se repitieron después con la misma configuración y el mismo espaciado. Llamadas de la corrida: 44. p90 calculado con el método inclusivo de `statistics.quantiles` (n = 10). Esta es la tabla de latencia que debe reportarse.

| Etapa | Mediana | p90 | Mín. | Máx. |
|---|---:|---:|---:|---:|
| extraction | 978 | 1287 | 873 | 1295 |
| profile | 14 | 26 | 6 | 38 |
| sparql | 290 | 444 | 23 | 571 |
| scoring | 78 | 141 | 35 | 325 |
| metrics | 0 | 0 | 0 | 0 |
| narrative | 2030 | 4365 | 1513 | 5424 |
| verification | 28 | 166 | 19 | 349 |
| total | 3661 | 5603 | 2977 | 6759 |

Valores en ms sobre las 10 consultas sin ningún 429. Detalle por consulta en `results/latency_run.jsonl`.
Antes de Q9 se reinició el contenedor de Fuseki, así que esa consulta incluye el calentamiento de Fuseki y de la caché del catálogo del verificador (SPARQL, scoring y verificación).

### 5.5 Salida del juez en Q3 y Q6 (repetición 1)

**Q3 — "Psychological horror, something disturbing and tense"** (commit `7547596`)

Top-5: What We Do in the Shadows (2014, Comedy, Horror); [REC] (2007, Drama, Horror, Thriller); Dog Soldiers (2002, Action, Horror); Cabin in the Woods, The (2012, Comedy, Horror, Sci-Fi, Thriller); It Follows (2015, Horror).

- Puntuación del juez en la ejecución: 0,3; regeneraciones: static_issues, low_quality.
- Salida cruda del juez: `{"score":3,"reason":"It omits the requested first recommendation and only lists other films, reducing relevance despite detailed specifics."}`
- El juez puntuó un texto previo que la regeneración reemplazó; el texto juzgado está en `narrative_quality.judgedText` del registro.

**Q6 — "A historical drama from the 90s, something deep"** (commit `e227386`)

Top-5: Fight Club (1999, Action, Crime, Drama, Thriller); Arizona Dream (1993, Comedy, Drama, Fantasy, Romance); Schindler's List (1993, Drama, War); Neon Genesis Evangelion: The End of Evangelion (Shin seiki Evangelion Gekijô-ban: Air/Magokoro wo, kimi ni) (1997, Action, Animation, Drama, Fantasy, Sci-Fi); Lamerica (1994, Adventure, Drama).

- Puntuación del juez en la ejecución: 0,2; regeneraciones: static_issues, low_quality.
- Este registro es anterior al cambio 2.26, así que la ejecución **no guardó la justificación del juez** ni el texto que juzgó.
- **Reevaluación** posterior de la narrativa final almacenada (1 llamada, commit `7547596`): puntuación 0,2; salida cruda: `{"score":2,"reason":"The explanation does not mention the requested movie 'Fight Club' and thus fails to clearly justify the recommendation."}`

### 5.6 Q3 antes y después de la corrección del mood (`anxious → nervous`)

| | Contexto (rep. 1) | Estrategia (rep. 1) | Fracción C < 1 | ILD | Novedad (bits) | Cumplimiento | Juez |
|---|---|---|---|---|---|---|---|
| Antes (sustituido) | mood=anxious; genres=['Horror'] | `ontology_mood_only+genre_filter` | 1,000 | 0,742 ± 0,082 | 6,45 ± 0,07 | 1,000 ± 0,000 | 0,2, 0,2, 0,2 |
| Después | mood=anxious; genres=['Horror', 'Thriller'] | `ontology_mood_only+genre_filter` | 0,321 | 0,662 ± 0,023 | 6,29 ± 0,75 | 1,000 ± 0,000 | 0,3, 0,4, 0,5 |

## 6. Notas

- **Validación de ontologías:** la validación OWL 2 DL (ROBOT `validate-profile`) y la de consistencia (HermiT) cubren los **archivos de ontología** (`movie-ontology.ttl`, `context-ontology.ttl`, `bridge-ontology.ttl` con sus importaciones), **no el ABox completo** (`movies_data.ttl`, `bridge_data.ttl`).
- **Métricas de red:** las métricas de la Fase 6 de la tesis (centralidades, clústeres Louvain y sus etiquetas) son de **julio de 2026** y **no se recalcularon**; se exportaron tal cual desde Fuseki (`network_metrics.nt`). Solo intervienen en la rama B (serendipia) del scorer.
- **GDS y Onto-Recall** se retiraron de los resultados (ver §1).
- **Desajuste de vocabulario de mood** (hallazgo de esta evaluación, **corregido**): el extractor admite `anxious`, pero el puente no tiene ese valor. Se mapea a `nervous` (CHANGELOG 2.24) y Q3 se repitió con la corrección (tabla 5.6). Ningún otro valor del enum estaba desajustado.
- **Compatibilidad contextual C(m,q):** cuando la estrategia ganadora ya filtra por mood o compañía en SPARQL, los candidatos coinciden por construcción (C = 1); la tabla 5.2 muestra la fracción de candidatos con C < 1 por escenario.
- **Contexto de las líneas base:** popularidad y contenido usan el contexto extraído por MOVIQ en la misma repetición; sus diferencias con MOVIQ no incluyen errores de extracción propios.
- **Juez y primera película:** los puntajes del juez por debajo de 0,6 se concentran en Q3, Q4 y Q6 (9 de 30 ejecuciones). En todos los casos la crítica del juez apunta a la **primera película del top-5**, por dos vías: (a) la narrativa la omite (Q6, las 3 repeticiones: *Fight Club* para "historical drama"; Q3 rep. 1: *What We Do in the Shadows*), o (b) la narrativa la menciona, pero el juez considera que no encaja con la consulta (Q3 rep. 2 y 3: una comedia de terror para "psychological horror"; Q4: *Logan* para "epic science fiction"). Es un indicio de problemas de relevancia del primer puesto, no de fidelidad: la narrativa no afirma nada falso sobre esas películas. En Q4 y Q6 la ejecución no guardó la justificación ni el texto juzgado (anteriores al cambio 2.26); sus justificaciones proceden de reevaluar la narrativa final almacenada (`results/judge_inspection.jsonl`), y en Q4 esa reevaluación puntúa 0,8, 0,8 y 0,4: el 0,4 original correspondía al texto previo a la regeneración.
- **Solo LLM:** las métricas se calculan sobre los títulos emparejados con el catálogo; los no emparejados no penalizan las métricas de lista (sí aparecen en la fracción emparejada).

## 7. Infraestructura

- **CPU:** AMD Ryzen 9 7900X 12-Core Processor (12 núcleos físicos, 24 lógicos).
- **RAM:** 31,1 GB.
- **Sistema operativo:** Windows 11 (10.0.26200).
- **Python:** 3.14.6; paquetes: groq 1.5.0, rdflib 7.6.0, networkx 3.6.1, pydantic 2.13.4, fastapi 0.139.0, openpyxl 3.1.5.
- **Fuseki:** Apache Jena Fuseki 5.1.0 en Docker 29.6.1 (`stain/jena-fuseki:latest created 2026-07-16T02:53:44.444818612Z`), dataset `/Cine`; almacenamiento: TDB2 (`/fuseki/databases/Cine`); JVM_ARGS: `(por defecto)`.
- **Disco del host:** `{ "FriendlyName": "Samsung SSD 990 EVO Plus 1TB", "MediaType": "SSD", "BusType": "NVMe" }`.
- **Groq:** endpoint `https://api.groq.com/openai/v1/chat/completions`; cabecera de región `dls` (Groq no documenta su significado); nivel `on_demand`, con un límite de 8.000 tokens por minuto para `gpt-oss-120b` según el error 429 registrado.

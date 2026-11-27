---
title: Ontologías del Sistema MOVIQ
tags:
  - ontologia
  - OWL
  - RDF
  - SPARQL
  - GraphRAG
  - semantica
author: Luis F. Hernández
institution: Universidad del Valle
year: 2026
---

# Ontologías del Sistema MOVIQ

El sistema usa **tres ontologías OWL 2 DL** interdependientes que modelan el dominio cinematográfico, el contexto del usuario, y el puente semántico entre ambos mundos. Juntas conforman el grafo de conocimiento sobre el que se ejecutan las consultas SPARQL para generar recomendaciones explicables.

## Mapa de relaciones entre ontologías

```mermaid
graph TD
    MO["🎬 movie-ontology\nDominio cinematográfico"]
    CO["👤 context-ontology\nContexto del usuario"]
    BO["🌉 bridge-ontology\nIntegración semántica"]

    MO -->|"importada por"| BO
    CO -->|"importada por"| BO
    BO -->|"isRecommendedIn"| CO
    BO -->|"satisfiesRequirement"| CO
    BO -->|"alignsWithMood"| CO
    BO -->|"suitableForSocialContext"| CO
    MO -->|"Movie ← conecta"| BO
```

---

## 1 — movie-ontology

> [!info] Identificador
> `http://www.semanticweb.org/movierecommendation/ontologies/2025/movie-ontology`
> Archivo: `data/ontologies/base/movie-ontology.ttl` · Versión 1.0

Modela el dominio cinematográfico completo. Es la ontología más grande del sistema. Define películas, personas, géneros, elementos narrativos, calificaciones, premios y clusters para GraphRAG.

Alineada con vocabularios externos: `schema:Movie`, `dbo:Film`, `foaf:Person`, `schema:Person`, `dbo:Award`.

### 1.1 Jerarquía de clases

```mermaid
classDiagram
    Entity <|-- Movie
    Entity <|-- Person
    Entity <|-- Attribute
    Entity <|-- Role
    Entity <|-- ProductionCompany
    Entity <|-- Certification
    Entity <|-- Award
    Entity <|-- MovieCluster

    Movie <|-- FeatureFilm
    Movie <|-- Documentary
    Movie <|-- ShortFilm
    Movie <|-- AnimatedFilm

    Person <|-- Director
    Person <|-- Actor
    Person <|-- Producer
    Person <|-- Screenwriter
    Person <|-- Cinematographer
    Person <|-- Composer
    Person <|-- Editor

    Attribute <|-- Genre
    Attribute <|-- Keyword
    Attribute <|-- NarrativeElement
    Attribute <|-- CulturalContext
    Attribute <|-- AgeRatingCategory
    Attribute <|-- Rating

    Genre <|-- MainGenre
    Genre <|-- Subgenre

    NarrativeElement <|-- Theme
    NarrativeElement <|-- Tone
    NarrativeElement <|-- PlotStructure

    Tone <|-- DramaticTone
    Tone <|-- ComedyTone
    Tone <|-- SuspensefulTone
    Tone <|-- RomanticTone
    Tone <|-- DarkTone

    PlotStructure <|-- LinearNarrative
    PlotStructure <|-- NonLinearNarrative
    PlotStructure <|-- EpisodicNarrative

    CulturalContext <|-- CountryOfOrigin
    CulturalContext <|-- HistoricalPeriod
    CulturalContext <|-- Language

    HistoricalPeriod <|-- Contemporary
    HistoricalPeriod <|-- Historical
    HistoricalPeriod <|-- Futuristic

    Role <|-- ActingRole
    Role <|-- CreativeRole
    ActingRole <|-- LeadRole
    ActingRole <|-- SupportingRole
    ActingRole <|-- CameoRole

    Award <|-- FilmAward
    Award <|-- PersonAward
    FilmAward <|-- BestPicture
    PersonAward <|-- BestDirector
    PersonAward <|-- BestActor
```

### 1.2 Propiedades de objeto principales

| Propiedad | Dominio | Rango | Inversa |
|---|---|---|---|
| `hasDirector` | `Movie` | `Director` | `isDirectorOf` |
| `hasActor` | `Movie` | `Actor` | `isActorIn` |
| `hasGenre` | `Movie` | `Genre` | `isGenreOf` |
| `hasMainGenre` | `Movie` | `MainGenre` | — |
| `hasKeyword` | `Movie` | `Keyword` | `isKeywordOf` |
| `hasProductionCompany` | `Movie` | `ProductionCompany` | `producedMovie` |
| `hasTone` | `Movie` | `Tone` | — |
| `hasTheme` | `Movie` | `Theme` | — |
| `hasPlotStructure` | `Movie` | `PlotStructure` | — |
| `hasCountryOfOrigin` | `Movie` | `CountryOfOrigin` | `isCountryOfOriginOf` |
| `hasLanguage` | `Movie` | `Language` | `isLanguageOf` |
| `hasRating` | `Movie` | `Rating` | — |
| `isSimilarTo` | `Movie` | `Movie` | *(simétrica)* |
| `belongsToCluster` | `Movie` | `MovieCluster` | `containsMovie` |
| `hasAwardParticipation` | `Movie\|Person` | `AwardParticipation` | — |

### 1.3 Propiedades de datos clave de `Movie`

| Propiedad | Tipo XSD | Cardinalidad | Notas |
|---|---|---|---|
| `hasTitle` | `string` | exactamente 1 | Funcional |
| `releaseDate` | `date` | exactamente 1 | Formato YYYY-MM-DD |
| `runtime` | `integer` | máx. 1 | En minutos (1–1000) |
| `hasPlotSummary` | `string` | máx. 1 | Usado para embeddings RAG |
| `hasIMDbID` | `string` | máx. 1 | Funcional |
| `hasTMDbID` | `string` | máx. 1 | Funcional |
| `hasPosterUrl` | `anyURI` | máx. 1 | URL del poster |
| `hasAverageRating` | `decimal` | máx. 1 | MovieLens (0–5) |
| `hasTMDbRating` | `decimal` | máx. 1 | TMDb (0–10) |
| `hasIMDbRating` | `decimal` | máx. 1 | IMDb (0–10) |
| `hasMetascore` | `integer` | máx. 1 | Metacritic (0–100) |
| `hasPopularity` | `decimal` | máx. 1 | TMDb (≥ 0) |
| `hasSimilarityScore` | `decimal` | máx. 1 | GraphRAG (0–1) |
| `hasToneValue` | `string` | múltiple | Valores separados por \| |
| `hasThemeValue` | `string` | múltiple | Valores separados por \| |

### 1.4 `MovieCluster` — GraphRAG

Clase especial para la navegación jerárquica en GraphRAG. Los clusters son detectados por algoritmos de comunidad (Louvain/Leiden sobre el grafo de co-aparición de géneros y keywords).

| Propiedad | Tipo | Descripción |
|---|---|---|
| `clusterID` | `string` | Identificador único (funcional) |
| `clusterLabel` | `string` | Nombre descriptivo corto (ej: *"Epic Sci-Fi"*) |
| `clusterDescription` | `string` | Descripción generada por LLM |
| `clusterSize` | `integer` | Número de películas en el cluster |
| `clusterCohesion` | `decimal` | Cohesión interna (0–1) |
| `clusterCentrality` | `decimal` | Importancia en el grafo (0–1) |

### 1.5 Restricciones y axiomas

> [!warning] Restricciones duras (OWL)
> - `Movie` debe tener **al menos 1** `Director` y **al menos 1** `MainGenre`
> - `Movie` debe tener **exactamente 1** título y fecha de estreno
> - `Director` debe haber dirigido **al menos 1** película
> - Los tipos de película (`FeatureFilm`, `Documentary`, `ShortFilm`, `AnimatedFilm`) son **disjuntos**
> - Los tonos narrativos son **disjuntos** entre sí
> - Las nueve clases raíz (`Movie`, `Person`, `Attribute`, `Role`, `ProductionCompany`, `Certification`, `Award`, `AwardParticipation`, `MovieCluster`) son **AllDisjointClasses**

---

## 2 — context-ontology

> [!info] Identificador
> `http://www.semanticweb.org/movierecommendation/ontologies/2025/context-ontology`
> Archivo: `data/ontologies/base/context-ontology.ttl` · Versión 1.0

Modela el contexto de la interacción del usuario en el momento de la recomendación. El principio central de diseño es que **ningún dato se solicita mediante formularios**: el LLM infiere toda la información a partir del lenguaje natural del usuario.

Solo tiene **5 clases** para mantener la simplicidad operacional.

### 2.1 Jerarquía de clases

```mermaid
classDiagram
    class ContextSnapshot {
        snapshotID: string
        requestTimestamp: dateTime
        userIntent: string
        dayOfWeek: string
        hourOfDay: integer [0-23]
    }
    class User {
        userID: string
        userName: string
    }
    class SocialContext {
        companionType: string
        hasChildren: boolean
        groupSize: integer [1-50]
    }
    class EmotionalContext {
        moodDescription: string
        emotionalNeed: string
        moodIntensity: decimal [0-1]
        desiredEnergyLevel: string
    }
    class RequirementContext {
        availableTime: integer [1-1000 min]
        contentRestrictions: string
        preferredLanguage: language
        excludedGenre: string
        negativeConstraint: string
    }

    User "1" --> "0..1" ContextSnapshot : hasCurrentContext
    ContextSnapshot "1" --> "0..1" SocialContext : withCompanion
    ContextSnapshot "1" --> "0..1" EmotionalContext : feelsMood
    ContextSnapshot "1" --> "0..1" RequirementContext : hasRequirement
```

### 2.2 Propiedades de objeto

| Propiedad | Dominio | Rango | Inversa | Cardinalidad |
|---|---|---|---|---|
| `hasCurrentContext` | `User` | `ContextSnapshot` | `isContextOfUser` | máx. 1 (funcional) |
| `withCompanion` | `ContextSnapshot` | `SocialContext` | `isCompanionIn` | máx. 1 |
| `feelsMood` | `ContextSnapshot` | `EmotionalContext` | `isMoodOfSnapshot` | máx. 1 |
| `hasRequirement` | `ContextSnapshot` | `RequirementContext` | `isRequirementOf` | máx. 1 |

### 2.3 Valores de vocabulario controlado

Los valores de las propiedades de datos siguen un vocabulario normalizado para garantizar consistencia con las consultas SPARQL.

**`companionType`**
```
solo · pareja · familia · familia con niños · familia extendida · amigos · compañeros de trabajo
```

**`desiredEnergyLevel`**
```
bajo · medio · alto
```

**`moodDescription`** (ejemplos inferibles)
```
relajado · estresado · alegre · triste · ansioso · emocionado · aburrido · curioso
concentrado · romántico · nostálgico · aventurero · nervioso · solo
```

**`compatibleTimeOfDay`** (bridge-ontology)
```
morning · afternoon · evening · night
```

### 2.4 Ejemplos de inferencia LLM → RDF

| Frase del usuario | Propiedades inferidas |
|---|---|
| *"algo ligero, tengo una hora"* | `moodDescription="relajado"`, `availableTime=60` |
| *"con los niños este fin de semana"* | `companionType="familia con niños"`, `hasChildren=true` |
| *"estoy estresado, necesito desconectarme"* | `moodDescription="estresado"`, `emotionalNeed="escapar del estrés"` |
| *"son las 3 AM, algo épico, nada de terror"* | `hourOfDay=3`, `desiredEnergyLevel="alto"`, `excludedGenre="horror"` |
| *"somos 6 amigos"* | `companionType="amigos"`, `groupSize=6` |
| *"nada de Marvel ni secuelas"* | `negativeConstraint="no Marvel, no sequels"` |

### 2.5 Restricciones y axiomas

> [!warning] Restricciones duras (OWL)
> - `User` debe tener **exactamente 1** `userID`
> - `ContextSnapshot` debe tener **exactamente 1** `snapshotID` y `requestTimestamp`
> - `hourOfDay` debe estar en el rango **[0, 23]**
> - `availableTime` debe estar en el rango **[1, 1000]** minutos
> - `moodIntensity` debe estar en **[0.0, 1.0]**
> - `groupSize` debe estar en **[1, 50]**
> - Las 5 clases son **AllDisjointClasses**
> - Un usuario tiene como máximo **1 contexto activo** simultáneo

---

## 3 — bridge-ontology

> [!info] Identificador
> `http://www.semanticweb.org/movierecommendation/ontologies/2025/bridge-ontology`
> Archivos: `data/ontologies/bridge/bridge-ontology.ttl` · `bridge-ontology-rules.owl` · Versión 2.1

Ontología de integración semántica. **No define clases nuevas**. Su único propósito es conectar `movie-ontology` y `context-ontology` mediante propiedades de puente, métricas de compatibilidad y reglas SWRL para filtrado lógico automático.

### 3.1 Arquitectura de integración

```mermaid
graph LR
    subgraph movie["🎬 movie-ontology"]
        M["Movie"]
    end

    subgraph context["👤 context-ontology"]
        CS["ContextSnapshot"]
        EC["EmotionalContext"]
        SC["SocialContext"]
        RC["RequirementContext"]
        U["User"]
    end

    M -->|"isRecommendedIn"| CS
    M -->|"alignsWithMood"| EC
    M -->|"suitableForSocialContext"| SC
    M -->|"satisfiesRequirement"| RC
    U -->|"hasWatched / hasRated"| M
```

### 3.2 Propiedades de objeto (puente)

| Propiedad | Dominio | Rango | Inversa | Descripción |
|---|---|---|---|---|
| `isRecommendedIn` | `Movie` | `ContextSnapshot` | `recommends` | Película alineada con el snapshot activo |
| `satisfiesRequirement` | `Movie` | `RequirementContext` | `isSatisfiedBy` | Película que cumple restricciones logísticas |
| `alignsWithMood` | `Movie` | `EmotionalContext` | `isAlignedWith` | Película compatible con el estado emocional |
| `suitableForSocialContext` | `Movie` | `SocialContext` | `isSuitableFor` | Película apropiada para el contexto social |
| `hasWatched` | `User` | `Movie` | `wasWatchedBy` | Historial de visualización |
| `hasRated` | `User` | `Movie` | `wasRatedBy` | Películas calificadas (implica haberlas visto) |

### 3.3 Propiedades de datos de scoring

Todos los scores tienen rango `xsd:float` y están restringidos a **[0.0, 1.0]**.

| Propiedad | Descripción | Generada por |
|---|---|---|
| `compatibilityScore` | Compatibilidad global película-contexto | LLM (por request) |
| `moodMatchScore` | Alineación con estado emocional | LLM |
| `socialMatchScore` | Adecuación para el contexto social | LLM |
| `energyMatchScore` | Coincidencia con nivel de energía deseado | LLM |
| `requirementMatchScore` | Cumplimiento de restricciones logísticas | LLM |
| `timeMatchScore` | Proporción de períodos del día compatibles | Calculado (count/4) |

> [!note] `compatibilityScore` no es precomputado
> Se calcula dinámicamente en cada request por el LLM, combinando las 5 dimensiones anteriores más factores del dominio fílmico (rating, popularidad, pertinencia de géneros).

### 3.4 Propiedades de datos de compatibilidad precomputada

Estas propiedades se asignan a cada `Movie` durante el pipeline ETL. Permiten matching SPARQL directo sin intervención del LLM.

| Propiedad | Valores posibles | Cardinalidad |
|---|---|---|
| `compatibleMood` | `relajado`, `estresado`, `alegre`, … | múltiple |
| `compatibleCompanion` | `solo`, `pareja`, `familia`, `amigos`, … | múltiple |
| `compatibleEnergyLevel` | `bajo`, `medio`, `alto` | múltiple |
| `compatibleTimeOfDay` | `morning`, `afternoon`, `evening`, `night` | múltiple |
| `isKidFriendly` | `true` / `false` | funcional |

### 3.5 Reglas SWRL

#### Regla 1 — Runtime vs tiempo disponible

```
Movie(?m) ∧ RequirementContext(?req)
∧ runtime(?m, ?r) ∧ availableTime(?req, ?t)
∧ swrlb:lessThanOrEqual(?r, ?t)
→ satisfiesRequirement(?m, ?req)
```

> [!warning] Restricción dura
> Si una película no cumple `satisfiesRequirement`, debe excluirse del resultado aunque tenga `compatibilityScore` alto. El LLM puede relajar esta restricción solo si el usuario lo solicita explícitamente.

#### Regla 2 — Filtrado por edad (`hasChildren`)

```
IF SocialContext.hasChildren = true
THEN incluir solo Movie con certification IN ["G", "PG", "TV-Y", "TV-G"]
```

> [!note] Implementación
> Esta regla se implementa en el código del backend (no en el reasoner OWL) por limitaciones de SWRL con disyunciones sobre strings. El predicado `isKidFriendly` la sintetiza:
> - `G` → siempre `true`
> - `PG` → `true` solo si tiene género `Animation` o `Children`
> - `PG-13`, `R`, `NC-17` → siempre `false`

### 3.6 Interpretación de `compatibilityScore`

| Rango | Interpretación |
|---|---|
| 0.90 – 1.00 | Altamente recomendada (match casi perfecto) |
| 0.75 – 0.89 | Buena opción (coincide en la mayoría de dimensiones) |
| 0.60 – 0.74 | Opción aceptable (algunas coincidencias) |
| 0.00 – 0.59 | Baja compatibilidad (pocas coincidencias) |

---

## 4 — Flujo GraphRAG completo

```mermaid
sequenceDiagram
    actor U as Usuario
    participant LLM
    participant CO as context-ontology
    participant BO as bridge-ontology
    participant MO as movie-ontology
    participant FS as Fuseki

    U->>LLM: "Algo relajante para ver en familia, tengo 90 min"
    LLM->>CO: Crea ContextSnapshot + SocialContext + EmotionalContext + RequirementContext
    CO->>BO: ContextSnapshot activo
    BO->>FS: Genera SPARQL (compatibleMood + compatibleCompanion + runtime ≤ 90)
    FS->>MO: Consulta grafo de películas
    MO-->>FS: Candidatas (genre, runtime, rating, isKidFriendly…)
    FS-->>BO: ResultSet de candidatas
    BO-->>LLM: Películas filtradas por SWRL
    LLM->>LLM: Calcula compatibilityScore por dimensión
    LLM-->>U: Top-5 películas + explicación narrativa
```

### Estrategia de consulta progresiva (backend)

Cuando la consulta estricta no retorna suficientes resultados, el backend relaja los filtros en cascada:

```
strict          →  género + runtime exactos
relaxed_runtime →  solo género (relaja tiempo)
relaxed_genre   →  solo runtime (relaja género)
broad           →  solo rating mínimo
```

Si Fuseki no responde, el sistema hace **fallback** a señales de favoritos del usuario.

---

## 5 — Ejemplo SPARQL

Consulta que el sistema genera para *"algo relajado para ver en familia, 90 minutos"*:

```sparql
PREFIX movie: <http://www.semanticweb.org/movierecommendation/ontologies/2025/movie-ontology#>
PREFIX bridge: <http://www.semanticweb.org/movierecommendation/ontologies/2025/bridge-ontology#>

SELECT DISTINCT ?movie ?title ?runtime ?genre ?rating
WHERE {
    ?movie a movie:Movie ;
           movie:hasTitle ?title ;
           movie:runtime ?runtime ;
           movie:genreName ?genre ;
           movie:hasAverageRating ?rating .

    # Filtro contextual por mood compatible
    ?movie bridge:compatibleMood "relajado" .

    # Filtro por compañía compatible
    ?movie bridge:compatibleCompanion "familia" .

    # Filtro duro: runtime dentro del tiempo disponible
    FILTER(?runtime <= 90)

    # Filtro de contenido para familia con niños
    ?movie bridge:isKidFriendly true .

    # Rating mínimo de calidad
    FILTER(?rating >= 3.5)
}
ORDER BY DESC(?rating)
LIMIT 20
```

---

## 6 — Namespaces de referencia

| Prefijo | URI |
|---|---|
| `movie:` | `http://www.semanticweb.org/movierecommendation/ontologies/2025/movie-ontology#` |
| `context:` | `http://www.semanticweb.org/movierecommendation/ontologies/2025/context-ontology#` |
| `bridge:` | `http://www.semanticweb.org/movierecommendation/ontologies/2025/bridge-ontology#` |
| `schema:` | `http://schema.org/` |
| `dbo:` | `http://dbpedia.org/ontology/` |
| `foaf:` | `http://xmlns.com/foaf/0.1/` |

---

## 7 — Archivos del proyecto

| Archivo | Descripción |
|---|---|
| `data/ontologies/base/movie-ontology.ttl` | Ontología cinematográfica |
| `data/ontologies/base/context-ontology.ttl` | Ontología de contexto |
| `data/ontologies/bridge/bridge-ontology.ttl` | Ontología puente |
| `data/ontologies/bridge/bridge-ontology-rules.owl` | Reglas SWRL |
| `data/ontologies/instances/movies_data.ttl` | Instancias de películas (generadas por pipeline) |
| `data/ontologies/instances/bridge_data.ttl` | Conexiones película-contexto (generadas por pipeline) |
| `data/ontologies/VOCABULARIO_CONTROLADO.md` | Valores válidos de cada propiedad |
| `docs/figures/movie-ontology-diagram.png` | Diagrama visual de la ontología de películas |
| `docs/figures/context-ontology-diagram.png` | Diagrama visual de la ontología de contexto |
| `docs/figures/bridge-ontology-diagram.png` | Diagrama visual de la ontología puente |
| `docs/figures/ontology-integration.png` | Integración de las tres ontologías |
| `docs/figures/graphrag-flow.png` | Flujo completo GraphRAG |

---

## 8 — Pipeline ETL: construcción de la base de conocimiento

El conocimiento cinematográfico no está escrito a mano en los archivos TTL: se genera automáticamente a través de un pipeline ETL de cuatro pasos que transforma datos crudos de fuentes externas en tripletas RDF conformes con la ontología.

### 8.1 Fuentes de datos

| Fuente | Tipo | Qué aporta |
|---|---|---|
| **MovieLens 25M** | Dataset CSV | `movies.csv` (título, géneros), `ratings.csv` (5M ratings de usuarios), `links.csv` (IDs de IMDb y TMDb) |
| **TMDb API** | REST API | Sinopsis, duración, presupuesto, taquilla, popularidad, fecha de estreno, póster, reparto (15 actores), equipo técnico (director, guionista, productor, cinematógrafo, compositor, editor), keywords, países, idiomas, certificación etaria (MPAA) |
| **OMDb API** | REST API | Rating de IMDb, número de votos, Metascore, argumento (plot) extendido, premios |

### 8.2 Pasos del pipeline (`pipeline.py`)

```mermaid
flowchart LR
    A["MovieLens CSV\n(movies, ratings, links)"]
    B["data_loader.py\nETL base"]
    C["movies_processed.csv\n(título, géneros, IDs,\nrating promedio)"]
    D["enrichment.py\nAPIs externas"]
    E["movies_enriched.csv\n(+sinopsis, reparto,\ncertificación, etc.)"]
    F["rdf_generator.py\nGenerador RDF"]
    G["movies_data.ttl\n(tripletas de películas)"]
    H["regenerate_bridge_data.py\nGenerador de bridges"]
    I["bridge_data.ttl\n(compatibilidades\npelicula-contexto)"]
    J["Apache Jena Fuseki\n(triple store)"]

    A --> B --> C --> D --> E --> F --> G --> H --> I --> J
    G --> H
```

#### Paso 1 — ETL base (`data_loader.py`)

Carga los tres CSV de MovieLens y los une en un DataFrame estructurado:

- Selección de las películas más populares (por número de ratings) si se limita el volumen
- Extracción del año del título (`"Toy Story (1995)"` → `year=1995`, `clean_title="Toy Story"`)
- Normalización de `imdbId` al formato estándar `tt0000000` con prefijo `tt` y 8 dígitos
- Cálculo de estadísticas de ratings por película: promedio (`avg_rating`) y conteo (`rating_count`)
- Modo incremental: upsert por `movieId` sobre `movies_processed.csv` existente, preservando películas ya procesadas

#### Paso 2 — Enriquecimiento con APIs (`enrichment.py`)

Por cada película, realiza hasta **tres llamadas HTTP** a TMDb y una a OMDb:

1. `GET /movie/{tmdbId}` → datos generales (sinopsis, runtime, presupuesto, popularidad, etc.)
2. `GET /movie/{tmdbId}/credits` → reparto completo y equipo técnico
3. `GET /movie/{tmdbId}/keywords` → keywords temáticas
4. `GET /movie/{tmdbId}/release_dates` → certificación MPAA (US)
5. `GET OMDb/?i={imdbId}` → rating IMDb, Metascore, argumento extendido

El reparto se clasifica según la ontología: los 3 primeros actores por `order` son `LeadRole`; los actores 4–15 son `SupportingRole`. El crew se simplifica: solo el primer director, productor y guionista. Los géneros se convierten a **one-hot encoding** (columnas `genre_Comedy`, `genre_Drama`, etc.) para facilitar su conversión a tripletas.

El resultado es `movies_enriched.csv`, que puede tener más de 80 columnas.

#### Paso 3 — Generación RDF de películas (`rdf_generator.py`)

La clase `RDFMovieGenerator` lee el CSV enriquecido y construye un grafo RDF con **rdflib**. Por cada fila genera un subgrafo completo:

```
moviedata:movie_1_Toy_Story  a  movie:FeatureFilm ;
    movie:hasTitle            "Toy Story" ;
    movie:releaseDate         "1995-11-22"^^xsd:date ;
    movie:runtime             81^^xsd:integer ;
    movie:hasIMDbID           "tt0114709" ;
    movie:hasTMDbID           "862" ;
    movie:hasPosterUrl        "https://image.tmdb.org/t/p/w500/..." ;
    movie:hasPlotSummary      "A cowboy doll is profoundly..." ;
    movie:hasRating           7.6^^xsd:float ;
    movie:hasVoteCount        5341^^xsd:integer ;
    movie:hasMainGenre        genre:Animation, genre:Adventure, genre:Comedy ;
    movie:hasDirector         person:John_Lasseter ;
    movie:hasActor            person:Tom_Hanks, person:Tim_Allen ;
    movie:hasKeyword          keyword:toy, keyword:friendship ;
    movie:hasProductionCompany company:Pixar_Animation_Studios ;
    movie:hasCertification    moviedata:certification_G ;
    movie:hasCountryOfOrigin  country:United_States_of_America ;
    movie:hasLanguage         language:English .
```

Cada entidad relacionada (actores, directores, géneros, keywords, etc.) también se crea como nodo independiente con su propio tipo y propiedades, formando un grafo densamente conectado.

El rating se normaliza con una cadena de fallback: primero usa `avg_rating` de MovieLens (escalado de 0–5 a 0–10), luego IMDb, luego TMDb. Esto garantiza que **cada película tenga exactamente una propiedad `movie:hasRating`** para que las consultas SPARQL sean predecibles.

En modo incremental, el generador carga el TTL existente, elimina el subgrafo de las películas procesadas (por prefijo de URI) y agrega los nuevos, conservando todo lo demás.

#### Paso 4 — Generación de bridges (`regenerate_bridge_data.py`)

Este script construye `bridge_data.ttl` asignando a cada película las propiedades de compatibilidad contextual definidas en `bridge-ontology`. No requiere el CSV; trabaja directamente sobre `movies_data.ttl`.

El proceso es:

1. **Extracción** de géneros, certificación MPAA, título y duración de cada película desde `movies_data.ttl` vía regex
2. **Inferencia de mood** por tabla de mapeo género → estados de ánimo compatibles (ej: `Comedy` → `feliz, relajado, aburrido`)
3. **Inferencia de companion** por tabla género → tipos de compañía (ej: `Animation` → `familia, familia con ninos`)
4. **Inferencia de energía** por tabla género → nivel de energía (ej: `Action` → `alto`)
5. **Inferencia de hora del día** a partir de los moods y companions resultantes (ej: `romantico` → `evening, night`)
6. **Cómputo de `isKidFriendly`**: `G` siempre → `true`; `PG` + género `Animation` o `Children` → `true`; `PG-13`, `R`, `NC-17` → `false`; sin certificación → `true` si tiene `Animation`, `Children` o `Family`
7. **Cálculo de scores**: `moodMatchScore`, `socialMatchScore`, `energyMatchScore` = 0.9 si hay valores inferidos, 0.5 si no; `compatibilityScore` = promedio de los tres; `timeMatchScore` = número de períodos del día compatibles / 4

El resultado es un bloque TTL por película:

```turtle
moviedata:movie_1_Toy_Story a movie:Movie ;
    movie:hasTitle "Toy Story" ;
    movie:runtime 81 ;
    bridge:compatibleMood "feliz" ;
    bridge:compatibleMood "relajado" ;
    bridge:compatibleMood "aburrido" ;
    bridge:compatibleCompanion "familia" ;
    bridge:compatibleCompanion "familia con ninos" ;
    bridge:compatibleEnergyLevel "medio" ;
    bridge:compatibleEnergyLevel "bajo" ;
    bridge:compatibleTimeOfDay "morning" ;
    bridge:compatibleTimeOfDay "afternoon" ;
    bridge:isKidFriendly true ;
    bridge:compatibilityScore "0.9"^^xsd:float ;
    bridge:moodMatchScore "0.9"^^xsd:float ;
    bridge:socialMatchScore "0.9"^^xsd:float ;
    bridge:energyMatchScore "0.9"^^xsd:float ;
    bridge:timeMatchScore "0.5"^^xsd:float .
```

### 8.3 Vocabulario controlado

Todos los valores de las propiedades de compatibilidad siguen un vocabulario estrictamente normalizado definido en `vocabulary_standard.py`. Los valores se almacenan **sin tildes** para evitar falsas negativas en comparaciones de strings SPARQL:

- `romantico` (no `romántico`), `nostalgico` (no `nostálgico`)

Esto garantiza que la consulta `FILTER(?mood = "relajado")` funcione correctamente independientemente de cómo el LLM transcriba el texto del usuario.

### 8.4 Carga a Fuseki

El paso final del pipeline importa los TTL al triple store Apache Jena Fuseki mediante HTTP POST al endpoint `/data`. El orden de carga es crítico:

```
1. movie-ontology.ttl      ← schema: clases y propiedades
2. context-ontology.ttl    ← schema: contexto de usuario
3. bridge-ontology.ttl     ← schema: puente + reglas SWRL
4. movies_data.ttl         ← instancias: ~5000 películas enriquecidas
5. bridge_data.ttl         ← instancias: compatibilidades precomputadas
```

El backend verifica el conteo de tripletas al arrancar: si ya hay más de 1000 tripletas en Fuseki, omite la carga (los datos ya existen). Esto permite reinicios rápidos del contenedor Docker sin re-cargar el dataset completo.

### 8.5 Volumen de datos resultante

Para un dataset de ~5000 películas, el grafo resultante tiene aproximadamente:

| Entidad | Cantidad estimada |
|---|---|
| Películas | ~5 000 |
| Actores (nodos únicos) | ~15 000–20 000 |
| Directores | ~4 000–5 000 |
| Géneros (instancias) | ~17 |
| Keywords | ~30 000–50 000 |
| Compañías productoras | ~3 000–5 000 |
| **Tripletas totales** | **~800 000–1 200 000** |

---

*Universidad del Valle · Escuela de Ingeniería de Sistemas y Computación · 2026*

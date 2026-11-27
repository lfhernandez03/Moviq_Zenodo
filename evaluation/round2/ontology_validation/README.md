# Validación de las ontologías (ronda 2)

- **Fecha:** 2026-11-23
- **Herramienta:** ROBOT 1.9.11 (`robot.jar`, SHA-256 `53cd275c8e4c0dad1fc2c1c34174876795cd7d6b6926e1444adcbb0cb3c7ab26`), Java 26.0.2, razonador HermiT incluido en ROBOT.
- **Entradas:** `movie-graph-rag-ontologies/data/ontologies/base/{movie,context}-ontology.ttl` y `bridge/bridge-ontology.ttl`. El puente se valida **con sus importaciones**, resueltas con `bridge/catalog-v001.xml` (rutas relativas).

## Comandos

Desde `movie-graph-rag-ontologies/data/ontologies/`, con `ROBOT="java -jar robot.jar"`:

```bash
# Perfil OWL 2 DL
$ROBOT validate-profile --profile DL --input base/movie-ontology.ttl   --output movie-ontology_DL.txt
$ROBOT validate-profile --profile DL --input base/context-ontology.ttl --output context-ontology_DL.txt
$ROBOT --catalog bridge/catalog-v001.xml validate-profile --profile DL --input bridge/bridge-ontology.ttl --output bridge-ontology_DL.txt

# Consistencia y clases insatisfacibles (ROBOT termina con error si hay alguna)
$ROBOT reason --reasoner HermiT --input base/movie-ontology.ttl   --dump-unsatisfiable movie-ontology_unsat.txt   --output /dev/null
$ROBOT reason --reasoner HermiT --input base/context-ontology.ttl --dump-unsatisfiable context-ontology_unsat.txt --output /dev/null
$ROBOT --catalog bridge/catalog-v001.xml reason --reasoner HermiT --input bridge/bridge-ontology.ttl --dump-unsatisfiable bridge-ontology_unsat.txt --output /dev/null

# Métricas (OWL API)
$ROBOT measure --input base/movie-ontology.ttl   --metrics extended --format tsv --output movie-ontology_metrics.tsv
$ROBOT measure --input base/context-ontology.ttl --metrics extended --format tsv --output context-ontology_metrics.tsv
$ROBOT --catalog bridge/catalog-v001.xml measure --input bridge/bridge-ontology.ttl --metrics extended --format tsv --output bridge-ontology_metrics.tsv
```

## Resultados

| Ontología | Perfil OWL 2 DL | HermiT | Archivos |
|---|---|---|---|
| movie | ✔ "Ontology and imports closure in profile" | ✔ consistente, 0 clases insatisfacibles (exit 0) | `movie-ontology_DL.txt`, `movie-ontology_HermiT.log` |
| context | ✔ | ✔ consistente, 0 insatisfacibles | `context-ontology_DL.txt`, `context-ontology_HermiT.log` |
| bridge (+ movie + context importadas) | ✔ | ✔ consistente, 0 insatisfacibles | `bridge-ontology_DL.txt`, `bridge-ontology_HermiT.log` |

No se generaron archivos `*_unsat.txt` porque no hay clases insatisfacibles.

## Métricas oficiales (OWL API, `robot measure --metrics extended`)

Desde esta ronda, **estas son las cifras oficiales** del artículo.

| Ontología | Axiomas totales | Axiomas lógicos | Clases | Prop. de objeto | Prop. de datos | Prop. de anotación | Individuos |
|---|---:|---:|---:|---:|---:|---:|---:|
| movie | 1.226 | 530 | 86 | 45 | 82 | 3 | 20 |
| context | 277 | 140 | 6 | 8 | 19 | 3 | 9 |
| bridge (solo su archivo) | 162 | 66 | 6 | 12 | 12 | 3 | 0 |
| **Suma de las tres** | **1.665** | **736** | | | | | |
| bridge con importaciones (`*_incl`) | 1.665 | 736 | 91 | 65 | 113 | 3 | 29 |

Notas:
- Las 86 clases de movie incluyen las 13 clases externas declaradas (Schema.org, DBpedia, FOAF y LinkedMDB).
- Frente a la auditoría (§10.3: 1.672 / 741), los axiomas lógicos bajan de 535 a 530 en movie porque desaparece el *punning* de `xsd:Literal` (las 11 propiedades de datos ya no se cuentan también como propiedades de objeto: 56 → 45). Los axiomas totales de bridge bajan de 191 a 162 al quitar las 2 reglas SWRL serializadas en RDF.
- El total del puente con importaciones (1.665) coincide con la suma de los tres archivos, lo que confirma que el catálogo resolvió las importaciones localmente.

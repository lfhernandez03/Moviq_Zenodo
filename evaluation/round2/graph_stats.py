#!/usr/bin/env python3
"""Phase 7: graph figures computed on Fuseki after all reloads -> evaluation/round2/GRAPH_STATS.md.

Read-only (SELECT). Per-file triple counts come from rdflib on the repository
files loaded by BE/scripts/round2_reload_fuseki.py; their union is checked
against the Fuseki default graph.

Usage (repo root): movie-graph-rag-backend-fastapi/.venv/Scripts/python.exe evaluation/round2/graph_stats.py
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "movie-graph-rag-backend-fastapi"))
ONT = REPO / "movie-graph-rag-ontologies" / "data" / "ontologies"
FILES = [
    ("Ontología de películas (TBox)", ONT / "base" / "movie-ontology.ttl"),
    ("Ontología de contexto (TBox)", ONT / "base" / "context-ontology.ttl"),
    ("Ontología puente (TBox)", ONT / "bridge" / "bridge-ontology.ttl"),
    ("Datos de películas (ABox)", ONT / "instances" / "movies_data.ttl"),
    ("Datos del puente (ABox)", ONT / "instances" / "bridge_data.ttl"),
    ("Métricas de red de julio de 2026 (ABox)", ONT / "instances" / "network_metrics.nt"),
]
PREFIXES = (
    "PREFIX movie: <http://www.semanticweb.org/movierecommendation/ontologies/2025/movie-ontology#>\n"
    "PREFIX bridge: <http://www.semanticweb.org/movierecommendation/ontologies/2025/bridge-ontology#>\n"
    "PREFIX owl: <http://www.w3.org/2002/07/owl#>\n"
)
QUERIES = {
    "Tripletas del grafo por defecto": "SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }",
    "Grafos nombrados (historial de usuarios)": "SELECT (COUNT(DISTINCT ?g) AS ?n) WHERE { GRAPH ?g { ?s ?p ?o } }",
    "Tripletas en grafos nombrados": "SELECT (COUNT(*) AS ?n) WHERE { GRAPH ?g { ?s ?p ?o } }",
    "Películas en el catálogo (FeatureFilm + ShortFilm)":
        "SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { VALUES ?t { movie:FeatureFilm movie:ShortFilm } ?m a ?t }",
    "Largometrajes (movie:FeatureFilm)": "SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { ?m a movie:FeatureFilm }",
    "Cortometrajes (movie:ShortFilm)": "SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { ?m a movie:ShortFilm }",
    "Películas con datos del puente": "SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { ?m bridge:compatibilityScore ?c }",
    "Individuos tipados movie:Movie por el puente": "SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { ?m a movie:Movie }",
    "Mapeos bridge:compatibleMood": "SELECT (COUNT(*) AS ?n) WHERE { ?m bridge:compatibleMood ?v }",
    "Mapeos bridge:compatibleCompanion": "SELECT (COUNT(*) AS ?n) WHERE { ?m bridge:compatibleCompanion ?v }",
    "Mapeos bridge:compatibleEnergyLevel": "SELECT (COUNT(*) AS ?n) WHERE { ?m bridge:compatibleEnergyLevel ?v }",
    "Mapeos bridge:compatibleTimeOfDay": "SELECT (COUNT(*) AS ?n) WHERE { ?m bridge:compatibleTimeOfDay ?v }",
    "Películas con bridge:isKidFriendly true": "SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { ?m bridge:isKidFriendly true }",
    "Tripletas con predicado del puente (bridge:)":
        "SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o FILTER(STRSTARTS(STR(?p), "
        "\"http://www.semanticweb.org/movierecommendation/ontologies/2025/bridge-ontology#\")) }",
    "Películas con más de un movie:hasTitle":
        "SELECT (COUNT(*) AS ?n) WHERE { SELECT ?m WHERE { ?m movie:hasTitle ?t } GROUP BY ?m HAVING (COUNT(?t) > 1) }",
    "Películas con sinopsis (movie:hasPlotSummary)": "SELECT (COUNT(DISTINCT ?m) AS ?n) WHERE { ?m movie:hasPlotSummary ?p }",
    "Directores distintos (movie:hasDirector)": "SELECT (COUNT(DISTINCT ?d) AS ?n) WHERE { ?m movie:hasDirector ?d }",
    "Géneros distintos (movie:hasMainGenre)": "SELECT (COUNT(DISTINCT ?g) AS ?n) WHERE { ?m movie:hasMainGenre ?g }",
    "Asignaciones película–género": "SELECT (COUNT(*) AS ?n) WHERE { ?m movie:hasMainGenre ?g }",
}


def main() -> int:
    from rdflib import Graph

    from app.core.fuseki_client import execute_select_query

    values = {name: execute_select_query(PREFIXES + q)[0]["n"] for name, q in QUERIES.items()}
    per_file, union = [], Graph()
    for label, path in FILES:
        g = Graph()
        g.parse(path, format="nt" if path.suffix == ".nt" else "turtle")
        per_file.append((label, path.relative_to(REPO).as_posix(), len(g)))
        union += g
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=REPO).stdout.strip()

    md = ["# Cifras del grafo (ronda 2)\n",
          f"Calculadas sobre Fuseki (`fuseki-dev`, dataset `/Cine`) después de todas las recargas, el "
          f"{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} (commit `{commit}`), con el script "
          "`evaluation/round2/graph_stats.py`. Todas las consultas son SELECT de solo lectura y usan estos prefijos:\n",
          "```sparql", PREFIXES.strip(), "```\n",
          "## Tripletas por archivo de origen\n",
          "Los archivos se cargan en el grafo por defecto con `BE/scripts/round2_reload_fuseki.py` (un `PUT` del primero "
          "y `POST` del resto). Fuseki no guarda de qué archivo procede cada tripleta, así que el recuento por archivo se "
          "hace con rdflib sobre los archivos del repositorio, y su unión se contrasta con el grafo por defecto.\n",
          "| Archivo | Ruta | Tripletas (rdflib) |", "|---|---|---:|"]
    def fmt(n: int) -> str:
        return f"{n:,}".replace(",", ".")

    for label, path, n in per_file:
        md.append(f"| {label} | `{path}` | {fmt(n)} |")
    total_files = sum(n for _, _, n in per_file)
    default = int(values["Tripletas del grafo por defecto"])
    dup = total_files - len(union)
    md += [f"| **Suma de archivos** | | {fmt(total_files)} |",
           f"| **Unión de archivos** (sin duplicados entre archivos) | | {fmt(len(union))} |",
           f"| **Grafo por defecto en Fuseki** | | {fmt(default)} |", "",
           f"Unión de archivos = grafo por defecto: **{'sí' if len(union) == default else 'NO'}**. "
           + (f"Hay {fmt(dup)} tripletas repetidas en más de un archivo.\n" if dup else
              "Ninguna tripleta se repite entre archivos.\n"),
           "## Cifras en Fuseki\n", "| Cifra | Valor | Consulta |", "|---|---:|---|"]
    for name, q in QUERIES.items():
        md.append(f"| {name} | {fmt(int(float(values[name])))} | `{q}` |")
    md += ["", "**Individuos de la TBox** (OWL API, `robot measure`, Fase 1): movie 20 (géneros, tonos, clasificaciones, "
           "premios, países, idiomas y periodos de ejemplo), context 9, bridge 0. No están tipados como "
           "`owl:NamedIndividual`, así que no se cuentan con SPARQL."]
    md += ["",
           "Notas:",
           "- **Catálogo:** 5.000 películas; el catálogo recomendable por defecto son los 4.973 largometrajes "
           "(los 27 cortometrajes solo se recomiendan si la consulta los pide, CHANGELOG 2.17).",
           "- **Puente:** cubre las 5.000 películas. Los \"mapeos\" son las tripletas película → valor de contexto "
           "(`bridge:compatible*`). Los individuos `movie:Movie` los tipa el ABox del puente; la TBox del puente no "
           "tiene individuos (ROBOT `measure`: 0).",
           "- **Grafos nombrados:** solo contienen historial de usuarios (`http://users/{id}/history`), no forman parte "
           "del catálogo y la evaluación no escribe en ellos.",
           "- **Grafo completo y grafo publicado:** estas cifras se midieron sobre el grafo completo de la evaluación "
           "(`movies_data.ttl` con 561.953 tripletas). El repositorio público incluye una versión reducida "
           "(65.877 tripletas, sin texto ni imágenes de TMDb; ver `DATA_LICENSES.md`): cargada en Fuseki da 204.486 "
           "tripletas en el grafo por defecto y estas consultas devuelven otros valores (p. ej., 0 sinopsis)."]
    out = REPO / "evaluation" / "round2" / "GRAPH_STATS.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    (REPO / "evaluation" / "round2" / "results" / "graph_stats.json").write_text(
        json.dumps({"fuseki": values, "files": per_file, "union": len(union)}, indent=2, ensure_ascii=False),
        encoding="utf-8")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())

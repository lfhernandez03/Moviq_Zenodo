#!/usr/bin/env python3
"""Build evaluation/round2/RESULTS.md (and results/summary.json) from the raw JSONL.

Descriptive statistics only (10 scenarios: no significance tests).

Conventions
-----------
* Per-system "mean ± sd" is over all valid (scenario, repetition) records.
* Per-scenario values are the mean over the 3 repetitions.
* Win/tie/loss of MOVIQ vs a baseline is decided on the per-scenario means;
  a tie is a difference whose absolute value is < 0.005 (metrics are reported
  with 3 decimals). Higher is better for ILD, novelty and compliance.
* Constraint compliance is averaged only over the records whose query has at
  least one explicit constraint (the count n is reported).

Usage (repo root): .../python.exe evaluation/round2/summarize.py
"""
from __future__ import annotations

import json
import os
import statistics
import sys
from collections import defaultdict
from itertools import combinations
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RESULTS = Path(os.environ.get("EVAL_RESULTS_DIR", str(REPO / "evaluation" / "round2" / "results")))
OUT_MD = Path(os.environ.get("EVAL_RESULTS_MD", str(REPO / "evaluation" / "round2" / "RESULTS.md")))
SYSTEMS = ["moviq", "popularity", "content_no_ontology", "llm_only"]
NAMES = {"moviq": "MOVIQ", "popularity": "Popularidad", "content_no_ontology": "Contenido sin ontología",
         "llm_only": "Solo LLM"}
SCEN = [f"Q{i}" for i in range(1, 11)]
CATALOG_DEFAULT, CATALOG_TOTAL = 4973, 5000
TIE = 0.005


def load(system: str) -> list[dict]:
    f = RESULTS / f"{system}.jsonl"
    if not f.exists():
        return []
    return [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]


def mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def sd(xs):
    xs = [x for x in xs if x is not None]
    return statistics.stdev(xs) if len(xs) > 1 else (0.0 if xs else None)


def f3(x, nd=3):
    return "—" if x is None else f"{x:.{nd}f}".replace(".", ",")


def pm(xs, nd=3):
    m, s = mean(xs), sd(xs)
    return "—" if m is None else f"{f3(m, nd)} ± {f3(s, nd)}"


def metric(rec: dict, key: str):
    m = rec.get("metrics") or {}
    c = m.get("compliance") or {}
    if key == "ild":
        return m.get("ild")
    if key == "novelty":
        return m.get("novelty_bits")
    if key == "compliance":
        return c.get("aggregate")
    if key == "compliance_hard":
        return mean(list((c.get("hard") or {}).values())) if c.get("hard") else None
    if key == "compliance_not_hard":
        return mean(list((c.get("not_hard") or {}).values())) if c.get("not_hard") else None
    if key == "n":
        return m.get("n")
    raise KeyError(key)


def by_scenario(records, key):
    d = defaultdict(list)
    for r in records:
        d[r["scenario"]].append(metric(r, key))
    return {s: mean(v) for s, v in d.items()}


def wtl(a: dict, b: dict) -> tuple[int, int, int, int]:
    w = t = l = 0
    for s in SCEN:
        if a.get(s) is None or b.get(s) is None:
            continue
        diff = a[s] - b[s]
        if abs(diff) < TIE:
            t += 1
        elif diff > 0:
            w += 1
        else:
            l += 1
    return w, t, l, w + t + l


def main() -> int:
    data = {s: [r for r in load(s) if r.get("valid")] for s in SYSTEMS}
    invalid = {s: [r for r in load(s) if not r.get("valid")] for s in SYSTEMS}
    lam = [r for r in load("moviq_lambda") if r.get("valid")]
    infra_f = RESULTS / "infrastructure.json"
    infra = json.loads(infra_f.read_text(encoding="utf-8")) if infra_f.exists() else {}
    mv = data["moviq"]
    first = mv[0] if mv else {}
    summary: dict = {"systems": {}}
    L: list[str] = []
    w = L.append

    calls_total = sum((r.get("llm") or {}).get("calls") or 0 for s in SYSTEMS for r in load(s))
    w("# Resultados de la evaluación — ronda 2 (MOVIQ corregido)\n")
    w("> **Este sistema difiere del evaluado en la tesis.** Todos los cambios están en `CHANGELOG_ROUND2.md`. "
      "Los resultados de la tesis no son comparables con estos.\n")
    w("## 1. Configuración y protocolo\n")
    commits: dict[str, list] = defaultdict(list)
    for s in SYSTEMS:
        for r in data[s]:
            commits[r.get("git_commit", "?")].append(r)
    w("- **Commits del código evaluado** (cada registro guarda el suyo; son commits del repositorio de desarrollo, que es privado):")
    for c, rs in sorted(commits.items(), key=lambda kv: min(r["timestamp"] for r in kv[1])):
        scen = sorted({r["scenario"] for r in rs}, key=lambda q: int(q[1:]))
        dirty = any(r.get("git_dirty") for r in rs)
        state = ("árbol de código limpio; los únicos archivos modificados eran los JSONL de `evaluation/round2/results/` "
                 "(traslado de los registros antiguos de Q3)" if dirty and c.startswith("7547596") else
                 ("árbol con cambios" if dirty else "árbol limpio"))
        w(f"  - `{c[:7]}` ({state}): {len(rs)} registros; escenarios "
          f"{', '.join(scen)}.")
    if len(commits) > 1:
        w("  - **Q3 (las 3 repeticiones y sus líneas base) y Q5 rep. 2 se ejecutaron con un commit posterior.** Q3 se repitió "
          "tras corregir el mapeo de mood `anxious → nervous` (CHANGELOG 2.24); con el código anterior la estrategia por "
          "mood no recuperaba nada. Los registros anteriores de Q3 están en `results/superseded_q3.jsonl` y no entran en el "
          "análisis. Q5 rep. 2 faltaba por un 429. Entre ambos commits solo cambian, además de 2.24, los reintentos tras 429 "
          "(2.25) y el registro de la salida del juez (2.26), que no alteran las recomendaciones.")
    w(f"- **Modelo:** `{first.get('model')}`, `reasoning_effort={first.get('reasoning_effort')}`, `seed={first.get('seed')}`. "
      f"Temperaturas: extracción {f3(first.get('temperatures', {}).get('extraction'), 1)}, narrativa {f3(first.get('temperatures', {}).get('narrative'), 1)}, "
      f"juez {f3(first.get('temperatures', {}).get('judge'), 1)}, línea base solo LLM {f3(first.get('temperatures', {}).get('baseline_llm_only'), 1)}.")
    w(f"- **Fechas de ejecución:** {min((r['timestamp'] for s in SYSTEMS for r in data[s]), default='?')[:19]} → "
      f"{max((r['timestamp'] for s in SYSTEMS for r in data[s]), default='?')[:19]} (UTC).")
    w("- **Protocolo cold-start:** cada consulta de MOVIQ se ejecuta con un usuario desechable nuevo, sin historial ni favoritos, "
      "y no se archiva nada en Fuseki; **todas** las consultas son cold-start "
      f"({sum(1 for r in mv if r.get('is_cold_start'))}/{len(mv)} registros con `isColdStart = true`).")
    w("- **Escenarios:** las 10 consultas del ejemplo de `MetricsReportRequest` (Q1–Q10). k = 5.")
    w("- **MOVIQ:** λ = 0,7 (explícito), 3 repeticiones por escenario. La muestra aleatoria de géneros de cold-start usa la "
      "semilla `1000 + índice del escenario`, igual en las 3 repeticiones: entre repeticiones solo varía el LLM.")
    w("- **Líneas base:** popularidad y contenido sin ontología usan el contexto que extrajo MOVIQ en la misma repetición "
      "(0 llamadas al LLM). Solo LLM: 3 repeticiones independientes por escenario.")
    inv_att = load("invalid_attempts") + [r for s in SYSTEMS for r in load(s) if not r.get("valid")]
    dups = load("duplicate_reruns")

    def calls_of(name):
        return sum((r.get("llm") or {}).get("calls") or 0 for r in load(name))

    extra = {"re-ejecuciones duplicadas": calls_of("duplicate_reruns"), "Q3 sustituida": calls_of("superseded_q3"),
             "reevaluación del juez": calls_of("judge_inspection"), "corrida de latencia": calls_of("latency_run")}
    w(f"- **Llamadas a Groq:** {calls_total} en los registros analizados + "
      + " + ".join(f"{v} ({k})" for k, v in extra.items())
      + f" = **{calls_total + sum(extra.values())}** (presupuesto aprobado: 240 hasta la Fase 7; las llamadas a gpt-oss de las verificaciones "
      "complementarias del 2026-11-26 —latencia de Q9 y Q10 y reevaluaciones del juez— se hicieron sin tope y están incluidas). "
      "Desde el commit con la corrección 2.25 cada reintento tras un 429 cuenta como llamada; antes, los reintentos "
      "automáticos del SDK no se registraban.")
    expected = {(q, r) for q in SCEN for r in (1, 2, 3)}
    missing = sorted(expected - {(r["scenario"], r["repetition"]) for r in data["moviq"]}, key=lambda x: (int(x[0][1:]), x[1]))
    if inv_att:
        w(f"- **Consultas inválidas** (modo estricto): {len(inv_att)} — "
          + "; ".join(f"{r['scenario']} rep. {r['repetition']}: {r.get('error', '')[:110]}…" for r in inv_att)
          + ". Se repitieron y sus registros se conservan aparte (`results/invalid_attempts.jsonl`).")
    w(f"- **Repeticiones de MOVIQ que faltan:** {', '.join(f'{q} rep. {r}' for q, r in missing) or 'ninguna (30/30)'}.")
    if dups:
        w(f"- **Re-ejecuciones duplicadas:** {len(dups)} consultas de MOVIQ ya completadas se ejecutaron de nuevo por un "
          "defecto del script al reanudar (corregido). Se guardan en `results/duplicate_reruns.jsonl` y **no** entran en el "
          "análisis; el análisis usa la primera ejecución de cada (escenario, repetición).")
    pr = first.get("rating_prior") or {}
    w(f"- **Rating bayesiano:** C = {f3(pr.get('C'), 4)}, m = {f3(pr.get('m'), 0)}.")
    w("- **Métricas retiradas de los resultados:** GDS (con el BFS corregido, todos los pares quedan a 1 salto y la métrica no "
      "discrimina) y Onto-Recall (con el puente al 100 % equivale a 5/|pool|). En su lugar se reporta el tamaño del pool. "
      "Ver `CHANGELOG_ROUND2.md`, Fase 4.")
    w("- Salida cruda: `evaluation/round2/results/*.jsonl` (una línea por consulta y sistema).\n")

    # ── 2. Per-system tables ───────────────────────────────────────────────
    w("## 2. Resultados por sistema\n")
    w("Media ± desviación estándar sobre los registros válidos (10 escenarios × 3 repeticiones). "
      "Novedad en bits (máximo log2 610 = 9,25). Cumplimiento: fracción de películas recomendadas que cumplen **todas** las "
      "restricciones explícitas de la consulta (solo consultas con alguna restricción).\n")
    w("| Sistema | n | ILD | Novedad (bits) | Cumplimiento agregado | Cumpl. restricciones que filtra | Cumpl. restricciones que no filtra | Cobertura de catálogo (/4.973) | Cobertura (/5.000) |")
    w("|---|---:|---|---|---|---|---|---:|---:|")
    for s in SYSTEMS:
        recs = data[s]
        uris = {m["uri"] for r in recs for m in r.get("top5", []) if m.get("uri")}
        comp = [metric(r, "compliance") for r in recs]
        n_comp = sum(1 for c in comp if c is not None)
        row = {
            "n": len(recs), "ild": [metric(r, "ild") for r in recs], "novelty": [metric(r, "novelty") for r in recs],
            "compliance": comp, "compliance_hard": [metric(r, "compliance_hard") for r in recs],
            "compliance_not_hard": [metric(r, "compliance_not_hard") for r in recs],
            "coverage_default": len(uris) / CATALOG_DEFAULT, "coverage_total": len(uris) / CATALOG_TOTAL,
            "distinct_movies": len(uris),
        }
        summary["systems"][s] = {k: (v if not isinstance(v, list) else {"mean": mean(v), "sd": sd(v)}) for k, v in row.items()}
        w(f"| {NAMES[s]} | {len(recs)} | {pm(row['ild'])} | {pm(row['novelty'], 2)} | {pm(comp)} (n={n_comp}) | "
          f"{pm(row['compliance_hard'])} | {pm(row['compliance_not_hard'])} | {f3(row['coverage_default'])} ({len(uris)}) | "
          f"{f3(row['coverage_total'])} |")
    w("")
    llm = data["llm_only"]
    w(f"**Solo LLM, títulos existentes en el catálogo:** {pm([r.get('match_rate') for r in llm])} de los 5 títulos devueltos "
      f"(las métricas de esta línea base se calculan solo sobre los títulos emparejados; n medio de películas por lista "
      f"= {f3(mean([metric(r, 'n') for r in llm]), 2)}).\n")

    # per scenario values
    for key, label, nd in (("ild", "ILD", 3), ("novelty", "Novedad (bits)", 2), ("compliance", "Cumplimiento agregado", 3)):
        w(f"### 2.{['ild', 'novelty', 'compliance'].index(key) + 1} {label} por escenario (media de 3 repeticiones)\n")
        w("| Sistema | " + " | ".join(SCEN) + " |")
        w("|---|" + "---:|" * len(SCEN))
        for s in SYSTEMS:
            v = by_scenario(data[s], key)
            w(f"| {NAMES[s]} | " + " | ".join(f3(v.get(q), nd) for q in SCEN) + " |")
        w("")

    w("### 2.4 Cumplimiento por restricción (media sobre los registros donde la restricción está presente)\n")
    w("✔ = el sistema la aplica como filtro duro.\n")
    cons = ["runtime_max", "kid_friendly", "excluded_genres", "requested_genre", "year_range"]
    cname = {"runtime_max": "Duración máx.", "kid_friendly": "Niños", "excluded_genres": "Géneros excluidos",
             "requested_genre": "Género pedido", "year_range": "Rango de años"}
    hard_sets = {"moviq": {"runtime_max", "kid_friendly", "excluded_genres", "year_range"},
                 "popularity": {"runtime_max", "kid_friendly", "excluded_genres", "year_range"},
                 "content_no_ontology": {"runtime_max", "kid_friendly", "excluded_genres", "year_range", "requested_genre"},
                 "llm_only": set()}
    w("| Sistema | " + " | ".join(cname[c] for c in cons) + " |")
    w("|---|" + "---|" * len(cons))
    for s in SYSTEMS:
        cells = []
        for c in cons:
            vals = [(r["metrics"]["compliance"]["per_constraint"] or {}).get(c) for r in data[s] if r.get("metrics")]
            vals = [v for v in vals if v is not None]
            cells.append(("—" if not vals else f"{f3(mean(vals))} (n={len(vals)})") + (" ✔" if c in hard_sets[s] else ""))
        w(f"| {NAMES[s]} | " + " | ".join(cells) + " |")
    w("")

    # ── 3. Lambda sensitivity ─────────────────────────────────────────────
    w("## 3. Sensibilidad de λ (MOVIQ)\n")
    w("Mismo contexto y mismo pool puntuado de cada repetición; solo se repite el MMR (sin llamadas al LLM ni narrativa). "
      "Similitud del MMR: Jaccard sobre los géneros completos.\n")
    base_lists = {(r["scenario"], r["repetition"]): [m["uri"] for m in r["top5"]] for r in lam if r["lambda"] == 0.7}
    w("| λ | ILD | Novedad (bits) | Cumplimiento agregado | Listas distintas de λ = 0,7 | Solapamiento medio con λ = 0,7 |")
    w("|---:|---|---|---|---:|---|")
    summary["lambda"] = {}
    for lv in sorted({r["lambda"] for r in lam}):
        recs = [r for r in lam if r["lambda"] == lv]
        diff, overl = 0, []
        for r in recs:
            b = base_lists.get((r["scenario"], r["repetition"]), [])
            cur = [m["uri"] for m in r["top5"]]
            diff += int(set(cur) != set(b))
            overl.append(len(set(cur) & set(b)) / 5)
        summary["lambda"][str(lv)] = {"ild": mean([metric(r, "ild") for r in recs]),
                                      "novelty": mean([metric(r, "novelty") for r in recs]), "lists_different": diff}
        w(f"| {f3(lv, 1)} | {pm([metric(r, 'ild') for r in recs])} | {pm([metric(r, 'novelty') for r in recs], 2)} | "
          f"{pm([metric(r, 'compliance') for r in recs])} | {diff}/{len(recs)} | {f3(mean(overl))} |")
    w("")

    # ── 4. MOVIQ vs baselines ─────────────────────────────────────────────
    w("## 4. MOVIQ frente a cada línea base\n")
    w(f"Diferencia de medias (MOVIQ − línea base) y número de escenarios en que MOVIQ gana / empata / pierde, sobre la "
      f"media de las 3 repeticiones por escenario (empate: |diferencia| < {f3(TIE)}). Con 10 escenarios no se hacen pruebas "
      "de significancia: las diferencias son descriptivas.\n")
    w("| Línea base | Métrica | MOVIQ | Línea base | Diferencia | Gana / empata / pierde (escenarios) |")
    w("|---|---|---|---|---:|---|")
    summary["comparison"] = {}
    for b in SYSTEMS[1:]:
        for key, label, nd in (("ild", "ILD", 3), ("novelty", "Novedad (bits)", 2), ("compliance", "Cumplimiento", 3)):
            a_s, b_s = by_scenario(data["moviq"], key), by_scenario(data[b], key)
            wins, ties, losses, n = wtl(a_s, b_s)
            ma = mean([a_s[q] for q in SCEN if a_s.get(q) is not None and b_s.get(q) is not None])
            mb = mean([b_s[q] for q in SCEN if a_s.get(q) is not None and b_s.get(q) is not None])
            summary["comparison"][f"{b}:{key}"] = {"moviq": ma, "baseline": mb, "win": wins, "tie": ties, "loss": losses}
            w(f"| {NAMES[b]} | {label} | {f3(ma, nd)} | {f3(mb, nd)} | {f3(None if ma is None else ma - mb, nd)} | "
              f"{wins} / {ties} / {losses} (de {n}) |")
    w("")
    w("### 4.1 Gana / empata / pierde por escenario\n")
    w("G = MOVIQ mejor, E = empate, P = MOVIQ peor, — = métrica no definida (p. ej. consulta sin restricciones).\n")
    w("| Línea base | Métrica | " + " | ".join(SCEN) + " |")
    w("|---|---|" + "---|" * len(SCEN))
    for b in SYSTEMS[1:]:
        for key, label in (("ild", "ILD"), ("novelty", "Novedad"), ("compliance", "Cumplimiento")):
            a_s, b_s = by_scenario(data["moviq"], key), by_scenario(data[b], key)
            cells = []
            for q in SCEN:
                if a_s.get(q) is None or b_s.get(q) is None:
                    cells.append("—")
                else:
                    d = a_s[q] - b_s[q]
                    cells.append("E" if abs(d) < TIE else ("G" if d > 0 else "P"))
            w(f"| {NAMES[b]} | {label} | " + " | ".join(cells) + " |")
    w("")

    # ── 5. MOVIQ per scenario: variability, pool, C<1, fidelity ──────────
    w("## 5. MOVIQ por escenario\n")
    w("### 5.1 Variabilidad entre repeticiones\n")
    per = defaultdict(list)
    for r in mv:
        per[r["scenario"]].append(r)
    same_set = same_order = same_ctx = 0
    overlaps_all = []
    rows = []
    for q in SCEN:
        rs = sorted(per.get(q, []), key=lambda r: r["repetition"])
        lists = [[m["uri"] for m in r["top5"]] for r in rs]
        ctxs = [json.dumps({k: v for k, v in r["context"].items() if k not in ("time_of_day", "confidence")}, sort_keys=True)
                for r in rs]
        ov = [len(set(a) & set(b)) / 5 for a, b in combinations(lists, 2)]
        overlaps_all.extend(ov)
        ss = len(lists) == 3 and all(set(l) == set(lists[0]) for l in lists)
        so = len(lists) == 3 and all(l == lists[0] for l in lists)
        sc = len(ctxs) == 3 and len(set(ctxs)) == 1
        same_set += ss; same_order += so; same_ctx += sc
        rows.append((q, len(rs), "sí" if sc else "no", "sí" if ss else "no", "sí" if so else "no", mean(ov)))
    w(f"- Escenarios con el **mismo top-5** (como conjunto) en las 3 repeticiones: **{same_set}/10**; con el mismo orden: {same_order}/10.")
    w(f"- **Solapamiento medio** entre pares de repeticiones (|A∩B|/5): **{f3(mean(overlaps_all))}**.")
    w(f"- Escenarios con el **mismo contexto extraído** en las 3 repeticiones: {same_ctx}/10.\n")
    w("| Escenario | Repeticiones válidas | Mismo contexto | Mismo top-5 (conjunto) | Mismo orden | Solapamiento medio |")
    w("|---|---:|---|---|---|---|")
    for q, n, sc, ss, so, ov in rows:
        w(f"| {q} | {n} | {sc} | {ss} | {so} | {f3(ov)} |")
    w("")
    summary["variability"] = {"same_top5_set": same_set, "same_top5_order": same_order, "same_context": same_ctx,
                              "mean_overlap": mean(overlaps_all)}

    w("### 5.2 Contexto, pool, compatibilidad contextual, narrativa y latencia\n")
    w("Por escenario (repetición 1 para el contexto; medias de las 3 repeticiones para el resto). "
      "Pool = películas distintas recuperadas por SPARQL. C < 1 = fracción de candidatos del pool con compatibilidad "
      "contextual C(m,q) < 1. Fidelidad = fracción de narrativas sin afirmaciones no respaldadas.\n")
    w("| Escenario | Contexto (rep. 1) | Estrategia (rep. 1) | Pool por repetición | Fracción C < 1 | Dimensiones sin coincidencia | Fidelidad | Regeneraciones | Juez | Latencia total (s) |")
    w("|---|---|---|---|---|---|---|---|---|---|")
    summary["moviq_scenarios"] = {}
    for q in SCEN:
        rs = sorted(per.get(q, []), key=lambda r: r["repetition"])
        if not rs:
            w(f"| {q} | — | — | — | — | — | — | — | — | — |")
            continue
        c = rs[0]["context"]
        ctx_txt = "; ".join(f"{k}={v}" for k, v in c.items()
                            if v not in (None, [], False) and k in ("mood", "companion", "has_children", "energy", "genres",
                                                                    "runtime_max", "year_range", "time_of_day_query", "exclusions"))
        pools = [r.get("pool_size") for r in rs]
        cfrac = [((r.get("context_pool_stats") or {}).get("n_c_below_1") or 0) / r["pool_size"]
                 if r.get("pool_size") and (r.get("context_pool_stats") or {}).get("dimensions_present") else None for r in rs]
        dims = defaultdict(int)
        for r in rs:
            for d, n in ((r.get("context_pool_stats") or {}).get("unmatched_by_dimension") or {}).items():
                dims[d] += n
        fid = [((r.get("verification") or {}).get("supported")) for r in rs if r.get("verification") is not None]
        regen = [len((r.get("narrative_quality") or {}).get("regenerations") or []) for r in rs]
        judge = [(r.get("narrative_quality") or {}).get("judgeScore") for r in rs]
        lat = [r["latency_ms"]["total"] / 1000 for r in rs]
        summary["moviq_scenarios"][q] = {"pools": pools, "c_below_1": cfrac, "fidelity": mean(fid), "regenerations": regen,
                                         "judge": judge}
        w(f"| {q} | {ctx_txt or '—'} | `{rs[0]['strategy_used']}` | {', '.join(str(p) for p in pools)} | "
          f"{f3(mean(cfrac)) if any(x is not None for x in cfrac) else '— (sin dimensiones)'} | "
          f"{', '.join(f'{d}: {n}' for d, n in sorted(dims.items())) or '—'} | "
          f"{sum(1 for x in fid if x)}/{len(fid)} | {sum(regen)} | {', '.join(f3(j, 1) for j in judge)} | {pm(lat, 1)} |")
    w("")
    all_fid = [((r.get("verification") or {}).get("supported")) for r in mv if r.get("verification") is not None]
    w(f"**Fidelidad global de la narrativa:** {sum(1 for x in all_fid if x)}/{len(all_fid)} = "
      f"{f3(sum(1 for x in all_fid if x) / len(all_fid) if all_fid else None)}. "
      f"Regeneraciones totales: {sum(len((r.get('narrative_quality') or {}).get('regenerations') or []) for r in mv)}. "
      f"Juez: media {f3(mean([(r.get('narrative_quality') or {}).get('judgeScore') for r in mv]), 2)}.\n")
    import re as _re
    n_years = sum(len(_re.findall(r"(?<!\d)(18[89]\d|19\d\d|20[0-4]\d)(?!\d|s\b)", r["narrative"])) for r in mv)
    n_mins = sum(len(_re.findall(r"\d{2,3}\s*[-‑]?\s*(?:minutes?|min\b)", r["narrative"])) for r in mv)
    n_dir = sum(len(_re.findall(r"directed by", r["narrative"], _re.I)) for r in mv)
    n_rev = sum(1 for r in mv if (r.get("verification") or {}).get("reverified"))
    n_changed = sum(1 for r in mv if r.get("verification_initial")
                    and r["verification_initial"].get("supported") != (r.get("verification") or {}).get("supported"))
    w(f"Hechos comprobados por el verificador en las {len(mv)} narrativas: {n_years} años, {n_mins} duraciones y "
      f"{n_dir} atribuciones \"directed by\", además de todos los títulos.")
    if n_rev:
        w(f"**Reverificación sin LLM:** {n_rev} de las {len(mv)} narrativas (las ejecutadas antes de la corrección; las "
          f"{len(mv) - n_rev} posteriores ya se verificaron con el verificador corregido) se reverificaron tras corregir un falso positivo del "
          "verificador: títulos de una sola palabra, como *Michael* o *Hitchcock*, que aparecían dentro de nombres de "
          f"directores. Cambió el veredicto de {n_changed}. El resultado inicial se conserva en `verification_initial`.\n")
    unsupported = [(r["scenario"], r["repetition"], c) for r in mv
                   for c in ((r.get("verification") or {}).get("unsupportedClaims") or [])]
    if unsupported:
        w("Afirmaciones no respaldadas detectadas:\n")
        w("| Escenario | Rep. | Tipo | Afirmación | Frase |")
        w("|---|---:|---|---|---|")
        for q, rep, c in unsupported:
            w(f"| {q} | {rep} | `{c['type']}` | {c['claim']} | {c['sentence'][:160].replace('|', '/')} |")
        w("")
    w("> **Nota sobre el juez:** el juez LLM es el **mismo modelo** (`gpt-oss-120b`) que genera la narrativa; su "
      "puntuación no es una evaluación independiente de la calidad. La fidelidad se mide con el verificador automático "
      "(determinista, contra el grafo), no con el juez.\n")

    w("### 5.3 Latencia por etapa en la evaluación principal (MOVIQ, ms) — inflada por el límite de tasa\n")
    stages = ["extraction", "profile", "sparql", "scoring", "metrics", "narrative", "verification", "total"]
    w("| Etapa | Media ± sd | Mín. | Máx. |")
    w("|---|---|---:|---:|")
    for st in stages:
        vals = [r["latency_ms"].get(st) for r in mv if r.get("latency_ms", {}).get(st) is not None]
        w(f"| {st} | {pm(vals, 0)} | {min(vals) if vals else '—'} | {max(vals) if vals else '—'} |")
    w("\n`narrative` incluye la generación, el juez y las regeneraciones. `metrics` no incluye GDS (retirado).\n")
    w("> **Las latencias de las etapas LLM no representan la latencia del modelo.** La evaluación se ejecutó en el nivel "
      "gratuito de Groq (8.000 tokens por minuto). El SDK de Groq reintenta automáticamente las respuestas 429 con espera "
      "exponencial (por defecto, 2 reintentos), y esos reintentos no aparecen en el registro de llamadas. Esto afecta a "
      "los registros del commit `e227386`; los de `7547596` (Q3 y Q5 rep. 2) se ejecutaron espaciados y con reintentos "
      "propios registrados. En la prueba de "
      "humo, sin presión de cuota, la extracción tardó 0,7–1,1 s y la narrativa 1,1–9,9 s. Las etapas no LLM (SPARQL, "
      "scoring y verificación) sí son representativas.\n")

    # ── 5.4 Dedicated latency run ─────────────────────────────────────────
    lat_all = load("latency_run")
    lat = [r for r in lat_all if r.get("valid")]
    w("### 5.4 Latencia por etapa: corrida dedicada (sin límite de tasa)\n")
    if lat:
        def _has_429(r):
            return any(c.get("http_status") == 429 for c in (r.get("llm") or {}).get("callLog", []))
        clean_n = sum(1 for r in lat if not _has_429(r))
        valid_sids = {r["scenario"] for r in lat}
        failed = [r for r in lat_all if not r.get("valid")]
        reason = ""
        if failed:
            err = next((c.get("error") or "" for r in failed for c in (r.get("llm") or {}).get("callLog", [])
                        if not c.get("ok")), "")
            tpd = "tokens per day" in err
            redone = [r["scenario"] for r in failed if r["scenario"] in valid_sids]
            reason = (f" **{', '.join(r['scenario'] for r in failed)}:** el primer intento "
                      + ("agotó el límite diario de Groq (200.000 tokens/día del nivel `on_demand`); los reintentos "
                         "propios esperaron y volvieron a recibir 429. "
                         if tpd else "falló por límite de tasa. ")
                      + f"Esos intentos ({sum((r.get('llm') or {}).get('calls') or 0 for r in failed)} llamadas) quedan "
                      "registrados como inválidos en `results/latency_run.jsonl`"
                      + (f"; {', '.join(redone)} se repitieron después con la misma configuración y el mismo espaciado."
                         if redone else "."))
        commits = []
        for r in lat:
            c = r.get("git_commit", "?")[:7]
            if c not in [x for x, _ in commits]:
                commits.append((c, [s["scenario"] for s in lat if s.get("git_commit", "?")[:7] == c]))
        commit_txt = "; ".join(f"`{c}` ({', '.join(s)})" for c, s in commits)
        w(f"Corrida aparte, 1 repetición por escenario, con al menos 65 s entre consultas para no superar 8.000 "
          f"tokens/min. Commits: {commit_txt} (sin cambios en el código del sistema entre ellos). "
          f"Consultas válidas: **{len(lat)}/10**, de ellas {clean_n} sin ningún 429.{reason} "
          f"Llamadas de la corrida: {sum((r.get('llm') or {}).get('calls') or 0 for r in lat_all)}. "
          f"p90 calculado con el método inclusivo de `statistics.quantiles` (n = {clean_n}). "
          "Esta es la tabla de latencia que debe reportarse.\n")
        w("| Etapa | Mediana | p90 | Mín. | Máx. |")
        w("|---|---:|---:|---:|---:|")
        clean = [r for r in lat if not _has_429(r)]
        for st in stages:
            vals = sorted(r["latency_ms"][st] for r in clean if r.get("latency_ms", {}).get(st) is not None)
            if not vals:
                continue
            p90 = statistics.quantiles(vals, n=10, method="inclusive")[8] if len(vals) > 1 else vals[0]
            w(f"| {st} | {statistics.median(vals):.0f} | {p90:.0f} | {vals[0]} | {vals[-1]} |")
        w(f"\nValores en ms sobre las {len(clean)} consultas sin ningún 429. Detalle por consulta en "
          "`results/latency_run.jsonl`.")
        if len(commits) > 1:
            w(f"Antes de {commits[1][1][0]} se reinició el contenedor de Fuseki, así que esa consulta incluye el "
              "calentamiento de Fuseki y de la caché del catálogo del verificador (SPARQL, scoring y verificación).")
        w("")
        summary["latency_run"] = {st: sorted(r["latency_ms"][st] for r in clean if r.get("latency_ms", {}).get(st) is not None)
                                  for st in stages}
    else:
        w("(falta `results/latency_run.jsonl`)\n")

    # ── 5.5 Judge output for Q3 and Q6 (repetition 1) ─────────────────────
    w("### 5.5 Salida del juez en Q3 y Q6 (repetición 1)\n")
    inspections = {(r["scenario"], r["repetition"]): r for r in load("judge_inspection")}
    for q in ("Q3", "Q6"):
        r = next((x for x in mv if x["scenario"] == q and x["repetition"] == 1), None)
        if not r:
            continue
        nq = r.get("narrative_quality") or {}
        w(f"**{q} — \"{r['query']}\"** (commit `{r.get('git_commit', '?')[:7]}`)\n")
        w("Top-5: " + "; ".join(f"{m['title']} ({m.get('year')}, {', '.join(m.get('genres') or [])})" for m in r["top5"]) + ".\n")
        w(f"- Puntuación del juez en la ejecución: {f3(nq.get('judgeScore'), 1)}; regeneraciones: "
          f"{', '.join(nq.get('regenerations') or []) or 'ninguna'}.")
        if nq.get("judgeRaw"):
            w(f"- Salida cruda del juez: `{nq['judgeRaw'].strip()}`")
            if nq.get("judgedText") and nq.get("judgedText") != r["narrative"]:
                w("- El juez puntuó un texto previo que la regeneración reemplazó; el texto juzgado está en "
                  "`narrative_quality.judgedText` del registro.")
        elif (q, 1) in inspections:
            ins = inspections[(q, 1)]
            w("- Este registro es anterior al cambio 2.26, así que la ejecución **no guardó la justificación del juez** "
              "ni el texto que juzgó.")
            w(f"- **Reevaluación** posterior de la narrativa final almacenada (1 llamada, commit `{ins['git_commit'][:7]}`): "
              f"puntuación {f3(ins.get('rejudge_score'), 1)}; salida cruda: `{(ins.get('judge_raw') or '(sin salida)').strip()}`")
        else:
            w("- El juez no devolvió justificación para este registro (no se guardó).")
        w("")

    # ── 5.6 Q3 before/after the mood fix ──────────────────────────────────
    sup = [x for x in load("superseded_q3") if x.get("system") == "moviq" and x.get("valid")]
    new_q3 = [x for x in mv if x["scenario"] == "Q3"]
    if sup and new_q3:
        w("### 5.6 Q3 antes y después de la corrección del mood (`anxious → nervous`)\n")
        w("| | Contexto (rep. 1) | Estrategia (rep. 1) | Fracción C < 1 | ILD | Novedad (bits) | Cumplimiento | Juez |")
        w("|---|---|---|---|---|---|---|---|")
        for label, rs in (("Antes (sustituido)", sup), ("Después", new_q3)):
            rs = sorted(rs, key=lambda x: x["repetition"])
            cf = [((x.get("context_pool_stats") or {}).get("n_c_below_1") or 0) / x["pool_size"] for x in rs if x.get("pool_size")]
            w(f"| {label} | mood={rs[0]['context'].get('mood')}; genres={rs[0]['context'].get('genres')} | "
              f"`{rs[0]['strategy_used']}` | {f3(mean(cf))} | {pm([metric(x, 'ild') for x in rs])} | "
              f"{pm([metric(x, 'novelty') for x in rs], 2)} | {pm([metric(x, 'compliance') for x in rs])} | "
              f"{', '.join(f3((x.get('narrative_quality') or {}).get('judgeScore'), 1) for x in rs)} |")
        w("")

    # ── 6. Notes and infrastructure ───────────────────────────────────────
    w("## 6. Notas\n")
    w("- **Validación de ontologías:** la validación OWL 2 DL (ROBOT `validate-profile`) y la de consistencia (HermiT) cubren "
      "los **archivos de ontología** (`movie-ontology.ttl`, `context-ontology.ttl`, `bridge-ontology.ttl` con sus importaciones), "
      "**no el ABox completo** (`movies_data.ttl`, `bridge_data.ttl`).")
    w("- **Métricas de red:** las métricas de la Fase 6 de la tesis (centralidades, clústeres Louvain y sus etiquetas) son de "
      "**julio de 2026** y **no se recalcularon**; se exportaron tal cual desde Fuseki (`network_metrics.nt`). Solo intervienen "
      "en la rama B (serendipia) del scorer.")
    w("- **GDS y Onto-Recall** se retiraron de los resultados (ver §1).")
    w("- **Desajuste de vocabulario de mood** (hallazgo de esta evaluación, **corregido**): el extractor admite `anxious`, "
      "pero el puente no tiene ese valor. Se mapea a `nervous` (CHANGELOG 2.24) y Q3 se repitió con la corrección "
      "(tabla 5.6). Ningún otro valor del enum estaba desajustado.")
    w("- **Compatibilidad contextual C(m,q):** cuando la estrategia ganadora ya filtra por mood o compañía en SPARQL, los "
      "candidatos coinciden por construcción (C = 1); la tabla 5.2 muestra la fracción de candidatos con C < 1 por escenario.")
    w("- **Contexto de las líneas base:** popularidad y contenido usan el contexto extraído por MOVIQ en la misma repetición; "
      "sus diferencias con MOVIQ no incluyen errores de extracción propios.")
    w("- **Juez y primera película:** los puntajes del juez por debajo de 0,6 se concentran en Q3, Q4 y Q6 (9 de 30 "
      "ejecuciones). En todos los casos la crítica del juez apunta a la **primera película del top-5**, por dos vías: "
      "(a) la narrativa la omite (Q6, las 3 repeticiones: *Fight Club* para \"historical drama\"; Q3 rep. 1: *What We Do "
      "in the Shadows*), o (b) la narrativa la menciona, pero el juez considera que no encaja con la consulta (Q3 rep. 2 y "
      "3: una comedia de terror para \"psychological horror\"; Q4: *Logan* para \"epic science fiction\"). Es un indicio "
      "de problemas de relevancia del primer puesto, no de fidelidad: la narrativa no afirma nada falso sobre esas "
      "películas. En Q4 y Q6 la ejecución no guardó la justificación ni el texto juzgado (anteriores al cambio 2.26); "
      "sus justificaciones proceden de reevaluar la narrativa final almacenada (`results/judge_inspection.jsonl`), y en "
      "Q4 esa reevaluación puntúa 0,8, 0,8 y 0,4: el 0,4 original correspondía al texto previo a la regeneración.")
    w("- **Solo LLM:** las métricas se calculan sobre los títulos emparejados con el catálogo; los no emparejados no penalizan "
      "las métricas de lista (sí aparecen en la fracción emparejada).\n")
    w("## 7. Infraestructura\n")
    if infra:
        fz, gq = infra.get("fuseki", {}), infra.get("groq", {})
        w(f"- **CPU:** {infra.get('cpu', {}).get('model')} ({infra.get('cpu', {}).get('physical_cores')} núcleos físicos, "
          f"{infra.get('cpu', {}).get('logical_cores')} lógicos).")
        w(f"- **RAM:** {f3(infra.get('ram_gb'), 1)} GB.")
        w(f"- **Sistema operativo:** {infra.get('os')}.")
        w(f"- **Python:** {infra.get('python')}; paquetes: " + ", ".join(f"{k} {v}" for k, v in (infra.get('packages') or {}).items() if v) + ".")
        w(f"- **Fuseki:** Apache Jena Fuseki {fz.get('version')} en Docker {infra.get('docker')} "
          f"(`{fz.get('container')}`), dataset `/{fz.get('dataset')}`; almacenamiento: "
          f"{'TDB2 (`/fuseki/databases/Cine`)' if 'DatasetTDB2' in str(fz.get('storage')) else fz.get('storage')}; "
          f"JVM_ARGS: `{fz.get('jvm_args') or '(por defecto)'}`.")
        w(f"- **Disco del host:** `{' '.join(str(infra.get('host_disks', '')).split())[:300]}`.")
        w(f"- **Groq:** endpoint `{gq.get('endpoint')}`; cabecera de región `{gq.get('region_header')}` (Groq no documenta "
          "su significado); nivel `on_demand`, con un límite de 8.000 tokens por minuto para `gpt-oss-120b` según el error "
          "429 registrado.")
    else:
        w("- (falta `results/infrastructure.json`: ejecutar `evaluation/round2/collect_infrastructure.py`)")
    OUT_MD.write_text("\n".join(L) + "\n", encoding="utf-8")
    (RESULTS / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"written {OUT_MD}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

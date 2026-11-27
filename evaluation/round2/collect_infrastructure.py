#!/usr/bin/env python3
"""Record the evaluation infrastructure to evaluation/round2/results/infrastructure.json.

CPU, RAM, OS, Python, key package versions, Fuseki version and storage,
Docker, and the Groq endpoint (the region is read from the response headers
of GET /models, which costs no tokens, if Groq exposes it).

Fuseki admin endpoints need credentials: FUSEKI_ADMIN_USER / FUSEKI_ADMIN_PASSWORD.
"""
from __future__ import annotations

import base64
import json
import os
import platform
import subprocess
import sys
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from urllib import request

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "movie-graph-rag-backend-fastapi"))


def _run(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception as exc:
        return f"unavailable ({exc})"


def _version(pkg: str) -> str | None:
    try:
        return metadata.version(pkg)
    except metadata.PackageNotFoundError:
        return None


def main() -> int:
    import psutil

    info: dict = {"collected_at": datetime.now(timezone.utc).isoformat()}
    cpu_name = _run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name"]) \
        if platform.system() == "Windows" else platform.processor()
    info["cpu"] = {"model": cpu_name, "physical_cores": psutil.cpu_count(logical=False),
                   "logical_cores": psutil.cpu_count(logical=True)}
    info["ram_gb"] = round(psutil.virtual_memory().total / 1024**3, 1)
    info["os"] = f"{platform.system()} {platform.release()} ({platform.version()})"
    info["python"] = sys.version.split()[0]
    info["packages"] = {p: _version(p) for p in ("groq", "rdflib", "networkx", "pydantic", "fastapi", "openpyxl")}
    if platform.system() == "Windows":
        disks = _run(["powershell", "-NoProfile", "-Command",
                      "Get-PhysicalDisk | Select-Object FriendlyName,MediaType,BusType | ConvertTo-Json"])
        info["host_disks"] = disks
    info["docker"] = _run(["docker", "version", "--format", "{{.Server.Version}}"])

    # Fuseki
    from app.core.config import settings
    fuseki = {"url": settings.fuseki_url, "dataset": settings.fuseki_dataset}
    user, pwd = os.environ.get("FUSEKI_ADMIN_USER", ""), os.environ.get("FUSEKI_ADMIN_PASSWORD", "")
    headers = {}
    if user:
        headers["Authorization"] = "Basic " + base64.b64encode(f"{user}:{pwd}".encode()).decode()
    try:
        req = request.Request(settings.fuseki_url.rstrip("/") + "/$/server", headers=headers)
        with request.urlopen(req, timeout=10) as r:
            srv = json.loads(r.read())
        fuseki["version"] = srv.get("version")
        fuseki["datasets"] = [d.get("ds.name") for d in srv.get("datasets", [])]
    except Exception as exc:
        fuseki["version"] = f"unavailable ({exc})"
    fuseki["container"] = _run(["docker", "inspect", "fuseki-dev", "--format", "{{.Config.Image}} created {{.Created}}"])
    fuseki["storage"] = _run(["docker", "exec", "fuseki-dev", "sh", "-c",
                              "grep -h 'tdb2:\\|location' /fuseki/configuration/Cine.ttl"])
    fuseki["jvm_args"] = _run(["docker", "exec", "fuseki-dev", "sh", "-c", "echo $JVM_ARGS"])
    info["fuseki"] = fuseki

    # Groq
    groq = {"endpoint": "https://api.groq.com/openai/v1/chat/completions", "model": settings.groq_model}
    try:
        import httpx  # urllib's default user agent is rejected (HTTP 403) by Groq's CDN

        r = httpx.get("https://api.groq.com/openai/v1/models",
                      headers={"Authorization": f"Bearer {settings.groq_api_key}"}, timeout=20)
        hdrs = {k.lower(): v for k, v in r.headers.items()}
        groq["http_status"] = r.status_code
        groq["region_header"] = hdrs.get("x-groq-region") or hdrs.get("x-region") or "not exposed"
        groq["via"] = hdrs.get("via")
        groq["server"] = hdrs.get("server")
    except Exception as exc:
        groq["region_header"] = f"unavailable ({exc})"
    info["groq"] = groq

    out = REPO / "evaluation" / "round2" / "results" / "infrastructure.json"
    out.write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(info, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

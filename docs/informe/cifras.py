"""Calcula las cifras del informe. Uso (desde la raíz): backend/.venv/bin/python docs/informe/cifras.py

Necesita data/sessions/{techo3,techo4,offline-20261207-133418}-ant{0,1} (salidas de GNSS-SDR, no versionadas).
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))
from app.services import dgps, fusion, stats  # noqa: E402

S = ROOT / "data" / "sessions"
RUNS = {"A": "techo3", "B": "techo4", "C": "offline-20261207-133418"}


def analyze(tag, window):
    real = json.loads((S / ("offline-20261207-133418" if tag.startswith("offline") else "techo-diferencial-v2") / "meta.json").read_text())["ref_real"]
    return fusion.analyze(S / f"{tag}-ant0", S / f"{tag}-ant1", h=real["h"], lat0_deg=real["lat"], lon0_deg=real["lon"], window=window, n_boot=1000)


def cep95(a):
    return float(np.percentile(np.hypot(a[:, 0], a[:, 1]), 95))


def paired(res, a, b, n_boot=1000):
    """Mejora % de b respecto a a (mismas épocas), con IC95 por bloques."""
    m = {x["key"]: np.array(x["series"]) for x in res["methods"]}
    A, B = m[a], m[b]
    n = len(A)
    z = lambda v: np.column_stack([v, np.zeros(n)])
    blk = max(20, stats.default_block_len(z(A)), stats.default_block_len(z(B)))
    rng = np.random.default_rng(0)
    imp = []
    for _ in range(n_boot):
        i = stats.block_bootstrap_indices(n, blk, rng)
        imp.append(100 * (1 - cep95(B[i]) / cep95(A[i])))
    return [100 * (1 - cep95(B) / cep95(A)), float(np.percentile(imp, 2.5)), float(np.percentile(imp, 97.5))]


R = {k: analyze(t, 100) for k, t in RUNS.items()}
R40 = {k: analyze(t, 40) for k, t in RUNS.items()}
M = {k: {x["key"]: x for x in r["methods"]} for k, r in R.items()}

num = {"runs": {}}
for k, r in R.items():
    num["runs"][k] = {
        "epochs": r["epochs"], "corr": r["correlation_ref_rover"], "cn0": r["mean_cn0"],
        "methods": {x["key"]: {"cep50": x["cep50"], "cep95": x["cep95"], "imp": x.get("improvement_cep95"), "ci": x.get("improvement_ci")} for x in r["methods"]},
        "cep95_w40": {x["key"]: x["cep95"] for x in R40[k]["methods"]},
        "vs_rover_smooth": {key: paired(r, "rover_smooth", key) for key in ("fused_smooth", "diff_pr_smooth", "diff_pr_filt")},
    }
ref, rov, meta = dgps.load_session(S / "techo-diferencial-v2")
a = dgps.analyze(ref, rov, ref_known=(meta["ref_real"]["lat"], meta["ref_real"]["lon"], meta["ref_real"]["h"]))
num["position_diff_app"] = {"epochs": a["epochs"], "cep95_before": a["before"]["cep95"], "cep95_after": a["after"]["cep95"]}

(OUT / "resultados.json").write_text(json.dumps(num, indent=1), encoding="utf-8")
print("resultados.json")

"""Fusión de dos receptores en el dominio del pseudorango, con suavizado por portadora.

El diferencial en posición (dgps.py) resta el error de la referencia al del móvil: solo ayuda si ese
error es *común*. Con receptores de bajo costo domina el ruido propio, que es independiente entre
antenas; restarlo lo suma. Aquí, en cambio, las dos antenas (en el mismo punto) se tratan como un
único receptor con dos juegos de medidas:

  1. Suavizado de Hatch con la fase de portadora de cada satélite (reduce el ruido del código).
  2. Mínimos cuadrados ponderados por C/N0 con una sola (lat, lon) y un sesgo de reloj por receptor
     (los osciladores de los dos dongles son distintos). Altura fija.

Entrada: observaciones RINEX 3 (C1C L1C D1C S1C) y efemérides de GNSS-SDR de cada receptor.
La métrica es la *precisión*: dispersión alrededor de la mediana de cada método. La exactitud
exige una verdad independiente del receptor.
"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import numpy as np

from . import stats
from .geo import A as A_E, E2

C = 299792458.0
LAM = C / 1575.42e6
MU = 3.986005e14
OMEGA_E = 7.2921151467e-5
F_REL = -4.442807633e-10
GPS_EPOCH = dt.datetime(1980, 1, 6)

METHODS = (
    # clave, etiqueta, receptores, suavizado
    ("rover_raw", "1 receptor (móvil), código", (1,), False),
    ("ref_raw", "1 receptor (referencia), código", (0,), False),
    ("fused_raw", "2 receptores fusionados, código", (0, 1), False),
    ("rover_smooth", "1 receptor (móvil) + portadora", (1,), True),
    ("fused_smooth", "2 receptores fusionados + portadora", (0, 1), True),
)
# Diferenciales (referencia → móvil). La "posición conocida" de la referencia es la mediana de sus
# propias soluciones (no hay verdad independiente).
DIFF_METHODS = (
    # clave, etiqueta, usa portadora
    ("diff_pos", "Diferencial en posición", False),
    ("diff_pr", "Diferencial en pseudorango", False),
    ("diff_pr_smooth", "Diferencial en pseudorango + portadora", True),
    ("diff_pr_filt", "Diferencial + portadora, corrección promediada 60 s", True),
)
BASELINE = "rover_raw"


class FusionError(ValueError):
    pass


# ───────────────────────── lectura de archivos ─────────────────────────

def read_rinex_obs(path: Path) -> dict[float, dict[int, tuple[float, float, float, float]]]:
    """{t (s GPS desde 1980-01-06): {prn: (C1C m, L1C ciclos, D1C Hz, S1C dB-Hz)}} (solo GPS)."""
    epochs: dict[float, dict] = {}
    cur = None
    in_body = False
    for ln in path.read_text(errors="ignore").splitlines():
        if not in_body:
            in_body = "END OF HEADER" in ln
            continue
        if ln.startswith(">"):
            f = ln[1:].split()
            y, mo, d, h, mi = (int(v) for v in f[:5])
            cur = (dt.datetime(y, mo, d, h, mi) - GPS_EPOCH).total_seconds() + float(f[5])
            epochs[cur] = {}
        elif ln.startswith("G") and cur is not None:
            v = ln[3:]
            try:
                epochs[cur][int(ln[1:3])] = (float(v[0:14]), float(v[16:30]), float(v[32:46]), float(v[48:62]))
            except ValueError:
                continue
    return epochs


def _xml_fields(block: str) -> dict[str, float]:
    return {k: float(v) for k, v in re.findall(r"<([A-Za-z_0-9]+)>\s*([-+0-9.eE]+)\s*</\1>", block)}


def read_ephemeris(path: Path) -> dict[int, dict]:
    out = {}
    for blk in re.split(r"<item[ >]", path.read_text(errors="ignore"))[1:]:
        f = _xml_fields(blk)
        if "sqrtA" in f and "PRN" in f:
            out[int(f["PRN"])] = f
    return out


def read_iono(path: Path) -> dict[str, float]:
    return _xml_fields(path.read_text(errors="ignore"))


def find_rinex(d: Path) -> Path:
    c = sorted(d.glob("*.[0-9][0-9]O"))
    if not c:
        raise FusionError(f"{d.name}: no hay archivo RINEX de observaciones (*.yyO)")
    return c[0]


# ───────────────────────── suavizado por portadora ─────────────────────────

def hatch_smooth(epochs: dict, window: int = 100, slip_cycles: float = 10.0) -> dict:
    """Filtro de Hatch. Devuelve {t: {prn: (P_suavizado, épocas_continuas, P_crudo, cn0)}}.

    La fase de GNSS-SDR incluye la deriva del oscilador del dongle (~60 m/s), común a todos los
    satélites; se estima en cada época con la mediana de (Δfase − Δcódigo) y se resta (el reloj de
    la solución la absorbe). Un salto de ciclos (Δfase incompatible con el Doppler) reinicia el filtro.
    """
    out: dict = {t: {} for t in epochs}
    state: dict = {}
    for t in sorted(epochs):
        inc = {}
        for prn, (p, ph, dop, _) in epochs[t].items():
            st = state.get(prn)
            if st is not None and abs(t - st["t"] - 1.0) < 1e-6:
                d_ph = ph - st["ph"]
                if abs(d_ph + 0.5 * (dop + st["dop"])) <= slip_cycles:
                    inc[prn] = (LAM * d_ph, p - st["p"])
        drift = float(np.median([a - b for a, b in inc.values()])) if len(inc) >= 3 else None
        new = {}
        for prn, (p, ph, dop, cn0) in epochs[t].items():
            st = state.get(prn)
            if prn in inc and drift is not None:
                n = min(st["n"] + 1, window)
                ps = p / n + (n - 1) / n * (st["ps"] + inc[prn][0] - drift)
                cnt = st["cnt"] + 1
            else:
                n, ps, cnt = 1, p, 1
            new[prn] = dict(t=t, ph=ph, dop=dop, p=p, ps=ps, n=n, cnt=cnt)
            out[t][prn] = (ps, cnt, p, cn0)
        state = new
    return out


# ───────────────────────── modelo de señal ─────────────────────────

def _sat_state(e: dict, t: float) -> tuple[np.ndarray, float]:
    """Posición ECEF (m) del satélite y su corrección de reloj (s, con relativista y TGD) a tiempo de transmisión t."""
    a = e["sqrtA"] ** 2
    n = np.sqrt(MU / a ** 3) + e["delta_n"]
    tk = (t - e["toe"] + 302400) % 604800 - 302400
    m = e["M_0"] + n * tk
    ea = m
    for _ in range(12):
        ea = m + e["ecc"] * np.sin(ea)
    nu = np.arctan2(np.sqrt(1 - e["ecc"] ** 2) * np.sin(ea), np.cos(ea) - e["ecc"])
    phi = nu + e["omega"]
    s2, c2 = np.sin(2 * phi), np.cos(2 * phi)
    u = phi + e["Cus"] * s2 + e["Cuc"] * c2
    r = a * (1 - e["ecc"] * np.cos(ea)) + e["Crs"] * s2 + e["Crc"] * c2
    i = e["i_0"] + e["idot"] * tk + e["Cis"] * s2 + e["Cic"] * c2
    om = e["OMEGA_0"] + (e["OMEGAdot"] - OMEGA_E) * tk - OMEGA_E * e["toe"]
    xo, yo = r * np.cos(u), r * np.sin(u)
    pos = np.array([xo * np.cos(om) - yo * np.cos(i) * np.sin(om),
                    xo * np.sin(om) + yo * np.cos(i) * np.cos(om), yo * np.sin(i)])
    dtc = (t - e["toc"] + 302400) % 604800 - 302400
    dts = (e["af0"] + e["af1"] * dtc + e["af2"] * dtc ** 2
           + F_REL * e["ecc"] * e["sqrtA"] * np.sin(ea) - e["TGD"])
    return pos, float(dts)


def _klobuchar(iono: dict, lat: float, lon: float, az: float, el: float, tgps: float) -> float:
    """Retardo ionosférico (s); lat/lon/az/el en rad."""
    al = [iono.get(f"alpha{i}", 0.0) for i in range(4)]
    be = [iono.get(f"beta{i}", 0.0) for i in range(4)]
    el_sc = el / np.pi
    psi = 0.0137 / (el_sc + 0.11) - 0.022
    phi_i = float(np.clip(lat / np.pi + psi * np.cos(az), -0.416, 0.416))
    lam_i = lon / np.pi + psi * np.sin(az) / np.cos(phi_i * np.pi)
    phi_m = phi_i + 0.064 * np.cos((lam_i - 1.617) * np.pi)
    t = (4.32e4 * lam_i + tgps) % 86400
    amp = max(0.0, sum(al[k] * phi_m ** k for k in range(4)))
    per = max(72000.0, sum(be[k] * phi_m ** k for k in range(4)))
    x = 2 * np.pi * (t - 50400) / per
    f = 1 + 16 * (0.53 - el_sc) ** 3
    return f * (5e-9 + amp * (1 - x ** 2 / 2 + x ** 4 / 24) if abs(x) < 1.57 else 5e-9)


def _tropo(el: float, h: float) -> float:
    p = 1013.25 * (1 - 2.2557e-5 * h) ** 5.2568
    return 2.3 * (p / 1013.25) / np.sin(max(el, np.radians(5)))


def _ecef(lat: float, lon: float, h: float) -> np.ndarray:
    n = A_E / np.sqrt(1 - E2 * np.sin(lat) ** 2)
    return np.array([(n + h) * np.cos(lat) * np.cos(lon), (n + h) * np.cos(lat) * np.sin(lon),
                     (n * (1 - E2) + h) * np.sin(lat)])


def solve_position(obs: list[tuple[int, int, float, float]], tow: float, ephs: dict, iono: dict,
                   h: float, lat0: float, lon0: float) -> tuple[float, float, float]:
    """Mínimos cuadrados ponderados. obs = [(receptor, prn, pseudorango m, peso)]; lat0/lon0 en rad.
    Incógnitas: lat, lon y un sesgo de reloj por receptor. Devuelve (lat, lon, rms de residuos en m)."""
    rxs = sorted({o[0] for o in obs})
    if len(obs) < 2 + len(rxs):
        raise FusionError("Pocas observaciones")
    lat, lon = lat0, lon0
    bias = {r: float(np.mean([o[2] for o in obs if o[0] == r])) - 2.3e7 for r in rxs}
    sats = {}                                  # (prn, t_tx) no cambia entre iteraciones
    for _, prn, p, _ in obs:
        t_tx = tow - p / C
        sats[(prn, p)] = (t_tx, *_sat_state(ephs[prn], t_tx))
    for _ in range(25):
        rx = _ecef(lat, lon, h)
        sl, cl, so, co = np.sin(lat), np.cos(lat), np.sin(lon), np.cos(lon)
        east, north = np.array([-so, co, 0.0]), np.array([-sl * co, -sl * so, cl])
        up = np.array([cl * co, cl * so, sl])
        m_rad = A_E * (1 - E2) / (1 - E2 * sl ** 2) ** 1.5 + h
        n_rad = (A_E / np.sqrt(1 - E2 * sl ** 2) + h) * cl
        rows, y, w = [], [], []
        for r, prn, p, wt in obs:
            t_tx, sat, dts = sats[(prn, p)]
            th = OMEGA_E * (p - bias[r]) / C                      # Sagnac
            sat_r = np.array([[np.cos(th), np.sin(th), 0], [-np.sin(th), np.cos(th), 0], [0, 0, 1]]) @ sat
            d = sat_r - rx
            rho = float(np.linalg.norm(d))
            u = d / rho
            el = np.arcsin(float(u @ up))
            az = np.arctan2(float(u @ east), float(u @ north))
            atm = C * _klobuchar(iono, lat, lon, az, el, t_tx) + _tropo(el, h)
            rows.append([-(u @ north) * m_rad, -(u @ east) * n_rad] + [1.0 if r == q else 0.0 for q in rxs])
            y.append(p + C * dts - atm - rho - bias[r])
            w.append(wt)
        a, y, sw = np.array(rows), np.array(y), np.sqrt(np.array(w))
        dx = np.linalg.lstsq(a * sw[:, None], y * sw, rcond=None)[0]
        lat += dx[0]
        lon += dx[1]
        for i, r in enumerate(rxs):
            bias[r] += dx[2 + i]
        if abs(dx[0]) * 6.4e6 < 1e-3 and abs(dx[1]) * 6.4e6 < 1e-3:
            break
    return float(lat), float(lon), float(np.sqrt(np.mean((y - a @ dx) ** 2)))


def pseudorange_corrections(obs: list[tuple[int, float]], tow: float, ephs: dict, iono: dict,
                            h: float, lat_ref: float, lon_ref: float) -> dict[int, float]:
    """Error de cada pseudorango de la referencia respecto a lo que predice su posición conocida,
    sin la parte común a todos los satélites (el reloj de la referencia). obs = [(prn, pseudorango)]."""
    rx = _ecef(lat_ref, lon_ref, h)
    sl, cl, so, co = np.sin(lat_ref), np.cos(lat_ref), np.sin(lon_ref), np.cos(lon_ref)
    east, north = np.array([-so, co, 0.0]), np.array([-sl * co, -sl * so, cl])
    up = np.array([cl * co, cl * so, sl])
    res = {}
    for prn, p in obs:
        t_tx = tow - p / C
        sat, dts = _sat_state(ephs[prn], t_tx)
        th = OMEGA_E * float(np.linalg.norm(sat - rx)) / C
        sat_r = np.array([[np.cos(th), np.sin(th), 0], [-np.sin(th), np.cos(th), 0], [0, 0, 1]]) @ sat
        d = sat_r - rx
        rho = float(np.linalg.norm(d))
        u = d / rho
        atm = C * _klobuchar(iono, lat_ref, lon_ref, np.arctan2(float(u @ east), float(u @ north)),
                             np.arcsin(float(u @ up)), t_tx) + _tropo(np.arcsin(float(u @ up)), h)
        res[prn] = p + C * dts - atm - rho
    common = float(np.mean(list(res.values())))
    return {k: v - common for k, v in res.items()}


# ───────────────────────── análisis ─────────────────────────

def analyze(ref_dir: Path, rover_dir: Path, *, h: float, lat0_deg: float, lon0_deg: float,
            window: int = 100, min_smooth: int = 10, block: int = 20, n_boot: int = 1000,
            seed: int = 0, max_series: int = 1500) -> dict:
    """Compara 1 receptor, 2 fusionados, con y sin portadora, en las épocas simultáneas con ≥4
    satélites comunes. ref_dir/rover_dir = carpetas de GNSS-SDR (RINEX, gps_ephemeris.xml, gps_iono.xml)."""
    ephs = read_ephemeris(ref_dir / "gps_ephemeris.xml")
    iono = read_iono(ref_dir / "gps_iono.xml")
    s = [hatch_smooth(read_rinex_obs(find_rinex(d)), window) for d in (ref_dir, rover_dir)]
    lat0, lon0 = np.radians(lat0_deg), np.radians(lon0_deg)
    pos: dict[str, list] = {k: [] for k, *_ in METHODS}
    times, cn0 = [], {0: [], 1: []}
    used: list[tuple[float, list[int]]] = []
    for t in sorted(set(s[0]) & set(s[1])):
        prns = [p for p in s[0][t] if p in s[1][t] and p in ephs
                and s[0][t][p][1] >= min_smooth and s[1][t][p][1] >= min_smooth]
        if len(prns) < 4:
            continue
        tow = t % 604800
        row = {}
        try:
            for key, _, rxs, smooth in METHODS:
                obs = [(r, p, s[r][t][p][0] if smooth else s[r][t][p][2],
                        10 ** (s[r][t][p][3] / 10) / 1e4) for r in rxs for p in prns]
                la, lo, _ = solve_position(obs, tow, ephs, iono, h, lat0, lon0)
                row[key] = [(lo - lon0) * A_E * np.cos(lat0), (la - lat0) * 6364000.0]
        except (FusionError, KeyError, np.linalg.LinAlgError):
            continue
        for k, v in row.items():
            pos[k].append(v)
        times.append(t)
        used.append((t, prns))
        for r in (0, 1):
            cn0[r].append(np.mean([s[r][t][p][3] for p in prns]))
    if len(times) < 20:
        raise FusionError(f"Solo {len(times)} épocas simultáneas con ≥4 satélites comunes y portadora estable")

    # ── diferenciales, en las mismas épocas
    ref_xy = np.array(pos["ref_raw"])
    med = np.median(ref_xy, axis=0)
    lat_ref = lat0 + med[1] / 6364000.0
    lon_ref = lon0 + med[0] / (A_E * np.cos(lat0))
    pos["diff_pos"] = (np.array(pos["rover_raw"]) - (ref_xy - med)).tolist()
    history: dict[int, list[tuple[float, float]]] = {}
    for key in ("diff_pr", "diff_pr_smooth", "diff_pr_filt"):
        pos[key] = []
    for t, prns in used:
        tow = t % 604800
        corr = {sm: pseudorange_corrections([(p, s[0][t][p][0 if sm else 2]) for p in prns],
                                            tow, ephs, iono, h, lat_ref, lon_ref) for sm in (False, True)}
        for p, v in corr[True].items():
            history[p] = [(a, b) for a, b in history.get(p, []) if t - a < 60] + [(t, v)]
        filt = {p: float(np.mean([b for _, b in history[p]])) for p in prns}
        for key, sm, c in (("diff_pr", False, corr[False]), ("diff_pr_smooth", True, corr[True]),
                           ("diff_pr_filt", True, filt)):
            obs = [(1, p, s[1][t][p][0 if sm else 2] - c[p], 10 ** (s[1][t][p][3] / 10) / 1e4) for p in prns]
            la, lo, _ = solve_position(obs, tow, ephs, iono, h, lat0, lon0)
            pos[key].append([(lo - lon0) * A_E * np.cos(lat0), (la - lat0) * 6364000.0])

    err = {}
    for k, v in pos.items():
        a = np.array(v)
        err[k] = np.column_stack([a - np.median(a, axis=0), np.zeros(len(a))])   # precisión: respecto a la mediana
    n = len(times)

    def cep95(e):
        return float(np.percentile(np.hypot(e[:, 0], e[:, 1]), 95))

    base = err[BASELINE]
    base_cep95 = stats.horizontal_metrics(base)["cep95"]
    methods = []
    step = max(1, n // max_series)
    table = [(k, label, list(rxs), sm, "single" if len(rxs) == 1 else "fusion") for k, label, rxs, sm in METHODS]
    table += [(k, label, [0, 1], sm, "differential") for k, label, sm in DIFF_METHODS]
    for key, label, rxs, smooth, family in table:
        m = stats.horizontal_metrics(err[key])
        row = {"key": key, "label": label, "family": family, "receivers": rxs, "carrier": smooth,
               "cep50": m["cep50"], "cep95": m["cep95"], "rmse_h": m["rmse_h"],
               "std_e": m["std_e"], "std_n": m["std_n"],
               "series": err[key][::step, :2].round(2).tolist()}
        if key != BASELINE and n_boot > 0:
            blk = min(n, max(block, stats.default_block_len(base), stats.default_block_len(err[key])))
            rng = np.random.default_rng(seed)
            imp = []
            for _ in range(n_boot):
                i = stats.block_bootstrap_indices(n, blk, rng)
                imp.append(100.0 * (1 - cep95(err[key][i]) / cep95(base[i])))
            row["block_s"] = blk
            row["improvement_ci"] = [float(np.percentile(imp, 2.5)), float(np.percentile(imp, 97.5))]
        if key != BASELINE:
            row["improvement_cep95"] = 100.0 * (1 - m["cep95"] / base_cep95)
        methods.append(row)
    corr_en = {name: [float(np.corrcoef(err[a][:, i], err[b][:, i])[0, 1]) for i in (0, 1)]
               for name, a, b in (("code", "ref_raw", "rover_raw"),)}
    return {
        "epochs": n, "baseline": BASELINE, "height": h, "center": [lat0_deg, lon0_deg], "window_s": window, "block_s": min(block, n),
        "n_boot": n_boot, "mean_cn0": {"ref": float(np.mean(cn0[0])), "rover": float(np.mean(cn0[1]))},
        "methods": methods, "correlation_ref_rover": corr_en["code"],
        "ref_series": err["ref_raw"][::step, :2].round(2).tolist(),
        "t_s": [float(t - times[0]) for t in times[::step]],
        "cn0_series": {"ref": [round(float(v), 2) for v in cn0[0][::step]], "rover": [round(float(v), 2) for v in cn0[1][::step]]},
        "note": "Precisión (dispersión respecto a la mediana de cada método), no exactitud.",
    }

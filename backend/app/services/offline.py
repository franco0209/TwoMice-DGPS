"""Grabar IQ de dos RTL-SDR y procesarlo después (dos receptores en tiempo real no caben en un portátil).

    rtl_sdr × 2 (uint8, L1) → quitar DC, ×16, int16 → gnss-sdr (pasada libre) → satélites comunes
    → gnss-sdr (pasada forzada) → sesión con NMEA, RINEX, diferencial y fusión

Solo recepción. El bias-tee alimenta las antenas activas durante la grabación y se apaga al terminar.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

from . import acquisition as acq
from . import dgps, fusion, sdr
from .gnsssdr import GnssSdrConfig, build_conf

RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw"
FS = 2.048e6
BYTES_PER_S = int(FS) * 2                 # uint8 I/Q, por receptor
MARGIN = 300 * 1024 * 1024
MIN_SECONDS, MAX_SECONDS = 60, 900


class OfflineError(RuntimeError):
    pass


def max_record_seconds(free_bytes: int) -> int:
    """Duración máxima que cabe: 2 crudos + el temporal int16 (2× un crudo) del receptor en proceso."""
    return max(0, int((free_bytes - MARGIN) / (4 * BYTES_PER_S)))


def free_bytes() -> int:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    return shutil.disk_usage(RAW_DIR).free


def convert_u8_to_sc16(src: Path, dst: Path, cancelled=lambda: False, chunk: int = 1 << 24) -> None:
    """uint8 de rtl_sdr → int16 sin componente DC y ×16 (lo que usa GNSS-SDR como `ishort`)."""
    total, count = np.zeros(2), 0
    with open(src, "rb") as f:
        while b := f.read(chunk):
            a = np.frombuffer(b[:len(b) // 2 * 2], np.uint8).reshape(-1, 2)
            total += a.sum(0, dtype=np.float64)
            count += len(a)
    if not count:
        raise OfflineError(f"{src.name} está vacío")
    mean = total / count
    with open(src, "rb") as f, open(dst, "wb") as o:
        while b := f.read(chunk):
            if cancelled():
                raise OfflineError("Cancelado")
            a = np.frombuffer(b[:len(b) // 2 * 2], np.uint8).reshape(-1, 2).astype(np.float32)
            o.write(np.round((a - mean) * 16).astype(np.int16).tobytes())


def usable_satellites(work: Path, min_epochs: int = 20) -> set[int]:
    """PRN con efemérides y observaciones suficientes. Descarta Doppler ≈ 0 (falso enganche al pico de DC)."""
    eph = fusion.read_ephemeris(work / "gps_ephemeris.xml")
    dop: dict[int, list[float]] = {}
    for sats in fusion.read_rinex_obs(fusion.find_rinex(work)).values():
        for prn, (_, _, d, _) in sats.items():
            dop.setdefault(prn, []).append(d)
    return {p for p, v in dop.items() if p in eph and len(v) >= min_epochs and abs(np.median(v)) > 50}


def run_gnsssdr(sc16: Path, work: Path, sats: list[int] | None, job: "Job") -> None:
    work.mkdir(parents=True, exist_ok=True)
    for old in work.iterdir():
        if old.is_file() or old.is_symlink():
            old.unlink()
    extra = {f"Channel{i}.satellite": str(p) for i, p in enumerate(sats)} if sats else {}
    cfg = GnssSdrConfig(source="file", fs=FS, file_path=str(sc16), sample_type="ishort", nmea_path="gnsssdr.nmea",
                        channels=len(sats) if sats else 8, extra=extra, pll_bw_hz=20.0, dll_bw_hz=1.5)
    (work / "gnss-sdr.conf").write_text(build_conf(cfg), encoding="utf-8")
    with open(work / "gnss-sdr.log", "w", encoding="utf-8") as log:
        rc = job.run_process(["gnss-sdr", "--config_file=gnss-sdr.conf", "--log_dir=."], cwd=work, stdout=log,
                             timeout=3600)
    if not (work / "gps_ephemeris.xml").exists():
        raise OfflineError(f"GNSS-SDR no decodificó efemérides (código {rc}): grabe más tiempo y a cielo abierto")


def _fix_median(nmea_file: Path) -> tuple[float, float, float]:
    eps = dgps.parse_nmea_text(nmea_file.read_text(encoding="ascii", errors="ignore"))
    fix = [e for e in eps if e["quality"] > 0 and e["lat"] is not None]
    if len(fix) < 10:
        raise OfflineError(f"La referencia solo tiene {len(fix)} posiciones: señal insuficiente")
    return tuple(float(np.median(v)) for v in zip(*[(e["lat"], e["lon"], e["alt"] + (e["geoid_sep"] or 0)) for e in fix]))


def build_session(sid: str, works: list[Path], sats: list[int], source: str) -> dict:
    """Crea la sesión (NMEA + meta), calcula diferencial y fusión. Devuelve un resumen."""
    d = acq.SESSIONS_DIR / sid
    d.mkdir(parents=True, exist_ok=True)
    for name, w in zip(("ref", "rover"), works):
        shutil.copyfile(w / "gnsssdr.nmea", d / f"{name}.nmea")
    lat, lon, h = _fix_median(d / "ref.nmea")
    epochs = {n: len(dgps.parse_nmea_text((d / f"{n}.nmea").read_text(errors="ignore"))) for n in ("ref", "rover")}
    meta = {
        "id": sid, "mode": "real", "receivers": ["ref", "rover"], "epochs": epochs,
        "bad_lines": {"ref": 0, "rover": 0},
        "ended_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "nota": f"Grabación IQ procesada offline ({source}). Satélites comunes forzados: {sats}. La posición de la "
                "referencia es la MEDIANA de sus propias lecturas: las cifras miden precisión, no exactitud.",
        "ref_real": {"lat": lat, "lon": lon, "h": h, "metodo": "mediana de las lecturas de la referencia"},
        "rover_real": None,
        "fusion": {"ref_dir": works[0].name, "rover_dir": works[1].name},
    }
    (d / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    out = {"session_id": sid, "satellites": sats, "differential": None, "fusion": None, "warnings": []}
    try:
        ref, rov, _ = dgps.load_session(d)
        res = dgps.analyze(ref, rov, ref_known=(lat, lon, h))
        res["session"] = {"id": sid, "mode": "real"}
        (d / "analysis.json").write_text(json.dumps(res), encoding="utf-8")
        out["differential"] = {"cep95_before": res["before"]["cep95"], "cep95_after": res["after"]["cep95"]}
    except dgps.AnalysisError as e:
        out["warnings"].append(f"Diferencial en posición: {e}")
    try:
        res = fusion.analyze(works[0], works[1], h=h, lat0_deg=lat, lon0_deg=lon)
        res["session"] = {"id": sid, "ref_dir": works[0].name, "rover_dir": works[1].name}
        (d / "fusion.json").write_text(json.dumps(res), encoding="utf-8")
        out["fusion"] = {m["key"]: m["cep95"] for m in res["methods"]}
    except fusion.FusionError as e:
        out["warnings"].append(f"Fusión: {e}")
    return out


class Job:
    """Un único trabajo a la vez (grabar y/o procesar) en un hilo de fondo."""

    def __init__(self, *, popen=subprocess.Popen, runner=None):
        self.popen = popen
        self.runner = runner or sdr._run
        self.state = "idle"                    # idle | recording | processing | done | error
        self.message = ""
        self.result: dict | None = None
        self.started_at: float | None = None
        self.thread: threading.Thread | None = None
        self._cancel = threading.Event()
        self._procs: list = []
        self._lock = threading.Lock()

    @property
    def busy(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def status(self) -> dict:
        return {"state": self.state, "message": self.message, "result": self.result,
                "elapsed_s": time.time() - self.started_at if self.started_at and self.busy else None}

    def start(self, target, state: str) -> None:
        with self._lock:
            if self.busy:
                raise OfflineError("Ya hay una grabación o un procesamiento en curso")
            self._cancel.clear()
            self.state, self.message, self.result, self.started_at = state, "Iniciando…", None, time.time()
            self.thread = threading.Thread(target=self._guard, args=(target,), daemon=True)
            self.thread.start()

    def _guard(self, target):
        try:
            self.result = target()
            self.state, self.message = "done", "Listo"
        except Exception as e:                 # el hilo no debe morir en silencio
            self.state, self.message = "error", str(e) or type(e).__name__

    def cancel(self) -> None:
        self._cancel.set()
        for p in list(self._procs):
            if p.poll() is None:
                p.terminate()

    def check(self):
        if self._cancel.is_set():
            raise OfflineError("Cancelado")

    def run_process(self, argv, *, cwd, stdout, timeout):
        self.check()
        p = self.popen(argv, cwd=str(cwd), stdout=stdout, stderr=subprocess.STDOUT)
        self._procs.append(p)
        try:
            return p.wait(timeout)
        finally:
            if p.poll() is None:
                p.kill()
            self._procs.remove(p)
            self.check()

    # ── pasos ──
    def record(self, seconds: int, gain: float, indexes: tuple[int, int], stamp: str) -> list[Path]:
        paths = [RAW_DIR / f"{stamp}-{n}.u8" for n in ("ref", "rover")]
        logs = [p.with_suffix(".log") for p in paths]
        procs, handles = [], []
        try:
            for i in indexes:
                r = sdr.set_biast(i, True, runner=self.runner)
                if not r["ok"]:
                    raise OfflineError(f"Bias-tee del RTL-SDR {i}: {r.get('message')}")
            for i, path, log in zip(indexes, paths, logs):
                fh = open(log, "w", encoding="utf-8")
                handles.append(fh)
                p = self.popen(["rtl_sdr", "-d", str(i), "-f", str(int(sdr.L1_HZ)), "-s", str(int(FS)),
                                "-g", str(gain), str(path)], stdout=fh, stderr=subprocess.STDOUT)
                procs.append(p)
                self._procs.append(p)
            t0 = time.time()
            while (left := seconds - (time.time() - t0)) > 0:
                self.check()
                dead = [i for i, p in zip(indexes, procs) if p.poll() is not None]
                if dead:
                    tail = logs[indexes.index(dead[0])].read_text(errors="ignore").strip().splitlines()[-2:]
                    raise OfflineError(f"rtl_sdr {dead[0]} se detuvo: {' | '.join(tail)}")
                self.message = f"Grabando las dos antenas… faltan {int(left)} s"
                time.sleep(min(0.5, left))
        finally:
            for p in procs:
                if p.poll() is None:
                    p.send_signal(signal.SIGINT)
            for p in procs:
                try:
                    p.wait(10)
                except subprocess.TimeoutExpired:
                    p.kill()
                if p in self._procs:
                    self._procs.remove(p)
            for fh in handles:
                fh.close()
            for i in indexes:
                sdr.set_biast(i, False, runner=self.runner)
        for path in paths:
            if not path.exists() or path.stat().st_size < 0.8 * seconds * BYTES_PER_S:
                raise OfflineError(f"{path.name}: grabación incompleta (revise USB; ver {path.with_suffix('.log').name})")
        return paths

    def process(self, raws: list[Path], stamp: str) -> dict:
        self.state = "processing"
        need = 2 * max(p.stat().st_size for p in raws) + MARGIN // 2
        if free_bytes() < need:
            raise OfflineError(f"Disco insuficiente para procesar: hacen falta {need / 1e9:.1f} GB libres")
        sid = f"offline-{stamp}"
        works = [acq.SESSIONS_DIR / f"{sid}-ant{i}" for i in (0, 1)]
        tmp = RAW_DIR / f"{stamp}.tmp.sc16"
        try:
            def run(i, sats, label):
                self.message = f"{label}: convirtiendo antena {i}…"
                convert_u8_to_sc16(raws[i], tmp, self._cancel.is_set)
                self.message = f"{label}: GNSS-SDR en antena {i}…"
                run_gnsssdr(tmp, works[i], sats, self)
                tmp.unlink()

            found = []
            for i in (0, 1):
                run(i, None, "Pasada 1/2 (buscar satélites)")
                found.append(usable_satellites(works[i]))
            common = sorted(found[0] & found[1])
            if len(common) < 4:
                raise OfflineError(f"Solo {len(common)} satélites comunes ({common}); antena 0: {sorted(found[0])}, "
                                   f"antena 1: {sorted(found[1])}. Se necesitan 4.")
            for i in (0, 1):
                run(i, common, "Pasada 2/2 (mismos satélites)")
        finally:
            tmp.unlink(missing_ok=True)
        self.message = "Calculando diferencial y fusión…"
        return build_session(sid, works, common, " + ".join(p.name for p in raws))


def raw_pairs() -> list[dict]:
    """Pares de grabaciones disponibles: <base>-ref.u8/<base>-rover.u8 o <base>0.u8/<base>1.u8."""
    out = []
    for a in sorted(RAW_DIR.glob("*.u8")):
        m = re.fullmatch(r"(.*?)(-ref|0)", a.stem)
        if not m:
            continue
        b = RAW_DIR / f"{m[1]}{'-rover' if m[2] == '-ref' else '1'}.u8"
        if b.exists():
            out.append({"ref": a.name, "rover": b.name, "seconds": round(min(a.stat().st_size, b.stat().st_size) / BYTES_PER_S)})
    return out


JOB = Job()


def stamp_now() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def missing_tools() -> list[str]:
    return [t for t in ("rtl_sdr", "rtl_biast", "gnss-sdr") if not shutil.which(t)]


__all__ = ["JOB", "Job", "OfflineError", "build_session", "convert_u8_to_sc16", "free_bytes", "max_record_seconds",
           "missing_tools", "raw_pairs", "stamp_now", "usable_satellites"]

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..services import offline
from . import gps

router = APIRouter(prefix="/api/offline", tags=["offline"])


class RecordBody(BaseModel):
    seconds: int = Field(180, ge=offline.MIN_SECONDS, le=offline.MAX_SECONDS)
    gain: float = Field(49.6, ge=0, le=60)
    swap: bool = False                      # False: dongle 0 = referencia, 1 = móvil


class ProcessBody(BaseModel):
    ref: str
    rover: str


@router.get("/info")
def info():
    free = offline.free_bytes()
    return {"free_gb": round(free / 1e9, 2), "max_seconds": min(offline.max_record_seconds(free), offline.MAX_SECONDS),
            "min_seconds": offline.MIN_SECONDS, "recordings": offline.raw_pairs(),
            "missing_tools": offline.missing_tools()}


@router.get("/status")
def status():
    return offline.JOB.status()


def _start(target, state):
    live = gps.current_session()
    if live is not None and live.state == "running":
        raise HTTPException(409, "Hay una adquisición en vivo usando los SDR: deténgala primero")
    try:
        offline.JOB.start(target, state)
    except offline.OfflineError as e:
        raise HTTPException(409, str(e))
    return offline.JOB.status()


@router.post("/record")
def record(body: RecordBody):
    """Graba las dos antenas y luego procesa (todo en segundo plano; consultar /status)."""
    cap = offline.max_record_seconds(offline.free_bytes())
    if body.seconds > cap:
        raise HTTPException(422, f"No cabe en disco: máximo {cap} s con el espacio libre actual")
    stamp = offline.stamp_now()
    idx = (1, 0) if body.swap else (0, 1)
    job = offline.JOB
    return _start(lambda: job.process(job.record(body.seconds, body.gain, idx, stamp), stamp), "recording")


@router.post("/process")
def process(body: ProcessBody):
    """Procesa un par de grabaciones que ya están en data/raw (solo esos nombres)."""
    pair = next((p for p in offline.raw_pairs() if p["ref"] == body.ref and p["rover"] == body.rover), None)
    if pair is None:
        raise HTTPException(404, "Ese par de grabaciones no existe en data/raw")
    paths = [offline.RAW_DIR / pair["ref"], offline.RAW_DIR / pair["rover"]]
    stamp, job = offline.stamp_now(), offline.JOB
    return _start(lambda: job.process(paths, stamp), "processing")


@router.post("/cancel")
def cancel():
    offline.JOB.cancel()
    return offline.JOB.status()

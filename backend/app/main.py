from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .routers import analysis, gps, offline, reports, sdr, vna
from .services.offline import JOB

@asynccontextmanager
async def lifespan(_app):
    yield
    JOB.cancel()                               # termina rtl_sdr / gnss-sdr del procesamiento offline
    # Al apagar o recargar el backend se cierran los gnss-sdr de la sesión en curso; si no, quedan
    # huérfanos reteniendo los dongles USB (un kill -9 no pasa por aquí).
    s = gps.current_session()
    if s is not None and s.state == "running":
        s.stop()


app = FastAPI(title="TwoMice-DGPS", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(vna.router)
app.include_router(gps.router)
app.include_router(sdr.router)
app.include_router(analysis.router)
app.include_router(offline.router)
app.include_router(reports.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}

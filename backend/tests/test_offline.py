import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import offline


def test_max_record_seconds_counts_raw_files_and_temporary():
    four_gb = 4 * 10 ** 9
    cap = offline.max_record_seconds(four_gb)
    assert 4 * offline.BYTES_PER_S * cap + offline.MARGIN <= four_gb
    assert offline.max_record_seconds(0) == 0


def test_convert_removes_dc_and_scales(tmp_path):
    rng = np.random.default_rng(0)
    iq = np.clip(np.round(rng.normal([140, 120], 10, (5000, 2))), 0, 255).astype(np.uint8)
    iq.tofile(tmp_path / "a.u8")
    offline.convert_u8_to_sc16(tmp_path / "a.u8", tmp_path / "a.sc16", chunk=1000)
    out = np.fromfile(tmp_path / "a.sc16", np.int16).reshape(-1, 2).astype(float)
    assert len(out) == 5000 and np.all(np.abs(out.mean(0)) < 1) and abs(out[:, 0].std() - 160) < 10


class FakeProc:
    def __init__(self, argv, **_):
        self.argv, self.rc, self.signals = argv, None, []
        with open(argv[-1], "wb") as f:                     # rtl_sdr: crea un archivo "completo"
            f.truncate(offline.BYTES_PER_S)

    def poll(self):
        return self.rc

    def send_signal(self, s):
        self.signals.append(s)
        self.rc = 0

    def wait(self, timeout=None):
        return self.rc

    def terminate(self):
        self.rc = -15

    kill = terminate


def test_record_powers_antennas_runs_two_dongles_and_turns_bias_off(tmp_path, monkeypatch):
    monkeypatch.setattr(offline, "RAW_DIR", tmp_path)
    calls, procs = [], []

    def runner(argv, timeout=10):
        calls.append(argv)
        return 0, "ok"

    def popen(argv, **kw):
        procs.append(FakeProc(argv, **kw))
        return procs[-1]

    job = offline.Job(popen=popen, runner=runner)
    paths = job.record(1, 49.6, (0, 1), "t")
    assert [p.name for p in paths] == ["t-ref.u8", "t-rover.u8"]
    assert [p.argv[p.argv.index("-d") + 1] for p in procs] == ["0", "1"]
    assert all(p.signals for p in procs)                    # se detienen con SIGINT
    assert [c[-1] for c in calls] == ["1", "1", "0", "0"]   # bias-tee encendido y luego apagado
    assert offline.raw_pairs() == [{"ref": "t-ref.u8", "rover": "t-rover.u8", "seconds": 1}]


def test_record_fails_clearly_when_biast_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(offline, "RAW_DIR", tmp_path)
    job = offline.Job(popen=FakeProc, runner=lambda argv, timeout=10: (1, "usb_claim_interface error -6"))
    with pytest.raises(offline.OfflineError, match="Bias-tee"):
        job.record(1, 49.6, (0, 1), "t")


def test_api_rejects_unknown_recording_and_oversized_capture(tmp_path, monkeypatch):
    monkeypatch.setattr(offline, "RAW_DIR", tmp_path)
    c = TestClient(app)
    assert c.post("/api/offline/process", json={"ref": "../x", "rover": "y"}).status_code == 404
    monkeypatch.setattr(offline, "free_bytes", lambda: offline.MARGIN)
    assert c.post("/api/offline/record", json={"seconds": 600}).status_code == 422
    assert c.get("/api/offline/info").json()["max_seconds"] == 0

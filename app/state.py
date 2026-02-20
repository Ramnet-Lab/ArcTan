from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .compute import fingerprint, run_job
from .schemas import ViewshedJobRequest


@dataclass
class JobRecord:
    job_id: str
    fingerprint: str
    payload: ViewshedJobRequest
    status: str = "queued"
    progress_pct: int = 0
    time_index_done: int = 0
    time_index_total: int = 0
    eta_s: int | None = None
    error: str | None = None
    result: dict | None = None
    created_at: str = field(default_factory=lambda: datetime.now(tz=timezone.utc).isoformat())


class JobStore:
    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(max_workers=2)
        self._lock = threading.Lock()
        self._jobs: dict[str, JobRecord] = {}
        self._fingerprint_map: dict[str, str] = {}

    def create_or_reuse(self, payload: ViewshedJobRequest) -> tuple[JobRecord, bool]:
        key = fingerprint(payload)
        with self._lock:
            existing_id = self._fingerprint_map.get(key)
            if existing_id and existing_id in self._jobs:
                return self._jobs[existing_id], True

            job_id = f"vs_{uuid.uuid4().hex[:12]}"
            rec = JobRecord(job_id=job_id, fingerprint=key, payload=payload)
            self._jobs[job_id] = rec
            self._fingerprint_map[key] = job_id

        self._executor.submit(self._run, job_id)
        return rec, False

    def _run(self, job_id: str) -> None:
        rec = self._jobs[job_id]
        rec.status = "running"

        def set_progress(progress: int, done: int, total: int) -> None:
            rec.progress_pct = progress
            rec.time_index_done = done
            rec.time_index_total = total

        try:
            result = run_job(rec.payload, set_progress)
            rec.result = result
            rec.status = "completed"
            rec.progress_pct = 100
        except Exception as exc:  # noqa: BLE001
            rec.error = str(exc)
            rec.status = "failed"

    def get(self, job_id: str) -> JobRecord | None:
        return self._jobs.get(job_id)


job_store = JobStore()

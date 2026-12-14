"""In-process background execution for simulation experiments."""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy.orm import Session

from app.domain.validator import VerdictSigner
from app.services import pipeline as pl


class ExperimentWorker:
    def __init__(self, session_factory: Callable[[], Session], signer: VerdictSigner, workers: int = 2) -> None:
        self._session_factory = session_factory
        self._signer = signer
        self._executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="experiment")
        self._events: dict[str, threading.Event] = {}
        self._lock = threading.Lock()

    def submit(self, experiment_id: str, actor: str) -> None:
        with self._lock:
            if experiment_id in self._events:
                raise RuntimeError(f"experiment {experiment_id} already has an active worker")
            event = threading.Event()
            self._events[experiment_id] = event
            self._executor.submit(self._run, experiment_id, actor, event)

    def request_cancel(self, experiment_id: str) -> bool:
        with self._lock:
            event = self._events.get(experiment_id)
            if event is None:
                return False
            event.set()
            return True

    def _run(self, experiment_id: str, actor: str, event: threading.Event) -> None:
        try:
            with self._session_factory() as db:
                e = pl.get_exp(db, experiment_id)
                duration = e.config["simulationDurationSec"]
                progress_lock = threading.Lock()
                last_pct = -1

                def report_progress(progress: float) -> None:
                    nonlocal last_pct
                    pct = min(99, int(progress * 100))
                    with progress_lock:
                        if pct < last_pct + 5:
                            return
                        db.refresh(e)
                        if e.status != "RUNNING":
                            return
                        info = dict(e.run_info or {})
                        info |= {
                            "progressPct": pct,
                            "currentSimTimeSec": round(duration * progress, 2),
                        }
                        e.run_info = info
                        db.commit()
                        last_pct = pct

                pl.start_experiment(db, e, actor, self._signer, event, report_progress)
        finally:
            with self._lock:
                self._events.pop(experiment_id, None)

    def shutdown(self) -> None:
        self._executor.shutdown(wait=True)

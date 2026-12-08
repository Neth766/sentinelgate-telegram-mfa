"""Long-polling worker for local development with a real bot token.

Polling and webhooks are mutually exclusive in the Bot API, so the worker
removes any webhook first. The offset is persisted so restarts never reprocess
or skip updates; the ``processed_updates`` ledger guards against overlap.
"""

from __future__ import annotations

import logging
import threading
import time

from app.db import get_database, utcnow
from app.models import BotState
from app.telegram.client import TelegramError
from app.telegram.service import TelegramService
from app.telegram.updates import InvalidUpdate, parse_update, process_update

log = logging.getLogger("sentinelgate.telegram.polling")
OFFSET_KEY = "polling_offset"


class PollingWorker:
    def __init__(self, tg: TelegramService, poll_timeout: int = 25) -> None:
        self.tg = tg
        self.poll_timeout = poll_timeout
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="telegram-polling", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _status(self, **kw) -> None:
        self.tg.poller_status.update(kw)

    def _run(self) -> None:
        self._status(running=True, started_at=utcnow().isoformat(), last_error=None)
        try:
            self.tg.call("deleteWebhook", {"drop_pending_updates": False})
        except TelegramError as exc:
            self._status(last_error=f"deleteWebhook: {exc.kind}")
        backoff = 1.0
        while not self._stop.is_set():
            try:
                self.poll_once()
                backoff = 1.0
            except TelegramError as exc:
                self._status(last_error=f"{exc.kind}: {exc.description}")
                log.warning("polling error: %s", exc)
                if exc.kind == "unauthorized":
                    self._status(running=False)
                    log.error("Bot token rejected; polling stopped.")
                    return
                self._stop.wait(backoff)
                backoff = min(backoff * 2, 60)
            except Exception:  # pragma: no cover - defensive
                log.exception("unexpected polling failure")
                self._stop.wait(backoff)
                backoff = min(backoff * 2, 60)
        self._status(running=False)

    def poll_once(self) -> int:
        db = get_database().session()
        try:
            state = db.get(BotState, OFFSET_KEY)
            offset = int(state.value) if state else 0
            updates = self.tg.call("getUpdates", {
                "offset": offset, "timeout": self.poll_timeout,
                "allowed_updates": ["message", "callback_query"],
            }, timeout=self.poll_timeout + 10)
            self._status(last_poll_at=utcnow().isoformat(), last_error=None)
            if not isinstance(updates, list):
                return 0
            for raw in updates:
                uid = raw.get("update_id") if isinstance(raw, dict) else None
                try:
                    upd = parse_update(raw)
                    process_update(db, self.tg, upd, "polling")
                except InvalidUpdate as exc:
                    log.warning("discarding malformed update: %s", exc)
                if isinstance(uid, int) and uid + 1 > offset:
                    offset = uid + 1
                    if state is None:
                        state = BotState(key=OFFSET_KEY, value=str(offset))
                        db.add(state)
                    else:
                        state.value = str(offset)
                    db.commit()
            return len(updates)
        finally:
            db.close()


def run_forever(tg: TelegramService) -> None:  # used by `python -m app.cli poll`
    w = PollingWorker(tg)
    w.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        w.stop()

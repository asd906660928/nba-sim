import logging
import time

import requests

from ..config import stamp
from ..db import put


class Feed:
    def __init__(self, db):
        self.db = db
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "NBA-Sim/1.0 (research)"
        self.last = 0.0

    def get(self, url, html=False, tries=3):
        for attempt in range(tries):
            time.sleep(max(0, 0.6 - (time.monotonic() - self.last)))
            self.last = time.monotonic()
            try:
                r = self.session.get(url, timeout=(6, 16))
                r.raise_for_status()
                return (r.text if html else r.json()), stamp()
            except (requests.RequestException, ValueError) as exc:
                error = str(exc)[:250]
                code = getattr(getattr(exc, "response", None), "status_code", 0)
                if code in (400, 401, 403, 404) or attempt + 1 == tries:
                    break
                time.sleep(
                    max(
                        2**attempt,
                        float(r.headers.get("Retry-After", "0"))
                        if code == 429 and r.headers.get("Retry-After", "").isdigit()
                        else 0,
                    )
                )
        logging.warning("%s: %s", url, error)
        put(self.db, "sync_log", stamp(), source=url, detail=error)
        return None, stamp()

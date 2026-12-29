"""python -m app.maintenance purge-audit   (run daily from cron / a scheduled job)"""

import sys

from .db import SessionLocal
from .services import audit

if __name__ == "__main__":
    if sys.argv[1:] == ["purge-audit"]:
        with SessionLocal() as db:
            print(f"deleted {audit.purge_expired(db)} audit rows past retention")
    else:
        sys.exit("usage: python -m app.maintenance purge-audit")

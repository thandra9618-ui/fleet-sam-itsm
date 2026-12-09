import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def mysql_up() -> bool:
    try:
        from fleet.db import connect
        connect().close()
        return True
    except Exception:
        return False


needs_mysql = pytest.mark.skipif(not mysql_up(), reason="MySQL not reachable (set MYSQL_HOST etc.)")


@pytest.fixture(scope="session")
def built_db():
    """Load the database once per test session from data/ (generated if missing)."""
    from fleet import pipeline
    if not (ROOT / "data" / "curated" / "usage_daily").exists():
        pipeline.run(regenerate=True, spark=True)
    else:
        pipeline.run(regenerate=not (ROOT / "data" / "host.csv").exists(), spark=False)
    from fleet import analytics
    return analytics.run()

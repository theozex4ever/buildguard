"""Reading a large workspace takes a fixed number of queries and stays quick.

Time budgets are several times the measured values, so they catch a change of
order, not a busy machine. Run with ``-s`` to see the measurements."""

from contextlib import contextmanager
from datetime import datetime, timedelta
from time import perf_counter

from sqlalchemy import event, insert, select

from app import services
from app.checklists import SWORDSTER
from app.db import transaction
from app.models import Attempt, Build, ChecklistItem, Defect, Event, Observation, Project

START = datetime(2026, 1, 1)
RESULTS = ("Pass", "Pass", "Fail", "Pass", "Blocked")


def seed(builds: int, defects: int) -> None:
    """Bulk rows in two comparable lines, plus the event that versions the workspace."""
    lines = [("Linux", "Debug"), ("Windows", "Release")]
    with transaction() as session:
        project = session.scalar(select(Project.id))
        rows = [
            {
                "id": n,
                "project_id": project,
                "number": n,
                "branch": f"feature/{n}",
                "platform": lines[n % 2][0],
                "configuration": lines[n % 2][1],
                "created_at": START + timedelta(hours=n),
                "revision": 10,
            }
            for n in range(1, builds + 1)
        ]
        items = [
            {
                "id": (b["id"] - 1) * 10 + i,
                "build_id": b["id"],
                "case_code": c.code,
                "title": c.title,
                "priority": c.priority,
                "required": c.required,
            }
            for b in rows
            for i, c in enumerate(SWORDSTER, 1)
        ]
        attempts = [
            {
                "item_id": item["id"],
                "sequence": s,
                "result": RESULTS[(item["id"] + s) % 5],
                "notes": "Seen.",
                "recorded_at": START,
            }
            for item in items
            for s in (1, 2)
        ]
        reports = [
            {
                "id": n,
                "project_id": project,
                "key": f"SWD-{n:04d}",
                "origin_build_id": n % builds + 1,
                "title": f"Problem {n}",
                "steps": "s",
                "expected": "e",
                "actual": "a",
                "severity": ("Critical", "Major", "Minor")[n % 3],
                "priority": "Low",
                "status": "Open",
                "created_at": START,
                "updated_at": START,
            }
            for n in range(1, defects + 1)
        ]
        seen = [
            {
                "defect_id": d["id"],
                "build_id": d["origin_build_id"],
                "outcome": "reported",
                "notes": "a",
                "recorded_at": START,
            }
            for d in reports
        ]
        for model, values in (
            (Build, rows),
            (ChecklistItem, items),
            (Attempt, attempts),
            (Defect, reports),
            (Observation, seen),
            (Event, [{"type": "build", "title": "Seeded", "at": START}]),
        ):
            session.execute(insert(model), values)


def add_builds(first: int, count: int) -> None:
    for n in range(first, first + count):
        services.register_build(
            {
                "project": "Swordster",
                "build_number": n,
                "branch": "develop",
                "platform": "Linux",
                "configuration": "Debug",
            }
        )


@contextmanager
def statements(app):
    seen = []

    def note(_conn, _cursor, statement, *_rest):
        seen.append(statement)

    engine = app.extensions["buildguard.engine"]
    event.listen(engine, "before_cursor_execute", note)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", note)


def measure(app, call, cold=False):
    if cold:
        app.extensions.get("buildguard.snapshot", {}).clear()
    with statements(app) as seen:
        start = perf_counter()
        call()
        return len(seen), (perf_counter() - start) * 1000


def test_query_count_does_not_grow_with_the_workspace(app):
    pages = {
        "workspace": services.workspace,
        "builds": services.list_builds,
        "overview": services.overview,
        "defects": services.list_defects,
        "build": lambda: services.get_build(1),
        "defect": lambda: services.get_defect("SWD-0001"),
        "compare": lambda: services.compare(1, 3),
    }
    seed(4, 2)
    small = {name: measure(app, page, cold=True)[0] for name, page in pages.items()}
    add_builds(1000, 40)
    large = {name: measure(app, page, cold=True)[0] for name, page in pages.items()}
    assert large == small
    assert small["workspace"] <= 12


def test_a_large_workspace_stays_within_budget(app):
    seed(300, 150)

    def everything():
        return services.list_builds(), services.overview()

    cold_queries, cold = measure(app, services.workspace, cold=True)
    decisions_queries, decisions = measure(app, everything)
    warm_queries, warm = measure(app, services.workspace)
    _, page = measure(app, lambda: services.get_build(299))
    print(
        f"\n300 builds, 3000 checks, 6000 attempts, 150 defects: cold {cold:.1f} ms "
        f"({cold_queries} statements), all decisions {decisions:.1f} ms "
        f"({decisions_queries}), warm {warm:.2f} ms ({warm_queries}), build page {page:.1f} ms"
    )
    assert len(services.workspace().builds) == 300
    assert warm_queries <= 3
    assert cold < 1500
    assert decisions < 1000
    assert warm < 100
    assert page < 500

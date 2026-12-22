"""Record one launch on the build without ever recording it twice."""

from __future__ import annotations

from buildguard_runner.client import CASE_CODE, ApiError, Client, NoAnswer


class SubmissionError(Exception):
    """The result is not known to be recorded. The message says what to do."""


class BuildReplaced(SubmissionError):
    """The build no longer refers to the export that was run."""


def artifact_of(build: dict) -> dict:
    return build.get("artifact") or {}


def launch_item(build: dict) -> dict | None:
    for item in build.get("items") or []:
        if item.get("case_code") == CASE_CODE:
            return item
    return None


def find_attempt(build: dict, run_id: str) -> dict | None:
    """Our attempt, recognized by the run ID in the notes as recorded, before any correction."""
    attempts = (launch_item(build) or {}).get("attempts") or []
    return next((a for a in attempts if run_id in (a.get("recorded_notes") or "")), None)


def submit_result(client: Client, build: dict, result: str, notes: str, run_id: str) -> int:
    """Record the attempt and return its sequence.

    After a stale revision or a lost answer the latest state decides: an attempt
    that is already there is returned, otherwise it is sent once more. Because
    the server accepts each revision once, a delayed first request can't also land.
    """
    build_id, fingerprint = build["id"], artifact_of(build).get("fingerprint")
    revision = build["revision"]
    problem: Exception | None = None
    for _ in range(2):
        try:
            answer = client.record_attempt(build_id, revision, result, notes)
            return int(answer["attempt"]["sequence"])
        except ApiError as exc:
            if exc.code != "stale-revision":
                raise
            problem = exc
        except (NoAnswer, KeyError, TypeError, ValueError) as exc:
            problem = exc
        try:
            latest = client.build(build_id)
        except NoAnswer as exc:
            raise SubmissionError(
                f"It is not known whether the result was recorded. {exc}\n"
                f"Look for run {run_id} in the {CASE_CODE} notes before running again."
            ) from exc
        if found := find_attempt(latest, run_id):
            return int(found["sequence"])
        if artifact_of(latest).get("fingerprint") != fingerprint:
            raise BuildReplaced("The build now refers to a different export. Nothing was recorded.")
        revision = latest["revision"]
    raise SubmissionError(f"The result was not recorded after two tries. {problem}")


def upload_evidence(client: Client, build_id: int, sequence: int, name: str, log: bytes) -> None:
    try:
        client.upload_log(build_id, sequence, name, log)
    except NoAnswer:
        item = launch_item(client.build(build_id)) or {}
        attempt = next((a for a in (item.get("attempts") or []) if a["sequence"] == sequence), {})
        if not any(file.get("filename") == name for file in attempt.get("evidence") or []):
            raise

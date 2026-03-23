from __future__ import annotations


def collect_feedback(collector, payload: dict) -> dict:
    return collector.collect(payload)


def list_feedback(collector) -> dict:
    return {"feedback": collector.storage.all()}


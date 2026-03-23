from __future__ import annotations


def list_tasks(store) -> dict:
    return store.get_tasks()


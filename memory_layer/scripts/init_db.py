from __future__ import annotations

from memory_layer.storage.document_store import DocumentStore


def main() -> None:
    store = DocumentStore()
    print(f"Initialized Memory SQLite store at {store.db_path}")


if __name__ == "__main__":
    main()


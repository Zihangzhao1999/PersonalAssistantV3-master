from __future__ import annotations

from common.models import StructuredQuery


def search_memory(search_backend, keywords: list[str] | None) -> dict:
    query = StructuredQuery(keywords=keywords, limit=10)
    if hasattr(search_backend, "structured_search"):
        result = search_backend.structured_search(query)
    elif hasattr(search_backend, "structured_query"):
        result = search_backend.structured_query(query)
    else:
        raise TypeError("search backend must expose structured_search() or structured_query()")
    return result.to_dict() if hasattr(result, "to_dict") else result

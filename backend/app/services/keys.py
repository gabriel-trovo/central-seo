import uuid
from datetime import date

from app.models import sha256_text


def metric_dedupe_key(
    property_id: uuid.UUID,
    metric_date: date,
    search_type: str,
    dimension_group: str,
    page_id: uuid.UUID | None,
    query_id: uuid.UUID | None,
    country: str | None,
    device: str | None,
) -> str:
    raw = "|".join(
        [
            str(property_id),
            metric_date.isoformat(),
            search_type,
            dimension_group,
            str(page_id or ""),
            str(query_id or ""),
            country or "",
            device or "",
        ]
    )
    return sha256_text(raw)


def page_key_for(project_id: uuid.UUID | None, property_id: uuid.UUID | None, url: str) -> str:
    if project_id:
        scope = f"proj:{project_id}"
    else:
        scope = f"prop:{property_id}"
    return sha256_text(f"{scope}|{url}")


def parse_metric_keys(dimensions: list[str], keys: list[str]) -> dict[str, str]:
    if len(keys) != len(dimensions):
        raise ValueError("A resposta do Google trouxe chaves incompatíveis com as dimensões pedidas.")
    return dict(zip(dimensions, keys, strict=True))

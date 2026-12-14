from datetime import date, timedelta


def compute_sync_window(
    today: date,
    last_successful_end: date | None,
    *,
    backfill_days: int,
    refresh_days: int,
    max_range_days: int,
    retention_days: int,
) -> tuple[date, date]:
    """Janela inclusiva.

    O dia corrente fica de fora: o Search Console ainda não o fecha.
    Sincronizações seguintes reabrem os dias recentes, porque esses números mudam.
    Se houver um buraco grande, cada execução avança no máximo `max_range_days`.
    """
    end_target = today - timedelta(days=1)
    earliest = end_target - timedelta(days=retention_days - 1)

    if last_successful_end is None:
        start = end_target - timedelta(days=backfill_days - 1)
        end = end_target
    else:
        start = last_successful_end - timedelta(days=refresh_days - 1)
        if start > end_target:
            start = end_target
        end = min(end_target, start + timedelta(days=max_range_days - 1))

    if start < earliest:
        start = earliest
    if start > end:
        start = end
    return start, end


def classify_data_state(metric_date: date, today: date, fresh_days: int) -> str:
    if metric_date >= today - timedelta(days=fresh_days):
        return "fresh"
    return "final"


def validate_manual_range(start: date, end: date, today: date, max_days: int, retention_days: int) -> None:
    if end > today - timedelta(days=1):
        raise ValueError("A data final precisa ser anterior a hoje. O dia corrente ainda está aberto.")
    if start > end:
        raise ValueError("A data inicial não pode ser posterior à data final.")
    if (end - start).days + 1 > max_days:
        raise ValueError(f"O intervalo manual máximo é de {max_days} dias. Divida a coleta em partes.")
    earliest = (today - timedelta(days=1)) - timedelta(days=retention_days - 1)
    if start < earliest:
        raise ValueError("O Search Console não guarda esse período tão antigo.")


DIMENSION_GROUPS: dict[str, list[str]] = {
    "date": ["date"],
    "page": ["date", "page"],
    "query": ["date", "query"],
    "country": ["date", "country"],
    "device": ["date", "device"],
    "page_query": ["date", "page", "query"],
    "page_country": ["date", "page", "country"],
    "page_device": ["date", "page", "device"],
    "query_country": ["date", "query", "country"],
    "query_device": ["date", "query", "device"],
}


def resolve_dimension_group(group: str, country: str | None, device: str | None) -> str:
    if country and device and group in {"date", "page", "query"}:
        raise ValueError("Filtre por país ou por dispositivo em cada consulta. O corte cruzado dos dois não é coletado.")
    if group == "date" and country:
        return "country"
    if group == "date" and device:
        return "device"
    if group == "page" and country:
        return "page_country"
    if group == "page" and device:
        return "page_device"
    if group == "query" and country:
        return "query_country"
    if group == "query" and device:
        return "query_device"
    if group not in DIMENSION_GROUPS:
        raise ValueError("Agrupamento desconhecido.")
    return group


def backoff_seconds(failed_attempt: int, base: float, cap: float, retry_after: str | None) -> float:
    if retry_after:
        try:
            parsed = float(retry_after)
            if parsed >= 0:
                return min(parsed, cap)
        except ValueError:
            pass
    return min(base * (2 ** (failed_attempt - 1)), cap)

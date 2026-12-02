"""Small shared checks for the API adapters' data contracts."""

from collections.abc import Callable


def format_error(site: str, detail: str) -> RuntimeError:
    return RuntimeError(f"{site}: {detail}; site data format may have changed")


def require_job_list(site: str, payload: object, key: str) -> list:
    if not isinstance(payload, dict):
        raise format_error(site, "response must be a JSON object")
    if key not in payload:
        raise format_error(site, f"response missing field '{key}'")
    if not isinstance(payload[key], list):
        raise format_error(site, f"response field '{key}' must be a list")
    return payload[key]


def has_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def valid_job_entities(
    site: str,
    entities: list,
    find_issues: Callable[[dict], list[str]],
) -> list[dict]:
    """Check all entities before keyword filtering or detail fetches.

    Empty lists are valid. Tolerate isolated bad cards, but fail if a strict
    majority is malformed. Count schema failures, not keyword mismatches.
    """
    valid: list[dict] = []
    issues: set[str] = set()
    for entity in entities:
        entity_issues = (
            find_issues(entity) if isinstance(entity, dict) else ["job must be an object"]
        )
        if entity_issues:
            issues.update(entity_issues)
        else:
            valid.append(entity)

    invalid_count = len(entities) - len(valid)
    if invalid_count * 2 > len(entities):
        raise format_error(
            site,
            f"{invalid_count}/{len(entities)} jobs have missing or invalid fields: "
            + ", ".join(sorted(issues)),
        )
    return valid

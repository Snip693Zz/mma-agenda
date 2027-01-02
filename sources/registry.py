"""Trusted application source registry.

Only connectors and source identifiers backed by production code are declared
here. Synthetic identifiers used by tests are deliberately not promoted to
application trust grants.
"""
from functools import lru_cache

from sources.common.registry import SourceDeclaration, SourceDefinition, SourceRegistry
from sources.ufcalendar.adapter import API
from sources.ufcalendar.persistence import (
    CONNECTOR_VERSION,
    ORGANIZATIONS,
    SOURCE_ID,
    SOURCE_KIND,
)

_UFCALENDAR_CANONICAL_FIELDS = (
    "event.title",
    "event.date",
    "fight.discipline",
    "fight.opponents",
    "fight.weight_class",
    "fight.rounds",
    "fight.order",
    "fight.status",
    "fighter.identity_redirect",
)


@lru_cache(maxsize=1)
def get_source_registry() -> SourceRegistry:
    """Return the immutable-by-contract registry for implemented connectors.

    UFCalendar is registered as secondary for the explicitly supported UFC/PFL
    pilot scope. No official source is registered until its real application
    source_id and organization-scoped connector contract are present in code.
    """
    return SourceRegistry(
        [
            SourceDefinition(
                SOURCE_ID,
                SOURCE_KIND,
                {
                    organization: _UFCALENDAR_CANONICAL_FIELDS
                    for organization in ORGANIZATIONS
                },
            ),
        ],
        declarations=[
            SourceDeclaration(
                SOURCE_ID,
                "UFCalendar",
                CONNECTOR_VERSION,
                "rest_api",
                API,
            ),
        ],
    )


__all__ = ["get_source_registry"]

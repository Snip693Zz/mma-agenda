"""Trusted application source registry.

Only connectors and source identifiers backed by production code are declared
here. Synthetic identifiers used by tests are deliberately not promoted to
application trust grants.
"""
from functools import lru_cache

from sources.common.registry import SourceDeclaration, SourceDefinition, SourceRegistry
from sources.ufcalendar.adapter import API
from sources.ufc.adapter import (
    CONNECTOR_VERSION as UFC_CONNECTOR_VERSION,
    REFERENCE_URL as UFC_REFERENCE_URL,
    SOURCE_ID as UFC_SOURCE_ID,
    SOURCE_KIND as UFC_SOURCE_KIND,
)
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

    UFCalendar remains secondary for its UFC/PFL pilot scope. UFC.com is
    official only for UFC event title, date and venue; this grant does not
    confer authority over cards, fights or fighter identities.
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
            SourceDefinition(
                UFC_SOURCE_ID,
                UFC_SOURCE_KIND,
                {"UFC": ("event.title", "event.date", "event.venue")},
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
            SourceDeclaration(
                UFC_SOURCE_ID,
                "UFC.com",
                UFC_CONNECTOR_VERSION,
                "html_parse",
                UFC_REFERENCE_URL,
            ),
        ],
    )


__all__ = ["get_source_registry"]

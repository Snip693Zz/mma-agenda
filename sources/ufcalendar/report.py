'''Construction du rapport : rapprochement par refine() (inchangé), puis sections propres au pilote.'''
from . import adapter
from collector.multisource_resolver import resolve_observations

NOTICE = ('Pilote exploratoire en rapport seul. Données secondaires UFCalendar ; aucune écriture Supabase, aucune publication, '
          'aucune valeur retenue automatiquement. Un new_candidate est uniquement une proposition calculée dans ce rapport, '
          'y compris pour UFC/PFL, et ne crée ni ne modifie une donnée persistée. La discipline est conservée séparément au '
          'niveau événement et combat ; les disciplines non-MMA et inconnues ne sont pas comparées à la base historique MMA. '
          'Les réponses réelles du fournisseur restent à valider par le pilote.')


def build_report(*, observations, rejected, orgs, duplicates, changes, merges, skipped_changes, entity_relation_observations, entity_relation_skipped, relation_collection_id, cards, state, baseline, today, since, calls, call_cap, observed_at=None):
    from collector.v2 import folded, refine
    raw = {'as_of': today, 'sources': [{'org': None, 'url': adapter.API + '/v1/events', 'status': 'observations_found' if observations else 'needs_adapter_or_review',
                                         'pages_read': state['pages']['events'], 'errors': [e for e in state['errors'] if e['path'] == '/v1/events'], 'coverage': 'partial'}],
           'candidates': observations, 'review': []}
    report = refine(raw, baseline)
    # Résolution des relations dans le moteur commun, en simulation pure.
    relation_resolution = resolve_observations([], entity_relation_observations)
    # Les champs sont produits uniquement à partir des valeurs réellement
    # présentes dans les événements et cartes déjà collectés par ce pilote.
    field_observations = (
        adapter.build_field_observations(observations, cards, relation_collection_id, observed_at)
        if observed_at else []
    )
    field_collections = []
    field_paths = sorted({item['field_path'] for item in field_observations})
    organizations = sorted({item['organization_scope'] for item in field_observations})
    for item in field_observations:
        evidence = item['evidence']
        field_collections.append({
            'collection_id': item['collection_id'],
            'source_id': item['source_id'],
            'source_kind': item['source_kind'],
            'connector_version': 'ufcalendar-rest',
            'scope': {
                'organizations': [item['organization_scope']],
                'entity_types': [item['entity_type']],
                'fields_requested': [item['field_path']],
            },
            'field_coverage': {
                item['entity_type']: {
                    item['field_path']: {
                        'state': 'returned',
                        'basis': 'response_payload',
                        'evidence': {
                            'kind': 'response_payload',
                            'reference': evidence['reference'],
                            'locator': evidence['locator'],
                        },
                    },
                },
            },
            'status': 'success',
            'coverage': 'partial',
        })
    source_registry = {
        'ufcalendar_rest': {
            'kind': 'secondary',
            'organizations': organizations,
            'fields': field_paths,
        },
    }
    eligible_sources = {
        field_path: {
            organization.casefold(): ['ufcalendar_rest']
            for organization in organizations
        }
        for field_path in field_paths
    }
    field_resolution = resolve_observations(
        field_collections, field_observations,
        eligible_sources=eligible_sources,
        source_registry=source_registry,
    )
    resolved_relations = {
        item.get('observation_id'): item
        for item in relation_resolution['relations']
        if item.get('observation_id')
    }
    def with_relation_resolution(relation):
        return {
            **relation,
            'resolution': resolved_relations.get(relation.get('observation_id')),
        }
    by_id = {b['id']: b for b in baseline if isinstance(b, dict) and 'id' in b}
    comparisons = {}
    relations_by_event = {}
    for relation in entity_relation_observations:
        event_id = (relation.get('parent_external_ids') or {}).get('event')
        if event_id:
            relations_by_event.setdefault(str(event_id), []).append(relation)
    field_event_by_observation_id = {}
    for observation in field_observations:
        parent = observation.get('parent_external_ids') or {}
        event_id = parent.get('event')
        if event_id is None and observation.get('entity_type') == 'event':
            event_id = observation.get('external_id')
        if event_id is not None:
            field_event_by_observation_id[observation.get('observation_id')] = str(event_id)
    fields_by_event = {}
    for field in field_resolution['fields']:
        selected = field.get('selected_observations') or []
        for selected_observation in selected:
            event_id = field_event_by_observation_id.get(selected_observation.get('observation_id'))
            if event_id is not None:
                fields_by_event.setdefault(event_id, []).append(field)
    for group in report['events']:
        ids = sorted({str(o['provider_event_id']) for o in group['observations'] if 'provider_event_id' in o})
        group['ufcalendar_field_resolution'] = [
            field
            for event_id in ids
            for field in fields_by_event.get(event_id, [])
        ]
        group['ufcalendar_entity_relations'] = [
            with_relation_resolution(relation)
            for event_id in ids
            for relation in relations_by_event.get(event_id, [])
        ]
        group['provider_event_ids'] = ids
        group['provider_statuses'] = sorted({str(o.get('provider_status')) for o in group['observations']})
        group['provider_event_disciplines'] = sorted({o.get('discipline') or 'unknown' for o in group['observations']})
        group['ufcalendar_changes'] = [changes[i] for i in ids if i in changes]
        if group['proposal'] == 'new_candidate':
            group['proposal_scope'] = 'report_only_secondary_candidate'
            same_title = [b['id'] for b in baseline if b.get('org') == group['org'] and folded(b.get('title')) == folded(group['display_title']) and b.get('date') != group['date']]
            if same_title:
                group['possible_reschedule_of'] = same_title
                group['note'] = 'Même titre qu un événement connu à une autre date : à examiner comme changement de date, pas comme nouvel événement.'
        for i in ids:
            if i in cards:
                old = by_id.get(group['existing_ids'][0]) if len(group['existing_ids']) == 1 else None
                comparisons[i] = adapter.compare_card(cards[i]['bouts'], old, folded)
    report.update({'pilot': 'ufcalendar_rest', 'notice': NOTICE, 'source_kind': 'secondary', 'database_writes': False, 'automatic_publication': False})
    report['ufcalendar'] = {
        'since': since, 'calls_made': len(calls), 'call_cap': call_cap, 'calls': calls,
        'cap_note': 'Plafond local par exécution ; ce n est pas une limite globale du quota mensuel de la clé.',
        'errors': state['errors'], 'truncated': state['truncated'], 'cards_not_fetched': state['not_fetched'],
        'relation_collection_id': relation_collection_id,
        'entity_relation_observations': entity_relation_observations,
        'entity_relation_resolution': relation_resolution,
        'entity_relation_skipped': entity_relation_skipped,
        'field_observations': field_observations,
        'field_resolution': field_resolution,
        'field_collections_count': len(field_collections),
        'organizations_seen': orgs, 'events_rejected': rejected, 'duplicate_events_dropped': duplicates,
        'changes_skipped': skipped_changes, 'fighter_merges': merges, 'status_conflicts': [],
        'discipline_policy': {'event_and_fight_separate': True, 'unknown_never_inferred_as_mma': True,
                              'mma_baseline_comparison_only': True, 'other_disciplines_preserved_in_report': True},
        'cards': {i: {**c, 'comparison': comparisons.get(i)} for i, c in cards.items()},
        'unresolved': [u for c in cards.values() for u in c['unresolved']],
        'discipline_unresolved': [u for c in cards.values() for u in c.get('discipline_unresolved', [])],
    }
    return report

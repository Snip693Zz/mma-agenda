'''Construction du rapport : rapprochement par refine() (inchangé), puis sections propres au pilote.'''
from . import adapter
from collector.multisource_resolver import resolve_observations
from .persistence import build_source_batch, normalize_resolver_observations, resolver_context_from_registry
from sources.registry import get_source_registry

NOTICE = ('Pilote exploratoire en rapport seul. Données secondaires UFCalendar ; aucune écriture Supabase, aucune publication, '
          'aucune valeur retenue automatiquement. Un new_candidate est uniquement une proposition calculée dans ce rapport, '
          'y compris pour UFC/PFL, et ne crée ni ne modifie une donnée persistée. La discipline est conservée séparément au '
          'niveau événement et combat ; les disciplines non-MMA et inconnues ne sont pas comparées à la base historique MMA. '
          'Les réponses réelles du fournisseur restent à valider par le pilote.')


def build_report(*, observations, rejected, orgs, duplicates, changes, merges, skipped_changes, entity_relation_observations, entity_relation_skipped, relation_collection_id, cards, state, baseline, today, since, calls, call_cap, observed_at=None, collection_started_at=None, identity_link_rows=(), source_lineage_rows=()):
    from collector.v2 import folded, refine
    raw = {'as_of': today, 'sources': [{'org': None, 'url': adapter.API + '/v1/events', 'status': 'observations_found' if observations else 'needs_adapter_or_review',
                                         'pages_read': state['pages']['events'], 'errors': [e for e in state['errors'] if e['path'] == '/v1/events'], 'coverage': 'partial'}],
           'candidates': observations, 'review': []}
    report = refine(raw, baseline)
    # Les relations et les champs partagent le même registre de collecte ; les deux
    # résolutions restent des simulations indépendantes et sans effet de bord.
    # Les champs sont produits uniquement à partir des valeurs réellement
    # présentes dans les événements et cartes déjà collectés par ce pilote.
    field_observations = (
        adapter.build_field_observations(observations, cards, relation_collection_id, observed_at)
        if observed_at else []
    )
    requested_fields_by_entity = {
        'event': ('event.title', 'event.date', 'event.sport'),
        'fight': (
            'fight.sport', 'fight.fighter_a.name', 'fight.fighter_b.name',
            'fight.weight_class', 'fight.scheduled_rounds', 'fight.order',
            'fight.section', 'fight.status',
        ),
    }
    field_paths = sorted({item['field_path'] for item in field_observations})
    requested_field_paths = [
        field_path
        for paths in requested_fields_by_entity.values()
        for field_path in paths
    ]
    all_observations = list(field_observations) + list(entity_relation_observations or [])
    organizations = sorted({item['organization_scope'] for item in all_observations if isinstance(item, dict) and isinstance(item.get('organization_scope'), str) and item['organization_scope'].strip()})
    # The scope describes what the connector attempted to collect, not only
    # the entity types for which it happened to receive usable values.
    entity_types = sorted(set(requested_fields_by_entity) | ({'fighter'} if entity_relation_observations else set()))
    field_coverage = {
        entity_type: {
            field_path: {
                'state': 'unknown',
                'basis': 'unknown',
                'evidence': None,
                'limitation': (
                    'Aucune valeur exploitable observée pour ce champ dans '
                    'cette collecte partielle ; cela ne démontre pas que la '
                    'source ne fournit pas le champ.'
                ),
            }
            for field_path in paths
        }
        for entity_type, paths in requested_fields_by_entity.items()
    }
    for item in field_observations:
        evidence = item['evidence']
        field_coverage[item['entity_type']][item['field_path']] = {
            'state': 'returned',
            'basis': 'response_payload',
            'evidence': {
                'kind': 'response_payload',
                'reference': evidence['reference'],
                'locator': evidence['locator'],
            },
            'limitation': (
                'Au moins une valeur a été observée dans la réponse ; '
                'la couverture de tous les enregistrements du périmètre '
                'n’est pas démontrée.'
            ),
        }
    for item in entity_relation_observations or []:
        if not isinstance(item, dict): continue
        entity_type, field_path = item.get('entity_type'), item.get('field_path')
        if not isinstance(entity_type, str) or not isinstance(field_path, str): continue
        evidence = item.get('evidence') or {}
        field_coverage.setdefault(entity_type, {})[field_path] = {
            'state': 'returned', 'basis': 'response_payload',
            'evidence': {'kind': 'response_payload', 'reference': evidence.get('reference'), 'locator': evidence.get('locator')},
            'limitation': 'Relation observée dans le flux fournisseur ; elle ne prouve aucune fusion d’identité locale.',
        }
    requested_field_paths = sorted(set(requested_field_paths) | {item.get('field_path') for item in (entity_relation_observations or []) if isinstance(item, dict) and isinstance(item.get('field_path'), str)})
    field_collections = []
    # Une exécution du pilote (state['status']) laisse toujours une trace, même vide ou en échec.
    status = state.get('status')
    if all_observations or status:
        observation_times = sorted(item.get('observed_at') for item in all_observations if isinstance(item, dict) and isinstance(item.get('observed_at'), str))
        collection_finished_at = observed_at or (observation_times[-1] if observation_times else None)
        collection_started_at_value = collection_started_at or (observation_times[0] if observation_times else collection_finished_at)
        fight_records = sum(
            len(card.get('bouts', [])) for card in cards.values()
            if isinstance(card, dict)
        )
        received_records = len(observations) + len(rejected) + fight_records + len(entity_relation_observations or [])
        retained_records = len(observations) + fight_records + len(entity_relation_observations or [])
        incomplete_run = bool(
            state.get('errors') or state.get('fatal')
            or state.get('not_fetched') or state.get('truncated')
        )
        field_collections.append({
            'contract_version': '1.0-draft',
            'collection_id': relation_collection_id,
            'source_id': 'ufcalendar_rest',
            'source_kind': 'secondary',
            'connector_version': 'ufcalendar-rest',
            'scope': {
                'organizations': organizations,
                'entity_types': entity_types,
                'fields_requested': requested_field_paths,
                'since': since,
                'as_of': today,
            },
            'field_coverage': field_coverage,
            'started_at': collection_started_at_value,
            'finished_at': collection_finished_at,
            'status': ({'complete': 'success', 'empty': 'success', 'partial': 'partial', 'failed': 'failed'}[status]
                       if status else 'partial' if incomplete_run else 'success'),
            # Jamais « complete » : le périmètre se limite aux événements à venir UFC et PFL.
            'coverage': 'unknown' if status == 'failed' else 'partial',
            'coverage_note': (
                'Le pilote ne collecte que les événements à venir et les cartes UFC et PFL ; '
                'une valeur retournée ne prouve pas l’exhaustivité du champ.'
            ),
            'counters': {
                'received': received_records,
                'parsed': received_records,
                'retained': retained_records,
                'rejected': len(rejected),
                'field_observations': len(field_observations),
                'entity_relation_observations': len(entity_relation_observations or []),
                'observations': len(all_observations),
            },
            'pagination': {
                'pages_read': dict(state.get('pages') or {}),
                'truncated': list(state.get('truncated') or []),
                'not_fetched': len(state.get('not_fetched') or []),
            },
            'errors': list(state.get('errors') or []),
            'warnings': [],
            **({'metadata': {'collection_status': status, 'feeds': state.get('feeds'), 'card_states': state.get('card_states')}}
               if status else {}),
        })
    # Préparation du contrat canonique et du lot RPC : cette étape est pure.
    # Aucun client Supabase n'est construit et aucune RPC n'est appelée ici.
    source_batch_preview = None
    canonical_projection = None
    canonicalization = {
        'status': 'not_prepared',
        'observation_count': 0,
        'unmapped': [],
        'unmapped_field_coverage': [],
    }
    if field_collections:
        canonical = adapter.canonicalize_field_observations(
            field_collections[0], all_observations
        )
        canonical_projection = canonical
        source_batch_preview = build_source_batch(
            canonical['collection'], canonical['observations']
        )
        canonicalization = {
            'status': 'prepared',
            'observation_count': len(canonical['observations']),
            'unmapped': canonical['unmapped'],
            'unmapped_field_coverage': canonical['collection'].get(
                'unmapped_field_coverage', []
            ),
            'warnings': canonical['collection'].get('warnings', []),
        }

    # Le registre applicatif est l'unique autorité pour les sources et les champs.
    # Le résolveur travaille sur la projection canonique, jamais sur les libellés bruts.
    source_registry = get_source_registry()
    policy = source_registry.resolver_policy()
    resolver_context = resolver_context_from_registry(identity_link_rows, source_lineage_rows)
    resolver_collections = []
    resolver_observations = []
    registry_validation = {"valid": True, "issues": []}
    if canonical_projection is not None:
        resolver_collections = [canonical_projection["collection"]]
        canonical_observations = canonical_projection["observations"]
        resolver_observations = [
            item for item in canonical_observations
            if item.get("observation_kind") != "entity_relation"
        ]
        if canonical_observations:
            registry_validation = source_registry.validate_collection(
                resolver_collections[0], canonical_observations
            )
            if not registry_validation["valid"]:
                reasons = sorted({
                    issue.get("reason", "SOURCE_REGISTRY_VALIDATION_FAILED")
                    for issue in registry_validation["issues"]
                })
                raise ValueError(
                    "La projection UFCalendar a été refusée par le registre applicatif : "
                    + ", ".join(reasons)
                )
    canonicalization["registry_validation"] = registry_validation
    field_resolution = resolve_observations(
        resolver_collections, normalize_resolver_observations(resolver_observations),
        source_relationships=resolver_context['source_relationships'],
        identity_registry=resolver_context['identity_registry'],
        eligible_sources=policy['eligible_sources'],
        source_registry=policy['source_registry'],
    )
    relation_resolution = resolve_observations(
        field_collections, normalize_resolver_observations(entity_relation_observations or []),
        source_relationships=resolver_context['source_relationships'],
        identity_registry=resolver_context['identity_registry'],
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
    for observation in resolver_observations:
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
    canonical_observations = (
        source_batch_preview.get('observations', [])
        if isinstance(source_batch_preview, dict) else []
    )
    fight_records = sum(
        len(card.get('bouts', [])) for card in cards.values()
        if isinstance(card, dict)
    )
    fight_field_observations = sum(
        item.get('entity_type') == 'fight'
        for item in field_observations if isinstance(item, dict)
    )
    canonical_fight_observations = sum(
        item.get('entity_type') == 'fight'
        for item in canonical_observations if isinstance(item, dict)
    )
    unmapped_observations = sum(
        isinstance(item, dict) and isinstance(item.get('observation_id'), str)
        for item in canonicalization.get('unmapped', [])
    )
    preserved_fighter_ids = sum(
        sum(
            isinstance(fighter, dict) and isinstance(fighter.get('external_id'), str)
            and bool(fighter['external_id'].strip())
            for fighter in extra.get('provider_fighter_external_ids', [])
        )
        for extra in (item.get('extra') or {} for item in canonical_observations if isinstance(item, dict))
        if isinstance(extra, dict)
    )
    ufcalendar_summary = {
        'event_records': len(observations),
        'cards_fetched': len(cards),
        'cards_not_fetched': len(state.get('not_fetched') or []),
        'fight_records': fight_records,
        'field_observations': len(field_observations),
        'fight_field_observations': fight_field_observations,
        'canonical_observations': len(canonical_observations),
        'canonical_fight_observations': canonical_fight_observations,
        'unmapped_observations': unmapped_observations,
        'provider_fighter_external_ids_preserved': preserved_fighter_ids,
        'legacy_v2_bout_observations': len(report.get('bout_observations') or []),
    }
    report.update({'pilot': 'ufcalendar_rest', 'notice': NOTICE, 'source_kind': 'secondary', 'database_writes': False, 'automatic_publication': False})
    report['ufcalendar'] = {
        'since': since, 'calls_made': len(calls), 'call_cap': call_cap, 'calls': calls,
        'cap_note': 'Plafond local par exécution ; ce n est pas une limite globale du quota mensuel de la clé.',
        'collection_status': status, 'feeds': state.get('feeds'), 'card_states': state.get('card_states'), 'quota': state.get('quota'),
        'errors': state['errors'], 'truncated': state['truncated'], 'cards_not_fetched': state['not_fetched'],
        'relation_collection_id': relation_collection_id,
        'entity_relation_observations': entity_relation_observations,
        'entity_relation_resolution': relation_resolution,
        'entity_relation_skipped': entity_relation_skipped,
        'field_observations': field_observations,
        'persistence_observations': all_observations,
        'field_collections': field_collections,
        'summary': ufcalendar_summary,
        'field_resolution': field_resolution,
        'field_collections_count': len(field_collections),
        'canonicalization': canonicalization,
        'source_batch_preview': source_batch_preview,
        'source_batch_ready': source_batch_preview is not None,
        'organizations_seen': orgs, 'events_rejected': rejected, 'duplicate_events_dropped': duplicates,
        'changes_skipped': skipped_changes, 'fighter_merges': merges, 'status_conflicts': [],
        'discipline_policy': {'event_and_fight_separate': True, 'unknown_never_inferred_as_mma': True,
                              'mma_baseline_comparison_only': True, 'other_disciplines_preserved_in_report': True},
        'cards': {i: {**c, 'comparison': comparisons.get(i)} for i, c in cards.items()},
        'unresolved': [u for c in cards.values() for u in c['unresolved']],
        'discipline_unresolved': [u for c in cards.values() for u in c.get('discipline_unresolved', [])],
    }
    return report

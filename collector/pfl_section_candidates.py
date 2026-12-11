"""Offline section candidates only; never validates an event or publishes data."""
import re
from collections import Counter
try:
    from .pfl_card_structure import Tree, extract_pairs
except ImportError:
    from pfl_card_structure import Tree, extract_pairs


class TextTree(Tree):
    def handle_data(self, data):
        node = self.stack[-1]
        node.text = getattr(node, 'text', '') + data


def heading_text(node):
    if node.tag in ('a', 'script', 'style'):
        return ''
    return ' '.join([getattr(node, 'text', '')] + [heading_text(c) for c in node.children])


def diagnose_sections(html, source_url):
    structural = extract_pairs(html, source_url)
    result = dict(status='review_required', diagnostic_only=True,
                  automatic_publication=False, database_writes=False,
                  event_identity_validated=False, source_url=source_url, rows=[])
    if structural['status'] != 'candidate_pairs':
        result['reason'] = structural['reason']
        return result
    tree = TextTree(html)
    components = [n for n in tree.root.walk() if n.attrs.get('id') == 'fight_card_component']
    if len(components) != 1:
        result['reason'] = 'missing_ambiguous_or_incomplete_component'
        return result
    component = components[0]
    ids = Counter(n.attrs['id'] for n in component.walk() if n.attrs.get('id'))

    def visit(parent):
        current, evidence = 'unassigned', None
        for node in parent.children:
            classes = (node.attrs.get('class') or '').split()
            if 'matchupRow' in classes:
                result['rows'].append(dict(row_index=len(result['rows']), row_id=node.attrs.get('id'),
                                           section=current, evidence=evidence))
                continue
            if re.fullmatch(r'h[1-6]', node.tag):
                text = ' '.join(heading_text(node).split())
                main = bool(re.search(r'\bmain\s+card\b', text, re.I))
                early = bool(re.search(r'\b(?:early\s+card|prelims?|preliminary\s+card)\b', text, re.I))
                identifier = node.attrs.get('id')
                duplicate_id = bool(identifier and ids[identifier] > 1)
                conflict = ((identifier == 'main-tab' and early) or
                            (identifier == 'prelim-tab' and main) or
                            duplicate_id)
                current = ('main_card' if main else 'early_card') if main != early and not conflict else 'unassigned'
                evidence = dict(id=identifier, text=text) if current != 'unassigned' else None
            else:
                visit(node)

    visit(component)
    result['counts'] = dict(Counter(row['section'] for row in result['rows']))
    result['reason'] = 'candidate_sections_only_identity_not_validated'
    return result



def extract_section_assignments(html, source_url):
    """Classifie chaque ligne de combat à partir d'un intitulé officiel non ambigu.

    L'ordre du DOM est conservé. Aucune section n'est déduite du seul ordre des
    combats ; les lignes sans titre explicite restent non affectées.
    """
    structural = extract_pairs(html, source_url)
    result = {
        'status': 'unassigned',
        'source_url': source_url,
        'rows': [],
        'counts': {},
        'complete': False,
        'reason': '',
    }
    if structural.get('status') != 'candidate_pairs':
        result['reason'] = structural.get('reason') or 'card_structure_unverified'
        return result
    if structural.get('duplicate_rows', 0):
        result['reason'] = 'duplicate_rows_make_section_mapping_ambiguous'
        return result

    tree = TextTree(html)
    if tree.malformed or len(tree.stack) != 1:
        result['reason'] = 'malformed_or_incomplete_html'
        return result
    components = [n for n in tree.root.walk() if n.attrs.get('id') == 'fight_card_component']
    if len(components) != 1:
        result['reason'] = 'missing_ambiguous_or_incomplete_component'
        return result
    component = components[0]
    ids = Counter(n.attrs['id'] for n in component.walk() if n.attrs.get('id'))
    id_sections = {
        'main-tab': 'main_card',
        'prelim-tab': 'early_card',
        'early-tab': 'early_card',
        'preliminary-tab': 'early_card',
    }

    def classify_heading(node):
        identifier = node.attrs.get('id')
        if identifier and ids[identifier] > 1:
            return 'unassigned', None
        text = ' '.join(heading_text(node).split())
        normalized = text.casefold()
        main = bool(re.search(r'\bmain\s+card\b|\bcarte\s+principale\b', normalized))
        early = bool(re.search(
            r'\b(?:early\s+card|prelims?|preliminary\s+card)\b|\bcarte\s+préliminaire\b|\bcarte\s+preliminaire\b',
            normalized,
        ))
        explicit = 'main_card' if main and not early else 'early_card' if early and not main else None
        hint = id_sections.get(identifier)
        if main and early:
            return 'unassigned', None
        if hint and explicit and hint != explicit:
            return 'unassigned', None
        section = explicit or hint
        if not section:
            return 'unassigned', None
        return section, {'id': identifier, 'text': text, 'method': 'official_heading_or_tab_id'}

    def visit(parent, inherited_section='unassigned', inherited_evidence=None):
        # A heading governs subsequent rows inside its own container, but must
        # not leak into sibling containers outside that scope.
        current, evidence = inherited_section, inherited_evidence
        for node in parent.children:
            if 'matchupRow' in (node.attrs.get('class') or '').split():
                result['rows'].append({
                    'row_index': len(result['rows']),
                    'row_id': node.attrs.get('id'),
                    'section': current,
                    'evidence': evidence,
                })
                continue
            if re.fullmatch(r'h[1-6]', node.tag):
                current, evidence = classify_heading(node)
            else:
                visit(node, current, evidence)

    visit(component)
    result['counts'] = dict(Counter(row['section'] for row in result['rows']))
    if len(result['rows']) != structural.get('row_count'):
        result['reason'] = 'section_rows_do_not_match_structured_fight_rows'
        result['rows'] = []
        result['counts'] = {}
        return result
    if result['rows'] and all(row['section'] != 'unassigned' for row in result['rows']):
        result.update(status='sections_detected', complete=True, reason='')
    else:
        result['status'] = 'partial_sections' if any(row['section'] != 'unassigned' for row in result['rows']) else 'unassigned'
        result['reason'] = 'one_or_more_rows_have_no_unambiguous_section_heading'
    return result

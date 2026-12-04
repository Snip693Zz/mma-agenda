"""Rafraichissement des cartes PFL depuis les communiques officiels (simulation).

Lit la liste des articles pflmma.com/news, repere les communiques de carte,
les rattache a un evenement PFL a venir, lance le parseur puis le planificateur
et ecrit un rapport. Aucune ecriture en base, aucune publication.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import http.client
import json
import os
import re
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

try:
    from .pfl_card_refresh import plan_refresh
    from .pfl_press_release import PFL_HOSTS, parse_full_card, validate_news_url
except ImportError:
    from pfl_card_refresh import plan_refresh
    from pfl_press_release import PFL_HOSTS, parse_full_card, validate_news_url

LISTING_URL = 'https://pflmma.com/news'
AGENT = 'mma-agenda/1.0 (+https://github.com/Snip693Zz/mma-agenda)'
MAX_BYTES = 5_000_000
MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
          'September', 'October', 'November', 'December']
BLOCK = {'p', 'div', 'br', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'section', 'article', 'tr'}
SKIP = {'script', 'style', 'noscript', 'template'}
LINK_RE = re.compile(r'href=["\'](?:https://(?:www\.)?pflmma\.com)?(/news/[a-z0-9-]+)/?["\']', re.IGNORECASE)
CARD_MARK = re.compile(r'Completed\s+\**\s*PFL')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.skip += 1
        elif tag in ('strong', 'b'):
            self.parts.append('**')
        elif tag in ('em', 'i'):
            self.parts.append('*')
        elif tag in BLOCK:
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in ('strong', 'b'):
            self.parts.append('**')
        elif tag in ('em', 'i'):
            self.parts.append('*')
        elif tag in BLOCK:
            self.parts.append('\n')

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    extractor = TextExtractor()
    extractor.feed(html)
    text = ''.join(extractor.parts).replace('\xa0', ' ')
    lines = [re.sub(r'[ \t]+', ' ', line).strip() for line in text.splitlines()]
    return '\n'.join(line for line in lines if line)


def fetch_html(url: str, opener=None) -> str:
    """Page PFL officielle en HTTPS, sans redirection ni contenu non HTML."""
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.hostname not in PFL_HOSTS or parsed.query or parsed.fragment:
        raise ValueError('Source PFL non autorisee')
    request = Request(url, headers={'User-Agent': AGENT, 'Accept': 'text/html', 'Accept-Encoding': 'identity'})
    with (opener or build_opener(NoRedirect())).open(request, timeout=30) as response:
        if response.status != 200:
            raise ValueError('Reponse PFL non valide')
        if response.headers.get_content_type() not in ('text/html', 'application/xhtml+xml'):
            raise ValueError('Contenu non HTML')
        raw = response.read(MAX_BYTES + 1)
        if not raw or len(raw) > MAX_BYTES:
            raise ValueError('Taille de source invalide')
        return raw.decode(response.headers.get_content_charset() or 'utf-8', errors='replace')


def extract_news_links(html: str, hint: str = 'card') -> list[str]:
    links: list[str] = []
    for path in LINK_RE.findall(html or ''):
        url = 'https://pflmma.com' + path
        try:
            validate_news_url(url)
        except ValueError:
            continue
        if hint in path and url not in links:
            links.append(url)
    return links


def match_events(text: str, url: str, events: list[dict]) -> list[dict]:
    slug = urlsplit(url).path.rstrip('/').rsplit('/', 1)[-1]
    matches = []
    for event in events:
        try:
            day = dt.date.fromisoformat(event['event_date'])
        except (KeyError, ValueError, TypeError):
            continue
        date_text = re.compile(r'\b%s\s+%d\b' % (MONTHS[day.month - 1], day.day))
        if slug.startswith(event['id'] + '-') and date_text.search(text):
            matches.append(event)
    return matches


def load_pfl_events(client, today: str) -> list[dict]:
    rows = client.table('events').select('id,title,event_date').eq('org', 'PFL').gte('event_date', today).execute().data
    if not isinstance(rows, list):
        raise ValueError('Reponse Supabase invalide')
    return rows


def load_cards(client, event_id: str) -> list[dict]:
    cards = client.table('event_cards').select('event_id,position,start_at,is_active').eq('event_id', event_id).execute().data
    fights = client.table('fights').select('event_id,card_position,position,fighter_a,fighter_b').eq('event_id', event_id).execute().data
    if not isinstance(cards, list) or not isinstance(fights, list):
        raise ValueError('Reponse Supabase invalide')
    return [{
        'position': c['position'], 'start_at': c.get('start_at'), 'is_active': bool(c.get('is_active')),
        'fights': [f for f in fights if f['card_position'] == c['position']],
    } for c in cards]


def run_refresh(client, fetcher=fetch_html, today: str | None = None, limit: int = 10, pause=time.sleep) -> dict:
    if not 1 <= limit <= 30:
        raise ValueError('Limite invalide')
    today = today or dt.date.today().isoformat()
    events = load_pfl_events(client, today)
    listing = fetcher(LISTING_URL)
    links = extract_news_links(listing)[:limit]
    items: list[dict] = []
    errors: list[dict] = []
    for index, url in enumerate(links):
        if index:
            pause(1)
        try:
            text = html_to_text(fetcher(url))
        except (HTTPError, URLError, ValueError, http.client.HTTPException, TimeoutError, OSError) as error:
            errors.append({'source_url': url, 'reason': str(error)[:300]})
            continue
        if not CARD_MARK.search(text):
            if 'full-card-confirmed' in url:
                items.append({'source_url': url, 'status': 'unrecognized_card_release',
                              'reason': 'no_card_section_marker'})
            else:
                items.append({'source_url': url, 'status': 'not_a_card_release'})
            continue
        matches = match_events(text, url, events)
        if len(matches) != 1:
            items.append({'source_url': url, 'status': 'blocked', 'reason': f'event_match_{len(matches)}'})
            continue
        event = matches[0]
        parsed = parse_full_card(text, url)
        plan = plan_refresh(parsed, event['id'], event['event_date'], load_cards(client, event['id']))
        items.append({
            'source_url': url, 'status': plan['status'], 'reason': plan['reason'], 'event_id': event['id'],
            'source_sha256': hashlib.sha256(text.encode('utf-8')).hexdigest(),
            'parser_status': parsed['status'], 'plan': plan,
        })
    counts: dict[str, int] = {}
    for item in items:
        counts[item['status']] = counts.get(item['status'], 0) + 1
    return {
        'schema_version': 1, 'mode': 'pfl_news_refresh_simulation', 'as_of': today,
        'database_writes': False, 'automatic_publication': False,
        'listing_url': LISTING_URL, 'links_examined': len(links),
        'items': items, 'errors': errors,
        'summary': {'by_status': counts, 'fetch_errors': len(errors)},
    }


def supabase_client():
    from supabase import create_client

    url, key = os.environ.get('SUPABASE_URL'), os.environ.get('SUPABASE_SERVICE_ROLE_KEY')
    if not url or not key:
        raise RuntimeError('SUPABASE_URL et SUPABASE_SERVICE_ROLE_KEY sont requis')
    return create_client(url, key)


def main() -> int:
    parser = argparse.ArgumentParser(description='Rafraichissement PFL depuis les communiques (simulation)')
    parser.add_argument('--limit', type=int, default=10)
    parser.add_argument('--output', default='reports/pfl-news-refresh.json')
    parser.add_argument('--as-of', default=dt.date.today().isoformat())
    args = parser.parse_args()
    report = run_refresh(supabase_client(), today=args.as_of, limit=args.limit)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report['summary'], ensure_ascii=False))
    return 0 if not report['errors'] else 2


if __name__ == '__main__':
    raise SystemExit(main())

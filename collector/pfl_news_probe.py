"""Diagnostic PFL en lecture seule : HTTP simple sur un communique officiel.

Aucune base de donnees, aucun secret, aucune publication. Ecrit un rapport Markdown.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

URL = 'https://pflmma.com/news/pfl-lyon-full-card-confirmed-for-december-19-at-ldlc-arena'
AGENT = 'mma-agenda/1.0 (+https://github.com/Snip693Zz/mma-agenda)'
MAX_BYTES = 5_000_000
BLOCK = {'p', 'div', 'br', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'section', 'article', 'tr'}
SKIP = {'script', 'style', 'noscript', 'template'}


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


def fetch(url: str) -> dict:
    result = {'url': url, 'http': None, 'content_type': '', 'size': 0, 'error': '', 'html': ''}
    request = Request(url, headers={'User-Agent': AGENT, 'Accept': 'text/html', 'Accept-Encoding': 'identity'})
    started = time.time()
    try:
        with build_opener(NoRedirect()).open(request, timeout=30) as response:
            raw = response.read(MAX_BYTES + 1)
            result.update(http=response.status, content_type=response.headers.get_content_type(), size=len(raw))
            if len(raw) <= MAX_BYTES:
                result['html'] = raw.decode(response.headers.get_content_charset() or 'utf-8', errors='replace')
    except HTTPError as error:
        result.update(http=error.code, error=f'HTTPError {error.code}')
    except (URLError, TimeoutError, OSError) as error:
        result['error'] = f'{type(error).__name__}: {str(error)[:200]}'
    result['seconds'] = round(time.time() - started, 1)
    return result


def diagnose(url: str) -> dict:
    page = fetch(url)
    html = page.pop('html')
    text = html_to_text(html) if html else ''
    report = dict(page)
    report['raw_has_main_marker'] = 'Completed PFL Lyon Main Card' in html
    report['raw_has_shainidze'] = 'Shainidze' in html
    report['text_has_main_marker'] = 'Completed PFL Lyon Main Card' in text
    report['has_script_tags'] = html.lower().count('<script')
    report['parser'] = {}
    if text:
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
            from collector.pfl_press_release import parse_full_card
            parsed = parse_full_card(text, url)
            report['parser'] = {
                'status': parsed['status'], 'reason': parsed['reason'],
                'announced_fights': parsed['announced_fights'], 'fights_total': parsed['fights_total'],
                'sections': [(s['kind'], s['start_local'], len(s['fights'])) for s in parsed['sections']],
            }
        except Exception as error:
            report['parser'] = {'status': 'exception', 'reason': f'{type(error).__name__}: {str(error)[:200]}'}
    marker = text.find('Completed PFL Lyon Main Card')
    report['text_excerpt'] = (text[marker:marker + 500] if marker >= 0 else text[:500])
    if report['http'] == 200 and report['raw_has_main_marker'] and report['parser'].get('status') == 'card_confirmed':
        report['verdict'] = 'cas_1_html_complet'
    elif report['http'] == 200 and not report['raw_has_main_marker']:
        report['verdict'] = 'cas_2_contenu_charge_par_javascript'
    elif report['http'] in (401, 403, 429) or (report['http'] or 0) >= 500:
        report['verdict'] = 'cas_3_acces_bloque'
    else:
        report['verdict'] = 'a_examiner'
    return report


def to_markdown(report: dict) -> str:
    body = {k: v for k, v in report.items() if k != 'text_excerpt'}
    excerpt = report['text_excerpt'].replace('```', '~~~')
    return ('## Diagnostic HTTP simple - communique PFL Lyon\n\n```json\n'
            + json.dumps(body, ensure_ascii=False, indent=2) + '\n```\n\nExtrait du texte converti :\n\n```text\n'
            + excerpt + '\n```\n')


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', default=URL)
    parser.add_argument('--output', default='reports/pfl-news-probe.md')
    args = parser.parse_args()
    report = diagnose(args.url)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(to_markdown(report), encoding='utf-8')
    print(json.dumps({'verdict': report['verdict'], 'http': report['http']}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

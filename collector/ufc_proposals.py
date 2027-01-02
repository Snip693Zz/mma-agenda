"""Propositions UFC : aucune écriture Supabase ou dans les données de secours."""
import argparse
import collections
import copy
import datetime as dt
import hashlib
import json
import re
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit

SECTION_API={'Carte principale':'Main Card','Préliminaires':'Prelims','Premiers préliminaires':'Early Prelims'}

def digest(value): return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def canonical(value):
 try:
  p=urlsplit(value or '')
  if p.scheme!='https' or p.hostname not in ('ufc.com','www.ufc.com') or p.username or p.password or p.port not in (None,443) or not re.fullmatch(r'/event/[^/]+/?',p.path): return None
  return urlunsplit(('https','www.ufc.com',p.path.rstrip('/'),'',''))
 except (TypeError,ValueError): return None

def pair_key(pair):
 if not isinstance(pair,list) or len(pair)!=2 or any(not isinstance(n,str) or not n.strip() for n in pair): raise ValueError('Paire invalide')
 def norm(n): return ' '.join(re.sub(r'[^a-z0-9]+',' ',unicodedata.normalize('NFKD',n).encode('ascii','ignore').decode().casefold()).split())
 key=tuple(sorted(norm(n) for n in pair))
 if not all(key) or key[0]==key[1]: raise ValueError('Combattants non distincts')
 return key

def card_sections(detail,new,address):
 if not isinstance(detail,dict) or detail.get('status')!='parsed' or detail.get('issues') or canonical(detail.get('source_url'))!=address: return None
 sections=[];seen=set()
 for card in detail.get('cards',[]):
  name=SECTION_API.get(card.get('name'))
  if not name or name in [s['name'] for s in sections]: return None
  try: keys=[pair_key(p) for p in card['fights']]
  except (KeyError,TypeError,ValueError): return None
  if len(set(keys))!=len(keys) or set(keys)&seen: return None
  seen|=set(keys)
  sections.append({'name':name,'start_at':card.get('start'),'fights':[list(p) for p in card['fights']]})
 return sections if sections and seen==set(new) else None

def title_action(current, observed):
 if not isinstance(observed,str) or not observed.strip(): return 'keep'
 current=(current or '').strip();observed=observed.strip()
 if current==observed: return 'keep'
 def norm(value): return ' '.join(re.sub(r'[^a-z0-9]+',' ',unicodedata.normalize('NFKD',value).encode('ascii','ignore').decode().casefold()).split())
 old=norm(current);new=norm(observed)
 if old==new: return 'keep'
 header=re.fullmatch(r'(?:polymarket )?(ufc (?:[0-9]+|fight night))',new)
 if header and (old==header[1] or old.startswith(header[1]+' ')):
  return 'incomplete'
 if current.casefold() in observed.casefold(): return 'refine'
 return 'review'

def build(cards,baseline,catalog,*,today=None):
 today=today or dt.datetime.now(dt.timezone.utc).date()
 result={'mode':'proposals_only','database_writes':False,'database_read':False,'fallback_writes':False,'automatic_publication':False,'baseline_source':'mma-data.json, pas la base Supabase en direct','baseline_sha256':digest(baseline),'cards_generated_at':cards.get('generated_at'),'generated_at':dt.datetime.now(dt.timezone.utc).isoformat(),'entries':[],'errors':copy.deepcopy(cards.get('errors',[]))}
 known={};metadata={};details=cards.get('details') or {}
 for event in baseline['events']:
  if event.get('org')!='UFC': continue
  for address in {canonical(event.get('url')),canonical(event.get('officialCardUrl'))}-{None}: known.setdefault(address,[]).append(event)
 for group in catalog.get('events',[]):
  for item in group.get('observations',[group]):
   address=canonical(item.get('source_url'))
   if address and item.get('source_kind')=='official' and item.get('method')=='ufc_hero_timestamp':
    metadata.setdefault(address,{})[digest(item)]=item
 counts=collections.Counter(canonical(e.get('source_url')) for e in cards.get('events',[]))
 for observed in cards.get('events',[]):
  address=canonical(observed.get('source_url'))
  entry={'source_url':address or observed.get('source_url'),'type':'blocked','requires_review':True,'ready_to_publish':False,'deletions_allowed':False}
  result['entries'].append(entry)
  if not address or counts[address]!=1 or len(known.get(address,[]))>1:
   entry['reason']='URL invalide ou rapprochement ambigu';continue
  previous=known.get(address,[None])[0]
  if previous: entry['existing_id']=previous['id'];entry['existing_sha256']=digest(previous)
  if previous and (previous.get('date') or '9999-12-31')<today.isoformat():
   entry['type']='unchanged';entry['reason']='Soirée passée : aucune modification proposée';continue
  pending=observed.get('status')=='pending_card'
  if pending:
   if previous and any(c.get('fights') for c in previous.get('cards',[])): entry['reason']='Combats existants absents du relevé';continue
   evidence=observed.get('pending_evidence') or {}
   verified=(evidence.get('visible_placeholder')=='TBD vs TBD' and evidence.get('event_metadata_checked') is True and evidence.get('athlete_links_found') is False and evidence.get('structured_fighter_fields_found') is False and observed.get('html_rows')==0 and observed.get('fights')==[] and not observed.get('issues'))
   if previous or not verified:
    entry['type']='watch_only';entry['reason']='Carte en attente, aucune création ou suppression proposée';continue
   entry['pending_evidence']=copy.deepcopy(evidence)
  if observed.get('status') not in ('parsed','pending_card') or observed.get('issues'):
   entry['reason']='Extraction non validée';continue
  try:
   new={}
   for fight in observed.get('fights',[]):
    if fight.get('source_kind')!='official' or canonical(fight.get('source_url'))!=address: raise ValueError('Provenance incohérente')
    new[pair_key(fight['fighters'])]=fight['fighters']
   if not new and not pending: raise ValueError('Aucun combat exploitable')
   old={pair_key(pair):pair for c in previous.get('cards',[]) for pair in c.get('fights',[])} if previous else {}
  except (KeyError,TypeError,ValueError) as error:
   entry['reason']=str(error);continue
  added=[new[k] for k in sorted(new.keys()-old.keys())];missing=[old[k] for k in sorted(old.keys()-new.keys())]
  entry['observed_fights']=list(new.values());entry['new_pairs']=added;entry['existing_not_observed']=missing;entry['coverage']='partial'
  if previous:
   entry['preserve_existing_cards']=True
   metas=list(metadata.get(address,{}).values())
   meta=metas[0] if len(metas)==1 else None
   date_change=bool(meta and isinstance(meta.get('date'),str) and meta['date'].strip() and meta['date'].strip()!=previous.get('date'))
   detail=details.get(address)
   sections=card_sections(detail,new,address) if missing and not date_change else None
   patch=(detail or {}).get('event_patch') or {}
   if sections and patch.get('date') and patch['date']!=previous.get('date'): sections=None
   if sections:
    action=title_action(previous.get('title'),patch.get('title'))
    entry['title_comparison']={'action':action,'existing_title':previous.get('title'),'observed_title':patch.get('title')}
    event_updates={}
    if action=='refine': event_updates['title']=patch['title'].strip()
    place=patch.get('place')
    if isinstance(place,str) and place.strip() and place.strip()!=previous.get('place'): event_updates['place']=place.strip()
    entry['type']='card_update_proposal';entry['auto_publishable']=False;entry['sections']=sections
    if event_updates: entry['event_updates']=event_updates
    entry['checks_before_publication']=['Les combats absents de la fiche officielle sont conservés sous « Combat non confirmé sur la fiche officielle », sauf remplacement par un combat officiel impliquant le même combattant','Aucune suppression']
    continue
   if missing or date_change:
    entry['type']='review_discrepancy'
    if date_change and not missing: entry['reason']='Changement de date à valider'
    continue
   updates=[]
   if meta:
    title=meta.get('title');place=meta.get('place')
    action=title_action(previous.get('title'),title)
    entry['title_comparison']={'action':action,'existing_title':previous.get('title'),'observed_title':title}
    if action=='review':
     entry['type']='review_discrepancy';entry['reason']='Changement de titre non confirmé';continue
    if action=='refine':
     updates.append({'field':'title','current_value':previous.get('title'),'proposed_value':title.strip()})
    if isinstance(place,str) and place.strip() and place.strip()!=previous.get('place'):
     updates.append({'field':'place','current_value':previous.get('place'),'proposed_value':place.strip()})
   if added:
    entry['type']='add_fights_proposal'
    continue
   if updates:
    entry['type']='update_event_proposal'
    entry['updates']=updates
    entry['metadata_evidence']=copy.deepcopy(meta)
    entry['checks_before_publication']=['Relire les données Supabase actuelles','Confirmer le titre ou le lieu sur la fiche officielle','Valider explicitement le lot']
    continue
   entry['type']='unchanged'
   continue
  metas=list(metadata.get(address,{}).values())
  if len(metas)!=1:
   entry['reason']='Métadonnées officielles absentes ou ambiguës';continue
  meta=metas[0];date=meta.get('date')
  try:
   if not isinstance(date,str) or dt.date.fromisoformat(date).isoformat()!=date: raise ValueError()
  except ValueError:
   entry['reason']='Date officielle non établie';continue
  if pending and (date < today.isoformat() or not isinstance(meta.get('title'),str) or not re.search(r'\bUFC\b',meta['title'],re.I)):
   entry['reason']='Annonce sans combats : date passée ou titre officiel absent';continue
  proposed_id='ufc-auto-'+hashlib.sha256(address.encode()).hexdigest()[:12]
  if any(e['id']==proposed_id for e in baseline['events']):
   entry['reason']='Identifiant proposé déjà utilisé';continue
  entry['type']='create_event_proposal'
  entry['metadata_evidence']=copy.deepcopy(meta)
  entry['checks_before_publication']=['Relire les données Supabase actuelles','Confirmer ou compléter le lieu et le titre','Vérifier les cartes et leurs horaires sans utiliser l’heure d’en-tête par défaut','Valider explicitement le lot']
  entry['draft_event']={'id':proposed_id,'org':'UFC','title':meta.get('title') or 'UFC','date':date,'place':meta.get('place') or 'Lieu à confirmer','official':False,'url':address,'officialCardUrl':address,'note':'Combats issus de la fiche officielle UFC. Répartition et horaires des cartes à confirmer ; aucun palmarès ajouté.','cards':[] if pending else [{'name':'Combats officiels — répartition à confirmer','start':None,'level':'official','source':address,'fights':list(new.values())}]}
  if pending:
   entry['draft_event']['note']='Événement annoncé sur la fiche officielle UFC ; combats et horaires des cartes non annoncés.'
 result['summary']=dict(collections.Counter(e['type'] for e in result['entries']))
 return result

def live(baseline):
 try:
  from .ufc_cards_review import collect_reviewed
  from .discover import Client
  from .v2 import ufc_html
  from .ufc_event_details import extract_details
 except ImportError:
  from ufc_cards_review import collect_reviewed
  from discover import Client
  from v2 import ufc_html
  from ufc_event_details import extract_details
 cards=collect_reviewed(baseline);catalog={'events':[]};client=None
 cards['details']={}
 today=dt.datetime.now(dt.timezone.utc).date().isoformat()
 for event in cards['events']:
  if event['status'] not in ('parsed','pending_card'): continue
  try:
   if client is None: client=Client('https://www.ufc.com/events')
   html=client.get(event['source_url'])
   metadata,issues,_=ufc_html(html,event['source_url'],today)
   catalog['events'].extend(metadata)
   if issues: cards['errors'].extend(issues)
   if event['status']=='parsed':
    address=canonical(event['source_url'])
    if address: cards['details'][address]=extract_details(html,address)
  except Exception as error: cards['errors'].append({'source':event['source_url'],'phase':'metadata','reason':str(error)})
 return cards,catalog

def main():
 p=argparse.ArgumentParser();p.add_argument('--baseline',default='mma-data.json');p.add_argument('--cards');p.add_argument('--catalog');p.add_argument('--output',default='reports/ufc-proposals.json');a=p.parse_args()
 if bool(a.cards)!=bool(a.catalog): p.error('cards et catalog doivent être fournis ensemble')
 if Path(a.output).resolve() in {Path(x).resolve() for x in (a.baseline,a.cards,a.catalog) if x}: p.error('Le rapport ne doit remplacer aucune source')
 baseline=json.loads(Path(a.baseline).read_text(encoding='utf-8'))
 cards,catalog=(json.loads(Path(a.cards).read_text(encoding='utf-8')),json.loads(Path(a.catalog).read_text(encoding='utf-8'))) if a.cards else live(baseline)
 result=build(cards,baseline,catalog);target=Path(a.output);target.parent.mkdir(parents=True,exist_ok=True);target.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result['summary']))
 return 2 if result['errors'] or not result['entries'] or any(e['type']=='blocked' for e in result['entries']) else 0
if __name__=='__main__': raise SystemExit(main())

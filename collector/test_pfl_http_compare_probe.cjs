'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {validateEventUrl,allowed,safeHeaders,summary,selfTest}=require('./pfl_http_compare_probe.cjs');

test('self-test intégré',()=>assert.doesNotThrow(selfTest));
test('URL PFL officielle normalisée',()=>assert.deepEqual(validateEventUrl('https://www.pflmma.com/event/pfl-lyon-2026/'),
  {url:'https://pflmma.com/event/pfl-lyon-2026',tag:'pfl-lyon-2026'}));
test('URL non officielle ou ambiguë rejetée',()=>{
  for(const u of ['http://pflmma.com/event/x','https://pflmma.com.evil.example/event/x',
    'https://pflmma.com/event/x?csrf=x','https://pflmma.com/events','https://user@pflmma.com/event/x',
    'https://pflmma.com:8443/event/x']) assert.throws(()=>validateEventUrl(u));
});
test('GET interdit sur la route AJAX PFL, avec ou sans query ou slash final',()=>{
  const body='event_tag=pfl-lyon-2026&is_mobile=0';
  for(const url of [
    'https://pflmma.com/ajax/get_fight_card_component',
    'https://pflmma.com/ajax/get_fight_card_component?test=1',
    'https://pflmma.com/ajax/get_fight_card_component/',
    'https://pflmma.com/ajax/get_fight_card_component/?test=1',
    'https://www.pflmma.com/ajax/get_fight_card_component?test=1'
  ]) assert.equal(allowed(url,'GET',body,'pfl-lyon-2026'),false,url);
  assert.equal(allowed('https://cdn.jsdelivr.net/library.js','GET','', 'pfl-lyon-2026'),true);
});
test('POST limité à endpoint et paramètres exacts',()=>{
  const b='event_tag=pfl-lyon-2026&is_mobile=0';
  assert.equal(allowed('https://pflmma.com/ajax/get_fight_card_component','POST',b,'pfl-lyon-2026'),true);
  assert.equal(allowed('https://pflmma.com/ajax/get_fight_card_component','POST',b+'&x=1','pfl-lyon-2026'),false);
  assert.equal(allowed('https://evil.example/ajax/get_fight_card_component','POST',b,'pfl-lyon-2026'),false);
  assert.equal(allowed('https://pflmma.com/ajax/other','POST',b,'pfl-lyon-2026'),false);
});
test('en-têtes sensibles exclus du rejeu exportable',()=>{
  const h=safeHeaders({'X-CSRF-TOKEN':'secret','Content-Type':'application/x-www-form-urlencoded',
    Cookie:'session=secret',Host:'pflmma.com',Authorization:'Bearer secret'});
  assert.deepEqual(h,{'x-csrf-token':'secret','content-type':'application/x-www-form-urlencoded'});
});
test('résumé limité aux métadonnées et empreinte',()=>{
  const s=summary(200,'text/html',Buffer.from('<div>ok</div>'));
  assert.deepEqual(Object.keys(s).sort(),['byte_count','content_type','http_status','sha256']);
  assert.equal(s.byte_count,13); assert.equal(s.sha256.length,64);
});

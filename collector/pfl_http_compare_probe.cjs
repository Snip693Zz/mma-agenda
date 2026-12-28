#!/usr/bin/env node
'use strict';
const fs = require('node:fs/promises');
const crypto = require('node:crypto');

const HOSTS = new Set(['pflmma.com','www.pflmma.com','cdn.jsdelivr.net','cdnjs.cloudflare.com','code.jquery.com','unpkg.com']);
const ENDPOINT = 'https://pflmma.com/ajax/get_fight_card_component';
const SAFE_HEADERS = new Set(['accept','content-type','origin','referer','user-agent','x-csrf-token','x-requested-with','x-xsrf-token']);
const MAX_BYTES = 5000000;

function validateEventUrl(value) {
  let u;
  try { u = new URL(value); } catch { throw new Error('invalid_url'); }
  if (u.protocol !== 'https:' || !['pflmma.com','www.pflmma.com'].includes(u.hostname) ||
      u.username || u.password || u.port || u.search || u.hash) throw new Error('invalid_url');
  const m = u.pathname.match(/^\/event\/([A-Za-z0-9-]+)\/?$/);
  if (!m) throw new Error('invalid_url');
  return {url:'https://pflmma.com/event/'+m[1], tag:m[1]};
}
function allowed(value, method, body, tag) {
  try {
    const u = new URL(value);
    if (u.protocol !== 'https:' || u.username || u.password || u.port || !HOSTS.has(u.hostname)) return false;
    if (method === 'GET') {
      const endpoint = new URL(ENDPOINT);
      const isPflHost = ['pflmma.com','www.pflmma.com'].includes(u.hostname);
      const requestPath = u.pathname.replace(/\\/+$/, '');
      return !(isPflHost && u.protocol === endpoint.protocol && requestPath === endpoint.pathname);
    }
    if (method !== 'POST' || u.href !== ENDPOINT) return false;
    const p = new URLSearchParams(body || '');
    return [...p].length === 2 && p.getAll('event_tag').length === 1 &&
      p.getAll('is_mobile').length === 1 && p.get('event_tag') === tag &&
      ['0','1'].includes(p.get('is_mobile'));
  } catch { return false; }
}
function safeHeaders(headers) {
  const out = {};
  for (const [k,v] of Object.entries(headers || {})) if (SAFE_HEADERS.has(k.toLowerCase()) && typeof v === 'string') out[k.toLowerCase()] = v;
  return out;
}
function summary(status, type, body) {
  return {http_status:status,content_type:String(type || '').slice(0,120),byte_count:body.length,
    sha256:crypto.createHash('sha256').update(body).digest('hex')};
}
function selfTest() {
  const body='event_tag=pfl-lyon-2026&is_mobile=0';
  if (!allowed(ENDPOINT,'POST',body,'pfl-lyon-2026')) throw Error('allowlist');
  if (allowed(ENDPOINT,'POST',body+'&extra=1','pfl-lyon-2026')) throw Error('extra_parameter');
  if (allowed(ENDPOINT,'POST',body+'&event_tag=x','pfl-lyon-2026')) throw Error('duplicate_parameter');
  if (allowed('https://evil.example/ajax/get_fight_card_component','POST',body,'pfl-lyon-2026')) throw Error('host');
  for (const url of [
    ENDPOINT,
    ENDPOINT+'?test=1',
    ENDPOINT+'/',
    ENDPOINT+'/?test=1',
    'https://www.pflmma.com/ajax/get_fight_card_component?test=1'
  ]) {
    if (allowed(url,'GET',body,'pfl-lyon-2026')) throw Error('ajax_get_not_blocked');
  }
  if (validateEventUrl('https://pflmma.com/event/pfl-lyon-2026').tag !== 'pfl-lyon-2026') throw Error('url');
  for (const bad of ['http://pflmma.com/event/x','https://pflmma.com.evil.example/event/x',
    'https://pflmma.com/event/x?token=x','https://user@pflmma.com/event/x','https://pflmma.com/events']) {
    let rejected=false; try { validateEventUrl(bad); } catch { rejected=true; }
    if (!rejected) throw Error('bad_url_accepted');
  }
  const h=safeHeaders({'X-CSRF-TOKEN':'secret','Cookie':'session=secret','Host':'pflmma.com','Content-Type':'application/x-www-form-urlencoded'});
  if (h['x-csrf-token'] !== 'secret' || 'cookie' in h || 'host' in h) throw Error('header_allowlist');
}
async function main() {
  selfTest();
  const event=validateEventUrl(process.env.PFL_EVENT_URL || '');
  const {chromium}=require('@playwright/test');
  await fs.mkdir('reports/pfl-http-compare',{recursive:true});
  const report={schema_version:1,mode:'diagnostic_only',method:'browser_observed_ajax_then_direct_http_replay',
    source_url:event.url,event_tag:event.tag,collected_at:new Date().toISOString(),
    database_writes:false,automatic_publication:false,sensitive_values_recorded:false,
    browser:null,direct_http:null,comparison:null,status:'not_started',errors:[],
    warning:'Le rejeu HTTP réutilise en mémoire les cookies et en-têtes observés par Chromium. Aucun jeton ni cookie n’est conservé dans le rapport.'};
  const browser=await chromium.launch({headless:true});
  try {
    const context=await browser.newContext({serviceWorkers:'block',acceptDownloads:false});
    const page=await context.newPage();
    let req=null,res=null,bodyPromise=null;
    await context.route('**/*',async route=>{
      const r=route.request();
      if (!allowed(r.url(),r.method(),r.postData(),event.tag) || ['image','media','font'].includes(r.resourceType())) return route.abort();
      return route.continue();
    });
    page.on('request',r=>{
      if (r.url()===ENDPOINT && r.method()==='POST' && allowed(r.url(),r.method(),r.postData(),event.tag))
        req={body:r.postData() || '',headers:safeHeaders(r.headers())};
    });
    page.on('response',r=>{
      if (r.url()===ENDPOINT && r.request().method()==='POST') {res=r;bodyPromise=r.body();}
    });
    try {
      const nav=await page.goto(event.url,{waitUntil:'domcontentloaded',timeout:45000});
      if (!nav || !nav.ok()) throw Error('navigation_http');
      try { await page.waitForFunction(()=>document.querySelectorAll('#fight_card_component .matchupRow').length>0,null,{timeout:20000}); } catch {}
      const dom=await page.evaluate(()=>({component_count:document.querySelectorAll('#fight_card_component').length,
        dom_row_count:document.querySelectorAll('#fight_card_component .matchupRow').length}));
      report.browser={page_http_status:nav.status(),...dom,ajax_request_observed:Boolean(req)};
      if (!req || !res || !bodyPromise) {
        report.status='browser_ajax_not_observed'; report.errors.push('ajax_request_or_response_not_observed');
      } else {
        const browserBody=await bodyPromise;
        if (browserBody.length>MAX_BYTES) throw Error('browser_response_too_large');
        const bs=summary(res.status(),res.headers()['content-type'],browserBody);
        report.browser.ajax_response=bs;
        const cookies=await context.cookies('https://pflmma.com');
        const cookieHeader=cookies.map(c=>c.name+'='+c.value).join('; ');
        const headers={...req.headers};
        if (cookieHeader) headers.cookie=cookieHeader;
        if (!headers.origin) headers.origin='https://pflmma.com';
        if (!headers.referer) headers.referer=event.url;
        const direct=await fetch(ENDPOINT,{method:'POST',headers,body:req.body,redirect:'manual',signal:AbortSignal.timeout(30000)});
        const directBody=Buffer.from(await direct.arrayBuffer());
        if (directBody.length>MAX_BYTES) throw Error('direct_response_too_large');
        const ds=summary(direct.status,direct.headers.get('content-type'),directBody);
        report.direct_http=ds;
        report.comparison={status_equal:bs.http_status===ds.http_status,content_type_equal:bs.content_type===ds.content_type,
          byte_count_equal:bs.byte_count===ds.byte_count,sha256_equal:bs.sha256===ds.sha256,
          exact_response_match:bs.http_status===ds.http_status && bs.sha256===ds.sha256,
          request_parameter_names:[...new URLSearchParams(req.body).keys()].sort(),
          direct_redirect_refused:direct.status>=300 && direct.status<400};
        report.status=report.comparison.exact_response_match?'exact_match':'response_mismatch';
        if (direct.status>=300 && direct.status<400) report.errors.push('direct_http_redirect_refused');
      }
    } catch (e) {
      report.status='diagnostic_failed';
      report.errors.push(['navigation_http','browser_response_too_large','direct_response_too_large'].includes(e.message)?e.message:'diagnostic_request_failed');
    } finally { await context.close(); }
  } finally { await browser.close(); }
  await fs.writeFile('reports/pfl-http-compare/report.json',JSON.stringify(report,null,2)+'\n','utf8');
  process.exitCode=report.status==='exact_match'?0:2;
}
if (process.argv.includes('--self-test')) { selfTest(); process.stdout.write('PFL HTTP compare self-tests passed\n'); }
else if (require.main===module) main().catch(async e=>{
  await fs.mkdir('reports/pfl-http-compare',{recursive:true});
  await fs.writeFile('reports/pfl-http-compare/report.json',JSON.stringify({schema_version:1,mode:'diagnostic_only',
    status:'diagnostic_failed',database_writes:false,automatic_publication:false,
    errors:[e.message==='invalid_url'?'invalid_event_url':'unexpected_diagnostic_failure']},null,2)+'\n');
  process.exitCode=2;
});
module.exports={validateEventUrl,allowed,safeHeaders,summary,selfTest};

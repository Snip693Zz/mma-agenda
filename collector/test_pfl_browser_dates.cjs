const test = require('node:test');
const assert = require('node:assert/strict');
const {extractDate} = require('./pfl_browser_discovery.cjs');

test('a visible date without a year stays unresolved even when the URL contains a year', () => {
  assert.deepEqual(
    extractDate('SAT DEC 19', 'https://pflmma.com/event/pfl-lyon-2026'),
    {date: '', source: 'visible_date_year_missing'},
  );
});

test('an explicit full date is accepted when its weekday is coherent', () => {
  assert.deepEqual(
    extractDate('SAT DEC 19, 2026'),
    {date: '2026-12-19', source: 'visible_date+explicit_year'},
  );
});

test('an explicit date with a mismatched weekday is rejected', () => {
  assert.deepEqual(
    extractDate('FRI DEC 19, 2026'),
    {date: '', source: 'explicit_date_invalid'},
  );
});

test('an explicit date conflicting with a trailing URL year is rejected', () => {
  assert.deepEqual(
    extractDate('SAT DEC 19, 2027', 'https://pflmma.com/event/pfl-lyon-2026'),
    {date: '', source: 'explicit_date_invalid'},
  );
});

test('an impossible calendar date is rejected', () => {
  assert.deepEqual(
    extractDate('MON FEB 29, 2027'),
    {date: '', source: 'explicit_date_invalid'},
  );
});

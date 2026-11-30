"use strict";
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {test} = require('node:test');
const acorn = require('acorn');
const {localize} = require('./i18n_context.js');
const source = fs.readFileSync(path.join(__dirname, '../botw_companion/web/app.js'), 'utf8');
const tree = acorn.parse(source, {ecmaVersion: 'latest'});
function loadFunction(context, name) {
  const node = tree.body.find(node => node.type === 'FunctionDeclaration' && node.id.name === name);
  assert(node, `Missing function: ${name}`);
  vm.runInContext(source.slice(node.start, node.end), context);
}

function context(locale) {
  const result = vm.createContext({Intl, BOTWI18n: {formatLocale: locale}});
  for (const name of ['formatUnit', 'bloodMoonDuration', 'formatDistance',
    'formatUpdateBytes', 'formatDecimal', 'formatPercent']) {
    loadFunction(result, name);
  }
  return result;
}

test('progress uses locale punctuation and preserves score precision', () => {
  for (const [locale, decimal, space] of [['fr-FR', ',', '\u00a0'], ['en-US', '.', ''], ['ru-RU', ',', '\u00a0']]) {
    const c = context(locale);
    assert.equal(c.formatPercent(3.12, 2), '3' + decimal + '12' + space + '%');
    assert.equal(c.formatPercent(100, 1), '100' + decimal + '0' + space + '%');
    assert.equal(c.formatPercent(0, 0), '0' + space + '%');
    assert.equal(c.formatDecimal(3.5, 1), '3' + decimal + '5');
  }
});

test('English browser messages localize the empty route, search count and save preview', () => {
  const {BOTWI18n} = localize(context('en'), 'en');
  for (const key of ['renderroute-premier-objective', 'downloadroute-premier-objective']) {
    assert.equal(BOTWI18n.t(key), 'first objective');
  }
  for (const [count, expected] of [[0, '0 results'], [1, '1 result'], [2, '2 results']]) {
    assert.equal(BOTWI18n.t('renderitems-result', {
      value0: String(count), value1: count > 1 ? 's' : '', count
    }), expected);
  }
  assert.equal(BOTWI18n.t('rendersavepreview-preview-of-slot-mode-saved-on', {
    value0: '1', value1: 'Normal Mode', value2: '8/16/26'
  }), 'Preview of slot 1, Normal Mode, saved on 8/16/26');
});

test('download sizes retain binary thresholds and localize the units', () => {
  for (const [locale, outputs] of [
    ['fr', ['0 o', '1023 o', '1,0 Kio', '1,5 Kio', '1,0 Mio']],
    ['en', ['0 B', '1023 B', '1.0 KiB', '1.5 KiB', '1.0 MiB']],
  ]) {
    const c = localize(context(locale), locale);
    assert.deepEqual([-1, 1023, 1024, 1536, 1024 ** 2].map(bytes => c.formatUpdateBytes(bytes)), outputs);
  }
});

test('download text uses a single localized percent sign and the progress bar keeps its value', () => {
  for (const [locale, expected] of [
    ['fr', '1,5 Kio sur 2,0 Kio (75,5\u00a0%)'],
    ['en', '1.5 KiB of 2.0 KiB (75.5%)'],
  ]) {
    const elements = new Map();
    const c = localize(context(locale), locale);
    Object.assign(c, {
      $: id => {
        if (!elements.has(id)) elements.set(id, {});
        return elements.get(id);
      },
      updateInstallationPending: false,
      updatePrimaryBusy: false,
    });
    loadFunction(c, 'renderUpdateDownload');
    c.renderUpdateDownload({status: 'paused', progress: 75.5, bytes_received: 1536, bytes_total: 2048});
    assert.equal(elements.get('#updateProgressText').textContent, expected);
    assert.equal(elements.get('#updateProgressBar').value, 75.5);
  }
});

test('DSU diagnostics localize frequency and latency without dropping precision', () => {
  for (const [locale, decimal, space, hertz, milliseconds, average, maximum] of [
    ['fr', ',', '\u00a0', 'Hz', 'ms', 'moy.', 'max.'],
    ['en', '.', '\u00a0', 'Hz', 'ms', 'avg.', 'max.'],
  ]) {
    const elements = new Map();
    const c = localize(context(locale), locale);
    c.$ = id => {
      if (!elements.has(id)) elements.set(id, {});
      return elements.get(id);
    };
    for (const name of ['dsuMetric', 'dsuCounter', 'renderDsuDiagnostic']) loadFunction(c, name);
    c.renderDsuDiagnostic({telemetry: {clients: 1, received_hz: 199.8,
      sent_hz: 199, sample_age_ms: 0, received_jitter_mean_ms: .3, received_jitter_max_ms: 2.1}});
    assert.equal(elements.get('#dsuReceivedRate').textContent, `199${decimal}8${space}${hertz}`);
    assert.equal(elements.get('#dsuSentRate').textContent, `199${decimal}0${space}${hertz}`);
    assert.equal(elements.get('#dsuSampleAge').textContent, `0${decimal}0${space}${milliseconds}`);
    assert.equal(elements.get('#dsuReceivedJitter').textContent,
      `0${decimal}30${space}${milliseconds} ${average} • 2${decimal}10${space}${milliseconds} ${maximum}`);
    assert.equal(elements.get('#dsuSentJitter').textContent, '-');
  }
});

test('the all-modes warning avoids invalid agreements for different placement counts', () => {
  for (const [locale, prefix, separator] of [
    ['fr', 'Tous les modes sont affichés. Placements réservés au mode expert', '\u00a0: '],
    ['en', 'Showing all modes. Master Mode-only placements', ': '],
  ]) {
    const {BOTWI18n} = localize(context(locale), locale);
    for (const count of [0, 1, 2, 5, 11, 21, 22]) {
      const suffix = count > 1 ? 's' : '';
      assert.equal(BOTWI18n.t('renderfilterscopenotice-all-modes-are-displayed-placement-exclusive-to', {
        value0: String(count), value1: suffix, value2: suffix, count,
      }), `${prefix}${separator}${count}.`);
    }
  }
});

test('map pointer localizes the zoom without changing the coordinates', () => {
  const listener = tree.body.find(({expression}) =>
    expression?.callee?.object?.name === 'mapEl' && expression.arguments?.[0]?.value === 'pointermove');
  assert(listener);
  const callback = listener.expression.arguments[1];
  for (const [locale, expected] of [
    ['fr', 'X -10 • Z 20 • zoom 1,5×'],
    ['en', 'X -10 • Z 20 • zoom 1.5×'],
  ]) {
    const coords = {};
    const c = localize(context(locale), locale);
    Object.assign(c, {
      $: () => coords,
      mapRect: () => ({left: 0, top: 0}),
      mapState: {x: 0, y: 0, scale: 3, minScale: 2, dragging: false},
      MAP_W: 1200,
      MAP_H: 1000,
    });
    vm.runInContext(source.slice(callback.start, callback.end), c)({clientX: 1797, clientY: 1506});
    assert.equal(coords.textContent, expected);
  }
});

test('duration and route distances use the selected language', () => {
  for (const locale of ['fr-FR', 'en-US', 'ru-RU', 'ar-EG']) {
    const c = context(locale);
    const unit = (value, unit, options = {}) => new Intl.NumberFormat(locale,
      {style: 'unit', unit, unitDisplay: 'short', numberingSystem: 'latn', ...options}).format(value);
    assert.equal(c.bloodMoonDuration(3660), `${unit(1, 'hour')} ${unit(1, 'minute')}`);
    assert.equal(c.bloodMoonDuration(3600), unit(1, 'hour'));
    assert.equal(c.bloodMoonDuration(30), unit(1, 'minute'));
    assert.equal(c.formatDistance(23.7), unit(24, 'meter'));
    assert.equal(c.formatDistance(1234), unit(1.234, 'kilometer',
      {minimumFractionDigits: 2, maximumFractionDigits: 2}));
    assert.equal(c.formatDistance(12000), unit(12, 'kilometer',
      {minimumFractionDigits: 1, maximumFractionDigits: 1}));
  }
});

test('duration rounding carries into the next hour and rejects unavailable values', () => {
  const c = context('en-US');
  for (const seconds of [null, undefined, NaN, Infinity, -Infinity, 'invalid']) {
    assert.equal(c.bloodMoonDuration(seconds), '-', String(seconds));
  }
  for (const seconds of [-1, 0, 0.5, 60]) assert.equal(c.bloodMoonDuration(seconds), '1 min');
  assert.equal(c.bloodMoonDuration(61), '2 min');
  assert.equal(c.bloodMoonDuration(3599), '1 hr');
  assert.equal(c.bloodMoonDuration(3601), '1 hr 1 min');
  assert.equal(c.bloodMoonDuration(7199), '2 hr');
  assert.equal(c.bloodMoonDuration('7200'), '2 hr');
});

test('distance boundaries preserve the meter/kilometer threshold and precision', () => {
  const c = context('en-US');
  for (const [meters, expected] of [[0, '0 m'], [999.4, '999 m'], [999.7, '1,000 m'],
    [1000, '1.00 km'], [1234, '1.23 km'], [9999, '10.00 km'], [10000, '10.0 km']]) {
    assert.equal(c.formatDistance(meters), expected, String(meters));
  }
  assert.equal(context('fr-FR').formatDistance(1234).replace(/\s/gu, ' '), '1,23 km');
  assert.equal(context('ru-RU').formatDistance(1234).replace(/\s/gu, ' '), '1,23 км');
});

test('unit formatting retains Latin digits for locales using other numbering systems', () => {
  const c = context('ar-EG');
  for (const output of [c.formatDistance(1234), c.bloodMoonDuration(3660)]) {
    assert.match(output, /[0-9]/);
    assert.doesNotMatch(output, /[\u0660-\u0669\u06f0-\u06f9\u061c\u200e\u200f]/);
  }
});

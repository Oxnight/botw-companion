const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const acorn = require('acorn');
const {localize} = require('./i18n_context.js');
const runtime = fs.readFileSync('botw_companion/web/i18n.js', 'utf8');
const language = fs.readFileSync('botw_companion/web/language.js', 'utf8');
const session = fs.readFileSync('botw_companion/web/browser_session.js', 'utf8');

test('completion blockers accept both a single objective and several objectives', () => {
  for (const [locale, label] of [['en', 'left to reach 100% completion'], ['fr', 'à terminer pour atteindre 100 %']]) {
    const context = vm.createContext({});
    localize(context, locale);
    for (const count of [1, 2]) {
      assert.equal(context.BOTWI18n.t('rendercompletionblockers-items-prevent-100-completion', {value0: String(count)}), count + ' ' + label);
    }
  }
});

test('the results button uses the singular only for a single remaining result', () => {
  const cases = [
    ['en', 'Show 1 more result • 1 remaining', 'Show 2 more results • 2 remaining'],
    ['fr', 'Afficher 1 résultat supplémentaire • 1 restant', 'Afficher 2 résultats supplémentaires • 2 restants'],
  ];
  for (const [locale, singular, plural] of cases) {
    const {BOTWI18n} = localize(vm.createContext({}), locale);
    for (const [count, expected] of [[1, singular], [2, plural]]) {
      assert.equal(BOTWI18n.t('renderitems-show-more-results-remaining', {
        count, value0: String(count), value1: String(count), value2: count === 1 ? '' : 's',
        value3: '</button>', value4: '<button>',
      }), '<button>' + expected + '</button>');
    }
  }
});

for (const damaged of [undefined, {locale: {id: 'fr', format_locale: 'fr'}, registry: {locales: {fr: {}}}, contract: {missing: {params: []}}, messages: 'broken = {'}]) {
  test(`${damaged ? 'malformed' : 'missing'} catalog: bounded localized emergency UI and no storage/session actions`, () => {
    let ready, rendered, replacements = 0;
    const document = {currentScript: {}, querySelector: () => ({content: 'Synthetic emergency 日本語'}),
      addEventListener(type, callback) {assert.equal(type, 'DOMContentLoaded'); ready = callback;},
      getElementById() {assert.fail('The application entry must stay inert on catalog failure');},
      createElement: tag => ({tag, append(value) {this.child = value;}}),
      body: {replaceChildren(node) {rendered = node; replacements++;}}};
    const context = vm.createContext({document, BOTWLocaleData: damaged});
    vm.runInContext(runtime, context);
    assert.equal(context.BOTWI18n.failed, true);
    assert.throws(() => context.BOTWI18n.t('anything'), /Synthetic emergency/);
    vm.runInContext(language, context);
    vm.runInContext(session, context);
    ready();
    assert.equal(replacements, 1);
    assert.equal(rendered.child.child.textContent, 'Synthetic emergency 日本語');
  });
}

test('a verified catalog starts the classic app script only for the current document', () => {
  for (const navigating of [false, true]) {
    let ready;
    const scripts = [];
    const entry = {dataset: {src: '/app.js?lang=en'}, replaceWith: script => scripts.push(script)};
    const document = {
      currentScript: {}, documentElement: {dataset: navigating ? {languageNavigation: 'true'} : {}},
      addEventListener(type, callback) {assert.equal(type, 'DOMContentLoaded'); ready = callback;},
      getElementById(id) {assert.equal(id, 'applicationEntry'); return entry;},
      createElement(tag) {assert.equal(tag, 'script'); return {};},
    };
    const context = localize(vm.createContext({document}), 'en');
    assert.equal(context.BOTWI18n.failed, false);
    assert.equal(scripts.length, 0);
    ready();
    assert.equal(scripts.length, navigating ? 0 : 1);
    if (!navigating) assert.equal(scripts[0].src, '/app.js?lang=en');
  }
});

test('catalog scripts contain only JSON assignment and runtime requires no eval or network', () => {
  for (const locale of ['fr', 'en']) {
    const data = acorn.parse(fs.readFileSync(`botw_companion/locales/${locale}/browser.js`, 'utf8'), {ecmaVersion: 'latest'});
    assert.equal(data.body.length, 1);
    assert.equal(data.body[0].expression.type, 'AssignmentExpression');
    function constant(node) {
      assert(['ObjectExpression', 'ArrayExpression', 'Property', 'Literal', 'Identifier'].includes(node.type));
      for (const value of Object.values(node)) for (const child of Array.isArray(value) ? value : [value]) if (child?.type) constant(child);
    }
    constant(data.body[0].expression.right);
    const context = vm.createContext({fetch() {assert.fail('No network during locale initialization');}});
    localize(context, locale);
    assert.equal(context.BOTWI18n.failed, false);
    assert.equal(context.BOTWI18n.locale, locale);
  }
  function inspect(node) {
    assert(!(node.type === 'CallExpression' && ['eval', 'fetch', 'importScripts'].includes(node.callee.name)));
    assert(!(node.type === 'NewExpression' && node.callee.name === 'Function'));
    for (const value of Object.values(node)) for (const child of Array.isArray(value) ? value : [value]) if (child?.type) inspect(child);
  }
  inspect(acorn.parse(runtime, {ecmaVersion: 'latest'}));
});

test('browser selection keeps URL, cookie, storage and document precedence with broken storage', () => {
  for (const [query, cookie, saved, expected, broken] of [
    ['en', 'fr', 'fr', 'en'], ['invalid', 'en', 'fr', 'en'],
    [null, 'invalid', 'en', 'en'], [null, null, null, 'fr'],
    ['../../en', 'en', null, 'en', true], [null, null, 'en', 'fr', true]]) {
    const replacements = [], writes = [];
    const href = 'http://127.0.0.1:18765/' + (query ? '?lang=' + encodeURIComponent(query) : '');
    const document = {documentElement: {lang: 'fr', dataset: {}}, cookie: cookie ? 'botw-language=' + cookie : '', addEventListener() {}};
    const window = {location: {href, replace(value) {replacements.push(value);}}};
    const context = vm.createContext({URL, window, document, localStorage: {
      getItem() {if (broken) throw Error('Disabled'); return saved;},
      setItem(key, value) {if (broken) throw Error('Disabled'); writes.push([key, value]);}
    }});
    localize(context, 'fr');
    vm.runInContext(language, context);
    assert(document.cookie.startsWith('botw-language=' + expected + ';'));
    assert.equal(replacements.length, expected === 'fr' ? 0 : 1);
    if (!broken) assert.equal(writes[0][1], expected);
  }
});

for (const [locale, title, body] of [
  ['fr', 'Cet onglet BOTW Companion n’est plus actif',
    'L’application mise à jour est ouverte dans un autre onglet. Tu peux fermer celui-ci.'],
  ['en', 'This BOTW Companion tab is inactive', 'The updated app is open in another tab. You can close this one.'],
]) {
  test(`${locale}: retired-tab explanation uses resources available before report loading`, () => {
    let rendered, replacements = 0;
    const document = {createElement: tag => ({tag, append(...values) {this.children = values;}}),
      body: {replaceChildren(node) {rendered = node; replacements++;}}};
    const context = vm.createContext({document, window: {close() {throw Error('Cannot close');}},
      stopped: false, leaving: false, timer: null, stop() {}, clearTimeout() {}});
    localize(context, locale);
    vm.runInContext(session.slice(session.indexOf('    function retire()'), session.indexOf('    function begin(')), context);
    vm.runInContext('retire(); retire();', context);
    assert.equal(replacements, 1);
    const [heading, explanation] = rendered.children[0].children;
    assert.equal(heading.textContent, title);
    assert.equal(explanation.textContent, body);
  });
}

test('application collation uses formatting tags and preserves published FR/EN ordering', () => {
  const source = acorn.parse(fs.readFileSync('botw_companion/web/app.js', 'utf8'), {ecmaVersion: 'latest'});
  let checked = 0;
  function inspect(node) {
    if (node.type === 'CallExpression' && ['localeCompare', 'toLocaleLowerCase'].includes(node.callee.property?.name)) {
      for (const argument of node.arguments) if (argument.type === 'MemberExpression' && argument.object.name === 'BOTWI18n') {
        assert.equal(argument.property.name, 'formatLocale'); checked++;
      }
    }
    for (const value of Object.values(node)) for (const child of Array.isArray(value) ? value : [value]) if (child?.type) inspect(child);
  }
  inspect(source); assert(checked >= 5);
  for (const [locale, formatting] of [['fr', 'fr-FR'], ['en', 'en-US']]) {
    const data = JSON.parse(fs.readFileSync(`botw_companion/locales/${locale}/presentation-data.json`, 'utf8'));
    const names = Object.values(data.names_by_id);
    assert.deepEqual([...names].sort((a, b) => a.localeCompare(b, formatting)),
      [...names].sort((a, b) => a.localeCompare(b, locale)));
    assert.deepEqual(names.map(name => name.toLocaleLowerCase(formatting)), names.map(name => name.toLocaleLowerCase(locale)));
  }
});

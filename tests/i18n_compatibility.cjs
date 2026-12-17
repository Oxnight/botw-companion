/* Baseline: 8009763. Unit formatting and escaped filter counts have dedicated
 * behavior tests in localized_units.cjs and filter_localization.cjs.
 * All other symbolic hashes remain unchanged. */
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const vm = require('node:vm');
const acorn = require('acorn');
const {normalized} = require('./i18n_symbolic.js');
const {localize} = require('./i18n_context.js');
const expected = require('./fixtures/ui_compatibility.json');
const importFunctions = [
  {name: 'importManualFile', value: 'imported', message: 'importmanualfile-invalid-file',
    url: '/api/manual/import', label: {fr: 'Fichier invalide', en: 'Invalid file'}},
  {name: 'importRouteFile', value: 'session', message: 'importroutefile-invalid-route-file',
    url: '/api/routes/import', label: {fr: 'Fichier d’itinéraire invalide', en: 'Invalid route file'}},
];
const sharedReader = 'readImportedJson';

function functionSource(source, name) {
  const declarations = acorn.parse(source, {ecmaVersion: 'latest'}).body
    .filter(node => node.type === 'FunctionDeclaration' && node.id.name === name);
  assert.equal(declarations.length, 1, name);
  const {start, end} = declarations[0];
  return source.slice(start, end);
}

function replaceOnce(source, after, before) {
  assert.equal(source.split(after).length, 2, after);
  return source.replace(after, () => before);
}

function normalizeImportErrors(source) {
  // Preserve the baseline for all import logic around the localized reader.
  // The reader and both entry points are exercised separately below.
  source = replaceOnce(source, functionSource(source, sharedReader), '');
  for (const {name, value, message} of importFunctions) {
    const original = functionSource(source, name);
    const translation = `BOTWI18n.t("${message}", {})`;
    let restored = replaceOnce(original, `    const invalidFile = ${translation};\n`, '');
    restored = replaceOnce(restored, `const ${value} = await readImportedJson(file, invalidFile);`,
      `const ${value} = JSON.parse(await file.text());`);
    restored = replaceOnce(restored, 'error.message || invalidFile', `error.message || ${translation}`);
    source = replaceOnce(source, original, restored);
  }
  return source;
}

function normalizeSyncPresentation(source) {
  // Restore only the reviewed changes to sync presentation and success guards.
  const load = functionSource(source, 'load');
  const restoredLoad = load.replaceAll('dataset.languageNavigation === "true") return false;',
    'dataset.languageNavigation === "true") return;');
  source = replaceOnce(source, load, replaceOnce(restoredLoad,
    '        return true;\n    } catch (e) {\n        toast(e.message, true);\n        updateSync(report?.synchronisation, e.message);\n        return false;',
    '    } catch (e) {\n        toast(e.message, true);\n        updateSync(null, e.message);'));

  const sync = functionSource(source, 'updateSync');
  const lastRead = sync.match(/const lastRead = (BOTWI18n\.t\("updatesync-last-successful-read-at-internal-save-at", .*\));/);
  assert.ok(lastRead);
  const restoredSync = replaceOnce(sync, `    ${lastRead[0]}
    const detail = meta.error !== meta.status_label ? meta.error : null;
    $("#syncTimes").textContent = error
        ? (report ? BOTWI18n.t("updatesync-last-report-retained", {value0: String(error)}) : error)
        : (detail ? \`\${detail} • \${lastRead}\` : lastRead);`, `    $("#syncTimes").textContent =
        error
            ? BOTWI18n.t("updatesync-last-report-retained", {value0: String(error)})
            : ${lastRead[1]};`);
  source = replaceOnce(source, sync, restoredSync);
  return replaceOnce(source, `            if (await load(false)) {
                toast(BOTWI18n.t("checksync-new-save-analyzed-and-updated-catalog", {}));
            }`, `            await load(false);

            toast(
                BOTWI18n.t("checksync-new-save-analyzed-and-updated-catalog", {})
            );`);
}

for (const locale of ['fr', 'en']) for (const name of ['app', 'route_planner']) {
  test(`${locale}/${name}: all baseline logic and symbolic presentation remain equivalent`, () => {
    // Windows checkouts use CRLF; the reviewed expressions below are written with LF.
    let source = fs.readFileSync(path.join(__dirname, '../botw_companion/web', name + '.js'), 'utf8')
      .replaceAll('\r\n', '\n');
    if (name === 'app') {
      // Check the exact display expressions before comparing the surrounding logic with v1.
      for (const {before, after} of expected.localized_quantity_expressions) {
        source = replaceOnce(source, after, before);
      }
      source = normalizeImportErrors(source);
      source = normalizeSyncPresentation(source);
      // Linux has its own installation notice; the other platforms keep theirs.
      source = replaceOnce(source, `        : runtimePlatform.id === "linux"
        ? BOTWI18n.t("installverifiedupdate-the-linux-appimage-will-be-replaced", {}) +
          BOTWI18n.t("installverifiedupdate-then-restarted-the-previous-one-is-kept", {})
`, '');
      // The coordinate note now uses the same localized name as the heading.
      // Assert those expressions, then retain the original symbolic baseline.
      const mapLabel = 'x.interior_map_label || BOTWI18n.t("renderdetails-interior-map", {})';
      source = replaceOnce(source, `    const interiorMapLabel = ${mapLabel};\n`, '');
      source = replaceOnce(source, 'value0: String(esc(interiorMapLabel))', `value0: String(esc(${mapLabel}))`);
      source = replaceOnce(source, 'value6: String(esc(interiorMapLabel))', 'value6: String(esc(x.interior_map))');
      source = replaceOnce(source,
        'meta.save_mode === "normal"\n                ? BOTWI18n.t("renderall-normal-mode", {})',
        'meta.save_mode === "normal"\n                ? "normal"');
      source = replaceOnce(source,
        'if (force && data.synchronisation?.status === "a_jour") {',
        'if (force) {');
    }
    const formatters = ['formatUnit', 'formatDecimal', 'formatPercent'];
    const actual = normalized(acorn.parse(source, {ecmaVersion: 'latest'}), locale, expected.reviewed_text[locale]).body
      .filter(node => !(name === 'app' && node.type === 'FunctionDeclaration' && formatters.includes(node.id.name)));
    const reference = expected[`${locale}/${name}`];
    assert.equal(actual.length, reference.length);
    actual.forEach((node, i) => assert.equal(crypto.createHash('sha256').update(JSON.stringify(node)).digest('hex'),
      reference[i].sha256, `${locale}/${name}: ${reference[i].name}`));
  });
}

for (const locale of ['fr', 'en']) for (const {name, label, url} of importFunctions) {
  test(`${locale}/${name}: malformed files use the translated alert before sending a request`, async () => {
    const source = fs.readFileSync(path.join(__dirname, '../botw_companion/web/app.js'), 'utf8');
    const alerts = [];
    const requests = [];
    const rejected = 'Synthetic server diagnostic';
    const context = localize(vm.createContext({
      toast: (...values) => alerts.push(values),
      fetch: async request => {
        requests.push(request);
        return {ok: false, json: async () => ({erreur: rejected})};
      },
      routeSaveQueue: Promise.resolve(),
      routesData: {revision: 3},
      manualTracking: {revision: 4},
    }), locale);
    vm.runInContext(`${functionSource(source, sharedReader)}\n${functionSource(source, name)}`, context);
    await context[name]({text: async () => '{broken-json'});
    assert.deepEqual(alerts, [[label[locale], true]]);
    assert.deepEqual(requests, []);
    await context[name]({text: async () => { throw new Error('Synthetic file read failure'); }});
    assert.deepEqual(alerts, [[label[locale], true], [label[locale], true]]);
    assert.deepEqual(requests, []);
    await context[name]({text: async () => 'null'});
    assert.deepEqual(alerts.at(-1), [rejected, true]);
    assert.deepEqual(requests, [url]);
  });
}

for (const locale of ['fr', 'en']) {
  test(`${locale}: a failed sync never reports a successful unchanged read`, async () => {
    const source = fs.readFileSync(path.join(__dirname, '../botw_companion/web/app.js'), 'utf8');
    const refresh = {disabled: false};
    const notices = [];
    let metadata;
    const context = localize(vm.createContext({
      $: () => refresh,
      report: {},
      updateSync: () => {},
      scheduleSync: () => {},
      toast: text => notices.push(text),
      fetch: async () => ({ok: true, json: async () => ({changed: false, synchronisation: metadata})}),
    }), locale);
    vm.runInContext(functionSource(source, 'checkSync'), context);
    for (const status of ['source_indisponible', 'ecriture_en_cours', 'fichier_corrompu']) {
      metadata = {status};
      await context.checkSync(true);
      assert.deepEqual(notices, [], status);
      assert.equal(refresh.disabled, false);
    }
    metadata = {status: 'a_jour'};
    await context.checkSync(true);
    assert.deepEqual(notices, [context.BOTWI18n.t('checksync-re-read-save-unchanged-content', {})]);
  });

  test(`${locale}: a sync refresh announces success only after rendering a report`, async () => {
    const source = fs.readFileSync(path.join(__dirname, '../botw_companion/web/app.js'), 'utf8');
    const refresh = {disabled: false};
    const notices = [];
    let rendered = false;
    const context = localize(vm.createContext({
      $: () => refresh,
      report: {},
      updateSync: () => {},
      scheduleSync: () => {},
      toast: text => notices.push(text),
      load: async () => rendered,
      fetch: async () => ({ok: true, json: async () => ({changed: true})}),
    }), locale);
    vm.runInContext(functionSource(source, 'checkSync'), context);
    await context.checkSync(true);
    assert.deepEqual(notices, []);
    rendered = true;
    await context.checkSync(true);
    assert.deepEqual(notices, [context.BOTWI18n.t('checksync-new-save-analyzed-and-updated-catalog', {})]);
  });
}

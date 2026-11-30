#!/usr/bin/env node
// Render the installer artwork. The outputs are committed, so native builds do
// not need this script. Run it on macOS to refresh the Windows and DMG images.
// BOTW_CHROMIUM_EXECUTABLE may point to an already installed Chromium.
'use strict';
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const {chromium} = require('playwright');

const ROOT = path.resolve(__dirname, '..');
const WINDOWS = path.join(ROOT, 'windows', 'installer');
const MACOS = path.join(ROOT, 'macos', 'dmg');

// Colours of botw_companion/web/style.css.
const COLOR = {bg: '#0b1115', glow: '#18353c', gold: '#d5b765', text: '#f2f4eb'};
// Mid tone behind the black icon names drawn by Finder.
const PLATE = '#8c9a96';
// Sizes documented by Inno Setup for 100% to 250% display scaling.
const SIDE = [[202, 386], [269, 515], [336, 643], [403, 772], [430, 824], [498, 953], [534, 1022]];
const SMALL = [58, 77, 97, 116, 124, 143, 159];
const BACK = [[596, 432], [894, 648], [1192, 864], [1490, 1080]];

// Largest representation of the application icon (1024 px PNG chunk).
function applicationIcon() {
    const data = fs.readFileSync(path.join(ROOT, 'macos', 'BOTW Companion.icns'));
    for (let offset = 8; offset < data.length;) {
        const length = data.readUInt32BE(offset + 4);
        if (data.toString('ascii', offset, offset + 4) === 'ic10') {
            return 'data:image/png;base64,' + data.subarray(offset + 8, offset + length).toString('base64');
        }
        offset += length;
    }
    throw new Error('The application icon has no 1024 px representation');
}

// Original shapes only: a soft glow, concentric rings and a gold rule.
function background(width, height, strength) {
    const rings = [0, 1, 2, 3].map(index =>
        `<circle cx="${width * .92}" cy="${height * .98}" r="${width * (.16 + index * .1)}" opacity="${.6 - index * .12}"/>`
    ).join('');
    return `<defs><radialGradient id="glow" cx="72%" cy="-5%" r="85%">` +
        `<stop offset="0" stop-color="${COLOR.glow}"/><stop offset="1" stop-color="${COLOR.bg}"/>` +
        `</radialGradient></defs><rect width="${width}" height="${height}" fill="url(#glow)"/>` +
        `<g fill="none" stroke="${COLOR.gold}" opacity="${.45 * strength + .1}">${rings}</g>` +
        `<rect y="${height - 3}" width="${width}" height="3" fill="${COLOR.gold}" opacity="${strength}"/>`;
}

function diskImageBackground() {
    // Icon centres are (170, 200) and (490, 200); see tools/build_dmg_layout.sh.
    // Finder writes each name about 74 px below its icon, on these plates. It
    // draws it in black over a background picture (seen on macOS 27), so the
    // plates need a light tone to stay readable.
    const plates = [170, 490].map(center =>
        `<rect x="${center - 70}" y="262" width="140" height="24" rx="12" fill="${PLATE}"/>`).join('');
    return background(660, 420, .8) +
        `<text x="330" y="60" text-anchor="middle" font-family="Georgia, serif" font-size="27" fill="${COLOR.text}">BOTW Companion</text>` +
        plates +
        `<g stroke="${COLOR.gold}" stroke-width="5" fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="M262 200H392"/><path d="M376 184l18 16-18 16"/></g>`;
}

async function render(page, file, [width, height], [baseWidth, baseHeight], content) {
    await page.setViewportSize({width, height});
    await page.setContent('<style>html,body{margin:0;background:transparent}svg{display:block}</style>' +
        `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" ` +
        `viewBox="0 0 ${baseWidth} ${baseHeight}" preserveAspectRatio="none">${content}</svg>`);
    await page.evaluate(() => Promise.all([...document.querySelectorAll('image')].map(node => new Promise(resolve => {
        const probe = new Image();
        probe.onload = probe.onerror = resolve;
        probe.src = node.getAttribute('href');
    }))));
    await page.screenshot({path: file, omitBackground: true});
}

async function main() {
    const icon = applicationIcon();
    const executablePath = process.env.BOTW_CHROMIUM_EXECUTABLE;
    const browser = await chromium.launch(executablePath ? {executablePath} : {});
    const temporary = fs.mkdtempSync(path.join(os.tmpdir(), 'botw-installer-art-'));
    try {
        const page = await browser.newPage({deviceScaleFactor: 1});
        fs.mkdirSync(WINDOWS, {recursive: true});
        fs.mkdirSync(MACOS, {recursive: true});
        for (const size of SIDE) {
            await render(page, path.join(WINDOWS, `wizard-side-${size.join('x')}.png`), size, [202, 386],
                background(202, 386, 1) + `<image href="${icon}" x="31" y="96" width="140" height="140"/>`);
        }
        for (const size of SMALL) {
            await render(page, path.join(WINDOWS, `wizard-small-${size}.png`), [size, size], [58, 58],
                `<image href="${icon}" width="58" height="58"/>`);
        }
        for (const size of BACK) {
            await render(page, path.join(WINDOWS, `wizard-back-${size.join('x')}.png`), size, [596, 432],
                background(596, 432, .38));
        }
        if (process.platform !== 'darwin') {
            console.log('The disk image background needs tiffutil and was not rebuilt.');
            return;
        }
        const normal = path.join(temporary, 'background.png');
        const retina = path.join(temporary, 'background@2x.png');
        await render(page, normal, [660, 420], [660, 420], diskImageBackground());
        await render(page, retina, [1320, 840], [660, 420], diskImageBackground());
        execFileSync('/usr/bin/tiffutil',
            ['-cathidpicheck', normal, retina, '-out', path.join(MACOS, 'background.tiff')], {stdio: 'inherit'});
    } finally {
        await browser.close();
        fs.rmSync(temporary, {recursive: true, force: true});
    }
}

main().catch(error => {
    console.error(error.message);
    process.exit(1);
});

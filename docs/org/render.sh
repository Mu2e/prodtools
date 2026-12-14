#!/bin/bash
# Render org.html to org.png at 1920x1080, 2x (3840x2160), using the
# Chrome and puppeteer that mermaid-cli already installed. Plain
# `chrome --headless --screenshot` crops the bottom of the page, so the
# viewport is set through puppeteer instead.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
: "${CHROME:=$HOME/.cache/puppeteer/chrome/linux-131.0.6778.204/chrome-linux64/chrome}"
: "${PUPPETEER:=$HOME/.local/lib/node_modules/@mermaid-js/mermaid-cli/node_modules/puppeteer}"
/usr/bin/python3 -I "$here/build_org.py" "$here/org.yaml"
node - "$here" "$CHROME" "$PUPPETEER" <<'JS'
const [dir, chrome, pptr] = process.argv.slice(2);
const puppeteer = require(pptr);
(async () => {
  const browser = await puppeteer.launch({
    executablePath: chrome,
    args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"],
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 1920, height: 1080, deviceScaleFactor: 2 });
  await page.goto(`file://${dir}/org.html`, { waitUntil: "load" });
  const h = await page.evaluate(() => document.querySelector(".page").scrollHeight);
  if (h > 1080) throw new Error(`content is ${h}px tall, more than the 1080px slide`);
  await page.screenshot({ path: `${dir}/org.png` });
  await browser.close();
  console.log(`wrote ${dir}/org.png`);
})().catch((e) => { console.error(e.message); process.exit(1); });
JS

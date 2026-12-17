// Landing screenshots from the Storybook showcase (src/pages/Showcase, web/README.md "Showcase"):
// every story of "Showcase" is opened in Chrome and its frame [data-shot] is saved as PNG once it
// says ready. Uses the Storybook on --url if it runs, otherwise starts one for the shots.
//
//   npm run shots -- --out ../../floorplan-engine-landing/public/hero --lang uk,ru,en
//
// --out     folder of the PNG files (default shots/): <story>-<lang>.png — plan-uk.png, 3d-uk.png
// --lang    interface languages, comma separated (default uk). The project data stay in the
//           language of its build: the language changes the interface strings only
// --theme   light | dark (default light)
// --scale   device pixel ratio (default 2: sharp on retina at the frame width)
// --url     Storybook address (default http://127.0.0.1:6006)

import { spawn } from "node:child_process";
import { mkdir } from "node:fs/promises";
import { join, resolve } from "node:path";
import { parseArgs } from "node:util";
import { chromium } from "playwright-core";

const { values: opt } = parseArgs({
  options: {
    out: { type: "string", default: "shots" },
    lang: { type: "string", default: "uk" },
    theme: { type: "string", default: "light" },
    scale: { type: "string", default: "2" },
    url: { type: "string", default: "http://127.0.0.1:6006" },
  },
});

const up = async (url) => fetch(`${url}/index.json`).then((r) => r.ok, () => false);

async function storybook(url) {
  if (await up(url)) return null;
  const port = new URL(url).port || "6006";
  console.log(`Storybook не запущен — запускаю на ${port}…`);
  const child = spawn("npx", ["storybook", "dev", "-p", port, "--host", "127.0.0.1", "--no-open", "--ci"],
    { stdio: "ignore", detached: true });
  for (let i = 0; i < 90; i++) {
    if (await up(url)) return child;
    await new Promise((r) => setTimeout(r, 1000));
  }
  process.kill(-child.pid);
  throw new Error(`Storybook не поднялся на ${url}`);
}

async function launch() {
  try {
    return await chromium.launch({ channel: "chrome" });
  } catch {
    try {
      return await chromium.launch();
    } catch {
      throw new Error("Нет Chrome: установите Google Chrome или выполните npx playwright-core install chromium");
    }
  }
}

const child = await storybook(opt.url);
const browser = await launch();
try {
  const index = await (await fetch(`${opt.url}/index.json`)).json();
  const stories = Object.values(index.entries).filter((e) => e.type === "story" && e.title === "Showcase");
  if (!stories.length) throw new Error("Нет историй Showcase в Storybook");
  const out = resolve(opt.out);
  await mkdir(out, { recursive: true });
  const page = await browser.newPage({ viewport: { width: 1600, height: 1200 }, deviceScaleFactor: Number(opt.scale) });
  for (const lang of opt.lang.split(",")) {
    for (const story of stories) {
      await page.goto(`${opt.url}/iframe.html?id=${story.id}&viewMode=story&globals=lang:${lang};theme:${opt.theme}`);
      const shot = page.locator('[data-shot="ready"]');
      await shot.waitFor({ timeout: 60_000 });
      const file = join(out, `${story.name.toLowerCase()}-${lang}.png`);
      await shot.screenshot({ path: file });
      console.log(file);
    }
  }
} finally {
  await browser.close();
  if (child) process.kill(-child.pid);
}

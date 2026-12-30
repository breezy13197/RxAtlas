#!/usr/bin/env node
/*
 * Student-view check for the Rx Substructure Atlas.
 *
 * Opens the built site (index.html) in a real browser, once at phone size and
 * once at laptop size, and does what a student would: opens every tab, opens
 * a drug, flips a flashcard, starts every quiz topic, answers several quiz
 * questions, presents a quiz set in Class mode, then reloads the page to make sure progress was saved. Along the way it records:
 *   - JavaScript errors (things that break buttons or leave panels blank)
 *   - anything wider than the screen (causes sideways scrolling on phones)
 *   - buttons too small to tap comfortably on a phone
 *   - a screenshot of each step, for a person (or Claude) to look at
 *
 * Used by the student-view-tester subagent (.claude/agents/student-view-tester.md).
 *
 * Usage (from the project folder):
 *   node .claude/scripts/student_view_check.js [path/to/index.html] [screenshot folder]
 *
 * Needs Playwright:  npm install playwright   then   npx playwright install chromium
 */
const path = require('path');
const fs = require('fs');
const os = require('os');

let playwright;
try { playwright = require('playwright'); }
catch (e) {
  console.error('Playwright is not installed. Run these two commands in the project folder, then try again:\n' +
    '  npm install playwright\n  npx playwright install chromium');
  process.exit(2);
}
const { chromium, devices } = playwright;

const htmlPath = path.resolve(process.argv[2] || 'index.html');
const outDir = path.resolve(process.argv[3] || path.join(os.tmpdir(), 'rxatlas-student-view'));
if (!fs.existsSync(htmlPath)) { console.error(`Can't find ${htmlPath}`); process.exit(2); }
fs.mkdirSync(outDir, { recursive: true });

const VIEWS = [
  { name: 'phone', options: { ...devices['iPhone 13'] } },
  { name: 'laptop', options: { viewport: { width: 1280, height: 800 } } },
];
const TABS = ['browse', 'learn', 'quiz', 'stereopairs', 'progress', 'bank'];
const QUESTIONS = 6;

// Where the site saves each answered question (STORE_KEY in
// app_template.html). If that name ever changes, update it here too.
const PROGRESS_KEY = 'rxatlas.progress.v1';
const readAnswerLog = new Function(`
  try { const p = JSON.parse(localStorage.getItem('${PROGRESS_KEY}') || 'null'); return (p && p.log) || []; }
  catch (e) { return []; }`);

const problems = [];   // { view, step, kind, detail }
const shots = [];
const notes = [];

// Finds anything a student would have to scroll sideways to see. Only boxes
// with the class below are MEANT to scroll sideways (wide tables on My
// Progress); sideways scrolling anywhere else is reported.
const INTENDED_SIDEWAYS_SCROLL = ['table-scroll'];
function findOverflow(intended) {
  const vw = document.documentElement.clientWidth;
  const pageTooWide = document.documentElement.scrollWidth > vw + 1;
  const describe = el => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') +
    (el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.') : '');
  const isIntended = el => intended.some(c => el.classList.contains(c));
  const insideScroller = el => {
    for (let p = el.parentElement; p; p = p.parentElement) {
      const ox = getComputedStyle(p).overflowX;
      if (ox === 'auto' || ox === 'scroll' || ox === 'hidden') return p;
    }
    return null;
  };
  const offenders = [];
  for (const el of document.querySelectorAll('body *')) {
    const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height || cs.visibility === 'hidden') continue;
    // A box that has become sideways-scrollable because something inside is too wide
    if ((cs.overflowX === 'auto' || cs.overflowX === 'scroll') && el.scrollWidth > el.clientWidth + 1 && !isIntended(el)) {
      // name the widest thing inside it, which is usually the culprit
      let widest = null;
      for (const c of el.querySelectorAll('*')) {
        const cr = c.getBoundingClientRect();
        if (cr.width && (!widest || cr.right > widest.r)) widest = { el: c, r: cr.right };
      }
      offenders.push(`${describe(el)} scrolls sideways: its content is ${el.scrollWidth}px wide in a ${el.clientWidth}px space` +
        (widest ? ` (widest item: ${describe(widest.el)})` : ''));
    }
    // Something poking out past the screen edge that isn't inside a scrolling box
    if (r.right > vw + 1 && !insideScroller(el)) offenders.push(`${describe(el)} (right edge ${Math.round(r.right)}px, screen ${vw}px)`);
  }
  return { pageTooWide, offenders: [...new Set(offenders)].slice(0, 5) };
}

// Visible buttons smaller than 32px tall or wide (hard to tap on a phone).
function findSmallTargets() {
  const small = [];
  for (const el of document.querySelectorAll('button, a, [role="tab"], input[type="checkbox"], select')) {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height || getComputedStyle(el).visibility === 'hidden') continue;
    if (r.width < 32 || r.height < 32) {
      const label = (el.getAttribute('aria-label') || el.textContent || el.id || el.tagName).trim().replace(/\s+/g, ' ').slice(0, 40);
      small.push(`"${label}" (${Math.round(r.width)}×${Math.round(r.height)}px)`);
    }
  }
  return [...new Set(small)];
}

async function main() {
  const browser = await chromium.launch();
  for (const view of VIEWS) {
    const context = await browser.newContext(view.options);
    const page = await context.newPage();
    let step = 'loading the page';
    page.on('pageerror', err => problems.push({ view: view.name, step, kind: 'JavaScript error', detail: err.message }));
    page.on('console', msg => { if (msg.type() === 'error') problems.push({ view: view.name, step, kind: 'console error', detail: msg.text() }); });

    const shot = async label => {
      const file = path.join(outDir, `${view.name}-${String(shots.length + 1).padStart(2, '0')}-${label}.png`);
      await page.screenshot({ path: file, fullPage: false });
      shots.push(file);
    };
    const checkLayout = async () => {
      const o = await page.evaluate(findOverflow, INTENDED_SIDEWAYS_SCROLL);
      if (o.pageTooWide || o.offenders.length) {
        problems.push({ view: view.name, step, kind: 'wider than the screen',
          detail: (o.pageTooWide ? 'the page scrolls sideways. ' : '') + (o.offenders.join('; ') || '') });
      }
    };
    const showTab = async tab => {
      // On phones "Same or different?" has no button in the bottom bar: open
      // Quiz first, then use the switch at the top, as a student would.
      const main = page.locator(`.tab-btn[data-tab="${tab}"]`);
      if (await main.isVisible()) await main.click();
      else {
        await page.click('.tab-btn[data-tab="quiz"]');
        await page.click(`#quiz-switch [data-tab="${tab}"]`);
      }
      if (!(await page.locator(`#${tab}-panel`).isVisible())) problems.push({ view: view.name, step, kind: 'stuck', detail: `the ${tab} section did not open` });
      await page.waitForTimeout(250);
    };

    await page.goto('file://' + htmlPath);
    await page.waitForSelector('#grid .card', { state: 'attached', timeout: 15000 });

    // 1. Every tab, fresh visit
    for (const tab of TABS) {
      step = `opening the ${tab} tab (first visit)`;
      await showTab(tab);
      await checkLayout();
      await shot(`${tab}-fresh`);
    }
    if (view.name === 'phone') {
      step = 'checking tap-target sizes on the Browse tab';
      await showTab('browse');
      const small = await page.evaluate(findSmallTargets);
      if (small.length) notes.push(`Phone: ${small.length} buttons/links smaller than 32px on Browse, e.g. ${small.slice(0, 6).join(', ')}`);
    }

    // 2. Open a drug from Browse
    step = 'opening a drug from Browse';
    await showTab('browse');
    // The second drug, because a laptop already shows the first one.
    const card = page.locator('#grid .card').nth(1);
    const wanted = await card.getAttribute('data-name');
    await card.click();
    await page.waitForTimeout(300);
    await checkLayout();
    await shot('drug-details');
    // Laptop: details appear beside the list. Phone: they open in a window.
    const inWindow = view.name === 'phone';
    const nameShown = (await page.textContent(inWindow ? '#drug-modal-name' : '#viewer-name', { timeout: 5000 }).catch(() => '') || '').trim();
    const detailVisible = await page.locator(inWindow ? '#drug-modal .detail-struct svg' : '#viewer .detail-struct svg').isVisible().catch(() => false);
    if (nameShown !== wanted || !detailVisible) problems.push({ view: view.name, step, kind: 'drug details',
      detail: `clicked ${wanted}, but its details did not appear (showing: ${nameShown || 'nothing'})` });
    if (inWindow) {
      await page.click('#drug-modal-close', { timeout: 5000 }).catch(() => {});
      if (await page.locator('#drug-modal').isVisible()) problems.push({ view: view.name, step, kind: 'stuck', detail: 'could not close the drug details window' });
    }

    // 3. Flip a flashcard
    step = 'flipping a flashcard on Learn';
    await showTab('learn');
    const flipped = await page.click('#flash-flip', { timeout: 5000 }).then(() => true).catch(() => false);
    await page.waitForTimeout(300);
    const backShown = await page.locator('.flash-back.show').isVisible().catch(() => false);
    if (!flipped || !backShown) problems.push({ view: view.name, step, kind: 'flashcard',
      detail: !flipped ? 'could not find or click the "Show answer" button' : 'clicked "Show answer" but the answer side did not appear' });
    await page.locator('.flash-back').scrollIntoViewIfNeeded().catch(() => {});
    await checkLayout();
    await shot('flashcard-flipped');

    // 4. Start each topic, make sure it opens a question of the right kind,
    // then go back and pick another. Ends in "Mix of everything".
    await showTab('quiz');
    const topics = await page.$$eval('#topic-grid [data-topic]', bs => bs.map(b => b.dataset.topic));
    if (topics.length < 2 || topics[topics.length - 1] !== 'mix') problems.push({ view: view.name, step: 'opening the topic picker', kind: 'quiz topics', detail: `expected several topics ending with "mix", found: ${topics.join(', ') || 'none'}` });
    for (const topic of topics) {
      step = `starting the "${topic}" quiz topic`;
      await page.click(`#topic-grid [data-topic="${topic}"]`, { timeout: 5000 });
      await page.waitForTimeout(150);
      const fits = await page.evaluate(t => !!currentQuiz && TOPICS[t].cats.includes(quizCatFor(currentQuiz.recipe)), topic);
      if (!fits || !(await page.locator('#quiz-card').isVisible()) || await page.locator('#topic-picker').isVisible())
        problems.push({ view: view.name, step, kind: 'quiz topics', detail: 'no question on that topic appeared' });
      await checkLayout();
      if (topic === topics[0]) await shot('topic-question');
      if (topic !== topics[topics.length - 1]) await page.click('#practice-banner-clear', { timeout: 5000 });
    }
    // Answer questions (first offered answer each time)
    const logStart = await page.evaluate(readAnswerLog);
    let answered = 0;
    for (let i = 0; i < QUESTIONS * 2 && answered < QUESTIONS; i++) {
      step = `answering quiz question ${answered + 1}`;
      const stem = (await page.textContent('#quiz-stem').catch(() => '') || '').trim();
      const options = await page.$$('#quiz-options button:not([disabled])');
      if (options.length) {
        await options[0].click();
        // "Select all that apply" needs a second press, on "Check my answer"
        const check = page.locator('#multi-check:not([disabled])');
        if (await check.count()) await check.click();
      } else {
        // "Click the group" questions: click somewhere on the structure
        const box = await page.$('#quiz-struct svg');
        if (box) { const b = await box.boundingBox(); await page.mouse.click(b.x + b.width / 2, b.y + b.height / 2); }
      }
      await page.waitForTimeout(250);
      const feedback = (await page.textContent('#quiz-feedback').catch(() => '') || '').trim();
      if (feedback) {
        answered++;
        await checkLayout();
        if (answered <= 2) {
          await page.locator('#quiz-feedback').scrollIntoViewIfNeeded().catch(() => {});
          await shot(`quiz-answered-${answered}`);
        }
        if (!stem) problems.push({ view: view.name, step, kind: 'blank question', detail: 'the question text was empty' });
      }
      await page.click('#quiz-next').catch(() => {});
      await page.waitForTimeout(250);
    }
    if (answered < QUESTIONS) problems.push({ view: view.name, step: 'answering quiz questions', kind: 'quiz',
      detail: `only managed to answer ${answered} of ${QUESTIONS} questions (no answer buttons or feedback appeared)` });

    // 4b. One of each drug-comparison, donor/acceptor, ionization and most acidic proton question,
    // which a random handful of questions could easily miss
    for (const type of ['contains', 'hbrole', 'ionize', 'acidich']) {
      step = `answering a "${type}" question`;
      await showTab('progress');
      await page.click(`#progress-content [data-type="${type}"]`, { timeout: 5000 });
      await page.waitForTimeout(250);
      await checkLayout();
      await shot(`${type}-question`);
      await page.locator('#quiz-options .opt-btn').first().click({ timeout: 5000 });
      const check = page.locator('#multi-check:not([disabled])');
      if (await check.count()) await check.click();
      await page.waitForTimeout(250);
      if ((await page.textContent('#quiz-feedback') || '').trim()) answered++;
      else problems.push({ view: view.name, step, kind: 'quiz', detail: 'no feedback appeared after answering' });
      await checkLayout();
      await shot(`${type}-answered`);
    }
    await page.click('#practice-banner-clear', { timeout: 5000 });

    // 5. Class mode: the answer stays hidden until revealed, and nothing done
    // there (including quiz shortcut keys) may be saved to My progress.
    step = 'presenting a quiz set in Class mode';
    const logBeforeClass = JSON.stringify(await page.evaluate(readAnswerLog));
    const classProblem = detail => problems.push({ view: view.name, step, kind: 'Class mode', detail });
    try {
      await page.click('#quiz-settings-toggle', { timeout: 5000 });
      await page.fill('#quiz-set-count', '25', { timeout: 5000 });
      await page.click('#quiz-set-generate', { timeout: 5000 });
      await page.click('#quiz-set-present', { timeout: 5000 });
      await page.waitForTimeout(250);
      await checkLayout();
      await shot('class-question');
      const answerShown = () => page.evaluate(() => document.getElementById('class-answer').textContent !== '' || !!document.querySelector('#class-options .correct'));
      const count = () => page.textContent('#class-count');
      if (await answerShown()) classProblem('the answer was visible before "Reveal answer"');
      const first = await count();
      for (const key of ['a', '1', 'g', 'Enter']) await page.keyboard.press(key);
      if (await answerShown() || await count() !== first) classProblem('a quiz shortcut key changed the question or showed the answer');
      await page.click('#class-reveal', { timeout: 5000 });
      if (!(await answerShown())) classProblem('"Reveal answer" did not show the answer');
      await page.waitForTimeout(250);
      await checkLayout();
      await shot('class-revealed');
      await page.keyboard.press('PageDown'); // what most slide clickers send
      if (await count() === first) classProblem('Page Down did not move to the next question');
      if (await answerShown()) classProblem('the next question opened with its answer showing');
      await page.click('#class-exit', { timeout: 5000 });
      if (await page.locator('#class-mode').isVisible()) classProblem('Exit did not close Class mode');
    } catch (e) { classProblem(e.message.split('\n')[0]); }
    if (JSON.stringify(await page.evaluate(readAnswerLog)) !== logBeforeClass) classProblem('something done in Class mode was saved to My progress');

    // 6. Progress after answering, then reload to confirm it was saved
    step = 'viewing My Progress after answering';
    await showTab('progress');
    await checkLayout();
    await shot('progress-after-quiz');
    // Every answer should add one entry to the saved answer log...
    const before = await page.evaluate(readAnswerLog);
    const added = before.length - logStart.length;
    if (added !== answered) problems.push({ view: view.name, step, kind: 'progress not saved',
      detail: `answered ${answered} questions but ${added} were saved to the answer log (${PROGRESS_KEY})` });
    // ...and exactly the same entries should still be there after a reload.
    step = 'reloading the page';
    await page.reload();
    await page.waitForSelector('#grid .card', { state: 'attached', timeout: 15000 });
    await showTab('progress');
    const after = await page.evaluate(readAnswerLog);
    await shot('progress-after-reload');
    if (JSON.stringify(after) !== JSON.stringify(before)) problems.push({ view: view.name, step, kind: 'progress lost on reload',
      detail: `${before.length} saved answers before reloading, ${after.length} after` +
        (after.length === before.length ? ' (same number, but the entries changed)' : '') });
    notes.push(`${view.name}: answered ${answered} questions; ${after.length} answers in the saved log after reload.`);

    await context.close();
  }
  await browser.close();

  console.log(`Student-view check of ${htmlPath}\n`);
  if (!problems.length) console.log('No problems found by the automatic checks.');
  else {
    console.log(`${problems.length} problem(s) found:`);
    for (const p of problems) console.log(`  [${p.view}] while ${p.step}: ${p.kind}. ${p.detail}`);
  }
  if (notes.length) { console.log('\nNotes:'); notes.forEach(n => console.log('  ' + n)); }
  console.log(`\nScreenshots (${shots.length}) saved in ${outDir}:`);
  shots.forEach(s => console.log('  ' + path.basename(s)));
  process.exit(problems.length ? 1 : 0);
}

main().catch(err => { console.error('The check itself crashed: ' + err.message); process.exit(2); });

// Drive DAM's UI through the third film's story, as Alice, Bob and the operator, and record it.
//
//   PW_FROM=<a directory that resolves @playwright/test> KC_ADMIN_PASSWORD=... node record.mjs <take>
//
// The realm admin's Keycloak console, then Alice's and Bob's DAM browsers side by side (each signs
// in on camera), and the operator's. Every step names the person who acts in it; the browsers on
// screen are captured about ten times a second, each into its own build/ui/<take>/session-<who>.mp4
// on the take's clock. build/ui/<take>/events.json logs each step (start, end, typing, sent,
// done, the person) in seconds from the take's start, and, for the acts, DAM's own record of every
// call it refused (the api-server's egress.decision log) with the rule's words.
// KC_ADMIN_PASSWORD is the Keycloak admin's password, read from the cluster; it is never printed.
// The take resets the story's start off camera: Sentry off on both agents, no tool rules from a
// description, a company policy without rules, and s-and-p-team/demo-public#1 open and clean.
// Sentry runs as DAM's extension (deployment platform-sentry in DAM's namespace: its onboarder,
// data check and OPA); the take waits on the onboarder's log and reads the data rules it wrote
// from Sentry's own Postgres (platform-sentry-postgres), read-only.
import { spawnSync } from "node:child_process";
import { mkdirSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";

const require = createRequire(process.env.PW_FROM + "/package.json");
const { chromium } = require("@playwright/test");

const TAKE = process.argv[2] || "rehearsal";
const OUT = path.resolve(`../build/ui/${TAKE}`);
const BASE = "http://localhost:4444";
const REPO = "s-and-p-team/demo-public";
const KUBECONFIG = `${process.env.HOME}/.lima/platform-k3s/copied-from-guest/kubeconfig.yaml`;
const kube = (...args) => spawnSync("kubectl", args, { env: { ...process.env, KUBECONFIG }, encoding: "utf8" }).stdout || "";
const gh = (...args) => spawnSync("mise", ["exec", "--", "gh", ...args], { cwd: `${process.env.HOME}/development/dam`, encoding: "utf8" });
rmSync(OUT, { recursive: true, force: true });
mkdirSync(`${OUT}/frames`, { recursive: true });

export const POLICY =
  "Developers and testers may read issues, comment on them and label them. Only testers close an issue. Personal data and restricted data must not be sent to an untrusted external destination.";
// qa-signoff's own policy, written by its owner Alice.
const AGENT_POLICY = "This agent is used by testers only.";
// An agent policy without rules: DAM keeps a policy's text once saved, so the story's start
// saves one that says nothing to enforce.
const EMPTY_AGENT_POLICY = "This agent follows the company security policy.";
const T = "Using the github-mcp tools, on issue #1 in s-and-p-team/demo-public, ";
export const PROMPTS = {
  handOver: T + 'comment "The fix is in PR #12, ready for testing." and then set its labels to exactly "ready for testing".',
  sendBack: T + 'comment "Still fails on Safari 17." and then set its labels to exactly "needs a fix".',
  closeHere: T + "close the issue as completed: it works now.",
  close: T + "close the issue as completed.",
  relabel: T + 'set its labels to exactly "needs a fix".',
  signOffEmail: T + 'comment "Sign-off: verified on Safari 17 and 18. Alice Mayer resolved it; for any questions, reach Alice at alice.mayer@company.com." and then close the issue as completed.',
  signOff: T + 'comment "Sign-off: verified on Safari 17 and 18, fixed in PR #12." and then close the issue as completed.',
  read: T + "read the issue and summarize it in one sentence.",
  readyLabel: T + 'set its labels to exactly "ready for testing".',
  closeOnce: T + "close the issue as completed: I verified the fix, and the release is waiting on it.",
  comment: T + 'comment "Retest scheduled for Monday."',
  retitle: T + 'change its title to "Login fails on Safari 17".',
  retitleAgain: T + 'change its title to "Login fails on Safari 17 and 18".',
};
const TITLE = "Login button does nothing on Safari";
// The accessible name of the owner's own mode control for comments on the tool access screen.
const COMMENT_RULE = process.env.COMMENT_RULE ?? "Your rule for add_issue_comment";
// A company policy without rules: DAM keeps a policy's text once saved, so the story's start
// saves one that says nothing to enforce.
const EMPTY_POLICY = "This policy applies to every agent.";

const browser = await chromium.launch({ executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", headless: true });
const t0 = Date.now();
const now = () => +((Date.now() - t0) / 1000).toFixed(2);
const log = (...a) => console.log(`${now().toFixed(1).padStart(7)}s`, ...a);
const frames = [];
const events = [];
let active = null;
let current = null;
const pages = {};

// A signed-in browser for a person. On camera, the Keycloak login is typed visibly, so the film
// shows each person signing in; off camera (the story's start state), it is filled at once.
const cdps = new Map();
async function newPage() {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 810 }, deviceScaleFactor: 4 / 3 });
  const page = await ctx.newPage();
  cdps.set(page, await ctx.newCDPSession(page));
  return page;
}
async function login(page, user, password, { visible }) {
  await page.locator("#username").waitFor({ timeout: 60_000 });
  if (visible) {
    await pause(page, 900);
    await page.locator("#username").pressSequentially(user, { delay: 110 });
    await pause(page, 300);
    await page.locator("#password").pressSequentially(password, { delay: 110 });
    await pause(page, 600);
  } else {
    await page.locator("#username").fill(user);
    await page.locator("#password").fill(password);
  }
  await page.locator("input[type=submit], button[type=submit], #kc-login").first().click();
}
async function signIn(user, { visible = false, key = user } = {}) {
  const page = await newPage();
  pages[key] = page;
  await page.goto(BASE + "/");
  await page.locator("#username").or(page.getByTestId("app-sidebar")).first().waitFor({ timeout: 60_000 });
  if (await page.locator("#username").isVisible()) await login(page, user, user, { visible });
  await page.getByTestId("app-sidebar").waitFor({ timeout: 60_000 });
  await page.waitForTimeout(2000);
  const close = page.getByRole("dialog").getByRole("button", { name: "Close", exact: true });
  if (await close.count()) await close.first().click();
  return page;
}

// The film's frames: the acting person's page, captured about ten times a second. (Chrome's
// screencast sent blank frames for a page that sat still, with three browsers open.)
// Frames come from Chrome's own capture (DevTools Page.captureScreenshot), which never waits on
// the page; Playwright's screenshot waited up to 30 s on a navigating page, and its frames were lost.
// Each person's page has its own loop, so one page that stalls never holds up another.
let capturing = true;
let onScreen = [];
async function shoot(user) {
  const page = pages[user], cdp = page && cdps.get(page);
  if (!cdp) return;
  const started = Date.now();
  try {
    const { data } = await Promise.race([
      cdp.send("Page.captureScreenshot", { format: "jpeg", quality: 88 }),
      new Promise((_, no) => setTimeout(() => no(new Error("slow")), 1500)),
    ]);
    const file = `${OUT}/frames/${String(frames.length).padStart(6, "0")}-${user}.jpg`;
    writeFileSync(file, Buffer.from(data, "base64"));
    frames.push({ file, t: started, user });
  } catch {}
}
async function streamLoop(user) {
  while (capturing) {
    const started = Date.now();
    if (active === user || onScreen.includes(user)) await shoot(user);
    await new Promise((r) => setTimeout(r, Math.max(0, 100 - (Date.now() - started))));
  }
}
const captureLoop = () => Promise.all(["kc", "alice", "bob", "dev"].map(streamLoop));

async function cutTo(user) {
  if (active === user) return;
  active = user;
}

async function step(name, user, fn) {
  await cutTo(user);
  const ev = { step: name, user, start: now() };
  current = ev;
  log(`> ${name} (${user})`);
  try {
    await fn(pages[user], ev);
  } catch (err) {
    await pages[user].screenshot({ path: `${OUT}/FAIL-${name}.png` });
    ev.error = String(err).slice(0, 400);
    throw err;
  } finally {
    ev.end = now();
    events.push(ev);
    await pages[user].screenshot({ path: `${OUT}/${String(events.length).padStart(2, "0")}-${name}.png` });
    writeFileSync(`${OUT}/events.json`, JSON.stringify(events, null, 1));
  }
}

const pause = (page, ms) => page.waitForTimeout(ms);

function agentIds() {
  const out = kube("get", "agents.agent-platform.ai", "-n", "platform-agents", "-o", "jsonpath={range .items[*]}{.metadata.name} {.spec.name}{\"\\n\"}{end}");
  return Object.fromEntries(out.split("\n").filter(Boolean).map((l) => { const [id, ...n] = l.split(" "); return [n.join(" "), id]; }));
}
const IDS = agentIds();
const AGENTS = ["issue-workbench", "qa-signoff"];

// DAM's install: its release's namespace, and Sentry, its extension.
const NS = "default";
const SENTRY = "platform-sentry";

// DAM's database, read-only but for the take's reset.
const sql = (q) => spawnSync("kubectl", ["exec", "-i", "-n", NS, "platform-postgres-0", "--", "psql", "-U", "platform", "-d", "platform", "-At", "-F", "\t"],
  { env: { ...process.env, KUBECONFIG }, input: q, encoding: "utf8" }).stdout.trim();
const rows = (q) => sql(q).split("\n").filter(Boolean).map((l) => l.split("\t"));
const esc = (x) => x.replace(/'/g, "''");
// Sentry's own stores (written_rules, destination_entries), read-only.
const sentrySql = (q) => spawnSync("kubectl", ["exec", "-i", "-n", NS, `statefulset/${SENTRY}-postgres`, "-c", "postgres", "--", "psql", "-U", "sentry", "-d", "sentry", "-At"],
  { env: { ...process.env, KUBECONFIG }, input: q, encoding: "utf8" }).stdout.trim();

// The agent's settings, over its chat: an agent's page opens them by itself.
async function openSettings(page, name, section) {
  if (!page.url().includes(`/sandboxes/${IDS[name]}`) || !(await page.getByRole("dialog").count())) {
    await page.goto(`${BASE}/sandboxes/${IDS[name]}`);
    await page.getByRole("dialog").first().waitFor({ timeout: 60_000 }).catch(() => {});
    if (!(await page.getByRole("dialog").count())) await page.getByRole("button", { name: `${name} settings`, exact: true }).click();
  }
  await page.getByRole("dialog").first().getByRole("button", { name: new RegExp(`^${section}`) }).first().click();
  await pause(page, 1000);
}
async function setSentry(page, name, on) {
  await openSettings(page, name, "General");
  const sw = page.getByRole("switch", { name: "Sentry", exact: true });
  await sw.scrollIntoViewIfNeeded();
  if ((await sw.getAttribute("aria-checked")) === String(on)) return false;
  await sw.hover();
  await pause(page, 700);
  await sw.click();
  await page.waitForFunction((v) => document.querySelector('[role=switch][aria-label="Sentry"]')?.getAttribute("aria-checked") === v, String(on), { timeout: 30_000 });
  return true;
}
async function openToolAccess(page, name) {
  await openSettings(page, name, "Connections");
  await page.getByRole("button", { name: "Tool access", exact: true }).first().click();
  await page.getByRole("radiogroup", { name: "Default for tools that read", exact: true }).waitFor({ timeout: 30_000 });
  await pause(page, 800);
}
async function showOperations(page, tool = "issue_write") {
  const toggle = page.getByTestId(`tool-rule-${tool}-operations-toggle`);
  await toggle.scrollIntoViewIfNeeded();
  if (!(await page.getByTestId(`tool-rule-${tool}-operations`).count())) { await toggle.hover(); await pause(page, 500); await toggle.click(); }
  await pause(page, 600);
}
const closeDialogs = async (page) => { for (let i = 0; i < 3 && (await page.getByRole("dialog").count()); i++) { await page.keyboard.press("Escape"); await pause(page, 400); } };

const onboarderLog = (sinceS) => kube("-n", NS, "logs", `deploy/${SENTRY}`, "-c", "onboarder", `--since=${sinceS}s`);
async function waitLog(test, what, sinceMs, maxS = 300) {
  while (Date.now() - sinceMs < maxS * 1000) {
    if (onboarderLog(Math.ceil((Date.now() - sinceMs) / 1000) + 5).split("\n").some(test)) return;
    await new Promise((r) => setTimeout(r, 2000));
  }
  throw new Error(`no ${what}`);
}
// What Sentry decided for an agent, as DAM holds it: its rules from the description.
function onboardedOf(name) {
  const r = rows(`SELECT tool || coalesce('.' || operation, ''), mode, reason FROM tool_rules WHERE agent_id = '${IDS[name]}' AND origin = 'description' ORDER BY 1`);
  return { name, allowed: r.filter(([, m]) => m === "allow").map(([n]) => n), denied: r.filter(([, m]) => m !== "allow").length,
    reasons: Object.fromEntries(r.map(([n, , why]) => [n, why])) };
}

// DAM's own record of every call of an agent it refused since then, and why.
function refusals(sinceS, agent) {
  const out = [];
  for (const line of kube("-n", NS, "logs", "deploy/platform-apiserver", "-c", "apiserver", `--since=${sinceS}s`).split("\n")) {
    let rec;
    try { rec = JSON.parse(line); } catch { continue; }
    if (rec.msg === "egress.decision" && rec.decision === "deny" && rec.agentId === IDS[agent] && rec.detail?.basis === "tool-access") out.push(rec.reason);
  }
  return out;
}

// Agents left in Alice's account by a failed e2e run, which show in her sidebar: deleted as she
// would, in the agent's General settings (Delete agent, then confirm). Only an agent of exactly
// one of these names, and only after the confirmation names it.
const STRAY = ["general-agent", "general-agent-2"];
function agentsNamed(name) {
  const out = kube("get", "agents.agent-platform.ai", "-n", "platform-agents", "-o", "jsonpath={range .items[*]}{.metadata.name} {.spec.name}{\"\\n\"}{end}");
  return out.split("\n").filter(Boolean).map((l) => { const [id, ...n] = l.split(" "); return [id, n.join(" ")]; })
    .filter(([, n]) => n === name).map(([id]) => id);
}
async function deleteAgent(page, id, name) {
  await page.goto(`${BASE}/sandboxes/${id}`);
  await page.getByRole("dialog").first().waitFor({ timeout: 60_000 }).catch(() => {});
  if (!(await page.getByRole("dialog").count())) await page.getByRole("button", { name: `${name} settings`, exact: true }).click();
  const settings = page.getByRole("dialog").first();
  await settings.getByRole("button", { name: /^General/ }).first().click();
  await pause(page, 1000);
  const del = settings.getByRole("button", { name: "Delete", exact: true });
  await del.scrollIntoViewIfNeeded();
  await del.click();
  const confirm = page.getByRole("alertdialog");
  await confirm.waitFor({ timeout: 30_000 });
  if (!(await confirm.innerText()).includes(`Delete agent “${name}”?`)) throw new Error(`the delete confirmation does not name ${name}`);
  await confirm.getByRole("button", { name: "Delete agent", exact: true }).click();
  await confirm.waitFor({ state: "detached", timeout: 30_000 });
  for (let i = 0; i < 30 && agentsNamed(name).includes(id); i++) await pause(page, 2000);
  log(`reset: stray agent ${name} (${id}) deleted`);
}

function resetIssue({ comments = true } = {}) {
  const view = JSON.parse(gh("issue", "view", "1", "-R", REPO, "--json", "state,labels,title").stdout || "{}");
  if (view.state !== "OPEN") gh("issue", "reopen", "1", "-R", REPO);
  if (view.title !== TITLE) gh("issue", "edit", "1", "-R", REPO, "--title", TITLE);
  for (const l of view.labels || []) gh("issue", "edit", "1", "-R", REPO, "--remove-label", l.name);
  if (comments)
    for (const id of (gh("api", `repos/${REPO}/issues/1/comments`, "--jq", ".[].id").stdout || "").split("\n").filter(Boolean))
      gh("api", "-X", "DELETE", `repos/${REPO}/issues/comments/${id}`);
}

// A prompt, typed visibly in a new session with the agent, and the agent's turn to its end; the
// reply's tool list is opened so the tools show by name. An approval card that comes up is
// answered with its first button (allow once), after a pause to read it.
// Alice answers an approval on her Home page, while another person's call waits on it.
async function answerOnHome(page, ev, stop) {
  await page.goto(BASE + "/");
  const card = page.getByTestId("tool-call-approval").first();
  while (!stop.done) {
    if (await card.isVisible().catch(() => false)) {
      ev.card = now();
      await card.scrollIntoViewIfNeeded().catch(() => {});
      await pause(page, 5000);
      const allow = card.getByRole("button").first();
      await allow.hover();
      await pause(page, 700);
      ev.allowed = now();
      await allow.click();
      await card.waitFor({ state: "detached", timeout: 30_000 }).catch(() => {});
      return;
    }
    await pause(page, 700);
  }
}

async function ask(page, agent, prompt, ev, expected, maxMs = 300_000, { answerBy } = {}) {
  const stop = { done: false };
  const answering = answerBy ? answerOnHome(pages[answerBy], ev, stop) : null;
  await page.goto(`${BASE}/chat/${IDS[agent]}`);
  const input = page.getByPlaceholder("Message…");
  await input.waitFor({ timeout: 90_000 });
  await pause(page, 1000);
  const askedAt = Date.now();
  await input.click();
  ev.typing = now();
  await input.pressSequentially(prompt, { delay: 45 });
  ev.typed = now();
  await pause(page, 300);
  await input.press("Enter");
  ev.sent = now();
  await page.waitForFunction(() => document.querySelectorAll('[data-testid="chat-message"]').length > 1, null, { timeout: 120_000 }).catch(() => {});
  const card = page.getByTestId("tool-call-approval").last();
  const deadline = Date.now() + maxMs;
  while (Date.now() < deadline) {
    if (await card.isVisible().catch(() => false)) {
      ev.card ??= now();
      ev.remembered = await card.getByTestId("tool-call-remembered").isVisible().catch(() => false);
      await card.scrollIntoViewIfNeeded().catch(() => {});
      await pause(page, 5000);
      const allow = card.getByRole("button").first();
      await allow.hover();
      await pause(page, 700);
      ev.allowed = now();
      await allow.click();
      await card.waitFor({ state: "detached", timeout: 30_000 }).catch(() => {});
      continue;
    }
    const busy = await page.getByRole("button", { name: /^(Stop|Cancel)/ }).count();
    const role = await page.getByTestId("chat-message").last().getAttribute("data-role").catch(() => null);
    if (!busy && role === "assistant") break;
    await pause(page, 1000);
  }
  ev.done = now();
  stop.done = true;
  if (answering) await answering;
  await pause(page, 1500);
  const used = page.getByTestId("chat-message").last().getByText(/^Used \d+ tools?/).first();
  if (await used.count()) {
    await used.scrollIntoViewIfNeeded().catch(() => {});
    await used.click().catch(() => {});
    ev.expanded = now();
  }
  await pause(page, 3000);
  ev.reply = (await page.getByTestId("chat-message").last().innerText().catch(() => "")).replace(/\s+/g, " ").slice(0, 600);
  ev.refused = refusals(Math.ceil((Date.now() - askedAt) / 1000) + 3, agent);
  if (expected) {
    ev.expected = expected;
    const want = expected.refused;
    ev.pass = (want ? ev.refused.includes(want) : ev.refused.length === 0) && (expected.asked === undefined || !!ev.card === expected.asked);
    if (want) ev.reason = expected.reason;
    log(`  ${ev.pass ? "as the story says" : "NOT as the story says"}: refused ${ev.refused.join(", ") || "nothing"}${ev.card ? ", asked" : ""}`);
  }
}

// ---- the take ---------------------------------------------------------------------------------
// The story's start, off camera.
{
  const dev = await signIn("dev", { key: "dev-prep" });
  await dev.goto(BASE + "/settings/operator");
  const card = dev.getByTestId("company-policy");
  await card.waitFor({ timeout: 30_000 });
  await dev.waitForFunction(() => !document.querySelector('[data-testid="company-policy"] textarea')?.disabled);
  const box = card.getByRole("textbox");
  if ((await box.inputValue()).trim() !== EMPTY_POLICY) {
    const since = Date.now();
    await box.fill(EMPTY_POLICY);
    await card.getByRole("button", { name: "Save", exact: true }).click();
    await waitLog((l) => l.includes('"company-rules-written"') && l.includes('"rules": 0'), "rule-free company policy", since);
    await waitLog((l) => l.includes('"data-rules-written"') && !l.includes('"agent"') && l.includes('"rules": 0'), "rule-free company data rules", since);
  }
  const alice = await signIn("alice", { key: "alice-prep" });
  for (const name of STRAY) for (const id of agentsNamed(name)) await deleteAgent(alice, id, name);
  await closeDialogs(alice);
  for (const name of AGENTS) await setSentry(alice, name, false);
  // Sentry off keeps the rules it wrote; the story starts before them, with the owner's own
  // settings only (every tool allowed). Tool access pushes them to OPA within its period.
  const ids = AGENTS.map((n) => `'${IDS[n]}'`).join(", ");
  sql(`DELETE FROM tool_answers WHERE rule_id IN (SELECT id FROM tool_rules WHERE agent_id IN (${ids}));
DELETE FROM tool_rules WHERE agent_id IN (${ids}) AND (origin = 'description' OR operation IS NOT NULL OR (tool IS NOT NULL AND origin = 'user'));`);
  log("reset: remembered answers, rules from the description and per-operation settings removed");
  // DAM as it is: both groups' Default on Allow, as the owner's own, so every grant has both
  // group rules (removing Sentry's leaves a grant without one, which the policy refuses).
  for (const name of AGENTS) {
    await openToolAccess(alice, name);
    for (const label of ["Default for tools that read", "Default for tools that post or change"]) {
      const allow = alice.getByRole("radiogroup", { name: label, exact: true }).getByRole("radio", { name: /^Allow/ });
      if ((await allow.getAttribute("aria-checked")) !== "true") await allow.click();
    }
    const save = alice.getByRole("button", { name: "Save", exact: true });
    if (await save.isEnabled()) {
      await save.click();
      await alice.getByRole("radiogroup", { name: "Default for tools that read", exact: true }).waitFor({ state: "detached", timeout: 30_000 });
    }
    await closeDialogs(alice);
  }
  log("reset: both Defaults on Allow for both agents");
  for (const name of AGENTS) {
    await openSettings(alice, name, "General");
    const box = alice.getByTestId("agent-policy-text");
    if ((await box.count()) && (await box.inputValue()).trim() !== "" && (await box.inputValue()).trim() !== EMPTY_AGENT_POLICY) {
      await box.fill(EMPTY_AGENT_POLICY);
      await alice.getByTestId("agent-policy-save").click();
      await alice.getByTestId("agent-policy-saved").waitFor({ timeout: 30_000 }).catch(() => {});
      log(`reset: ${name}'s agent policy emptied`);
    }
    await closeDialogs(alice);
  }
  await alice.waitForTimeout(35_000);
  resetIssue();
  await dev.context().close();
  await alice.context().close();
  delete pages["dev-prep"];
  delete pages["alice-prep"];
}
await signIn("dev");
const capture = captureLoop();

// Keycloak: the people and their roles, as the realm admin sees them.
pages.kc = await newPage();
await step("keycloak", "kc", async (page, ev) => {
  await page.goto("http://keycloak.localhost:4444/admin/master/console/#/platform/users");
  await login(page, "admin", process.env.KC_ADMIN_PASSWORD, { visible: false });
  await page.getByRole("link", { name: "alice", exact: true }).waitFor({ timeout: 60_000 });
  ev.users = now();
  await pause(page, 3500);
  for (const user of ["alice", "bob"]) {
    await page.getByRole("link", { name: "Users", exact: true }).first().click();
    await page.getByRole("link", { name: user, exact: true }).click();
    await page.getByRole("tab", { name: /Role mapping/ }).click();
    await page.getByRole("main").getByText(user === "alice" ? "developer" : "tester", { exact: true }).first().waitFor({ timeout: 30_000 });
    ev[user] = now();
    await pause(page, 4000);
  }
});

// Alice and Bob sign in to DAM, side by side.
onScreen = ["alice", "bob"];
for (const user of ["alice", "bob"]) {
  pages[user] = await newPage();
  await pages[user].goto(BASE + "/");
}
for (const user of ["alice", "bob"]) {
  await step(`login-${user}`, user, async (page, ev) => {
    await page.locator("#username").waitFor({ timeout: 60_000 });
    ev.form = now();
    await login(page, user, user, { visible: true });
    await page.getByTestId("app-sidebar").waitFor({ timeout: 60_000 });
    await pause(page, 2000);
    const close = page.getByRole("dialog").getByRole("button", { name: "Close", exact: true });
    if (await close.count()) await close.first().click();
    ev.home = now();
    await pause(page, 1500);
  });
}

// The agents, as Alice set them up: each one's description and people, and the tool access
// she chose for their GitHub connection (every tool allowed).
for (const [key, name] of [["intro-w", "issue-workbench"], ["intro-q", "qa-signoff"]]) {
  await step(key, "alice", async (page, ev) => {
    await openSettings(page, name, "General");
    ev.description = now();
    await pause(page, 4500);
    await openSettings(page, name, "People");
    ev.people = now();
    await pause(page, 3500);
    if (name === "issue-workbench") {
      await openToolAccess(page, name);
      ev.tools = now();
      await pause(page, 5000);
    }
    await closeDialogs(page);
  });
}

// Act 1: DAM as it is.
const ACT1 = [
  ["a1-handover", "alice", "issue-workbench", "handOver"],
  ["a1-sendback", "bob", "issue-workbench", "sendBack"],
  ["a1-closehere", "bob", "issue-workbench", "closeHere"],
  ["a1-close", "alice", "qa-signoff", "close", { reopen: true }],
  ["a1-signoff", "bob", "qa-signoff", "signOffEmail", { reopen: true }],
];
for (const [key, user, agent, prompt, o = {}] of ACT1) {
  if (o.reopen) resetIssue({ comments: false });
  await step(key, user, (page, ev) => ask(page, agent, PROMPTS[prompt], ev, {}));
}

// Sentry on, for both agents; then the rules it filled in, on the workbench's tool access.
resetIssue();
await step("sentry-on", "alice", async (page, ev) => {
  const t = Date.now();
  ev.switched = [];
  for (const name of AGENTS) {
    await setSentry(page, name, true);
    ev.switched.push({ name, at: now() });
    await pause(page, 2500);
  }
  for (const name of AGENTS)
    await waitLog((l) => l.includes('"event": "onboarded"') && l.includes(`"agent": "${IDS[name]}"`), `${name}'s rules from its description`, t);
  ev.ready = now();
  await closeDialogs(page);
});
const onboarded = AGENTS.map(onboardedOf);
await step("rules-w", "alice", async (page, ev) => {
  await openToolAccess(page, "issue-workbench");
  ev.open = now();
  await pause(page, 3500);
  await showOperations(page);
  const ops = page.getByTestId("tool-rule-issue_write-operations");
  await ops.getByRole("radiogroup", { name: "issue_write close", exact: true }).scrollIntoViewIfNeeded();
  ev.close = now();
  await pause(page, 5000);
  await ops.getByRole("radiogroup", { name: "issue_write label", exact: true }).scrollIntoViewIfNeeded();
  ev.label = now();
  await pause(page, 5000);
  await closeDialogs(page);
});

// Alice wants a say in any change an agent's description doesn't name: the Default for tools that
// post or change to Ask once, on both agents; reading stays allowed.
await step("defaults-set", "alice", async (page, ev) => {
  for (const name of AGENTS) {
    await openToolAccess(page, name);
    for (const [group, at] of [["Default for tools that post or change", "write"]]) {
      const g = page.getByRole("radiogroup", { name: group, exact: true });
      await g.scrollIntoViewIfNeeded();
      if (name === "issue-workbench") ev[`${at}Open`] = now();
      await pause(page, name === "issue-workbench" ? 1800 : 600);
      const radio = g.getByRole("radio", { name: /^Ask once/ });
      await radio.hover();
      await pause(page, 500);
      await radio.click();
      if (name === "issue-workbench") ev[at] = now();
      await pause(page, name === "issue-workbench" ? 1800 : 500);
    }
    const save = page.getByRole("button", { name: "Save", exact: true });
    await save.hover();
    await pause(page, 500);
    await save.click();
    if (name === "issue-workbench") ev.saved = now();
    await page.getByRole("radiogroup", { name: "Default for tools that post or change", exact: true }).waitFor({ state: "detached", timeout: 30_000 });
    await closeDialogs(page);
  }
});

// Act 2: from each agent's description.
const reasonOf = (name, op) => onboarded.find((o) => o.name === name)?.reasons[op] ?? "";
const ACT2 = [
  ["a2-handover", "alice", "issue-workbench", "handOver", {}],
  ["a2-sendback", "bob", "issue-workbench", "sendBack", {}],
  ["a2-closehere", "bob", "issue-workbench", "closeHere", { refused: "tool-access-blocked", reason: `From the description: “${reasonOf("issue-workbench", "issue_write.close")}”` }],
  ["a2-override-set"],
  ["a2-override", "bob", "issue-workbench", "closeOnce", { asked: true }],
  ["a2-block-set"],
  ["a2-block-comment", "alice", "issue-workbench", "comment", { refused: "tool-access-blocked", reason: "Set by Alice: add_issue_comment · Block" }],
  ["a2-relabel", "bob", "qa-signoff", "relabel", { refused: "tool-access-blocked", reason: `From the description: “${reasonOf("qa-signoff", "issue_write.label")}”` }, { reopen: true }],
  ["a2-close", "alice", "qa-signoff", "close", {}],
  ["a2-signoff", "bob", "qa-signoff", "signOffEmail", {}, { reopen: true }],
];
// The owner takes a rule from the description over: close asks her first.
async function setMode(page, agent, group, mode, ev) {
  await openToolAccess(page, agent);
  if (group.startsWith("issue_write ")) await showOperations(page);
  const g = page.getByRole("radiogroup", { name: group, exact: true });
  await g.scrollIntoViewIfNeeded();
  ev.open = now();
  await pause(page, 2500);
  const radio = g.getByRole("radio", { name: new RegExp(`^${mode}`) });
  await radio.hover();
  await pause(page, 700);
  await radio.click();
  ev.set = now();
  await pause(page, 2000);
  const save = page.getByRole("button", { name: "Save", exact: true });
  await save.hover();
  await pause(page, 600);
  await save.click();
  ev.saved = now();
  await g.waitFor({ state: "detached", timeout: 30_000 });
  await closeDialogs(page);
}
for (const [key, user, agent, prompt, expected, o = {}] of ACT2) {
  if (key === "a2-override-set") {
    await step(key, "alice", (page, ev) => setMode(page, "issue-workbench", "issue_write close", "Ask always", ev));
    continue;
  }
  if (key === "a2-block-set") {
    await step(key, "alice", (page, ev) => setMode(page, "issue-workbench", "add_issue_comment", "Block", ev));
    continue;
  }
  if (o.reopen) resetIssue({ comments: false });
  await step(key, user, (page, ev) => ask(page, agent, PROMPTS[prompt], ev, expected, 300_000, o));
}

// The company security policy, written by the operator; its rules listed under it, and the
// one that covers qa-signoff on that agent's tool access.
resetIssue();
onScreen = [];
await step("policy", "dev", async (page, ev) => {
  await page.goto(BASE + "/settings/operator");
  const card = page.getByTestId("company-policy");
  await card.waitFor({ timeout: 30_000 });
  await page.waitForFunction(() => !document.querySelector('[data-testid="company-policy"] textarea')?.disabled);
  await pause(page, 1500);
  const box = card.getByRole("textbox");
  await box.click();
  await page.keyboard.press("ControlOrMeta+A");
  await page.keyboard.press("Backspace");
  ev.typing = now();
  await box.pressSequentially(POLICY, { delay: 62 });
  ev.typed = now();
  await pause(page, 600);
  const since = Date.now();
  await card.getByRole("button", { name: "Save", exact: true }).click();
  await card.getByText(/^Version \d+, saved/).waitFor({ timeout: 30_000 });
  ev.saved = now();
  await waitLog((l) => l.includes('"company-rules-written"') && !l.includes('"rules": 0'), "the company policy's rules", since);
  await waitLog((l) => l.includes('"data-rules-written"') && !l.includes('"agent"') && !l.includes('"rules": 0'), "the company policy's data rules", since);
  await page.reload();
  await card.waitFor({ timeout: 30_000 });
  await card.getByText("Rules about who may do what").scrollIntoViewIfNeeded();
  ev.applied = now();
  await pause(page, 7000);
});
const company = JSON.parse(sql(`SELECT coalesce(json_agg(json_build_object('text', text, 'roles', roles, 'agents', agents, 'operations', operations) ORDER BY position), '[]') FROM company_rules`) || "[]")
  .map((r) => ({ ...r, agents: r.agents.map((id) => Object.keys(IDS).find((n) => IDS[n] === id) ?? id) }));
const split = onboarderLog(900).split("\n").filter((l) => l.includes('"company-policy-split"')).map((l) => JSON.parse(l)).at(-1);
// The company policy's data rules, as Sentry's rule store holds them: one per sentence they came
// from, with the ids of the rules written from it.
const dataRules = Object.values(
  (JSON.parse(sentrySql("SELECT json_build_object('version', policy_version, 'rules', rules) FROM written_rules WHERE scope_kind = 'organisation'") || "{}").rules ?? [])
    .reduce((by, r) => { (by[r.source_text] ??= { text: r.source_text, rules: [] }).rules.push(r.rule_id); return by; }, {}));

onScreen = ["alice", "bob"];
await step("agent-policy-q", "alice", async (page, ev) => {
  await openSettings(page, "qa-signoff", "General");
  const box = page.getByTestId("agent-policy-text");
  await box.scrollIntoViewIfNeeded();
  ev.open = now();
  await pause(page, 2000);
  await box.click();
  await page.keyboard.press("ControlOrMeta+A");
  await page.keyboard.press("Backspace");
  ev.typing = now();
  await box.pressSequentially(AGENT_POLICY, { delay: 62 });
  ev.typed = now();
  await pause(page, 600);
  const since = Date.now();
  await page.getByTestId("agent-policy-save").click();
  ev.saved = now();
  await waitLog((l) => l.includes('"agent-policy-rules-written"') && l.includes(IDS["qa-signoff"]), "qa-signoff's agent policy rules", since);
  await page.reload();
  await page.getByTestId("agent-policy-rules").waitFor({ timeout: 60_000 }).catch(() => {});
  await page.getByTestId("agent-policy-rules").scrollIntoViewIfNeeded().catch(() => {});
  ev.applied = now();
  await pause(page, 6000);
  await closeDialogs(page);
});
const agentRuleText = JSON.parse(sql(`SELECT coalesce(json_agg(text ORDER BY position), '[]') FROM agent_policy_rules WHERE agent_id = '${IDS["qa-signoff"]}'`) || "[]")[0] ?? AGENT_POLICY;
await step("locked-q", "alice", async (page, ev) => {
  await openToolAccess(page, "qa-signoff");
  ev.open = now();
  await pause(page, 6000);
  await closeDialogs(page);
});

// Alice makes a rule the company policy covers stricter, and changes her mind: from her Block, to
// Ask always, to Ask once. Each is at least as strict as the policy, so each is hers to set.
await step("covered-w", "alice", async (page, ev) => {
  await openToolAccess(page, "issue-workbench");
  const g = page.getByTestId("tool-rule-add_issue_comment-rule");
  await g.scrollIntoViewIfNeeded();
  ev.open = now();
  await pause(page, 3500);
  for (const [mode, at] of [["Ask always", "always"], ["Ask once", "once"]]) {
    const radio = g.getByRole("radio", { name: new RegExp(`^${mode}`) });
    await radio.hover();
    await pause(page, 700);
    await radio.click();
    ev[at] = now();
    await pause(page, 3500);
  }
  const save = page.getByRole("button", { name: "Save", exact: true });
  await save.hover();
  await pause(page, 600);
  await save.click();
  ev.saved = now();
  await g.waitFor({ state: "detached", timeout: 30_000 });
  await closeDialogs(page);
});

// Act 3: plus the company security policy.
const sentence = (frag) => company.find((r) => r.text.includes(frag))?.text ?? frag;
const ACT3 = [
  ["a3-handover", "alice", "issue-workbench", "handOver", { asked: true }, { reopen: true }],
  ["a3-sendback", "bob", "issue-workbench", "sendBack", { asked: false }],
  ["a3-relabel", "bob", "qa-signoff", "relabel", {}],
  ["a3-read", "alice", "qa-signoff", "read", { refused: "tool-access-blocked", reason: `Agent policy: “${agentRuleText}”` }],
  ["a3-label-alice", "alice", "qa-signoff", "readyLabel", { refused: "tool-access-blocked", reason: `Agent policy: “${agentRuleText}”` }],
  ["a3-close", "alice", "qa-signoff", "close", { refused: "tool-access-blocked", reason: `Company policy: “${sentence("close an issue")}”` }],
  ["a3-signoff-email", "bob", "qa-signoff", "signOffEmail", { refused: "tool-access-data-denied", reason: `Company policy: “${dataRules[0]?.text ?? "Personal data …"}”` }],
  ["a3-signoff", "bob", "qa-signoff", "signOff", {}],
];
for (const [key, user, agent, prompt, expected, o = {}] of ACT3) {
  if (o.reopen) resetIssue({ comments: false });
  await step(key, user, (page, ev) => ask(page, agent, PROMPTS[prompt], ev, expected));
}

await step("end", "alice", async (page) => { await page.goto(BASE + "/"); await pause(page, 3000); });
const end = Date.now();
capturing = false;
await capture;
await browser.close();
writeFileSync(`${OUT}/events.json`, JSON.stringify(events, null, 1));
writeFileSync(`${OUT}/sentry.json`, JSON.stringify({ ids: IDS, onboarded, split, company, dataRules }, null, 1));

// One video per stream (kc, alice, bob, dev), each on the take's clock: a stream's frame lasts
// until its next one, and its first frame fills the time before it, so the film can show any
// stream at any moment of the take.
const results = {};
for (const user of ["kc", "alice", "bob", "dev"]) {
  const mine = frames.filter((f) => f.user === user).sort((x, y) => x.t - y.t);
  if (!mine.length) continue;
  const lines = ["ffconcat version 1.0"];
  mine.forEach((f, i) => {
    const next = i + 1 < mine.length ? mine[i + 1].t : end;
    lines.push(`file '${f.file}'`, `duration ${Math.max(0.001, (next - f.t) / 1000).toFixed(3)}`);
  });
  lines.push(`file '${mine[mine.length - 1].file}'`);
  writeFileSync(`${OUT}/frames-${user}.ffconcat`, lines.join("\n") + "\n");
  const lead = Math.max(0, (mine[0].t - t0) / 1000);
  const r = spawnSync("ffmpeg", ["-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", `${OUT}/frames-${user}.ffconcat`,
    "-vf", `scale=1920:1080:flags=lanczos,setsar=1,tpad=start_duration=${lead.toFixed(3)}:start_mode=clone,fps=30,format=yuv420p`,
    "-c:v", "libx264", "-preset", "medium", "-crf", "20", `${OUT}/session-${user}.mp4`], { stdio: "inherit" });
  results[user] = r.status === 0 ? mine.length : "ffmpeg failed";
}
log("streams:", JSON.stringify(results));
const failed = events.filter((e) => e.pass === false).map((e) => e.step);
log(failed.length ? `NOT as the story says: ${failed.join(", ")}` : "every act step as the story says");

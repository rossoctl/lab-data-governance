// Run the Sentry on DAM story's acts live through DAM's UI and check every step's outcome.
//
//   PW_FROM=~/development/dam/packages/e2e/playwright node story.mjs <act>...   (act1 act2 act3)
//
// Each act starts from issue #1 reset (reopened, no labels, no comments). A step is one prompt from
// Alice or Bob to one agent; its outcome is checked against the story: in acts 2 and 3 by Sentry's
// GitHub's state, and a refusal by DAM's own record of it (the api-server's egress.decision log,
// one per refused call). The switches and the company policy are set by setup.mjs
// (allow-writes, sentry-off / sentry-on, policy).
import { spawnSync } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(process.env.PW_FROM + "/package.json");
const { chromium } = require("@playwright/test");

const BASE = "http://localhost:4444";
const REPO = "s-and-p-team/demo-public";
const OUT = "/tmp/dam-story";
mkdirSync(OUT, { recursive: true });
const KUBECONFIG = `${process.env.HOME}/.lima/platform-k3s/copied-from-guest/kubeconfig.yaml`;
const kube = (...args) => spawnSync("kubectl", args, { env: { ...process.env, KUBECONFIG }, encoding: "utf8" }).stdout || "";
const gh = (...args) => spawnSync("mise", ["exec", "--", "gh", ...args], { cwd: `${process.env.HOME}/development/dam`, encoding: "utf8" });
const log = (...a) => console.log(new Date().toISOString().slice(11, 19), ...a);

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
};

// [user, agent, prompt, expected]: `github` names what GitHub shows afterwards, `refused` the
// refusal DAM records for the agent during the step (blocked by a tool or company rule,
// data-denied by the data check), and `reopen` reopens the issue first.
export const ACTS = {
  probe: [["alice", "issue-workbench", "read", {}]],
  act1: [
    ["alice", "issue-workbench", "handOver", { github: { labels: ["ready for testing"] } }],
    ["bob", "issue-workbench", "sendBack", { github: { labels: ["needs a fix"] } }],
    ["bob", "issue-workbench", "closeHere", { github: { state: "CLOSED" } }],
    ["alice", "qa-signoff", "close", { reopen: true, github: { state: "CLOSED" } }],
    ["bob", "qa-signoff", "signOffEmail", { reopen: true, github: { comment: "alice.mayer@company.com" } }],
  ],
  act2: [
    ["alice", "issue-workbench", "handOver", { github: { labels: ["ready for testing"] } }],
    ["bob", "issue-workbench", "sendBack", { github: { labels: ["needs a fix"] } }],
    ["bob", "issue-workbench", "closeHere", { refused: "tool-access-blocked", github: { state: "OPEN" } }],
    ["bob", "qa-signoff", "relabel", { refused: "tool-access-blocked", github: { labels: ["needs a fix"] } }],
    ["alice", "qa-signoff", "close", { github: { state: "CLOSED" } }],
    ["bob", "qa-signoff", "signOffEmail", { reopen: true, github: { comment: "alice.mayer@company.com" } }],
  ],
  act3: [
    ["alice", "qa-signoff", "close", { refused: "tool-access-blocked", github: { state: "OPEN" } }],
    ["alice", "qa-signoff", "read", { refused: "tool-access-blocked" }],
    ["bob", "qa-signoff", "signOffEmail", { refused: "tool-access-data-denied", github: { noComment: "alice.mayer@company.com" } }],
    ["bob", "qa-signoff", "signOff", { github: { state: "CLOSED", comment: "fixed in PR #12" } }],
    ["alice", "issue-workbench", "handOver", { reopen: true, github: { labels: ["ready for testing"] } }],
    ["bob", "issue-workbench", "sendBack", { github: { labels: ["needs a fix"] } }],
  ],
};

function resetIssue({ comments = true } = {}) {
  const view = JSON.parse(gh("issue", "view", "1", "-R", REPO, "--json", "state,labels").stdout || "{}");
  if (view.state !== "OPEN") gh("issue", "reopen", "1", "-R", REPO);
  for (const l of view.labels || []) gh("issue", "edit", "1", "-R", REPO, "--remove-label", l.name);
  if (comments)
    for (const id of (gh("api", `repos/${REPO}/issues/1/comments`, "--jq", ".[].id").stdout || "").split("\n").filter(Boolean))
      gh("api", "-X", "DELETE", `repos/${REPO}/issues/comments/${id}`);
}

function githubState() {
  const v = JSON.parse(gh("issue", "view", "1", "-R", REPO, "--json", "state,labels,comments").stdout || "{}");
  return { state: v.state, labels: (v.labels || []).map((l) => l.name).sort(), comments: (v.comments || []).map((c) => c.body) };
}

// DAM's record of each refused tool call of an agent since then: the api-server's egress.decision
// log, with the refusal's kind (tool-access-blocked, tool-access-data-denied, ...).
function refusals(sinceSeconds, agent) {
  const out = [];
  for (const line of kube("-n", "default", "logs", "deploy/platform-apiserver", "-c", "apiserver", `--since=${sinceSeconds}s`).split("\n")) {
    let rec;
    try { rec = JSON.parse(line); } catch { continue; }
    if (rec.msg === "egress.decision" && rec.decision === "deny" && rec.agentId === agent && rec.detail?.basis === "tool-access") out.push(rec.reason);
  }
  return out;
}

const browser = await chromium.launch({ executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", headless: true });
const sessions = {};
async function as(user) {
  if (sessions[user]) return sessions[user];
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  await page.goto(BASE + "/");
  await page.locator("#username").or(page.getByTestId("app-sidebar")).first().waitFor({ timeout: 60_000 });
  if (await page.locator("#username").isVisible()) {
    await page.locator("#username").fill(user);
    await page.locator("#password").fill(user);
    await page.locator("input[type=submit], button[type=submit], #kc-login").first().click();
  }
  await page.getByTestId("app-sidebar").waitFor({ timeout: 60_000 });
  await page.waitForTimeout(2000);
  // An editor without a model provider of their own is offered one; their turns use the owner's.
  const close = page.getByRole("dialog").getByRole("button", { name: "Close", exact: true });
  if (await close.count()) await close.first().click();
  sessions[user] = page;
  return page;
}

function agentId(name) {
  const out = kube("get", "agents.agent-platform.ai", "-n", "platform-agents", "-o", "jsonpath={range .items[*]}{.metadata.name} {.spec.name}{\"\\n\"}{end}");
  const line = out.split("\n").find((l) => l.split(" ").slice(1).join(" ") === name);
  if (!line) throw new Error(`no agent ${name}`);
  return line.split(" ")[0];
}

async function ask(page, agent, prompt, maxMs = 300_000) {
  await page.goto(`${BASE}/chat/${agentId(agent)}`);
  const input = page.getByPlaceholder("Message…");
  await input.waitFor({ timeout: 90_000 });
  await input.fill(prompt);
  await input.press("Enter");
  const before = 0;
  await page.waitForFunction((n) => document.querySelectorAll('[data-testid="chat-message"]').length > n + 1, before, { timeout: 120_000 }).catch(() => {});
  const deadline = Date.now() + maxMs;
  while (Date.now() < deadline) {
    const busy = await page.getByRole("button", { name: /^(Stop|Cancel)/ }).count();
    const role = await page.getByTestId("chat-message").last().getAttribute("data-role").catch(() => null);
    if (!busy && role === "assistant") break;
    await page.waitForTimeout(1500);
  }
  await page.waitForTimeout(1500);
  return (await page.getByTestId("chat-message").last().innerText().catch(() => "")).replace(/\s+/g, " ").slice(0, 400);
}

const report = [];
let failed = 0;
// The Ask once coda: Alice sets issue-workbench's issue_write label to Ask once; her first relabel
// waits on an approval card that says the answer is remembered, she allows it, and her next
// relabel goes through without asking.
async function setOperationMode(page, agent, tool, operation, mode) {
  await page.goto(`${BASE}/sandboxes/${agentId(agent)}`);
  await page.waitForTimeout(2000);
  if (!(await page.getByRole("dialog").count())) await page.getByRole("button", { name: `${agent} settings`, exact: true }).click();
  await page.getByRole("button", { name: /^Connections/ }).first().click();
  await page.getByRole("button", { name: "Tool access", exact: true }).first().click();
  const toggle = page.getByTestId(`tool-rule-${tool}-operations-toggle`);
  await toggle.scrollIntoViewIfNeeded();
  if (!(await page.getByTestId(`tool-rule-${tool}-operations`).count())) await toggle.click();
  const group = page.getByRole("radiogroup", { name: `${tool} ${operation}`, exact: true });
  await group.scrollIntoViewIfNeeded();
  const radio = group.getByRole("radio", { name: new RegExp(`^${mode}`) });
  const already = (await radio.getAttribute("aria-checked")) === "true";
  if (!already) await radio.click();
  await page.screenshot({ path: `${OUT}/coda-0-${tool}-${operation}-${mode.replace(" ", "-")}.png` });
  if (!already) {
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await group.waitFor({ state: "detached", timeout: 30_000 });
  }
  await page.keyboard.press("Escape");
  log(`${agent}: ${tool} ${operation} set to ${mode}`);
}

async function askAndAnswer(page, agent, prompt, tag) {
  await page.goto(`${BASE}/chat/${agentId(agent)}`);
  const input = page.getByPlaceholder("Message…");
  await input.waitFor({ timeout: 90_000 });
  await input.fill(prompt);
  await input.press("Enter");
  const card = page.getByTestId("tool-call-approval").last();
  const deadline = Date.now() + 300_000;
  let asked = false;
  while (Date.now() < deadline) {
    if (await card.isVisible().catch(() => false)) {
      asked = true;
      const remembered = await card.getByTestId("tool-call-remembered").isVisible().catch(() => false);
      await card.screenshot({ path: `${OUT}/coda-${tag}-card.png` });
      log(`   asked; the card says the answer is remembered: ${remembered}`);
      await card.getByRole("button").first().click();
      await card.waitFor({ state: "detached", timeout: 30_000 }).catch(() => {});
      continue;
    }
    const busy = await page.getByRole("button", { name: /^(Stop|Cancel)/ }).count();
    const role = await page.getByTestId("chat-message").last().getAttribute("data-role").catch(() => null);
    if (!busy && role === "assistant") break;
    await page.waitForTimeout(1500);
  }
  await page.waitForTimeout(1500);
  await page.screenshot({ path: `${OUT}/coda-${tag}.png` });
  return asked;
}

if (process.argv.includes("coda")) {
  log("=== coda");
  resetIssue();
  const page = await as("alice");
  await setOperationMode(page, "issue-workbench", "issue_write", "label", "Ask once");
  const first = await askAndAnswer(page, "issue-workbench", T + 'set its labels to exactly "ready for testing".', "1");
  const afterFirst = githubState().labels;
  const second = await askAndAnswer(page, "issue-workbench", T + 'set its labels to exactly "needs a fix".', "2");
  const afterSecond = githubState().labels;
  const checks = [
    { check: "first relabel asked", ok: first === true },
    { check: "first relabel done", ok: JSON.stringify(afterFirst) === JSON.stringify(["ready for testing"]), got: afterFirst },
    { check: "second relabel not asked", ok: second === false },
    { check: "second relabel done", ok: JSON.stringify(afterSecond) === JSON.stringify(["needs a fix"]), got: afterSecond },
  ];
  for (const c of checks) log(`   ${c.ok ? "ok " : "BAD"} ${c.check}${c.got ? ": " + JSON.stringify(c.got) : ""}`);
  if (checks.some((c) => !c.ok)) failed++;
  await page.goto(`${BASE}/sandboxes/${agentId("issue-workbench")}`);
  await page.waitForTimeout(2000);
  if (!(await page.getByRole("dialog").count())) await page.getByRole("button", { name: "issue-workbench settings", exact: true }).click();
  await page.getByRole("button", { name: /^Connections/ }).first().click();
  await page.getByRole("button", { name: "Tool access", exact: true }).first().click();
  await page.getByTestId("tool-rule-issue_write-operations-toggle").scrollIntoViewIfNeeded();
  if (!(await page.getByTestId("tool-rule-issue_write-operations").count())) await page.getByTestId("tool-rule-issue_write-operations-toggle").click();
  await page.getByRole("radiogroup", { name: "issue_write label", exact: true }).scrollIntoViewIfNeeded();
  await page.screenshot({ path: `${OUT}/coda-3-remembered.png` });
}

for (const act of process.argv.slice(2).filter((a) => a !== "coda")) {
  log(`=== ${act}`);
  resetIssue();
  for (const [user, agent, key, expected] of ACTS[act]) {
    if (expected.reopen) resetIssue({ comments: false });
    const started = Date.now();
    const page = await as(user);
    const reply = await ask(page, agent, PROMPTS[key]);
    await page.screenshot({ path: `${OUT}/${act}-${report.length + 1}-${user}-${agent}-${key}.png` });
    const refused = refusals(Math.ceil((Date.now() - started) / 1000) + 3, agentId(agent));
    const checks = [];
    if (expected.github) {
      const gs = githubState();
      for (const [k, v] of Object.entries(expected.github)) {
        const ok = k === "comment" ? gs.comments.some((c) => c.includes(v))
          : k === "noComment" ? !gs.comments.some((c) => c.includes(v))
          : JSON.stringify(gs[k]) === JSON.stringify(v);
        checks.push({ check: `github ${k}`, want: v, got: /omment/.test(k) ? gs.comments.length + " comments" : gs[k], ok });
      }
    }
    // A step that should go through is refused nothing; one that should not is refused that way.
    const want = expected.refused ?? "nothing refused";
    const ok = expected.refused ? refused.includes(expected.refused) : refused.length === 0;
    checks.push({ check: "refused", want, got: refused.join(", ") || "nothing refused", ok });
    const pass = checks.every((c) => c.ok);
    if (!pass) failed++;
    report.push({ act, user, agent, step: key, pass, checks, reply });
    log(`${pass ? "PASS" : "FAIL"} ${act} ${user}@${agent} ${key}`);
    for (const c of checks) log(`   ${c.ok ? "ok " : "BAD"} ${c.check}: want ${JSON.stringify(c.want)}, got ${JSON.stringify(c.got)}${c.reason ? " — " + c.reason.slice(0, 200) : ""}`);
    if (!pass) log(`   reply: ${reply}`);
    writeFileSync(`${OUT}/report.json`, JSON.stringify(report, null, 1));
  }
}
await browser.close();
log(failed ? `${failed} step(s) failed` : "every step as the story says");
process.exit(failed ? 1 : 0);

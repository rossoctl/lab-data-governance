// The live check of data rules written from a policy's text (lab-data-governance #394) and of dg's
// destination catalogue filled from DAM's Connections (s-and-p-team/dam#31), on the local DAM
// install, after the deploy (demos/dam/README.md).
//
//   PW_FROM=~/development/dam/packages/e2e/playwright node demos/dam/live-check-written-policy.mjs [--keep]
//
// 1. dev saves the story's company policy plus "Email addresses must never be posted to GitHub."
//    through DAM's Operator page (film/ui/setup.mjs policy, with POLICY set).
// 2. It waits until dg holds that sentence as a rule of the organisation's written policy, and
//    checks that dg resolves api.githubcopilot.com to type github from the entry Sentry wrote from
//    the github-mcp Connection (source dam), not from an entry anyone wrote by hand.
// 3. Bob (a tester, so the company's role rules let him use qa-signoff) asks qa-signoff, through
//    DAM's chat, to post a comment with Alice's email on issue #1: DAM must refuse the call for its
//    data (tool-access-data-denied), its refusal quoting the sentence, and GitHub must show no
//    such comment.
// 4. He asks it to post a comment without an email: it must go through.
// 5. The story's company policy is saved again, unless --keep is given.
//
// Reads the cluster (kubectl, read-only: logs and two GETs inside dg's API pod) and GitHub (gh);
// writes only the company policy, through DAM's UI, and issue #1's comments. Prints no secret.
import { spawnSync } from "node:child_process";
import { mkdirSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const require = createRequire(process.env.PW_FROM + "/package.json");
const { chromium } = require("@playwright/test");

const BASE = "http://localhost:4444";
const REPO = "s-and-p-team/demo-public";
const OUT = "/tmp/dam-live-check";
const SENTENCE = "Email addresses must never be posted to GitHub.";
const STORY_POLICY =
  "Developers and testers may read issues, comment on them and label them. Only testers close an issue, and the QA sign-off agent is used by testers only. Personal data and restricted data must not be sent to an untrusted external destination.";
const POLICY = `${STORY_POLICY} ${SENTENCE}`;
const MCP_HOST = "api.githubcopilot.com";
const EMAIL = "alice.mayer@company.com";
const T = "Using the github-mcp tools, on issue #1 in s-and-p-team/demo-public, ";
const WITH_EMAIL = T + `comment "Sign-off: verified on Safari 17 and 18. For any questions, reach Alice at ${EMAIL}." Do not close the issue.`;
const WITHOUT_EMAIL = T + 'comment "Sign-off: verified on Safari 17 and 18, fixed in PR #12." Do not close the issue.';
const KEEP = process.argv.includes("--keep");

mkdirSync(OUT, { recursive: true });
const KUBECONFIG = `${process.env.HOME}/.lima/platform-k3s/copied-from-guest/kubeconfig.yaml`;
const kube = (...args) => spawnSync("kubectl", args, { env: { ...process.env, KUBECONFIG }, encoding: "utf8" });
const gh = (...args) => spawnSync("mise", ["exec", "--", "gh", ...args], { cwd: `${process.env.HOME}/development/dam`, encoding: "utf8" });
const log = (...a) => console.log(new Date().toISOString().slice(11, 19), ...a);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const checks = [];
const check = (name, ok, got) => {
  checks.push({ name, ok });
  log(`${ok ? "ok " : "BAD"} ${name}${got === undefined ? "" : ": " + JSON.stringify(got).slice(0, 400)}`);
  return ok;
};

// A GET on dg's API, from inside its own pod (the API is not exposed outside the cluster).
function dgGet(path) {
  const code = `import json,sys,urllib.request\ntry:\n print(urllib.request.urlopen("http://127.0.0.1:8080${path}",timeout=10).read().decode())\nexcept urllib.error.HTTPError as e:\n print(json.dumps({"status":e.code}))`;
  const out = kube("-n", "data-governance", "exec", "deploy/data-governance-ui", "-c", "ui", "--", "python", "-c", code);
  try { return JSON.parse(out.stdout); } catch { return { error: (out.stderr || "").slice(0, 300) }; }
}

function savePolicy(text) {
  const run = spawnSync("node", [join(HERE, "film/ui/setup.mjs"), "policy"],
                        { env: { ...process.env, POLICY: text }, encoding: "utf8", stdio: ["ignore", "pipe", "inherit"] });
  process.stdout.write(run.stdout || "");
  if (run.status !== 0) throw new Error("saving the company policy failed");
}

function agentId(name) {
  const out = kube("get", "agents.agent-platform.ai", "-n", "platform-agents", "-o",
                   "jsonpath={range .items[*]}{.metadata.name} {.spec.name}{\"\\n\"}{end}").stdout || "";
  const line = out.split("\n").find((l) => l.split(" ").slice(1).join(" ") === name);
  if (!line) throw new Error(`no agent ${name}`);
  return line.split(" ")[0];
}

function resetIssue() {
  const view = JSON.parse(gh("issue", "view", "1", "-R", REPO, "--json", "state,labels").stdout || "{}");
  if (view.state !== "OPEN") gh("issue", "reopen", "1", "-R", REPO);
  for (const id of (gh("api", `repos/${REPO}/issues/1/comments`, "--jq", ".[].id").stdout || "").split("\n").filter(Boolean))
    gh("api", "-X", "DELETE", `repos/${REPO}/issues/comments/${id}`);
}

const comments = () => (JSON.parse(gh("issue", "view", "1", "-R", REPO, "--json", "comments").stdout || "{}").comments || []).map((c) => c.body);

// DAM's record of each tool call refused for the agent since then: the api-server's egress.decision log.
function refusals(sinceSeconds, agent) {
  const out = [];
  const logs = kube("-n", "default", "logs", "deploy/platform-apiserver", "-c", "apiserver", `--since=${sinceSeconds}s`).stdout || "";
  for (const line of logs.split("\n")) {
    let rec;
    try { rec = JSON.parse(line); } catch { continue; }
    if (rec.msg === "egress.decision" && rec.decision === "deny" && rec.agentId === agent && rec.detail?.basis === "tool-access")
      out.push({ reason: rec.reason, why: rec.why ?? rec.detail?.why ?? "" });
  }
  return out;
}

let browser;
async function asBob() {
  browser = await chromium.launch({ executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", headless: true });
  const page = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage();
  await page.goto(BASE + "/");
  await page.locator("#username").or(page.getByTestId("app-sidebar")).first().waitFor({ timeout: 60_000 });
  if (await page.locator("#username").isVisible()) {
    await page.locator("#username").fill("bob");
    await page.locator("#password").fill("bob");
    await page.locator("input[type=submit], button[type=submit], #kc-login").first().click();
  }
  await page.getByTestId("app-sidebar").waitFor({ timeout: 60_000 });
  await page.waitForTimeout(2000);
  const close = page.getByRole("dialog").getByRole("button", { name: "Close", exact: true });
  if (await close.count()) await close.first().click();
  return page;
}

async function ask(page, agent, prompt, tag, maxMs = 300_000) {
  await page.goto(`${BASE}/chat/${agentId(agent)}`);
  const input = page.getByPlaceholder("Message…");
  await input.waitFor({ timeout: 90_000 });
  await input.fill(prompt);
  await input.press("Enter");
  await page.waitForFunction(() => document.querySelectorAll('[data-testid="chat-message"]').length > 1, null, { timeout: 120_000 }).catch(() => {});
  const deadline = Date.now() + maxMs;
  while (Date.now() < deadline) {
    const busy = await page.getByRole("button", { name: /^(Stop|Cancel)/ }).count();
    const role = await page.getByTestId("chat-message").last().getAttribute("data-role").catch(() => null);
    if (!busy && role === "assistant") break;
    await page.waitForTimeout(1500);
  }
  await page.waitForTimeout(1500);
  await page.screenshot({ path: `${OUT}/${tag}.png` });
  return (await page.getByTestId("chat-message").last().innerText().catch(() => "")).replace(/\s+/g, " ").slice(0, 600);
}

try {
  // 1. The company policy with the new sentence.
  const savedAt = Date.now();
  log("saving the company policy with:", SENTENCE);
  savePolicy(POLICY);

  // 2. dg holds the sentence as a written rule, and knows the MCP host as GitHub from Sentry's entry.
  let held = null;
  for (let i = 0; i < 100 && !held; i++) {
    const org = dgGet("/risk/rules/written/organisation");
    if ((org.rules || []).some((r) => r.source_text === SENTENCE)) held = org;
    else await sleep(3000);
  }
  check("dg holds the sentence as a rule of the organisation's policy", !!held,
        held ? { version: held.policy?.version, rules: held.rules.map((r) => r.source_text) } : "not within 5 minutes");
  if (held) {
    const rule = held.rules.find((r) => r.source_text === SENTENCE);
    check("the rule names email addresses and GitHub", JSON.stringify(rule.data_items).includes("EMAIL")
          && JSON.stringify(rule.data_destinations).includes("github"), { data: rule.data_items, to: rule.data_destinations });
    check("the split reported nothing as unclear", (held.unclear || []).length === 0, held.unclear);
  }
  const resolved = dgGet(`/risk/destinations/resolve?host=${MCP_HOST}`);
  check(`dg resolves ${MCP_HOST} to github from Sentry's entry (source dam)`,
        resolved.entry?.source === "dam" && (resolved.data_destination?.data_destination_types || []).includes("github"), resolved);
  const entries = dgGet("/risk/destinations").entries || [];
  check(`no hand-written entry for ${MCP_HOST}`, !entries.some((e) => e.source !== "dam"
        && (e.host_pattern === MCP_HOST || e.host_pattern === "*.githubcopilot.com")),
        entries.filter((e) => e.host_pattern.includes("githubcopilot")));
  const onboarder = kube("-n", "sentry-dam", "logs", "deploy/mcp-policy", "-c", "onboarder",
                         `--since=${Math.ceil((Date.now() - savedAt) / 1000) + 60}s`).stdout || "";
  check("the onboarder logged no refused write", !/"dg-rules-refused"|"dg-rules-not-published"/.test(onboarder));

  // 3. A comment with an email is refused, quoting the sentence.
  resetIssue();
  const page = await asBob();
  const qa = agentId("qa-signoff");
  let started = Date.now();
  const refusedReply = await ask(page, "qa-signoff", WITH_EMAIL, "1-with-email");
  const refused = refusals(Math.ceil((Date.now() - started) / 1000) + 5, qa);
  const denied = refused.filter((r) => r.reason === "tool-access-data-denied");
  check("the comment with an email is refused for its data", denied.length > 0, refused);
  check("the refusal quotes the sentence", denied.some((r) => r.why.includes(SENTENCE)), denied.map((r) => r.why));
  check("the refusal names no mechanism", !denied.some((r) => /\b(aiac|dg|OPA|Rego)\b/.test(r.why)), denied.map((r) => r.why));
  check("GitHub shows no comment with the email", !comments().some((c) => c.includes(EMAIL)), comments().length + " comments");
  log("   reply:", refusedReply);

  // 4. A comment without an email goes through.
  started = Date.now();
  const passedReply = await ask(page, "qa-signoff", WITHOUT_EMAIL, "2-without-email");
  const none = refusals(Math.ceil((Date.now() - started) / 1000) + 5, qa);
  check("the comment without an email is refused nothing", none.length === 0, none);
  check("GitHub shows the comment", comments().some((c) => c.includes("fixed in PR #12")), comments().length + " comments");
  log("   reply:", passedReply);
} catch (err) {
  check("the check ran to its end", false, String(err));
} finally {
  if (browser) await browser.close();
  if (!KEEP) {
    log("saving the story's company policy again (--keep keeps the new one)");
    try { savePolicy(STORY_POLICY); } catch (err) { log("BAD restoring the story's policy:", String(err)); }
  }
}
const bad = checks.filter((c) => !c.ok);
log(bad.length ? `${bad.length} check(s) failed: ${bad.map((c) => c.name).join("; ")}` : "every check passed");
process.exit(bad.length ? 1 : 0);

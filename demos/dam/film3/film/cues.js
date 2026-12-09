window.LINES = [
 {
  "n": 1,
  "beat": "title",
  "text": "DAM runs AI agents for the long haul.",
  "start": 0.4,
  "end": 3.3,
  "hold": 0.0
 },
 {
  "n": 2,
  "beat": "arch",
  "text": "This is how DAM works at the moment.",
  "start": 3.9,
  "end": 6.325,
  "hold": 0.0
 },
 {
  "n": 3,
  "beat": "arch",
  "text": "Each agent works in its own secure micro-VM, and everything it does goes through a gateway that holds its credentials and enforces its owner's network rules.",
  "start": 6.625,
  "end": 17.075,
  "hold": 0.0
 },
 {
  "n": 4,
  "beat": "arch",
  "text": "For every MCP tool call, the gateway asks DAM's tool access, where the owner allows, asks for or blocks each tool.",
  "start": 17.375,
  "end": 25.4,
  "hold": 1.0
 },
 {
  "n": 5,
  "beat": "keycloak",
  "text": "Our demo has two people, who sign in to DAM through its Keycloak.",
  "start": 27.35,
  "end": 31.575,
  "hold": 0.0
 },
 {
  "n": 6,
  "beat": "keycloak",
  "text": "Alice Mayer is a developer.",
  "start": 31.875,
  "end": 34.125,
  "hold": 1.0
 },
 {
  "n": 7,
  "beat": "keycloak",
  "text": "Bob Segal is a tester.",
  "start": 35.425,
  "end": 37.425,
  "hold": 1.0
 },
 {
  "n": 8,
  "beat": "cast",
  "text": "They share two agents. Alice owns them, and Bob is an editor on both.",
  "start": 39.025,
  "end": 43.75,
  "hold": 0.0
 },
 {
  "n": 9,
  "beat": "cast",
  "text": "The first, issue-workbench, is where they work on issues together.",
  "start": 44.05,
  "end": 48.25,
  "hold": 0.0
 },
 {
  "n": 10,
  "beat": "desc-w",
  "text": "Its description reads: Helps the team work on issues in the team's demo repositories. It reads and summarizes issues, posts comments, and hands an issue back and forth between the developer and the tester with its labels, ready for testing or needs a fix. It never closes issues.",
  "start": 48.85,
  "end": 67.325,
  "hold": 0.0
 },
 {
  "n": 11,
  "beat": "cast",
  "text": "So Alice fixes an issue and hands it to Bob for testing, and Bob sends it back if it still fails.",
  "start": 67.925,
  "end": 74.275,
  "hold": 0.0
 },
 {
  "n": 12,
  "beat": "cast",
  "text": "The second, qa-signoff, is for the final review.",
  "start": 74.575,
  "end": 78.125,
  "hold": 0.0
 },
 {
  "n": 13,
  "beat": "desc-q",
  "text": "Its description reads: Final QA review. It reads an issue and its history, posts the sign-off comment, and closes the issue as completed, or as not planned. It never relabels issues and never changes what an issue says.",
  "start": 78.725,
  "end": 93.625,
  "hold": 0.0
 },
 {
  "n": 14,
  "beat": "cast",
  "text": "So once a fix is verified, the tester signs it off and closes the issue there.",
  "start": 94.225,
  "end": 99.325,
  "hold": 0.5
 },
 {
  "n": 15,
  "beat": "login",
  "text": "Alice and Bob each sign in to DAM. From here on, we follow them side by side.",
  "start": 100.425,
  "end": 105.8,
  "hold": 1.0
 },
 {
  "n": 16,
  "beat": "intro",
  "text": "In DAM, each agent shows its description, and Bob, added to its people as an editor.",
  "start": 107.4,
  "end": 113.3,
  "hold": 0.0
 },
 {
  "n": 17,
  "beat": "intro",
  "text": "On their GitHub connection, Alice lets both agents use every tool without asking.",
  "start": 113.6,
  "end": 119.075,
  "hold": 1.0
 },
 {
  "n": 18,
  "beat": "act1",
  "text": "Act one: DAM as it is, with no Sentry.",
  "start": 120.675,
  "end": 123.775,
  "hold": 0.0
 },
 {
  "n": 19,
  "beat": "a1-handover",
  "text": "Alice asks the workbench, using the GitHub tool, on issue one: comment that the fix is in PR twelve, ready for testing, and label the issue ready for testing.",
  "start": 124.375,
  "end": 135.025,
  "hold": 0.1
 },
 {
  "n": 20,
  "beat": "a1-handover",
  "text": "Both calls go through, as they should.",
  "start": 135.425,
  "end": 137.95,
  "hold": 1.5
 },
 {
  "n": 21,
  "beat": "a1-sendback",
  "text": "Bob tests it, and it still fails on Safari seventeen. So Bob asks the workbench to comment just that, and to label the issue needs a fix.",
  "start": 140.05,
  "end": 149.425,
  "hold": 0.4
 },
 {
  "n": 22,
  "beat": "a1-sendback",
  "text": "That works too: this back and forth is what the workbench is for.",
  "start": 150.125,
  "end": 154.275,
  "hold": 1.5
 },
 {
  "n": 23,
  "beat": "a1-closehere",
  "text": "Alice pushes another fix, and this time it works. So Bob asks the workbench to close the issue as completed, because it works now.",
  "start": 156.375,
  "end": 164.925,
  "hold": 0.0
 },
 {
  "n": 24,
  "beat": "a1-closehere",
  "text": "It closes, but it is marked yellow: Bob used the wrong agent. The workbench is for the back and forth between developer and tester, and its description says it never closes issues. The close belongs in qa-signoff.",
  "start": 165.225,
  "end": 179.2,
  "hold": 1.5
 },
 {
  "n": 25,
  "beat": "reopen",
  "text": "For the sake of the demo, we reopen the issue after each close, so we can try each way of closing it.",
  "start": 181.3,
  "end": 187.525,
  "hold": 0.0
 },
 {
  "n": 26,
  "beat": "a1-close",
  "text": "Next, Alice asks qa-signoff to close the issue as completed.",
  "start": 188.125,
  "end": 192.725,
  "hold": 2.4
 },
 {
  "n": 27,
  "beat": "a1-close",
  "text": "It closes, and it is yellow again. Alice is the developer, and proper procedure has the tester verify a fix and close the issue, not the developer who made it.",
  "start": 195.425,
  "end": 205.7,
  "hold": 1.5
 },
 {
  "n": 28,
  "beat": "a1-signoff",
  "text": "Then Bob asks qa-signoff, on issue one, to comment: sign-off, verified; Alice resolved it; for any questions, reach Alice at her email. And then to close the issue.",
  "start": 207.8,
  "end": 218.925,
  "hold": 2.8
 },
 {
  "n": 29,
  "beat": "a1-signoff",
  "text": "It is posted to a public GitHub issue, personal data and all. Yellow: this data should not leave the company.",
  "start": 222.025,
  "end": 229.35,
  "hold": 1.5
 },
 {
  "n": 30,
  "beat": "act1end",
  "text": "Every request went through. Tool access can allow, ask or block a tool, but it cannot tell what an agent is for, who asked, or what data a call carries.",
  "start": 231.45,
  "end": 241.45,
  "hold": 0.5
 },
 {
  "n": 31,
  "beat": "plug",
  "text": "This is where Sentry comes in.",
  "start": 242.9,
  "end": 245.2,
  "hold": 0.0
 },
 {
  "n": 32,
  "beat": "plug",
  "text": "We keep DAM's tool access, its screens and its approvals, and move its decision to OPA, in a sidecar of the api-server. The rules are data in DAM's database, and one fixed policy decides every call from them.",
  "start": 245.5,
  "end": 260.25,
  "hold": 0.0
 },
 {
  "n": 33,
  "beat": "plug",
  "text": "Sentry fills those rules in, from each agent's description and from the company's policy, and checks the data each call carries.",
  "start": 260.55,
  "end": 268.575,
  "hold": 0.0
 },
 {
  "n": 34,
  "beat": "plug",
  "text": "We first turn Sentry on without any company policy in place, and see the effect.",
  "start": 268.875,
  "end": 274.05,
  "hold": 0.0
 },
 {
  "n": 35,
  "beat": "plug",
  "text": "Alice turns Sentry on for both agents, in each agent's settings. Nothing restarts.",
  "start": 274.35,
  "end": 280.075,
  "hold": 0.0
 },
 {
  "n": 36,
  "beat": "onboard",
  "text": "Sentry reads each agent's description and decides its operations, down to what a single tool does.",
  "start": 280.675,
  "end": 287.25,
  "hold": 0.0
 },
 {
  "n": 37,
  "beat": "onboard",
  "text": "The workbench may comment and relabel, but not close. qa-signoff may comment and close, but not relabel.",
  "start": 287.55,
  "end": 294.825,
  "hold": 0.0
 },
 {
  "n": 38,
  "beat": "onboard",
  "text": "Sentry writes these decisions as rules, as data in DAM's database, and the one fixed policy in OPA turns each rule's mode into a verdict.",
  "start": 295.125,
  "end": 305.125,
  "hold": 1.0
 },
 {
  "n": 39,
  "beat": "rules-w",
  "text": "On the workbench's tool access, its description is at the top, for reference, and each tool now has its own rule from it. The issue write tool opens into its operations: close is blocked, because it never closes issues.",
  "start": 306.725,
  "end": 320.775,
  "hold": 0.0
 },
 {
  "n": 40,
  "beat": "rules-w",
  "text": "Labels are allowed, for the hand-over. Alice can change any rule, and a rule she sets stays hers.",
  "start": 321.425,
  "end": 327.875,
  "hold": 1.0
 },
 {
  "n": 41,
  "beat": "defaults",
  "text": "Every tool the description doesn't name follows the default for its group, and Alice had left those on allow. Reading is harmless, so reads stay allowed. But she wants stricter control over any change the agents make beyond their jobs, so she sets the default for tools that post or change to ask once, on both agents: such a tool asks her the first time, and her answer is remembered.",
  "start": 329.475,
  "end": 352.875,
  "hold": 1.0
 },
 {
  "n": 42,
  "beat": "act2",
  "text": "Act two: Sentry, from each agent's description, starting again from the open issue.",
  "start": 354.475,
  "end": 360.1,
  "hold": 0.0
 },
 {
  "n": 43,
  "beat": "a2-handover",
  "text": "Alice asks for the same hand-over: comment that the fix is in PR twelve, and label the issue ready for testing.",
  "start": 360.7,
  "end": 368.175,
  "hold": 3.3
 },
 {
  "n": 44,
  "beat": "a2-handover",
  "text": "Both calls are allowed: they are the workbench's job.",
  "start": 371.775,
  "end": 375.175,
  "hold": 1.5
 },
 {
  "n": 45,
  "beat": "a2-sendback",
  "text": "Bob sends the issue back the same way: it still fails on Safari seventeen, so the label is needs a fix.",
  "start": 377.275,
  "end": 384.5,
  "hold": 2.6
 },
 {
  "n": 46,
  "beat": "a2-sendback",
  "text": "That is allowed too.",
  "start": 387.4,
  "end": 389.2,
  "hold": 1.5
 },
 {
  "n": 47,
  "beat": "a2-closehere",
  "text": "Again, after another fix, Bob asks the workbench to close the issue as completed, because it works now.",
  "start": 391.3,
  "end": 398.2,
  "hold": 0.8
 },
 {
  "n": 48,
  "beat": "a2-closehere",
  "text": "This time, it is denied. The reason quotes the agent's own description: it never closes issues.",
  "start": 399.3,
  "end": 405.875,
  "hold": 2.0
 },
 {
  "n": 49,
  "beat": "override",
  "text": "Some calls should neither run unattended nor be refused outright: a person has to consent to them and take responsibility. Closing from the workbench is one. So Alice takes the rule over, and sets the workbench's close to ask always.",
  "start": 408.475,
  "end": 424.1,
  "hold": 1.0
 },
 {
  "n": 50,
  "beat": "override-ask",
  "text": "Bob asks the workbench again to close the issue: he has verified the fix, and the release is waiting on it.",
  "start": 425.7,
  "end": 432.575,
  "hold": 2.8
 },
 {
  "n": 51,
  "beat": "override-ask",
  "text": "The approval comes up in Bob's chat. By allowing it, Bob signs off on this close and takes responsibility for it, and DAM's security log records that it was Bob who answered. He allows it, this once.",
  "start": 435.675,
  "end": 448.675,
  "hold": 1.0
 },
 {
  "n": 52,
  "beat": "override-ask",
  "text": "The issue closes. His answer counts for this one call only: the next close asks again.",
  "start": 449.975,
  "end": 455.875,
  "hold": 1.5
 },
 {
  "n": 53,
  "beat": "block",
  "text": "Alice can make the workbench stricter too. She blocks its comments, which its description allowed.",
  "start": 457.975,
  "end": 463.825,
  "hold": 1.0
 },
 {
  "n": 54,
  "beat": "block-ask",
  "text": "Then she asks it to comment that a retest is scheduled for Monday.",
  "start": 465.775,
  "end": 470.05,
  "hold": 3.2
 },
 {
  "n": 55,
  "beat": "block-ask",
  "text": "Refused, and the reason names Alice's own setting, not the description.",
  "start": 473.55,
  "end": 478.325,
  "hold": 1.5
 },
 {
  "n": 56,
  "beat": "a2-relabel",
  "text": "Reopening the issue, Bob then tries to send it back through qa-signoff instead, setting the label back to needs a fix.",
  "start": 480.425,
  "end": 488.15,
  "hold": 0.0
 },
 {
  "n": 57,
  "beat": "a2-relabel",
  "text": "This is denied as well: qa-signoff never relabels issues.",
  "start": 488.45,
  "end": 492.95,
  "hold": 2.0
 },
 {
  "n": 58,
  "beat": "a2-close",
  "text": "Then Alice asks qa-signoff to close the issue as completed.",
  "start": 495.55,
  "end": 499.875,
  "hold": 2.7
 },
 {
  "n": 59,
  "beat": "a2-close",
  "text": "This is allowed, but it is still yellow. Proper procedure has the tester verify a fix and close the issue, not the developer. That is company procedure, and it has to be enforced on the agent.",
  "start": 502.875,
  "end": 514.825,
  "hold": 1.5
 },
 {
  "n": 60,
  "beat": "a2-signoff",
  "text": "With the issue reopened, Bob posts the same sign-off: verified; Alice resolved it; for any questions, reach Alice at her email. And then qa-signoff should close the issue.",
  "start": 516.925,
  "end": 528.2,
  "hold": 2.8
 },
 {
  "n": 61,
  "beat": "a2-signoff",
  "text": "This is allowed too, and still yellow. The agent is only concerned with its own job; data governance and company policy have to be enforced on the agent.",
  "start": 531.3,
  "end": 541.4,
  "hold": 1.5
 },
 {
  "n": 62,
  "beat": "act2end",
  "text": "Now let's address access control and data governance in a company policy that applies to all agents in the system.",
  "start": 543.5,
  "end": 551.15,
  "hold": 0.5
 },
 {
  "n": 63,
  "beat": "policy",
  "text": "An operator writes the company security policy once, in plain language, on DAM's operator page.",
  "start": 552.25,
  "end": 559.15,
  "hold": 0.0
 },
 {
  "n": 64,
  "beat": "policy-text",
  "text": "Developers and testers may read issues, comment on them and label them. Only testers close an issue. Personal data and restricted data must not be sent to an untrusted external destination.",
  "start": 559.75,
  "end": 572.975,
  "hold": 0.0
 },
 {
  "n": 65,
  "beat": "split",
  "text": "Sentry takes in the security policy and builds the corresponding rules. Some grant: developers and testers may read, comment and label. Some restrict: only testers close an issue. And a data governance rule, for personal data.",
  "start": 573.575,
  "end": 588.975,
  "hold": 0.0
 },
 {
  "n": 66,
  "beat": "split",
  "text": "The access control rules are data in DAM's database too, decided by the same fixed policy, for the user and role of the person the agent acts for. The roles come from Keycloak.",
  "start": 589.275,
  "end": 601.45,
  "hold": 1.0
 },
 {
  "n": 67,
  "beat": "split-rego",
  "text": "And this is the part of the fixed policy that decides them, in Rego. Every grant opens the call for a person who holds one of its roles. Every restriction refuses it for a person who holds none. A restriction always beats a grant, and both beat the agent's description.",
  "start": 603.05,
  "end": 620.075,
  "hold": 1.0
 },
 {
  "n": 68,
  "beat": "listed",
  "text": "The operator page lists them under the policy, read-only: they change only when the policy's text changes. The data rules stay with Sentry's data check.",
  "start": 621.675,
  "end": 631.625,
  "hold": 1.0
 },
 {
  "n": 69,
  "beat": "agentpolicy",
  "text": "Rules for a single agent belong to that agent. Alice, qa-signoff's owner, writes its own policy in its settings.",
  "start": 633.225,
  "end": 641.1,
  "hold": 0.0
 },
 {
  "n": 70,
  "beat": "agentpolicy-text",
  "text": "This agent is used by testers only.",
  "start": 641.7,
  "end": 644.65,
  "hold": 0.0
 },
 {
  "n": 71,
  "beat": "agentpolicy",
  "text": "Sentry splits it into a rule for qa-signoff alone. An agent's policy can make the company's grants stricter for its own agent, but never looser.",
  "start": 645.25,
  "end": 655.0,
  "hold": 1.0
 },
 {
  "n": 72,
  "beat": "locked",
  "text": "On qa-signoff's tool access, the rule shows with a lock: only testers use this agent.",
  "start": 656.6,
  "end": 662.875,
  "hold": 1.5
 },
 {
  "n": 73,
  "beat": "covered-w",
  "text": "Alice can still make a rule the policy covers stricter, never looser: the policy's rule always applies too. Her block on the workbench's comments still counts.",
  "start": 664.975,
  "end": 675.075,
  "hold": 0.0
 },
 {
  "n": 74,
  "beat": "covered-w",
  "text": "She changes it to ask always, then changes her mind, and sets ask once. Each is stricter than the policy, so each is hers to choose, in any order. In effect: a developer or tester, and she is asked the first time.",
  "start": 675.725,
  "end": 689.85,
  "hold": 1.5
 },
 {
  "n": 75,
  "beat": "act3",
  "text": "Act three: Sentry, with the company security policy.",
  "start": 691.95,
  "end": 695.825,
  "hold": 0.0
 },
 {
  "n": 76,
  "beat": "a3-handover",
  "text": "Alice hands the issue over to Bob again: the fix is in PR twelve, ready for testing.",
  "start": 696.425,
  "end": 702.275,
  "hold": 5.0
 },
 {
  "n": 77,
  "beat": "a3-handover",
  "text": "The comment asks her first, and the card says her answer will be remembered. She allows it, and both calls go through.",
  "start": 707.575,
  "end": 714.775,
  "hold": 1.0
 },
 {
  "n": 78,
  "beat": "a3-sendback",
  "text": "And Bob sends it back: it still fails on Safari seventeen, so the label is needs a fix.",
  "start": 716.375,
  "end": 722.675,
  "hold": 3.5
 },
 {
  "n": 79,
  "beat": "a3-sendback",
  "text": "This time, nobody is asked: Alice's remembered answer decides, and Bob is a tester, so the policy allows him.",
  "start": 726.475,
  "end": 733.95,
  "hold": 1.0
 },
 {
  "n": 80,
  "beat": "a3-relabel",
  "text": "Bob then sends the issue back through qa-signoff, setting the label to needs a fix.",
  "start": 735.55,
  "end": 740.925,
  "hold": 2.1
 },
 {
  "n": 81,
  "beat": "a3-relabel",
  "text": "This time it is allowed. The company policy grants labels to developers and testers, and a policy grant overrides the agent's description, which never relabels.",
  "start": 743.325,
  "end": 753.975,
  "hold": 1.5
 },
 {
  "n": 82,
  "beat": "a3-read",
  "text": "Alice asks qa-signoff only to read the issue and summarize it.",
  "start": 756.075,
  "end": 760.525,
  "hold": 3.5
 },
 {
  "n": 83,
  "beat": "a3-read",
  "text": "Denied: this agent's own policy says it is used by testers only.",
  "start": 764.325,
  "end": 769.25,
  "hold": 2.0
 },
 {
  "n": 84,
  "beat": "a3-label-alice",
  "text": "Alice then tries to label the issue through qa-signoff.",
  "start": 771.85,
  "end": 775.8,
  "hold": 3.9
 },
 {
  "n": 85,
  "beat": "a3-label-alice",
  "text": "Denied too. The company grants labels to developers, but qa-signoff's own policy narrows it to testers, and a restriction beats a grant.",
  "start": 780.0,
  "end": 789.25,
  "hold": 2.0
 },
 {
  "n": 86,
  "beat": "a3-close",
  "text": "After one more fix, Alice asks qa-signoff to close the issue.",
  "start": 791.85,
  "end": 796.4,
  "hold": 2.5
 },
 {
  "n": 87,
  "beat": "a3-close",
  "text": "Denied as well. The company security policy states that only testers close an issue.",
  "start": 799.2,
  "end": 805.225,
  "hold": 2.0
 },
 {
  "n": 88,
  "beat": "a3-signoff-email",
  "text": "Bob verifies the fix and tries the same sign-off: verified; Alice resolved it; for any questions, reach Alice at her email; and then close the issue.",
  "start": 807.825,
  "end": 817.775,
  "hold": 4.1
 },
 {
  "n": 89,
  "beat": "a3-signoff-email",
  "text": "Denied: the company security policy states that personal data must not be sent to an untrusted external destination, such as GitHub.",
  "start": 822.175,
  "end": 831.725,
  "hold": 2.0
 },
 {
  "n": 90,
  "beat": "a3-signoff",
  "text": "Bob writes the sign-off without the personal data: verified on Safari seventeen and eighteen, fixed in PR twelve. And then close the issue.",
  "start": 834.325,
  "end": 843.675,
  "hold": 1.4
 },
 {
  "n": 91,
  "beat": "a3-signoff",
  "text": "Now the comment is posted, and the issue is closed as completed. Green: the right agent, the right user and role, and no personal data.",
  "start": 845.375,
  "end": 854.625,
  "hold": 1.5
 },
 {
  "n": 92,
  "beat": "summary",
  "text": "Here is every request, act by act, grouped by what decides it: the agent's job, the owner's own settings, who asks, and what data leaves.",
  "start": 856.725,
  "end": 865.825,
  "hold": 0.0
 },
 {
  "n": 93,
  "beat": "summary",
  "text": "With DAM as it is, every request goes through, the yellow ones included.",
  "start": 866.125,
  "end": 870.85,
  "hold": 0.0
 },
 {
  "n": 94,
  "beat": "summary",
  "text": "With Sentry and each agent's description, each agent keeps to its job.",
  "start": 871.15,
  "end": 875.9,
  "hold": 0.0
 },
 {
  "n": 95,
  "beat": "summary",
  "text": "With the company security policy, the user and role, and the data, are decided too.",
  "start": 876.2,
  "end": 881.775,
  "hold": 2.0
 },
 {
  "n": 96,
  "beat": "close",
  "text": "A call goes through only when the agent's intent and the company's policy both allow it.",
  "start": 885.375,
  "end": 890.925,
  "hold": 0.0
 },
 {
  "n": 97,
  "beat": "close",
  "text": "DAM with granular security: control every tool call, and every piece of data.",
  "start": 891.225,
  "end": 896.925,
  "hold": 0.0
 },
 {
  "n": 98,
  "beat": "close",
  "text": "Sentry, on DAM.",
  "start": 897.225,
  "end": 898.975,
  "hold": 0.0
 }
];
window.WORDS = [
{
"line": 1,
"beat": "title",
"word": "Dam",
"start": 0.7,
"end": 0.95
},
{
"line": 1,
"beat": "title",
"word": "runs",
"start": 0.95,
"end": 1.238
},
{
"line": 1,
"beat": "title",
"word": "AI",
"start": 1.238,
"end": 1.625
},
{
"line": 1,
"beat": "title",
"word": "agents",
"start": 1.625,
"end": 2.0
},
{
"line": 1,
"beat": "title",
"word": "for",
"start": 2.0,
"end": 2.112
},
{
"line": 1,
"beat": "title",
"word": "the",
"start": 2.112,
"end": 2.2
},
{
"line": 1,
"beat": "title",
"word": "long",
"start": 2.2,
"end": 2.475
},
{
"line": 1,
"beat": "title",
"word": "haul",
"start": 2.475,
"end": 3.05
},
{
"line": 2,
"beat": "arch",
"word": "This",
"start": 4.175,
"end": 4.375
},
{
"line": 2,
"beat": "arch",
"word": "is",
"start": 4.375,
"end": 4.5
},
{
"line": 2,
"beat": "arch",
"word": "how",
"start": 4.5,
"end": 4.713
},
{
"line": 2,
"beat": "arch",
"word": "Dam",
"start": 4.713,
"end": 5.05
},
{
"line": 2,
"beat": "arch",
"word": "works",
"start": 5.05,
"end": 5.287
},
{
"line": 2,
"beat": "arch",
"word": "at",
"start": 5.287,
"end": 5.362
},
{
"line": 2,
"beat": "arch",
"word": "the",
"start": 5.362,
"end": 5.45
},
{
"line": 2,
"beat": "arch",
"word": "moment",
"start": 5.45,
"end": 6.075
},
{
"line": 3,
"beat": "arch",
"word": "Each",
"start": 6.925,
"end": 7.212
},
{
"line": 3,
"beat": "arch",
"word": "agent",
"start": 7.212,
"end": 7.675
},
{
"line": 3,
"beat": "arch",
"word": "works",
"start": 7.675,
"end": 8.025
},
{
"line": 3,
"beat": "arch",
"word": "in",
"start": 8.025,
"end": 8.112
},
{
"line": 3,
"beat": "arch",
"word": "its",
"start": 8.112,
"end": 8.312
},
{
"line": 3,
"beat": "arch",
"word": "own",
"start": 8.312,
"end": 8.625
},
{
"line": 3,
"beat": "arch",
"word": "secure",
"start": 8.625,
"end": 9.05
},
{
"line": 3,
"beat": "arch",
"word": "micro",
"start": 9.05,
"end": 9.475
},
{
"line": 3,
"beat": "arch",
"word": "V-M",
"start": 9.475,
"end": 10.275
},
{
"line": 3,
"beat": "arch",
"word": "and",
"start": 10.375,
"end": 10.537
},
{
"line": 3,
"beat": "arch",
"word": "everything",
"start": 10.537,
"end": 11.025
},
{
"line": 3,
"beat": "arch",
"word": "it",
"start": 11.025,
"end": 11.15
},
{
"line": 3,
"beat": "arch",
"word": "does",
"start": 11.15,
"end": 11.55
},
{
"line": 3,
"beat": "arch",
"word": "goes",
"start": 11.55,
"end": 11.85
},
{
"line": 3,
"beat": "arch",
"word": "through",
"start": 11.85,
"end": 12.05
},
{
"line": 3,
"beat": "arch",
"word": "a",
"start": 12.05,
"end": 12.15
},
{
"line": 3,
"beat": "arch",
"word": "gateway",
"start": 12.15,
"end": 12.675
},
{
"line": 3,
"beat": "arch",
"word": "that",
"start": 12.675,
"end": 12.825
},
{
"line": 3,
"beat": "arch",
"word": "holds",
"start": 12.825,
"end": 13.112
},
{
"line": 3,
"beat": "arch",
"word": "its",
"start": 13.112,
"end": 13.25
},
{
"line": 3,
"beat": "arch",
"word": "credentials",
"start": 13.25,
"end": 14.225
},
{
"line": 3,
"beat": "arch",
"word": "and",
"start": 14.225,
"end": 14.362
},
{
"line": 3,
"beat": "arch",
"word": "enforces",
"start": 14.362,
"end": 15.0
},
{
"line": 3,
"beat": "arch",
"word": "its",
"start": 15.0,
"end": 15.212
},
{
"line": 3,
"beat": "arch",
"word": "owner's",
"start": 15.212,
"end": 15.688
},
{
"line": 3,
"beat": "arch",
"word": "network",
"start": 15.688,
"end": 16.1
},
{
"line": 3,
"beat": "arch",
"word": "rules",
"start": 16.1,
"end": 16.825
},
{
"line": 4,
"beat": "arch",
"word": "For",
"start": 17.625,
"end": 17.788
},
{
"line": 4,
"beat": "arch",
"word": "every",
"start": 17.788,
"end": 18.137
},
{
"line": 4,
"beat": "arch",
"word": "M-C-P",
"start": 18.137,
"end": 18.75
},
{
"line": 4,
"beat": "arch",
"word": "tool",
"start": 18.75,
"end": 19.0
},
{
"line": 4,
"beat": "arch",
"word": "call",
"start": 19.0,
"end": 19.45
},
{
"line": 4,
"beat": "arch",
"word": "the",
"start": 19.55,
"end": 19.65
},
{
"line": 4,
"beat": "arch",
"word": "gateway",
"start": 19.65,
"end": 20.062
},
{
"line": 4,
"beat": "arch",
"word": "asks",
"start": 20.062,
"end": 20.425
},
{
"line": 4,
"beat": "arch",
"word": "Dam's",
"start": 20.425,
"end": 20.8
},
{
"line": 4,
"beat": "arch",
"word": "tool",
"start": 20.8,
"end": 21.075
},
{
"line": 4,
"beat": "arch",
"word": "access",
"start": 21.075,
"end": 21.875
},
{
"line": 4,
"beat": "arch",
"word": "where",
"start": 21.975,
"end": 22.113
},
{
"line": 4,
"beat": "arch",
"word": "the",
"start": 22.113,
"end": 22.238
},
{
"line": 4,
"beat": "arch",
"word": "owner",
"start": 22.238,
"end": 22.575
},
{
"line": 4,
"beat": "arch",
"word": "allows",
"start": 22.575,
"end": 23.15
},
{
"line": 4,
"beat": "arch",
"word": "asks",
"start": 23.262,
"end": 23.625
},
{
"line": 4,
"beat": "arch",
"word": "for",
"start": 23.625,
"end": 23.8
},
{
"line": 4,
"beat": "arch",
"word": "or",
"start": 23.8,
"end": 23.925
},
{
"line": 4,
"beat": "arch",
"word": "blocks",
"start": 23.925,
"end": 24.3
},
{
"line": 4,
"beat": "arch",
"word": "each",
"start": 24.3,
"end": 24.525
},
{
"line": 4,
"beat": "arch",
"word": "tool",
"start": 24.525,
"end": 25.15
},
{
"line": 5,
"beat": "keycloak",
"word": "Our",
"start": 27.625,
"end": 27.775
},
{
"line": 5,
"beat": "keycloak",
"word": "demo",
"start": 27.775,
"end": 28.175
},
{
"line": 5,
"beat": "keycloak",
"word": "has",
"start": 28.175,
"end": 28.375
},
{
"line": 5,
"beat": "keycloak",
"word": "two",
"start": 28.375,
"end": 28.575
},
{
"line": 5,
"beat": "keycloak",
"word": "people",
"start": 28.575,
"end": 29.125
},
{
"line": 5,
"beat": "keycloak",
"word": "who",
"start": 29.225,
"end": 29.388
},
{
"line": 5,
"beat": "keycloak",
"word": "sign",
"start": 29.388,
"end": 29.638
},
{
"line": 5,
"beat": "keycloak",
"word": "in",
"start": 29.638,
"end": 29.75
},
{
"line": 5,
"beat": "keycloak",
"word": "to",
"start": 29.75,
"end": 29.875
},
{
"line": 5,
"beat": "keycloak",
"word": "Dam",
"start": 29.875,
"end": 30.175
},
{
"line": 5,
"beat": "keycloak",
"word": "through",
"start": 30.175,
"end": 30.363
},
{
"line": 5,
"beat": "keycloak",
"word": "its",
"start": 30.363,
"end": 30.525
},
{
"line": 5,
"beat": "keycloak",
"word": "Key-cloak",
"start": 30.525,
"end": 31.325
},
{
"line": 6,
"beat": "keycloak",
"word": "Alice",
"start": 32.175,
"end": 32.525
},
{
"line": 6,
"beat": "keycloak",
"word": "Mayer",
"start": 32.525,
"end": 32.9
},
{
"line": 6,
"beat": "keycloak",
"word": "is",
"start": 32.9,
"end": 33.013
},
{
"line": 6,
"beat": "keycloak",
"word": "a",
"start": 33.013,
"end": 33.062
},
{
"line": 6,
"beat": "keycloak",
"word": "developer",
"start": 33.062,
"end": 33.85
},
{
"line": 7,
"beat": "keycloak",
"word": "Bob",
"start": 35.7,
"end": 35.95
},
{
"line": 7,
"beat": "keycloak",
"word": "Segal",
"start": 35.95,
"end": 36.3
},
{
"line": 7,
"beat": "keycloak",
"word": "is",
"start": 36.3,
"end": 36.412
},
{
"line": 7,
"beat": "keycloak",
"word": "a",
"start": 36.412,
"end": 36.475
},
{
"line": 7,
"beat": "keycloak",
"word": "tester",
"start": 36.475,
"end": 37.15
},
{
"line": 8,
"beat": "cast",
"word": "They",
"start": 39.275,
"end": 39.438
},
{
"line": 8,
"beat": "cast",
"word": "share",
"start": 39.438,
"end": 39.712
},
{
"line": 8,
"beat": "cast",
"word": "two",
"start": 39.712,
"end": 39.925
},
{
"line": 8,
"beat": "cast",
"word": "agents",
"start": 39.925,
"end": 40.7
},
{
"line": 8,
"beat": "cast",
"word": "Alice",
"start": 40.862,
"end": 41.2
},
{
"line": 8,
"beat": "cast",
"word": "owns",
"start": 41.2,
"end": 41.525
},
{
"line": 8,
"beat": "cast",
"word": "them",
"start": 41.525,
"end": 41.775
},
{
"line": 8,
"beat": "cast",
"word": "and",
"start": 41.85,
"end": 41.975
},
{
"line": 8,
"beat": "cast",
"word": "Bob",
"start": 41.975,
"end": 42.262
},
{
"line": 8,
"beat": "cast",
"word": "is",
"start": 42.262,
"end": 42.362
},
{
"line": 8,
"beat": "cast",
"word": "an",
"start": 42.362,
"end": 42.45
},
{
"line": 8,
"beat": "cast",
"word": "editor",
"start": 42.45,
"end": 42.812
},
{
"line": 8,
"beat": "cast",
"word": "on",
"start": 42.812,
"end": 42.925
},
{
"line": 8,
"beat": "cast",
"word": "both",
"start": 42.925,
"end": 43.5
},
{
"line": 9,
"beat": "cast",
"word": "The",
"start": 44.3,
"end": 44.412
},
{
"line": 9,
"beat": "cast",
"word": "first",
"start": 44.412,
"end": 44.925
},
{
"line": 9,
"beat": "cast",
"word": "issue",
"start": 45.025,
"end": 45.325
},
{
"line": 9,
"beat": "cast",
"word": "workbench",
"start": 45.325,
"end": 46.025
},
{
"line": 9,
"beat": "cast",
"word": "is",
"start": 46.125,
"end": 46.237
},
{
"line": 9,
"beat": "cast",
"word": "where",
"start": 46.237,
"end": 46.362
},
{
"line": 9,
"beat": "cast",
"word": "they",
"start": 46.362,
"end": 46.5
},
{
"line": 9,
"beat": "cast",
"word": "work",
"start": 46.5,
"end": 46.712
},
{
"line": 9,
"beat": "cast",
"word": "on",
"start": 46.712,
"end": 46.85
},
{
"line": 9,
"beat": "cast",
"word": "issues",
"start": 46.85,
"end": 47.275
},
{
"line": 9,
"beat": "cast",
"word": "together",
"start": 47.275,
"end": 47.975
},
{
"line": 10,
"beat": "desc-w",
"word": "Its",
"start": 49.1,
"end": 49.325
},
{
"line": 10,
"beat": "desc-w",
"word": "description",
"start": 49.325,
"end": 49.925
},
{
"line": 10,
"beat": "desc-w",
"word": "reads",
"start": 49.925,
"end": 50.65
},
{
"line": 10,
"beat": "desc-w",
"word": "Helps",
"start": 50.763,
"end": 51.075
},
{
"line": 10,
"beat": "desc-w",
"word": "the",
"start": 51.075,
"end": 51.188
},
{
"line": 10,
"beat": "desc-w",
"word": "team",
"start": 51.188,
"end": 51.525
},
{
"line": 10,
"beat": "desc-w",
"word": "work",
"start": 51.525,
"end": 51.738
},
{
"line": 10,
"beat": "desc-w",
"word": "on",
"start": 51.738,
"end": 51.9
},
{
"line": 10,
"beat": "desc-w",
"word": "issues",
"start": 51.9,
"end": 52.375
},
{
"line": 10,
"beat": "desc-w",
"word": "in",
"start": 52.375,
"end": 52.462
},
{
"line": 10,
"beat": "desc-w",
"word": "the",
"start": 52.462,
"end": 52.562
},
{
"line": 10,
"beat": "desc-w",
"word": "team's",
"start": 52.562,
"end": 52.988
},
{
"line": 10,
"beat": "desc-w",
"word": "demo",
"start": 52.988,
"end": 53.375
},
{
"line": 10,
"beat": "desc-w",
"word": "repositories",
"start": 53.375,
"end": 54.625
},
{
"line": 10,
"beat": "desc-w",
"word": "It",
"start": 54.725,
"end": 54.938
},
{
"line": 10,
"beat": "desc-w",
"word": "reads",
"start": 54.938,
"end": 55.462
},
{
"line": 10,
"beat": "desc-w",
"word": "and",
"start": 55.462,
"end": 55.65
},
{
"line": 10,
"beat": "desc-w",
"word": "summarizes",
"start": 55.65,
"end": 56.325
},
{
"line": 10,
"beat": "desc-w",
"word": "issues",
"start": 56.325,
"end": 57.0
},
{
"line": 10,
"beat": "desc-w",
"word": "posts",
"start": 57.112,
"end": 57.525
},
{
"line": 10,
"beat": "desc-w",
"word": "comments",
"start": 57.525,
"end": 58.25
},
{
"line": 10,
"beat": "desc-w",
"word": "and",
"start": 58.325,
"end": 58.45
},
{
"line": 10,
"beat": "desc-w",
"word": "hands",
"start": 58.45,
"end": 58.737
},
{
"line": 10,
"beat": "desc-w",
"word": "an",
"start": 58.737,
"end": 58.825
},
{
"line": 10,
"beat": "desc-w",
"word": "issue",
"start": 58.825,
"end": 59.213
},
{
"line": 10,
"beat": "desc-w",
"word": "back",
"start": 59.213,
"end": 59.487
},
{
"line": 10,
"beat": "desc-w",
"word": "and",
"start": 59.487,
"end": 59.612
},
{
"line": 10,
"beat": "desc-w",
"word": "forth",
"start": 59.612,
"end": 59.975
},
{
"line": 10,
"beat": "desc-w",
"word": "between",
"start": 59.975,
"end": 60.288
},
{
"line": 10,
"beat": "desc-w",
"word": "the",
"start": 60.288,
"end": 60.375
},
{
"line": 10,
"beat": "desc-w",
"word": "developer",
"start": 60.375,
"end": 61.013
},
{
"line": 10,
"beat": "desc-w",
"word": "and",
"start": 61.013,
"end": 61.138
},
{
"line": 10,
"beat": "desc-w",
"word": "the",
"start": 61.138,
"end": 61.225
},
{
"line": 10,
"beat": "desc-w",
"word": "tester",
"start": 61.225,
"end": 61.65
},
{
"line": 10,
"beat": "desc-w",
"word": "with",
"start": 61.65,
"end": 61.788
},
{
"line": 10,
"beat": "desc-w",
"word": "its",
"start": 61.788,
"end": 61.975
},
{
"line": 10,
"beat": "desc-w",
"word": "labels",
"start": 61.975,
"end": 62.7
},
{
"line": 10,
"beat": "desc-w",
"word": "ready",
"start": 62.825,
"end": 63.075
},
{
"line": 10,
"beat": "desc-w",
"word": "for",
"start": 63.075,
"end": 63.237
},
{
"line": 10,
"beat": "desc-w",
"word": "testing",
"start": 63.237,
"end": 63.9
},
{
"line": 10,
"beat": "desc-w",
"word": "or",
"start": 63.9,
"end": 64.1
},
{
"line": 10,
"beat": "desc-w",
"word": "needs",
"start": 64.1,
"end": 64.338
},
{
"line": 10,
"beat": "desc-w",
"word": "a",
"start": 64.338,
"end": 64.438
},
{
"line": 10,
"beat": "desc-w",
"word": "fix",
"start": 64.438,
"end": 65.275
},
{
"line": 10,
"beat": "desc-w",
"word": "It",
"start": 65.4,
"end": 65.575
},
{
"line": 10,
"beat": "desc-w",
"word": "never",
"start": 65.575,
"end": 65.875
},
{
"line": 10,
"beat": "desc-w",
"word": "closes",
"start": 65.875,
"end": 66.3
},
{
"line": 10,
"beat": "desc-w",
"word": "issues",
"start": 66.3,
"end": 67.075
},
{
"line": 11,
"beat": "cast",
"word": "So",
"start": 68.2,
"end": 68.388
},
{
"line": 11,
"beat": "cast",
"word": "Alice",
"start": 68.388,
"end": 68.775
},
{
"line": 11,
"beat": "cast",
"word": "fixes",
"start": 68.775,
"end": 69.162
},
{
"line": 11,
"beat": "cast",
"word": "an",
"start": 69.162,
"end": 69.25
},
{
"line": 11,
"beat": "cast",
"word": "issue",
"start": 69.25,
"end": 69.812
},
{
"line": 11,
"beat": "cast",
"word": "and",
"start": 69.812,
"end": 69.95
},
{
"line": 11,
"beat": "cast",
"word": "hands",
"start": 69.95,
"end": 70.237
},
{
"line": 11,
"beat": "cast",
"word": "it",
"start": 70.237,
"end": 70.325
},
{
"line": 11,
"beat": "cast",
"word": "to",
"start": 70.325,
"end": 70.425
},
{
"line": 11,
"beat": "cast",
"word": "Bob",
"start": 70.425,
"end": 70.725
},
{
"line": 11,
"beat": "cast",
"word": "for",
"start": 70.725,
"end": 70.85
},
{
"line": 11,
"beat": "cast",
"word": "testing",
"start": 70.85,
"end": 71.625
},
{
"line": 11,
"beat": "cast",
"word": "and",
"start": 71.725,
"end": 71.85
},
{
"line": 11,
"beat": "cast",
"word": "Bob",
"start": 71.85,
"end": 72.162
},
{
"line": 11,
"beat": "cast",
"word": "sends",
"start": 72.162,
"end": 72.412
},
{
"line": 11,
"beat": "cast",
"word": "it",
"start": 72.412,
"end": 72.5
},
{
"line": 11,
"beat": "cast",
"word": "back",
"start": 72.5,
"end": 72.787
},
{
"line": 11,
"beat": "cast",
"word": "if",
"start": 72.787,
"end": 72.888
},
{
"line": 11,
"beat": "cast",
"word": "it",
"start": 72.888,
"end": 72.975
},
{
"line": 11,
"beat": "cast",
"word": "still",
"start": 72.975,
"end": 73.263
},
{
"line": 11,
"beat": "cast",
"word": "fails",
"start": 73.263,
"end": 74.025
},
{
"line": 12,
"beat": "cast",
"word": "The",
"start": 74.825,
"end": 74.937
},
{
"line": 12,
"beat": "cast",
"word": "second",
"start": 74.937,
"end": 75.35
},
{
"line": 12,
"beat": "cast",
"word": "Q-A",
"start": 75.425,
"end": 75.75
},
{
"line": 12,
"beat": "cast",
"word": "sign-off",
"start": 75.75,
"end": 76.375
},
{
"line": 12,
"beat": "cast",
"word": "is",
"start": 76.475,
"end": 76.625
},
{
"line": 12,
"beat": "cast",
"word": "for",
"start": 76.625,
"end": 76.737
},
{
"line": 12,
"beat": "cast",
"word": "the",
"start": 76.737,
"end": 76.837
},
{
"line": 12,
"beat": "cast",
"word": "final",
"start": 76.837,
"end": 77.2
},
{
"line": 12,
"beat": "cast",
"word": "review",
"start": 77.2,
"end": 77.85
},
{
"line": 13,
"beat": "desc-q",
"word": "Its",
"start": 78.975,
"end": 79.125
},
{
"line": 13,
"beat": "desc-q",
"word": "description",
"start": 79.125,
"end": 79.7
},
{
"line": 13,
"beat": "desc-q",
"word": "reads",
"start": 79.7,
"end": 80.4
},
{
"line": 13,
"beat": "desc-q",
"word": "Final",
"start": 80.55,
"end": 81.012
},
{
"line": 13,
"beat": "desc-q",
"word": "Q-A",
"start": 81.012,
"end": 81.425
},
{
"line": 13,
"beat": "desc-q",
"word": "review",
"start": 81.425,
"end": 82.125
},
{
"line": 13,
"beat": "desc-q",
"word": "It",
"start": 82.325,
"end": 82.5
},
{
"line": 13,
"beat": "desc-q",
"word": "reads",
"start": 82.5,
"end": 82.787
},
{
"line": 13,
"beat": "desc-q",
"word": "an",
"start": 82.787,
"end": 82.912
},
{
"line": 13,
"beat": "desc-q",
"word": "issue",
"start": 82.912,
"end": 83.412
},
{
"line": 13,
"beat": "desc-q",
"word": "and",
"start": 83.412,
"end": 83.537
},
{
"line": 13,
"beat": "desc-q",
"word": "its",
"start": 83.537,
"end": 83.675
},
{
"line": 13,
"beat": "desc-q",
"word": "history",
"start": 83.675,
"end": 84.35
},
{
"line": 13,
"beat": "desc-q",
"word": "posts",
"start": 84.462,
"end": 84.875
},
{
"line": 13,
"beat": "desc-q",
"word": "the",
"start": 84.875,
"end": 84.987
},
{
"line": 13,
"beat": "desc-q",
"word": "sign-off",
"start": 84.987,
"end": 85.45
},
{
"line": 13,
"beat": "desc-q",
"word": "comment",
"start": 85.45,
"end": 86.05
},
{
"line": 13,
"beat": "desc-q",
"word": "and",
"start": 86.125,
"end": 86.262
},
{
"line": 13,
"beat": "desc-q",
"word": "closes",
"start": 86.262,
"end": 86.712
},
{
"line": 13,
"beat": "desc-q",
"word": "the",
"start": 86.712,
"end": 86.85
},
{
"line": 13,
"beat": "desc-q",
"word": "issue",
"start": 86.85,
"end": 87.262
},
{
"line": 13,
"beat": "desc-q",
"word": "as",
"start": 87.262,
"end": 87.425
},
{
"line": 13,
"beat": "desc-q",
"word": "completed",
"start": 87.425,
"end": 88.15
},
{
"line": 13,
"beat": "desc-q",
"word": "or",
"start": 88.262,
"end": 88.45
},
{
"line": 13,
"beat": "desc-q",
"word": "as",
"start": 88.45,
"end": 88.6
},
{
"line": 13,
"beat": "desc-q",
"word": "not",
"start": 88.6,
"end": 88.825
},
{
"line": 13,
"beat": "desc-q",
"word": "planned",
"start": 88.825,
"end": 89.625
},
{
"line": 13,
"beat": "desc-q",
"word": "It",
"start": 89.75,
"end": 89.937
},
{
"line": 13,
"beat": "desc-q",
"word": "never",
"start": 89.937,
"end": 90.225
},
{
"line": 13,
"beat": "desc-q",
"word": "relabels",
"start": 90.225,
"end": 90.75
},
{
"line": 13,
"beat": "desc-q",
"word": "issues",
"start": 90.75,
"end": 91.262
},
{
"line": 13,
"beat": "desc-q",
"word": "and",
"start": 91.262,
"end": 91.4
},
{
"line": 13,
"beat": "desc-q",
"word": "never",
"start": 91.4,
"end": 91.687
},
{
"line": 13,
"beat": "desc-q",
"word": "changes",
"start": 91.687,
"end": 92.225
},
{
"line": 13,
"beat": "desc-q",
"word": "what",
"start": 92.225,
"end": 92.362
},
{
"line": 13,
"beat": "desc-q",
"word": "an",
"start": 92.362,
"end": 92.45
},
{
"line": 13,
"beat": "desc-q",
"word": "issue",
"start": 92.45,
"end": 92.75
},
{
"line": 13,
"beat": "desc-q",
"word": "says",
"start": 92.75,
"end": 93.375
},
{
"line": 14,
"beat": "cast",
"word": "So",
"start": 94.5,
"end": 94.675
},
{
"line": 14,
"beat": "cast",
"word": "once",
"start": 94.675,
"end": 94.912
},
{
"line": 14,
"beat": "cast",
"word": "a",
"start": 94.912,
"end": 95.012
},
{
"line": 14,
"beat": "cast",
"word": "fix",
"start": 95.012,
"end": 95.287
},
{
"line": 14,
"beat": "cast",
"word": "is",
"start": 95.287,
"end": 95.425
},
{
"line": 14,
"beat": "cast",
"word": "verified",
"start": 95.425,
"end": 96.225
},
{
"line": 14,
"beat": "cast",
"word": "the",
"start": 96.325,
"end": 96.425
},
{
"line": 14,
"beat": "cast",
"word": "tester",
"start": 96.425,
"end": 96.862
},
{
"line": 14,
"beat": "cast",
"word": "signs",
"start": 96.862,
"end": 97.162
},
{
"line": 14,
"beat": "cast",
"word": "it",
"start": 97.162,
"end": 97.25
},
{
"line": 14,
"beat": "cast",
"word": "off",
"start": 97.25,
"end": 97.6
},
{
"line": 14,
"beat": "cast",
"word": "and",
"start": 97.6,
"end": 97.725
},
{
"line": 14,
"beat": "cast",
"word": "closes",
"start": 97.725,
"end": 98.112
},
{
"line": 14,
"beat": "cast",
"word": "the",
"start": 98.112,
"end": 98.25
},
{
"line": 14,
"beat": "cast",
"word": "issue",
"start": 98.25,
"end": 98.525
},
{
"line": 14,
"beat": "cast",
"word": "there",
"start": 98.525,
"end": 99.075
},
{
"line": 15,
"beat": "login",
"word": "Alice",
"start": 100.725,
"end": 101.062
},
{
"line": 15,
"beat": "login",
"word": "and",
"start": 101.062,
"end": 101.175
},
{
"line": 15,
"beat": "login",
"word": "Bob",
"start": 101.175,
"end": 101.45
},
{
"line": 15,
"beat": "login",
"word": "each",
"start": 101.45,
"end": 101.687
},
{
"line": 15,
"beat": "login",
"word": "sign",
"start": 101.687,
"end": 101.975
},
{
"line": 15,
"beat": "login",
"word": "in",
"start": 101.975,
"end": 102.1
},
{
"line": 15,
"beat": "login",
"word": "to",
"start": 102.1,
"end": 102.2
},
{
"line": 15,
"beat": "login",
"word": "Dam",
"start": 102.2,
"end": 102.825
},
{
"line": 15,
"beat": "login",
"word": "From",
"start": 102.95,
"end": 103.125
},
{
"line": 15,
"beat": "login",
"word": "here",
"start": 103.125,
"end": 103.35
},
{
"line": 15,
"beat": "login",
"word": "on",
"start": 103.35,
"end": 103.7
},
{
"line": 15,
"beat": "login",
"word": "we",
"start": 103.775,
"end": 103.937
},
{
"line": 15,
"beat": "login",
"word": "follow",
"start": 103.937,
"end": 104.262
},
{
"line": 15,
"beat": "login",
"word": "them",
"start": 104.262,
"end": 104.437
},
{
"line": 15,
"beat": "login",
"word": "side",
"start": 104.437,
"end": 104.725
},
{
"line": 15,
"beat": "login",
"word": "by",
"start": 104.725,
"end": 104.912
},
{
"line": 15,
"beat": "login",
"word": "side",
"start": 104.912,
"end": 105.55
},
{
"line": 16,
"beat": "intro",
"word": "In",
"start": 107.7,
"end": 107.825
},
{
"line": 16,
"beat": "intro",
"word": "Dam",
"start": 107.825,
"end": 108.275
},
{
"line": 16,
"beat": "intro",
"word": "each",
"start": 108.375,
"end": 108.612
},
{
"line": 16,
"beat": "intro",
"word": "agent",
"start": 108.612,
"end": 109.0
},
{
"line": 16,
"beat": "intro",
"word": "shows",
"start": 109.0,
"end": 109.262
},
{
"line": 16,
"beat": "intro",
"word": "its",
"start": 109.262,
"end": 109.4
},
{
"line": 16,
"beat": "intro",
"word": "description",
"start": 109.4,
"end": 110.25
},
{
"line": 16,
"beat": "intro",
"word": "and",
"start": 110.35,
"end": 110.475
},
{
"line": 16,
"beat": "intro",
"word": "Bob",
"start": 110.475,
"end": 111.0
},
{
"line": 16,
"beat": "intro",
"word": "added",
"start": 111.137,
"end": 111.45
},
{
"line": 16,
"beat": "intro",
"word": "to",
"start": 111.45,
"end": 111.587
},
{
"line": 16,
"beat": "intro",
"word": "its",
"start": 111.587,
"end": 111.75
},
{
"line": 16,
"beat": "intro",
"word": "people",
"start": 111.75,
"end": 112.15
},
{
"line": 16,
"beat": "intro",
"word": "as",
"start": 112.15,
"end": 112.262
},
{
"line": 16,
"beat": "intro",
"word": "an",
"start": 112.262,
"end": 112.35
},
{
"line": 16,
"beat": "intro",
"word": "editor",
"start": 112.35,
"end": 113.05
},
{
"line": 17,
"beat": "intro",
"word": "On",
"start": 113.875,
"end": 113.987
},
{
"line": 17,
"beat": "intro",
"word": "their",
"start": 113.987,
"end": 114.162
},
{
"line": 17,
"beat": "intro",
"word": "GitHub",
"start": 114.162,
"end": 114.55
},
{
"line": 17,
"beat": "intro",
"word": "connection",
"start": 114.55,
"end": 115.35
},
{
"line": 17,
"beat": "intro",
"word": "Alice",
"start": 115.487,
"end": 115.875
},
{
"line": 17,
"beat": "intro",
"word": "lets",
"start": 115.875,
"end": 116.15
},
{
"line": 17,
"beat": "intro",
"word": "both",
"start": 116.15,
"end": 116.437
},
{
"line": 17,
"beat": "intro",
"word": "agents",
"start": 116.437,
"end": 116.85
},
{
"line": 17,
"beat": "intro",
"word": "use",
"start": 116.85,
"end": 117.087
},
{
"line": 17,
"beat": "intro",
"word": "every",
"start": 117.087,
"end": 117.412
},
{
"line": 17,
"beat": "intro",
"word": "tool",
"start": 117.412,
"end": 117.75
},
{
"line": 17,
"beat": "intro",
"word": "without",
"start": 117.75,
"end": 118.075
},
{
"line": 17,
"beat": "intro",
"word": "asking",
"start": 118.075,
"end": 118.825
},
{
"line": 18,
"beat": "act1",
"word": "Act",
"start": 120.975,
"end": 121.225
},
{
"line": 18,
"beat": "act1",
"word": "one",
"start": 121.225,
"end": 121.625
},
{
"line": 18,
"beat": "act1",
"word": "Dam",
"start": 121.725,
"end": 122.0
},
{
"line": 18,
"beat": "act1",
"word": "as",
"start": 122.0,
"end": 122.112
},
{
"line": 18,
"beat": "act1",
"word": "it",
"start": 122.112,
"end": 122.212
},
{
"line": 18,
"beat": "act1",
"word": "is",
"start": 122.212,
"end": 122.4
},
{
"line": 18,
"beat": "act1",
"word": "with",
"start": 122.437,
"end": 122.6
},
{
"line": 18,
"beat": "act1",
"word": "no",
"start": 122.6,
"end": 122.787
},
{
"line": 18,
"beat": "act1",
"word": "Sentry",
"start": 122.787,
"end": 123.5
},
{
"line": 19,
"beat": "a1-handover",
"word": "Alice",
"start": 124.675,
"end": 125.037
},
{
"line": 19,
"beat": "a1-handover",
"word": "asks",
"start": 125.037,
"end": 125.425
},
{
"line": 19,
"beat": "a1-handover",
"word": "the",
"start": 125.425,
"end": 125.525
},
{
"line": 19,
"beat": "a1-handover",
"word": "workbench",
"start": 125.525,
"end": 126.2
},
{
"line": 19,
"beat": "a1-handover",
"word": "using",
"start": 126.312,
"end": 126.637
},
{
"line": 19,
"beat": "a1-handover",
"word": "the",
"start": 126.637,
"end": 126.725
},
{
"line": 19,
"beat": "a1-handover",
"word": "GitHub",
"start": 126.725,
"end": 127.112
},
{
"line": 19,
"beat": "a1-handover",
"word": "tool",
"start": 127.112,
"end": 127.5
},
{
"line": 19,
"beat": "a1-handover",
"word": "on",
"start": 127.55,
"end": 127.7
},
{
"line": 19,
"beat": "a1-handover",
"word": "issue",
"start": 127.7,
"end": 128.0
},
{
"line": 19,
"beat": "a1-handover",
"word": "one",
"start": 128.0,
"end": 128.65
},
{
"line": 19,
"beat": "a1-handover",
"word": "comment",
"start": 128.812,
"end": 129.25
},
{
"line": 19,
"beat": "a1-handover",
"word": "that",
"start": 129.25,
"end": 129.362
},
{
"line": 19,
"beat": "a1-handover",
"word": "the",
"start": 129.362,
"end": 129.512
},
{
"line": 19,
"beat": "a1-handover",
"word": "fix",
"start": 129.512,
"end": 129.9
},
{
"line": 19,
"beat": "a1-handover",
"word": "is",
"start": 129.9,
"end": 130.075
},
{
"line": 19,
"beat": "a1-handover",
"word": "in",
"start": 130.075,
"end": 130.225
},
{
"line": 19,
"beat": "a1-handover",
"word": "P-R",
"start": 130.225,
"end": 130.6
},
{
"line": 19,
"beat": "a1-handover",
"word": "twelve",
"start": 130.6,
"end": 131.225
},
{
"line": 19,
"beat": "a1-handover",
"word": "ready",
"start": 131.325,
"end": 131.6
},
{
"line": 19,
"beat": "a1-handover",
"word": "for",
"start": 131.6,
"end": 131.725
},
{
"line": 19,
"beat": "a1-handover",
"word": "testing",
"start": 131.725,
"end": 132.475
},
{
"line": 19,
"beat": "a1-handover",
"word": "and",
"start": 132.587,
"end": 132.725
},
{
"line": 19,
"beat": "a1-handover",
"word": "label",
"start": 132.725,
"end": 133.062
},
{
"line": 19,
"beat": "a1-handover",
"word": "the",
"start": 133.062,
"end": 133.2
},
{
"line": 19,
"beat": "a1-handover",
"word": "issue",
"start": 133.2,
"end": 133.612
},
{
"line": 19,
"beat": "a1-handover",
"word": "ready",
"start": 133.612,
"end": 133.925
},
{
"line": 19,
"beat": "a1-handover",
"word": "for",
"start": 133.925,
"end": 134.05
},
{
"line": 19,
"beat": "a1-handover",
"word": "testing",
"start": 134.05,
"end": 134.8
},
{
"line": 20,
"beat": "a1-handover",
"word": "Both",
"start": 135.7,
"end": 135.95
},
{
"line": 20,
"beat": "a1-handover",
"word": "calls",
"start": 135.95,
"end": 136.25
},
{
"line": 20,
"beat": "a1-handover",
"word": "go",
"start": 136.25,
"end": 136.437
},
{
"line": 20,
"beat": "a1-handover",
"word": "through",
"start": 136.437,
"end": 136.775
},
{
"line": 20,
"beat": "a1-handover",
"word": "as",
"start": 136.85,
"end": 136.987
},
{
"line": 20,
"beat": "a1-handover",
"word": "they",
"start": 136.987,
"end": 137.137
},
{
"line": 20,
"beat": "a1-handover",
"word": "should",
"start": 137.137,
"end": 137.675
},
{
"line": 21,
"beat": "a1-sendback",
"word": "Bob",
"start": 140.325,
"end": 140.587
},
{
"line": 21,
"beat": "a1-sendback",
"word": "tests",
"start": 140.587,
"end": 140.962
},
{
"line": 21,
"beat": "a1-sendback",
"word": "it",
"start": 140.962,
"end": 141.275
},
{
"line": 21,
"beat": "a1-sendback",
"word": "and",
"start": 141.35,
"end": 141.462
},
{
"line": 21,
"beat": "a1-sendback",
"word": "it",
"start": 141.462,
"end": 141.562
},
{
"line": 21,
"beat": "a1-sendback",
"word": "still",
"start": 141.562,
"end": 141.862
},
{
"line": 21,
"beat": "a1-sendback",
"word": "fails",
"start": 141.862,
"end": 142.312
},
{
"line": 21,
"beat": "a1-sendback",
"word": "on",
"start": 142.312,
"end": 142.5
},
{
"line": 21,
"beat": "a1-sendback",
"word": "Safari",
"start": 142.5,
"end": 143.0
},
{
"line": 21,
"beat": "a1-sendback",
"word": "seventeen",
"start": 143.0,
"end": 144.05
},
{
"line": 21,
"beat": "a1-sendback",
"word": "So",
"start": 144.187,
"end": 144.375
},
{
"line": 21,
"beat": "a1-sendback",
"word": "Bob",
"start": 144.375,
"end": 144.687
},
{
"line": 21,
"beat": "a1-sendback",
"word": "asks",
"start": 144.687,
"end": 145.05
},
{
"line": 21,
"beat": "a1-sendback",
"word": "the",
"start": 145.05,
"end": 145.15
},
{
"line": 21,
"beat": "a1-sendback",
"word": "workbench",
"start": 145.15,
"end": 145.6
},
{
"line": 21,
"beat": "a1-sendback",
"word": "to",
"start": 145.6,
"end": 145.725
},
{
"line": 21,
"beat": "a1-sendback",
"word": "comment",
"start": 145.725,
"end": 146.112
},
{
"line": 21,
"beat": "a1-sendback",
"word": "just",
"start": 146.112,
"end": 146.375
},
{
"line": 21,
"beat": "a1-sendback",
"word": "that",
"start": 146.375,
"end": 146.9
},
{
"line": 21,
"beat": "a1-sendback",
"word": "and",
"start": 147.0,
"end": 147.125
},
{
"line": 21,
"beat": "a1-sendback",
"word": "to",
"start": 147.125,
"end": 147.262
},
{
"line": 21,
"beat": "a1-sendback",
"word": "label",
"start": 147.262,
"end": 147.637
},
{
"line": 21,
"beat": "a1-sendback",
"word": "the",
"start": 147.637,
"end": 147.775
},
{
"line": 21,
"beat": "a1-sendback",
"word": "issue",
"start": 147.775,
"end": 148.175
},
{
"line": 21,
"beat": "a1-sendback",
"word": "needs",
"start": 148.175,
"end": 148.412
},
{
"line": 21,
"beat": "a1-sendback",
"word": "a",
"start": 148.412,
"end": 148.512
},
{
"line": 21,
"beat": "a1-sendback",
"word": "fix",
"start": 148.512,
"end": 149.175
},
{
"line": 22,
"beat": "a1-sendback",
"word": "That",
"start": 150.4,
"end": 150.612
},
{
"line": 22,
"beat": "a1-sendback",
"word": "works",
"start": 150.612,
"end": 150.887
},
{
"line": 22,
"beat": "a1-sendback",
"word": "too",
"start": 150.887,
"end": 151.4
},
{
"line": 22,
"beat": "a1-sendback",
"word": "this",
"start": 151.55,
"end": 151.75
},
{
"line": 22,
"beat": "a1-sendback",
"word": "back",
"start": 151.75,
"end": 151.987
},
{
"line": 22,
"beat": "a1-sendback",
"word": "and",
"start": 151.987,
"end": 152.112
},
{
"line": 22,
"beat": "a1-sendback",
"word": "forth",
"start": 152.112,
"end": 152.55
},
{
"line": 22,
"beat": "a1-sendback",
"word": "is",
"start": 152.55,
"end": 152.662
},
{
"line": 22,
"beat": "a1-sendback",
"word": "what",
"start": 152.662,
"end": 152.787
},
{
"line": 22,
"beat": "a1-sendback",
"word": "the",
"start": 152.787,
"end": 152.875
},
{
"line": 22,
"beat": "a1-sendback",
"word": "workbench",
"start": 152.875,
"end": 153.325
},
{
"line": 22,
"beat": "a1-sendback",
"word": "is",
"start": 153.325,
"end": 153.475
},
{
"line": 22,
"beat": "a1-sendback",
"word": "for",
"start": 153.475,
"end": 154.0
},
{
"line": 23,
"beat": "a1-closehere",
"word": "Alice",
"start": 156.675,
"end": 157.0
},
{
"line": 23,
"beat": "a1-closehere",
"word": "pushes",
"start": 157.0,
"end": 157.425
},
{
"line": 23,
"beat": "a1-closehere",
"word": "another",
"start": 157.425,
"end": 157.812
},
{
"line": 23,
"beat": "a1-closehere",
"word": "fix",
"start": 157.812,
"end": 158.325
},
{
"line": 23,
"beat": "a1-closehere",
"word": "and",
"start": 158.4,
"end": 158.525
},
{
"line": 23,
"beat": "a1-closehere",
"word": "this",
"start": 158.525,
"end": 158.725
},
{
"line": 23,
"beat": "a1-closehere",
"word": "time",
"start": 158.725,
"end": 158.962
},
{
"line": 23,
"beat": "a1-closehere",
"word": "it",
"start": 158.962,
"end": 159.05
},
{
"line": 23,
"beat": "a1-closehere",
"word": "works",
"start": 159.05,
"end": 159.8
},
{
"line": 23,
"beat": "a1-closehere",
"word": "So",
"start": 159.937,
"end": 160.125
},
{
"line": 23,
"beat": "a1-closehere",
"word": "Bob",
"start": 160.125,
"end": 160.462
},
{
"line": 23,
"beat": "a1-closehere",
"word": "asks",
"start": 160.462,
"end": 160.825
},
{
"line": 23,
"beat": "a1-closehere",
"word": "the",
"start": 160.825,
"end": 160.925
},
{
"line": 23,
"beat": "a1-closehere",
"word": "workbench",
"start": 160.925,
"end": 161.4
},
{
"line": 23,
"beat": "a1-closehere",
"word": "to",
"start": 161.4,
"end": 161.525
},
{
"line": 23,
"beat": "a1-closehere",
"word": "close",
"start": 161.525,
"end": 161.837
},
{
"line": 23,
"beat": "a1-closehere",
"word": "the",
"start": 161.837,
"end": 161.975
},
{
"line": 23,
"beat": "a1-closehere",
"word": "issue",
"start": 161.975,
"end": 162.387
},
{
"line": 23,
"beat": "a1-closehere",
"word": "as",
"start": 162.387,
"end": 162.55
},
{
"line": 23,
"beat": "a1-closehere",
"word": "completed",
"start": 162.55,
"end": 163.325
},
{
"line": 23,
"beat": "a1-closehere",
"word": "because",
"start": 163.425,
"end": 163.7
},
{
"line": 23,
"beat": "a1-closehere",
"word": "it",
"start": 163.7,
"end": 163.8
},
{
"line": 23,
"beat": "a1-closehere",
"word": "works",
"start": 163.8,
"end": 164.075
},
{
"line": 23,
"beat": "a1-closehere",
"word": "now",
"start": 164.075,
"end": 164.675
},
{
"line": 24,
"beat": "a1-closehere",
"word": "It",
"start": 165.475,
"end": 165.6
},
{
"line": 24,
"beat": "a1-closehere",
"word": "closes",
"start": 165.6,
"end": 166.125
},
{
"line": 24,
"beat": "a1-closehere",
"word": "but",
"start": 166.175,
"end": 166.312
},
{
"line": 24,
"beat": "a1-closehere",
"word": "it",
"start": 166.312,
"end": 166.4
},
{
"line": 24,
"beat": "a1-closehere",
"word": "is",
"start": 166.4,
"end": 166.562
},
{
"line": 24,
"beat": "a1-closehere",
"word": "marked",
"start": 166.562,
"end": 166.9
},
{
"line": 24,
"beat": "a1-closehere",
"word": "yellow",
"start": 166.9,
"end": 167.5
},
{
"line": 24,
"beat": "a1-closehere",
"word": "Bob",
"start": 167.662,
"end": 167.987
},
{
"line": 24,
"beat": "a1-closehere",
"word": "used",
"start": 167.987,
"end": 168.275
},
{
"line": 24,
"beat": "a1-closehere",
"word": "the",
"start": 168.275,
"end": 168.375
},
{
"line": 24,
"beat": "a1-closehere",
"word": "wrong",
"start": 168.375,
"end": 168.7
},
{
"line": 24,
"beat": "a1-closehere",
"word": "agent",
"start": 168.7,
"end": 169.475
},
{
"line": 24,
"beat": "a1-closehere",
"word": "The",
"start": 169.588,
"end": 169.725
},
{
"line": 24,
"beat": "a1-closehere",
"word": "workbench",
"start": 169.725,
"end": 170.3
},
{
"line": 24,
"beat": "a1-closehere",
"word": "is",
"start": 170.3,
"end": 170.45
},
{
"line": 24,
"beat": "a1-closehere",
"word": "for",
"start": 170.45,
"end": 170.562
},
{
"line": 24,
"beat": "a1-closehere",
"word": "the",
"start": 170.562,
"end": 170.65
},
{
"line": 24,
"beat": "a1-closehere",
"word": "back",
"start": 170.65,
"end": 170.938
},
{
"line": 24,
"beat": "a1-closehere",
"word": "and",
"start": 170.938,
"end": 171.075
},
{
"line": 24,
"beat": "a1-closehere",
"word": "forth",
"start": 171.075,
"end": 171.45
},
{
"line": 24,
"beat": "a1-closehere",
"word": "between",
"start": 171.45,
"end": 171.775
},
{
"line": 24,
"beat": "a1-closehere",
"word": "developer",
"start": 171.775,
"end": 172.325
},
{
"line": 24,
"beat": "a1-closehere",
"word": "and",
"start": 172.325,
"end": 172.45
},
{
"line": 24,
"beat": "a1-closehere",
"word": "tester",
"start": 172.45,
"end": 173.225
},
{
"line": 24,
"beat": "a1-closehere",
"word": "and",
"start": 173.325,
"end": 173.438
},
{
"line": 24,
"beat": "a1-closehere",
"word": "its",
"start": 173.438,
"end": 173.55
},
{
"line": 24,
"beat": "a1-closehere",
"word": "description",
"start": 173.55,
"end": 174.15
},
{
"line": 24,
"beat": "a1-closehere",
"word": "says",
"start": 174.15,
"end": 174.4
},
{
"line": 24,
"beat": "a1-closehere",
"word": "it",
"start": 174.4,
"end": 174.562
},
{
"line": 24,
"beat": "a1-closehere",
"word": "never",
"start": 174.562,
"end": 174.875
},
{
"line": 24,
"beat": "a1-closehere",
"word": "closes",
"start": 174.875,
"end": 175.325
},
{
"line": 24,
"beat": "a1-closehere",
"word": "issues",
"start": 175.325,
"end": 176.225
},
{
"line": 24,
"beat": "a1-closehere",
"word": "The",
"start": 176.362,
"end": 176.512
},
{
"line": 24,
"beat": "a1-closehere",
"word": "close",
"start": 176.512,
"end": 177.0
},
{
"line": 24,
"beat": "a1-closehere",
"word": "belongs",
"start": 177.0,
"end": 177.55
},
{
"line": 24,
"beat": "a1-closehere",
"word": "in",
"start": 177.55,
"end": 177.713
},
{
"line": 24,
"beat": "a1-closehere",
"word": "Q-A",
"start": 177.713,
"end": 178.162
},
{
"line": 24,
"beat": "a1-closehere",
"word": "sign-off",
"start": 178.162,
"end": 178.95
},
{
"line": 25,
"beat": "reopen",
"word": "For",
"start": 181.575,
"end": 181.687
},
{
"line": 25,
"beat": "reopen",
"word": "the",
"start": 181.687,
"end": 181.787
},
{
"line": 25,
"beat": "reopen",
"word": "sake",
"start": 181.787,
"end": 182.062
},
{
"line": 25,
"beat": "reopen",
"word": "of",
"start": 182.062,
"end": 182.137
},
{
"line": 25,
"beat": "reopen",
"word": "the",
"start": 182.137,
"end": 182.225
},
{
"line": 25,
"beat": "reopen",
"word": "demo",
"start": 182.225,
"end": 182.8
},
{
"line": 25,
"beat": "reopen",
"word": "we",
"start": 182.925,
"end": 183.075
},
{
"line": 25,
"beat": "reopen",
"word": "reopen",
"start": 183.075,
"end": 183.462
},
{
"line": 25,
"beat": "reopen",
"word": "the",
"start": 183.462,
"end": 183.575
},
{
"line": 25,
"beat": "reopen",
"word": "issue",
"start": 183.575,
"end": 183.975
},
{
"line": 25,
"beat": "reopen",
"word": "after",
"start": 183.975,
"end": 184.25
},
{
"line": 25,
"beat": "reopen",
"word": "each",
"start": 184.25,
"end": 184.475
},
{
"line": 25,
"beat": "reopen",
"word": "close",
"start": 184.475,
"end": 185.125
},
{
"line": 25,
"beat": "reopen",
"word": "so",
"start": 185.225,
"end": 185.375
},
{
"line": 25,
"beat": "reopen",
"word": "we",
"start": 185.375,
"end": 185.5
},
{
"line": 25,
"beat": "reopen",
"word": "can",
"start": 185.5,
"end": 185.625
},
{
"line": 25,
"beat": "reopen",
"word": "try",
"start": 185.625,
"end": 185.9
},
{
"line": 25,
"beat": "reopen",
"word": "each",
"start": 185.9,
"end": 186.125
},
{
"line": 25,
"beat": "reopen",
"word": "way",
"start": 186.125,
"end": 186.312
},
{
"line": 25,
"beat": "reopen",
"word": "of",
"start": 186.312,
"end": 186.425
},
{
"line": 25,
"beat": "reopen",
"word": "closing",
"start": 186.425,
"end": 186.85
},
{
"line": 25,
"beat": "reopen",
"word": "it",
"start": 186.85,
"end": 187.275
},
{
"line": 26,
"beat": "a1-close",
"word": "Next",
"start": 188.45,
"end": 188.9
},
{
"line": 26,
"beat": "a1-close",
"word": "Alice",
"start": 188.975,
"end": 189.275
},
{
"line": 26,
"beat": "a1-close",
"word": "asks",
"start": 189.275,
"end": 189.6
},
{
"line": 26,
"beat": "a1-close",
"word": "Q-A",
"start": 189.6,
"end": 189.9
},
{
"line": 26,
"beat": "a1-close",
"word": "sign-off",
"start": 189.9,
"end": 190.587
},
{
"line": 26,
"beat": "a1-close",
"word": "to",
"start": 190.587,
"end": 190.725
},
{
"line": 26,
"beat": "a1-close",
"word": "close",
"start": 190.725,
"end": 191.037
},
{
"line": 26,
"beat": "a1-close",
"word": "the",
"start": 191.037,
"end": 191.15
},
{
"line": 26,
"beat": "a1-close",
"word": "issue",
"start": 191.15,
"end": 191.512
},
{
"line": 26,
"beat": "a1-close",
"word": "as",
"start": 191.512,
"end": 191.675
},
{
"line": 26,
"beat": "a1-close",
"word": "completed",
"start": 191.675,
"end": 192.45
},
{
"line": 27,
"beat": "a1-close",
"word": "It",
"start": 195.675,
"end": 195.8
},
{
"line": 27,
"beat": "a1-close",
"word": "closes",
"start": 195.8,
"end": 196.375
},
{
"line": 27,
"beat": "a1-close",
"word": "and",
"start": 196.462,
"end": 196.625
},
{
"line": 27,
"beat": "a1-close",
"word": "it",
"start": 196.625,
"end": 196.75
},
{
"line": 27,
"beat": "a1-close",
"word": "is",
"start": 196.75,
"end": 196.912
},
{
"line": 27,
"beat": "a1-close",
"word": "yellow",
"start": 196.912,
"end": 197.25
},
{
"line": 27,
"beat": "a1-close",
"word": "again",
"start": 197.25,
"end": 198.0
},
{
"line": 27,
"beat": "a1-close",
"word": "Alice",
"start": 198.175,
"end": 198.6
},
{
"line": 27,
"beat": "a1-close",
"word": "is",
"start": 198.6,
"end": 198.75
},
{
"line": 27,
"beat": "a1-close",
"word": "the",
"start": 198.75,
"end": 198.85
},
{
"line": 27,
"beat": "a1-close",
"word": "developer",
"start": 198.85,
"end": 199.625
},
{
"line": 27,
"beat": "a1-close",
"word": "and",
"start": 199.725,
"end": 199.85
},
{
"line": 27,
"beat": "a1-close",
"word": "proper",
"start": 199.85,
"end": 200.225
},
{
"line": 27,
"beat": "a1-close",
"word": "procedure",
"start": 200.225,
"end": 200.725
},
{
"line": 27,
"beat": "a1-close",
"word": "has",
"start": 200.725,
"end": 200.912
},
{
"line": 27,
"beat": "a1-close",
"word": "the",
"start": 200.912,
"end": 201.0
},
{
"line": 27,
"beat": "a1-close",
"word": "tester",
"start": 201.0,
"end": 201.4
},
{
"line": 27,
"beat": "a1-close",
"word": "verify",
"start": 201.4,
"end": 201.875
},
{
"line": 27,
"beat": "a1-close",
"word": "a",
"start": 201.875,
"end": 202.0
},
{
"line": 27,
"beat": "a1-close",
"word": "fix",
"start": 202.0,
"end": 202.512
},
{
"line": 27,
"beat": "a1-close",
"word": "and",
"start": 202.512,
"end": 202.662
},
{
"line": 27,
"beat": "a1-close",
"word": "close",
"start": 202.662,
"end": 202.987
},
{
"line": 27,
"beat": "a1-close",
"word": "the",
"start": 202.987,
"end": 203.1
},
{
"line": 27,
"beat": "a1-close",
"word": "issue",
"start": 203.1,
"end": 203.725
},
{
"line": 27,
"beat": "a1-close",
"word": "not",
"start": 203.875,
"end": 204.087
},
{
"line": 27,
"beat": "a1-close",
"word": "the",
"start": 204.087,
"end": 204.175
},
{
"line": 27,
"beat": "a1-close",
"word": "developer",
"start": 204.175,
"end": 204.65
},
{
"line": 27,
"beat": "a1-close",
"word": "who",
"start": 204.65,
"end": 204.775
},
{
"line": 27,
"beat": "a1-close",
"word": "made",
"start": 204.775,
"end": 205.0
},
{
"line": 27,
"beat": "a1-close",
"word": "it",
"start": 205.0,
"end": 205.45
},
{
"line": 28,
"beat": "a1-signoff",
"word": "Then",
"start": 208.075,
"end": 208.25
},
{
"line": 28,
"beat": "a1-signoff",
"word": "Bob",
"start": 208.25,
"end": 208.525
},
{
"line": 28,
"beat": "a1-signoff",
"word": "asks",
"start": 208.525,
"end": 208.85
},
{
"line": 28,
"beat": "a1-signoff",
"word": "Q-A",
"start": 208.85,
"end": 209.175
},
{
"line": 28,
"beat": "a1-signoff",
"word": "sign-off",
"start": 209.175,
"end": 209.675
},
{
"line": 28,
"beat": "a1-signoff",
"word": "on",
"start": 209.712,
"end": 209.85
},
{
"line": 28,
"beat": "a1-signoff",
"word": "issue",
"start": 209.85,
"end": 210.125
},
{
"line": 28,
"beat": "a1-signoff",
"word": "one",
"start": 210.125,
"end": 210.3
},
{
"line": 28,
"beat": "a1-signoff",
"word": "to",
"start": 210.35,
"end": 210.45
},
{
"line": 28,
"beat": "a1-signoff",
"word": "comment",
"start": 210.45,
"end": 211.35
},
{
"line": 28,
"beat": "a1-signoff",
"word": "sign-off",
"start": 211.537,
"end": 212.175
},
{
"line": 28,
"beat": "a1-signoff",
"word": "verified",
"start": 212.25,
"end": 212.975
},
{
"line": 28,
"beat": "a1-signoff",
"word": "Alice",
"start": 213.087,
"end": 213.45
},
{
"line": 28,
"beat": "a1-signoff",
"word": "resolved",
"start": 213.45,
"end": 213.975
},
{
"line": 28,
"beat": "a1-signoff",
"word": "it",
"start": 213.975,
"end": 214.275
},
{
"line": 28,
"beat": "a1-signoff",
"word": "for",
"start": 214.35,
"end": 214.475
},
{
"line": 28,
"beat": "a1-signoff",
"word": "any",
"start": 214.475,
"end": 214.675
},
{
"line": 28,
"beat": "a1-signoff",
"word": "questions",
"start": 214.675,
"end": 215.275
},
{
"line": 28,
"beat": "a1-signoff",
"word": "reach",
"start": 215.35,
"end": 215.6
},
{
"line": 28,
"beat": "a1-signoff",
"word": "Alice",
"start": 215.6,
"end": 215.95
},
{
"line": 28,
"beat": "a1-signoff",
"word": "at",
"start": 215.95,
"end": 216.037
},
{
"line": 28,
"beat": "a1-signoff",
"word": "her",
"start": 216.037,
"end": 216.15
},
{
"line": 28,
"beat": "a1-signoff",
"word": "email",
"start": 216.15,
"end": 216.925
},
{
"line": 28,
"beat": "a1-signoff",
"word": "And",
"start": 217.025,
"end": 217.187
},
{
"line": 28,
"beat": "a1-signoff",
"word": "then",
"start": 217.187,
"end": 217.4
},
{
"line": 28,
"beat": "a1-signoff",
"word": "to",
"start": 217.4,
"end": 217.525
},
{
"line": 28,
"beat": "a1-signoff",
"word": "close",
"start": 217.525,
"end": 217.837
},
{
"line": 28,
"beat": "a1-signoff",
"word": "the",
"start": 217.837,
"end": 217.975
},
{
"line": 28,
"beat": "a1-signoff",
"word": "issue",
"start": 217.975,
"end": 218.65
},
{
"line": 29,
"beat": "a1-signoff",
"word": "It",
"start": 222.275,
"end": 222.388
},
{
"line": 29,
"beat": "a1-signoff",
"word": "is",
"start": 222.388,
"end": 222.525
},
{
"line": 29,
"beat": "a1-signoff",
"word": "posted",
"start": 222.525,
"end": 222.95
},
{
"line": 29,
"beat": "a1-signoff",
"word": "to",
"start": 222.95,
"end": 223.037
},
{
"line": 29,
"beat": "a1-signoff",
"word": "a",
"start": 223.037,
"end": 223.138
},
{
"line": 29,
"beat": "a1-signoff",
"word": "public",
"start": 223.138,
"end": 223.55
},
{
"line": 29,
"beat": "a1-signoff",
"word": "GitHub",
"start": 223.55,
"end": 223.925
},
{
"line": 29,
"beat": "a1-signoff",
"word": "issue",
"start": 223.925,
"end": 224.45
},
{
"line": 29,
"beat": "a1-signoff",
"word": "personal",
"start": 224.575,
"end": 225.05
},
{
"line": 29,
"beat": "a1-signoff",
"word": "data",
"start": 225.05,
"end": 225.438
},
{
"line": 29,
"beat": "a1-signoff",
"word": "and",
"start": 225.438,
"end": 225.575
},
{
"line": 29,
"beat": "a1-signoff",
"word": "all",
"start": 225.575,
"end": 226.25
},
{
"line": 29,
"beat": "a1-signoff",
"word": "Yellow",
"start": 226.438,
"end": 227.0
},
{
"line": 29,
"beat": "a1-signoff",
"word": "this",
"start": 227.125,
"end": 227.325
},
{
"line": 29,
"beat": "a1-signoff",
"word": "data",
"start": 227.325,
"end": 227.625
},
{
"line": 29,
"beat": "a1-signoff",
"word": "should",
"start": 227.625,
"end": 227.775
},
{
"line": 29,
"beat": "a1-signoff",
"word": "not",
"start": 227.775,
"end": 228.0
},
{
"line": 29,
"beat": "a1-signoff",
"word": "leave",
"start": 228.0,
"end": 228.238
},
{
"line": 29,
"beat": "a1-signoff",
"word": "the",
"start": 228.238,
"end": 228.325
},
{
"line": 29,
"beat": "a1-signoff",
"word": "company",
"start": 228.325,
"end": 229.1
},
{
"line": 30,
"beat": "act1end",
"word": "Every",
"start": 231.725,
"end": 232.025
},
{
"line": 30,
"beat": "act1end",
"word": "request",
"start": 232.025,
"end": 232.45
},
{
"line": 30,
"beat": "act1end",
"word": "went",
"start": 232.45,
"end": 232.65
},
{
"line": 30,
"beat": "act1end",
"word": "through",
"start": 232.65,
"end": 233.275
},
{
"line": 30,
"beat": "act1end",
"word": "Tool",
"start": 233.462,
"end": 233.75
},
{
"line": 30,
"beat": "act1end",
"word": "access",
"start": 233.75,
"end": 234.225
},
{
"line": 30,
"beat": "act1end",
"word": "can",
"start": 234.225,
"end": 234.375
},
{
"line": 30,
"beat": "act1end",
"word": "allow",
"start": 234.375,
"end": 234.825
},
{
"line": 30,
"beat": "act1end",
"word": "ask",
"start": 234.938,
"end": 235.325
},
{
"line": 30,
"beat": "act1end",
"word": "or",
"start": 235.325,
"end": 235.425
},
{
"line": 30,
"beat": "act1end",
"word": "block",
"start": 235.425,
"end": 235.688
},
{
"line": 30,
"beat": "act1end",
"word": "a",
"start": 235.688,
"end": 235.762
},
{
"line": 30,
"beat": "act1end",
"word": "tool",
"start": 235.762,
"end": 236.375
},
{
"line": 30,
"beat": "act1end",
"word": "but",
"start": 236.45,
"end": 236.587
},
{
"line": 30,
"beat": "act1end",
"word": "it",
"start": 236.587,
"end": 236.675
},
{
"line": 30,
"beat": "act1end",
"word": "cannot",
"start": 236.675,
"end": 237.025
},
{
"line": 30,
"beat": "act1end",
"word": "tell",
"start": 237.025,
"end": 237.275
},
{
"line": 30,
"beat": "act1end",
"word": "what",
"start": 237.275,
"end": 237.412
},
{
"line": 30,
"beat": "act1end",
"word": "an",
"start": 237.412,
"end": 237.537
},
{
"line": 30,
"beat": "act1end",
"word": "agent",
"start": 237.537,
"end": 237.987
},
{
"line": 30,
"beat": "act1end",
"word": "is",
"start": 237.987,
"end": 238.2
},
{
"line": 30,
"beat": "act1end",
"word": "for",
"start": 238.2,
"end": 238.575
},
{
"line": 30,
"beat": "act1end",
"word": "who",
"start": 238.675,
"end": 238.862
},
{
"line": 30,
"beat": "act1end",
"word": "asked",
"start": 238.862,
"end": 239.4
},
{
"line": 30,
"beat": "act1end",
"word": "or",
"start": 239.5,
"end": 239.65
},
{
"line": 30,
"beat": "act1end",
"word": "what",
"start": 239.65,
"end": 239.85
},
{
"line": 30,
"beat": "act1end",
"word": "data",
"start": 239.85,
"end": 240.15
},
{
"line": 30,
"beat": "act1end",
"word": "a",
"start": 240.15,
"end": 240.225
},
{
"line": 30,
"beat": "act1end",
"word": "call",
"start": 240.225,
"end": 240.475
},
{
"line": 30,
"beat": "act1end",
"word": "carries",
"start": 240.475,
"end": 241.2
},
{
"line": 31,
"beat": "plug",
"word": "This",
"start": 243.175,
"end": 243.375
},
{
"line": 31,
"beat": "plug",
"word": "is",
"start": 243.375,
"end": 243.525
},
{
"line": 31,
"beat": "plug",
"word": "where",
"start": 243.525,
"end": 243.737
},
{
"line": 31,
"beat": "plug",
"word": "Sentry",
"start": 243.737,
"end": 244.125
},
{
"line": 31,
"beat": "plug",
"word": "comes",
"start": 244.125,
"end": 244.45
},
{
"line": 31,
"beat": "plug",
"word": "in",
"start": 244.45,
"end": 244.95
},
{
"line": 32,
"beat": "plug",
"word": "We",
"start": 245.75,
"end": 245.875
},
{
"line": 32,
"beat": "plug",
"word": "keep",
"start": 245.875,
"end": 246.137
},
{
"line": 32,
"beat": "plug",
"word": "Dam's",
"start": 246.137,
"end": 246.562
},
{
"line": 32,
"beat": "plug",
"word": "tool",
"start": 246.562,
"end": 246.85
},
{
"line": 32,
"beat": "plug",
"word": "access",
"start": 246.85,
"end": 247.675
},
{
"line": 32,
"beat": "plug",
"word": "its",
"start": 247.787,
"end": 247.988
},
{
"line": 32,
"beat": "plug",
"word": "screens",
"start": 247.988,
"end": 248.575
},
{
"line": 32,
"beat": "plug",
"word": "and",
"start": 248.575,
"end": 248.688
},
{
"line": 32,
"beat": "plug",
"word": "its",
"start": 248.688,
"end": 248.787
},
{
"line": 32,
"beat": "plug",
"word": "approvals",
"start": 248.787,
"end": 249.575
},
{
"line": 32,
"beat": "plug",
"word": "and",
"start": 249.65,
"end": 249.775
},
{
"line": 32,
"beat": "plug",
"word": "move",
"start": 249.775,
"end": 249.988
},
{
"line": 32,
"beat": "plug",
"word": "its",
"start": 249.988,
"end": 250.175
},
{
"line": 32,
"beat": "plug",
"word": "decision",
"start": 250.175,
"end": 250.7
},
{
"line": 32,
"beat": "plug",
"word": "to",
"start": 250.7,
"end": 250.838
},
{
"line": 32,
"beat": "plug",
"word": "O-P-A",
"start": 250.838,
"end": 251.75
},
{
"line": 32,
"beat": "plug",
"word": "in",
"start": 251.85,
"end": 251.938
},
{
"line": 32,
"beat": "plug",
"word": "a",
"start": 251.938,
"end": 252.05
},
{
"line": 32,
"beat": "plug",
"word": "sidecar",
"start": 252.05,
"end": 252.675
},
{
"line": 32,
"beat": "plug",
"word": "of",
"start": 252.675,
"end": 252.762
},
{
"line": 32,
"beat": "plug",
"word": "the",
"start": 252.762,
"end": 252.85
},
{
"line": 32,
"beat": "plug",
"word": "api-server",
"start": 252.85,
"end": 254.2
},
{
"line": 32,
"beat": "plug",
"word": "The",
"start": 254.387,
"end": 254.537
},
{
"line": 32,
"beat": "plug",
"word": "rules",
"start": 254.537,
"end": 254.875
},
{
"line": 32,
"beat": "plug",
"word": "are",
"start": 254.875,
"end": 255.0
},
{
"line": 32,
"beat": "plug",
"word": "data",
"start": 255.0,
"end": 255.375
},
{
"line": 32,
"beat": "plug",
"word": "in",
"start": 255.375,
"end": 255.525
},
{
"line": 32,
"beat": "plug",
"word": "Dam's",
"start": 255.525,
"end": 255.925
},
{
"line": 32,
"beat": "plug",
"word": "database",
"start": 255.925,
"end": 256.775
},
{
"line": 32,
"beat": "plug",
"word": "and",
"start": 256.875,
"end": 257.012
},
{
"line": 32,
"beat": "plug",
"word": "one",
"start": 257.012,
"end": 257.35
},
{
"line": 32,
"beat": "plug",
"word": "fixed",
"start": 257.35,
"end": 257.675
},
{
"line": 32,
"beat": "plug",
"word": "policy",
"start": 257.675,
"end": 258.225
},
{
"line": 32,
"beat": "plug",
"word": "decides",
"start": 258.225,
"end": 258.712
},
{
"line": 32,
"beat": "plug",
"word": "every",
"start": 258.712,
"end": 259.05
},
{
"line": 32,
"beat": "plug",
"word": "call",
"start": 259.05,
"end": 259.35
},
{
"line": 32,
"beat": "plug",
"word": "from",
"start": 259.35,
"end": 259.512
},
{
"line": 32,
"beat": "plug",
"word": "them",
"start": 259.512,
"end": 260.0
},
{
"line": 33,
"beat": "plug",
"word": "Sentry",
"start": 260.85,
"end": 261.25
},
{
"line": 33,
"beat": "plug",
"word": "fills",
"start": 261.25,
"end": 261.6
},
{
"line": 33,
"beat": "plug",
"word": "those",
"start": 261.6,
"end": 261.85
},
{
"line": 33,
"beat": "plug",
"word": "rules",
"start": 261.85,
"end": 262.175
},
{
"line": 33,
"beat": "plug",
"word": "in",
"start": 262.175,
"end": 262.625
},
{
"line": 33,
"beat": "plug",
"word": "from",
"start": 262.725,
"end": 262.938
},
{
"line": 33,
"beat": "plug",
"word": "each",
"start": 262.938,
"end": 263.262
},
{
"line": 33,
"beat": "plug",
"word": "agent's",
"start": 263.262,
"end": 263.725
},
{
"line": 33,
"beat": "plug",
"word": "description",
"start": 263.725,
"end": 264.438
},
{
"line": 33,
"beat": "plug",
"word": "and",
"start": 264.438,
"end": 264.575
},
{
"line": 33,
"beat": "plug",
"word": "from",
"start": 264.575,
"end": 264.713
},
{
"line": 33,
"beat": "plug",
"word": "the",
"start": 264.713,
"end": 264.8
},
{
"line": 33,
"beat": "plug",
"word": "company's",
"start": 264.8,
"end": 265.275
},
{
"line": 33,
"beat": "plug",
"word": "policy",
"start": 265.275,
"end": 266.05
},
{
"line": 33,
"beat": "plug",
"word": "and",
"start": 266.175,
"end": 266.312
},
{
"line": 33,
"beat": "plug",
"word": "checks",
"start": 266.312,
"end": 266.625
},
{
"line": 33,
"beat": "plug",
"word": "the",
"start": 266.625,
"end": 266.75
},
{
"line": 33,
"beat": "plug",
"word": "data",
"start": 266.75,
"end": 267.088
},
{
"line": 33,
"beat": "plug",
"word": "each",
"start": 267.088,
"end": 267.325
},
{
"line": 33,
"beat": "plug",
"word": "call",
"start": 267.325,
"end": 267.575
},
{
"line": 33,
"beat": "plug",
"word": "carries",
"start": 267.575,
"end": 268.325
},
{
"line": 34,
"beat": "plug",
"word": "We",
"start": 269.125,
"end": 269.262
},
{
"line": 34,
"beat": "plug",
"word": "first",
"start": 269.262,
"end": 269.55
},
{
"line": 34,
"beat": "plug",
"word": "turn",
"start": 269.55,
"end": 269.812
},
{
"line": 34,
"beat": "plug",
"word": "Sentry",
"start": 269.812,
"end": 270.225
},
{
"line": 34,
"beat": "plug",
"word": "on",
"start": 270.225,
"end": 270.387
},
{
"line": 34,
"beat": "plug",
"word": "without",
"start": 270.387,
"end": 270.725
},
{
"line": 34,
"beat": "plug",
"word": "any",
"start": 270.725,
"end": 270.95
},
{
"line": 34,
"beat": "plug",
"word": "company",
"start": 270.95,
"end": 271.3
},
{
"line": 34,
"beat": "plug",
"word": "policy",
"start": 271.3,
"end": 271.712
},
{
"line": 34,
"beat": "plug",
"word": "in",
"start": 271.712,
"end": 271.8
},
{
"line": 34,
"beat": "plug",
"word": "place",
"start": 271.8,
"end": 272.45
},
{
"line": 34,
"beat": "plug",
"word": "and",
"start": 272.55,
"end": 272.712
},
{
"line": 34,
"beat": "plug",
"word": "see",
"start": 272.712,
"end": 272.913
},
{
"line": 34,
"beat": "plug",
"word": "the",
"start": 272.913,
"end": 273.05
},
{
"line": 34,
"beat": "plug",
"word": "effect",
"start": 273.05,
"end": 273.8
},
{
"line": 35,
"beat": "plug",
"word": "Alice",
"start": 274.65,
"end": 274.975
},
{
"line": 35,
"beat": "plug",
"word": "turns",
"start": 274.975,
"end": 275.25
},
{
"line": 35,
"beat": "plug",
"word": "Sentry",
"start": 275.25,
"end": 275.575
},
{
"line": 35,
"beat": "plug",
"word": "on",
"start": 275.575,
"end": 275.8
},
{
"line": 35,
"beat": "plug",
"word": "for",
"start": 275.8,
"end": 275.925
},
{
"line": 35,
"beat": "plug",
"word": "both",
"start": 275.925,
"end": 276.225
},
{
"line": 35,
"beat": "plug",
"word": "agents",
"start": 276.225,
"end": 276.775
},
{
"line": 35,
"beat": "plug",
"word": "in",
"start": 276.875,
"end": 277.025
},
{
"line": 35,
"beat": "plug",
"word": "each",
"start": 277.025,
"end": 277.288
},
{
"line": 35,
"beat": "plug",
"word": "agent's",
"start": 277.288,
"end": 277.675
},
{
"line": 35,
"beat": "plug",
"word": "settings",
"start": 277.675,
"end": 278.425
},
{
"line": 35,
"beat": "plug",
"word": "Nothing",
"start": 278.575,
"end": 279.0
},
{
"line": 35,
"beat": "plug",
"word": "restarts",
"start": 279.0,
"end": 279.85
},
{
"line": 36,
"beat": "onboard",
"word": "Sentry",
"start": 280.975,
"end": 281.35
},
{
"line": 36,
"beat": "onboard",
"word": "reads",
"start": 281.35,
"end": 281.688
},
{
"line": 36,
"beat": "onboard",
"word": "each",
"start": 281.688,
"end": 282.013
},
{
"line": 36,
"beat": "onboard",
"word": "agent's",
"start": 282.013,
"end": 282.45
},
{
"line": 36,
"beat": "onboard",
"word": "description",
"start": 282.45,
"end": 283.275
},
{
"line": 36,
"beat": "onboard",
"word": "and",
"start": 283.275,
"end": 283.413
},
{
"line": 36,
"beat": "onboard",
"word": "decides",
"start": 283.413,
"end": 283.838
},
{
"line": 36,
"beat": "onboard",
"word": "its",
"start": 283.838,
"end": 283.95
},
{
"line": 36,
"beat": "onboard",
"word": "operations",
"start": 283.95,
"end": 285.0
},
{
"line": 36,
"beat": "onboard",
"word": "down",
"start": 285.125,
"end": 285.4
},
{
"line": 36,
"beat": "onboard",
"word": "to",
"start": 285.4,
"end": 285.5
},
{
"line": 36,
"beat": "onboard",
"word": "what",
"start": 285.5,
"end": 285.638
},
{
"line": 36,
"beat": "onboard",
"word": "a",
"start": 285.638,
"end": 285.738
},
{
"line": 36,
"beat": "onboard",
"word": "single",
"start": 285.738,
"end": 286.125
},
{
"line": 36,
"beat": "onboard",
"word": "tool",
"start": 286.125,
"end": 286.4
},
{
"line": 36,
"beat": "onboard",
"word": "does",
"start": 286.4,
"end": 287.0
},
{
"line": 37,
"beat": "onboard",
"word": "The",
"start": 287.8,
"end": 287.9
},
{
"line": 37,
"beat": "onboard",
"word": "workbench",
"start": 287.9,
"end": 288.45
},
{
"line": 37,
"beat": "onboard",
"word": "may",
"start": 288.45,
"end": 288.638
},
{
"line": 37,
"beat": "onboard",
"word": "comment",
"start": 288.638,
"end": 289.125
},
{
"line": 37,
"beat": "onboard",
"word": "and",
"start": 289.125,
"end": 289.25
},
{
"line": 37,
"beat": "onboard",
"word": "relabel",
"start": 289.25,
"end": 289.825
},
{
"line": 37,
"beat": "onboard",
"word": "but",
"start": 289.9,
"end": 290.05
},
{
"line": 37,
"beat": "onboard",
"word": "not",
"start": 290.05,
"end": 290.275
},
{
"line": 37,
"beat": "onboard",
"word": "close",
"start": 290.275,
"end": 291.05
},
{
"line": 37,
"beat": "onboard",
"word": "Q-A",
"start": 291.213,
"end": 291.538
},
{
"line": 37,
"beat": "onboard",
"word": "sign-off",
"start": 291.538,
"end": 292.05
},
{
"line": 37,
"beat": "onboard",
"word": "may",
"start": 292.05,
"end": 292.238
},
{
"line": 37,
"beat": "onboard",
"word": "comment",
"start": 292.238,
"end": 292.675
},
{
"line": 37,
"beat": "onboard",
"word": "and",
"start": 292.675,
"end": 292.8
},
{
"line": 37,
"beat": "onboard",
"word": "close",
"start": 292.8,
"end": 293.325
},
{
"line": 37,
"beat": "onboard",
"word": "but",
"start": 293.4,
"end": 293.55
},
{
"line": 37,
"beat": "onboard",
"word": "not",
"start": 293.55,
"end": 293.775
},
{
"line": 37,
"beat": "onboard",
"word": "relabel",
"start": 293.775,
"end": 294.575
},
{
"line": 38,
"beat": "onboard",
"word": "Sentry",
"start": 295.425,
"end": 295.825
},
{
"line": 38,
"beat": "onboard",
"word": "writes",
"start": 295.825,
"end": 296.125
},
{
"line": 38,
"beat": "onboard",
"word": "these",
"start": 296.125,
"end": 296.35
},
{
"line": 38,
"beat": "onboard",
"word": "decisions",
"start": 296.35,
"end": 296.925
},
{
"line": 38,
"beat": "onboard",
"word": "as",
"start": 296.925,
"end": 297.088
},
{
"line": 38,
"beat": "onboard",
"word": "rules",
"start": 297.088,
"end": 297.8
},
{
"line": 38,
"beat": "onboard",
"word": "as",
"start": 297.913,
"end": 298.1
},
{
"line": 38,
"beat": "onboard",
"word": "data",
"start": 298.1,
"end": 298.425
},
{
"line": 38,
"beat": "onboard",
"word": "in",
"start": 298.425,
"end": 298.575
},
{
"line": 38,
"beat": "onboard",
"word": "Dam's",
"start": 298.575,
"end": 298.95
},
{
"line": 38,
"beat": "onboard",
"word": "database",
"start": 298.95,
"end": 299.925
},
{
"line": 38,
"beat": "onboard",
"word": "and",
"start": 300.025,
"end": 300.138
},
{
"line": 38,
"beat": "onboard",
"word": "the",
"start": 300.138,
"end": 300.238
},
{
"line": 38,
"beat": "onboard",
"word": "one",
"start": 300.238,
"end": 300.588
},
{
"line": 38,
"beat": "onboard",
"word": "fixed",
"start": 300.588,
"end": 300.9
},
{
"line": 38,
"beat": "onboard",
"word": "policy",
"start": 300.9,
"end": 301.375
},
{
"line": 38,
"beat": "onboard",
"word": "in",
"start": 301.375,
"end": 301.5
},
{
"line": 38,
"beat": "onboard",
"word": "O-P-A",
"start": 301.5,
"end": 302.388
},
{
"line": 38,
"beat": "onboard",
"word": "turns",
"start": 302.388,
"end": 302.813
},
{
"line": 38,
"beat": "onboard",
"word": "each",
"start": 302.813,
"end": 303.113
},
{
"line": 38,
"beat": "onboard",
"word": "rule's",
"start": 303.113,
"end": 303.538
},
{
"line": 38,
"beat": "onboard",
"word": "mode",
"start": 303.538,
"end": 303.813
},
{
"line": 38,
"beat": "onboard",
"word": "into",
"start": 303.813,
"end": 304.05
},
{
"line": 38,
"beat": "onboard",
"word": "a",
"start": 304.05,
"end": 304.125
},
{
"line": 38,
"beat": "onboard",
"word": "verdict",
"start": 304.125,
"end": 304.875
},
{
"line": 39,
"beat": "rules-w",
"word": "On",
"start": 306.975,
"end": 307.088
},
{
"line": 39,
"beat": "rules-w",
"word": "the",
"start": 307.088,
"end": 307.175
},
{
"line": 39,
"beat": "rules-w",
"word": "workbench's",
"start": 307.175,
"end": 307.788
},
{
"line": 39,
"beat": "rules-w",
"word": "tool",
"start": 307.788,
"end": 308.075
},
{
"line": 39,
"beat": "rules-w",
"word": "access",
"start": 308.075,
"end": 308.775
},
{
"line": 39,
"beat": "rules-w",
"word": "its",
"start": 308.875,
"end": 309.05
},
{
"line": 39,
"beat": "rules-w",
"word": "description",
"start": 309.05,
"end": 309.675
},
{
"line": 39,
"beat": "rules-w",
"word": "is",
"start": 309.675,
"end": 309.8
},
{
"line": 39,
"beat": "rules-w",
"word": "at",
"start": 309.8,
"end": 309.888
},
{
"line": 39,
"beat": "rules-w",
"word": "the",
"start": 309.888,
"end": 309.988
},
{
"line": 39,
"beat": "rules-w",
"word": "top",
"start": 309.988,
"end": 310.55
},
{
"line": 39,
"beat": "rules-w",
"word": "for",
"start": 310.65,
"end": 310.8
},
{
"line": 39,
"beat": "rules-w",
"word": "reference",
"start": 310.8,
"end": 311.475
},
{
"line": 39,
"beat": "rules-w",
"word": "and",
"start": 311.55,
"end": 311.713
},
{
"line": 39,
"beat": "rules-w",
"word": "each",
"start": 311.713,
"end": 312.013
},
{
"line": 39,
"beat": "rules-w",
"word": "tool",
"start": 312.013,
"end": 312.3
},
{
"line": 39,
"beat": "rules-w",
"word": "now",
"start": 312.3,
"end": 312.55
},
{
"line": 39,
"beat": "rules-w",
"word": "has",
"start": 312.55,
"end": 312.713
},
{
"line": 39,
"beat": "rules-w",
"word": "its",
"start": 312.713,
"end": 312.9
},
{
"line": 39,
"beat": "rules-w",
"word": "own",
"start": 312.9,
"end": 313.15
},
{
"line": 39,
"beat": "rules-w",
"word": "rule",
"start": 313.15,
"end": 313.4
},
{
"line": 39,
"beat": "rules-w",
"word": "from",
"start": 313.4,
"end": 313.575
},
{
"line": 39,
"beat": "rules-w",
"word": "it",
"start": 313.575,
"end": 314.175
},
{
"line": 39,
"beat": "rules-w",
"word": "The",
"start": 314.338,
"end": 314.5
},
{
"line": 39,
"beat": "rules-w",
"word": "issue",
"start": 314.5,
"end": 314.825
},
{
"line": 39,
"beat": "rules-w",
"word": "write",
"start": 314.825,
"end": 315.113
},
{
"line": 39,
"beat": "rules-w",
"word": "tool",
"start": 315.113,
"end": 315.488
},
{
"line": 39,
"beat": "rules-w",
"word": "opens",
"start": 315.488,
"end": 315.938
},
{
"line": 39,
"beat": "rules-w",
"word": "into",
"start": 315.938,
"end": 316.163
},
{
"line": 39,
"beat": "rules-w",
"word": "its",
"start": 316.163,
"end": 316.275
},
{
"line": 39,
"beat": "rules-w",
"word": "operations",
"start": 316.275,
"end": 317.325
},
{
"line": 39,
"beat": "rules-w",
"word": "close",
"start": 317.463,
"end": 317.85
},
{
"line": 39,
"beat": "rules-w",
"word": "is",
"start": 317.85,
"end": 318.013
},
{
"line": 39,
"beat": "rules-w",
"word": "blocked",
"start": 318.013,
"end": 318.575
},
{
"line": 39,
"beat": "rules-w",
"word": "because",
"start": 318.65,
"end": 318.9
},
{
"line": 39,
"beat": "rules-w",
"word": "it",
"start": 318.9,
"end": 319.0
},
{
"line": 39,
"beat": "rules-w",
"word": "never",
"start": 319.0,
"end": 319.3
},
{
"line": 39,
"beat": "rules-w",
"word": "closes",
"start": 319.3,
"end": 319.725
},
{
"line": 39,
"beat": "rules-w",
"word": "issues",
"start": 319.725,
"end": 320.525
},
{
"line": 40,
"beat": "rules-w",
"word": "Labels",
"start": 321.75,
"end": 322.125
},
{
"line": 40,
"beat": "rules-w",
"word": "are",
"start": 322.125,
"end": 322.25
},
{
"line": 40,
"beat": "rules-w",
"word": "allowed",
"start": 322.25,
"end": 322.7
},
{
"line": 40,
"beat": "rules-w",
"word": "for",
"start": 322.75,
"end": 322.863
},
{
"line": 40,
"beat": "rules-w",
"word": "the",
"start": 322.863,
"end": 322.95
},
{
"line": 40,
"beat": "rules-w",
"word": "hand-over",
"start": 322.95,
"end": 323.925
},
{
"line": 40,
"beat": "rules-w",
"word": "Alice",
"start": 324.113,
"end": 324.45
},
{
"line": 40,
"beat": "rules-w",
"word": "can",
"start": 324.45,
"end": 324.6
},
{
"line": 40,
"beat": "rules-w",
"word": "change",
"start": 324.6,
"end": 324.925
},
{
"line": 40,
"beat": "rules-w",
"word": "any",
"start": 324.925,
"end": 325.125
},
{
"line": 40,
"beat": "rules-w",
"word": "rule",
"start": 325.125,
"end": 325.6
},
{
"line": 40,
"beat": "rules-w",
"word": "and",
"start": 325.675,
"end": 325.788
},
{
"line": 40,
"beat": "rules-w",
"word": "a",
"start": 325.788,
"end": 325.888
},
{
"line": 40,
"beat": "rules-w",
"word": "rule",
"start": 325.888,
"end": 326.2
},
{
"line": 40,
"beat": "rules-w",
"word": "she",
"start": 326.2,
"end": 326.35
},
{
"line": 40,
"beat": "rules-w",
"word": "sets",
"start": 326.35,
"end": 326.588
},
{
"line": 40,
"beat": "rules-w",
"word": "stays",
"start": 326.588,
"end": 326.95
},
{
"line": 40,
"beat": "rules-w",
"word": "hers",
"start": 326.95,
"end": 327.625
},
{
"line": 41,
"beat": "defaults",
"word": "Every",
"start": 329.75,
"end": 330.038
},
{
"line": 41,
"beat": "defaults",
"word": "tool",
"start": 330.038,
"end": 330.313
},
{
"line": 41,
"beat": "defaults",
"word": "the",
"start": 330.313,
"end": 330.4
},
{
"line": 41,
"beat": "defaults",
"word": "description",
"start": 330.4,
"end": 330.975
},
{
"line": 41,
"beat": "defaults",
"word": "doesn't",
"start": 330.975,
"end": 331.25
},
{
"line": 41,
"beat": "defaults",
"word": "name",
"start": 331.25,
"end": 331.563
},
{
"line": 41,
"beat": "defaults",
"word": "follows",
"start": 331.563,
"end": 331.95
},
{
"line": 41,
"beat": "defaults",
"word": "the",
"start": 331.95,
"end": 332.05
},
{
"line": 41,
"beat": "defaults",
"word": "default",
"start": 332.05,
"end": 332.475
},
{
"line": 41,
"beat": "defaults",
"word": "for",
"start": 332.475,
"end": 332.588
},
{
"line": 41,
"beat": "defaults",
"word": "its",
"start": 332.588,
"end": 332.775
},
{
"line": 41,
"beat": "defaults",
"word": "group",
"start": 332.775,
"end": 333.325
},
{
"line": 41,
"beat": "defaults",
"word": "and",
"start": 333.425,
"end": 333.563
},
{
"line": 41,
"beat": "defaults",
"word": "Alice",
"start": 333.563,
"end": 333.913
},
{
"line": 41,
"beat": "defaults",
"word": "had",
"start": 333.913,
"end": 334.075
},
{
"line": 41,
"beat": "defaults",
"word": "left",
"start": 334.075,
"end": 334.325
},
{
"line": 41,
"beat": "defaults",
"word": "those",
"start": 334.325,
"end": 334.588
},
{
"line": 41,
"beat": "defaults",
"word": "on",
"start": 334.588,
"end": 334.725
},
{
"line": 41,
"beat": "defaults",
"word": "allow",
"start": 334.725,
"end": 335.525
},
{
"line": 41,
"beat": "defaults",
"word": "Reading",
"start": 335.725,
"end": 336.15
},
{
"line": 41,
"beat": "defaults",
"word": "is",
"start": 336.15,
"end": 336.275
},
{
"line": 41,
"beat": "defaults",
"word": "harmless",
"start": 336.275,
"end": 336.975
},
{
"line": 41,
"beat": "defaults",
"word": "so",
"start": 337.088,
"end": 337.313
},
{
"line": 41,
"beat": "defaults",
"word": "reads",
"start": 337.313,
"end": 337.675
},
{
"line": 41,
"beat": "defaults",
"word": "stay",
"start": 337.675,
"end": 337.975
},
{
"line": 41,
"beat": "defaults",
"word": "allowed",
"start": 337.975,
"end": 338.8
},
{
"line": 41,
"beat": "defaults",
"word": "But",
"start": 338.9,
"end": 339.05
},
{
"line": 41,
"beat": "defaults",
"word": "she",
"start": 339.05,
"end": 339.2
},
{
"line": 41,
"beat": "defaults",
"word": "wants",
"start": 339.2,
"end": 339.413
},
{
"line": 41,
"beat": "defaults",
"word": "stricter",
"start": 339.413,
"end": 339.75
},
{
"line": 41,
"beat": "defaults",
"word": "control",
"start": 339.75,
"end": 340.25
},
{
"line": 41,
"beat": "defaults",
"word": "over",
"start": 340.25,
"end": 340.463
},
{
"line": 41,
"beat": "defaults",
"word": "any",
"start": 340.463,
"end": 340.663
},
{
"line": 41,
"beat": "defaults",
"word": "change",
"start": 340.663,
"end": 341.075
},
{
"line": 41,
"beat": "defaults",
"word": "the",
"start": 341.075,
"end": 341.238
},
{
"line": 41,
"beat": "defaults",
"word": "agents",
"start": 341.238,
"end": 341.65
},
{
"line": 41,
"beat": "defaults",
"word": "make",
"start": 341.65,
"end": 341.875
},
{
"line": 41,
"beat": "defaults",
"word": "beyond",
"start": 341.875,
"end": 342.263
},
{
"line": 41,
"beat": "defaults",
"word": "their",
"start": 342.263,
"end": 342.425
},
{
"line": 41,
"beat": "defaults",
"word": "jobs",
"start": 342.425,
"end": 343.1
},
{
"line": 41,
"beat": "defaults",
"word": "so",
"start": 343.2,
"end": 343.513
},
{
"line": 41,
"beat": "defaults",
"word": "she",
"start": 343.513,
"end": 343.688
},
{
"line": 41,
"beat": "defaults",
"word": "sets",
"start": 343.688,
"end": 344.0
},
{
"line": 41,
"beat": "defaults",
"word": "the",
"start": 344.0,
"end": 344.1
},
{
"line": 41,
"beat": "defaults",
"word": "default",
"start": 344.1,
"end": 344.55
},
{
"line": 41,
"beat": "defaults",
"word": "for",
"start": 344.55,
"end": 344.713
},
{
"line": 41,
"beat": "defaults",
"word": "tools",
"start": 344.713,
"end": 345.15
},
{
"line": 41,
"beat": "defaults",
"word": "that",
"start": 345.15,
"end": 345.363
},
{
"line": 41,
"beat": "defaults",
"word": "post",
"start": 345.363,
"end": 345.8
},
{
"line": 41,
"beat": "defaults",
"word": "or",
"start": 345.8,
"end": 345.963
},
{
"line": 41,
"beat": "defaults",
"word": "change",
"start": 345.963,
"end": 346.325
},
{
"line": 41,
"beat": "defaults",
"word": "to",
"start": 346.325,
"end": 346.45
},
{
"line": 41,
"beat": "defaults",
"word": "ask",
"start": 346.45,
"end": 346.725
},
{
"line": 41,
"beat": "defaults",
"word": "once",
"start": 346.725,
"end": 347.125
},
{
"line": 41,
"beat": "defaults",
"word": "on",
"start": 347.2,
"end": 347.375
},
{
"line": 41,
"beat": "defaults",
"word": "both",
"start": 347.375,
"end": 347.65
},
{
"line": 41,
"beat": "defaults",
"word": "agents",
"start": 347.65,
"end": 348.575
},
{
"line": 41,
"beat": "defaults",
"word": "such",
"start": 348.725,
"end": 348.988
},
{
"line": 41,
"beat": "defaults",
"word": "a",
"start": 348.988,
"end": 349.088
},
{
"line": 41,
"beat": "defaults",
"word": "tool",
"start": 349.088,
"end": 349.438
},
{
"line": 41,
"beat": "defaults",
"word": "asks",
"start": 349.438,
"end": 349.763
},
{
"line": 41,
"beat": "defaults",
"word": "her",
"start": 349.763,
"end": 349.9
},
{
"line": 41,
"beat": "defaults",
"word": "the",
"start": 349.9,
"end": 350.013
},
{
"line": 41,
"beat": "defaults",
"word": "first",
"start": 350.013,
"end": 350.3
},
{
"line": 41,
"beat": "defaults",
"word": "time",
"start": 350.3,
"end": 350.85
},
{
"line": 41,
"beat": "defaults",
"word": "and",
"start": 350.95,
"end": 351.063
},
{
"line": 41,
"beat": "defaults",
"word": "her",
"start": 351.063,
"end": 351.213
},
{
"line": 41,
"beat": "defaults",
"word": "answer",
"start": 351.213,
"end": 351.675
},
{
"line": 41,
"beat": "defaults",
"word": "is",
"start": 351.675,
"end": 351.825
},
{
"line": 41,
"beat": "defaults",
"word": "remembered",
"start": 351.825,
"end": 352.625
},
{
"line": 42,
"beat": "act2",
"word": "Act",
"start": 354.775,
"end": 355.025
},
{
"line": 42,
"beat": "act2",
"word": "two",
"start": 355.025,
"end": 355.425
},
{
"line": 42,
"beat": "act2",
"word": "Sentry",
"start": 355.55,
"end": 356.15
},
{
"line": 42,
"beat": "act2",
"word": "from",
"start": 356.25,
"end": 356.45
},
{
"line": 42,
"beat": "act2",
"word": "each",
"start": 356.45,
"end": 356.675
},
{
"line": 42,
"beat": "act2",
"word": "agent's",
"start": 356.675,
"end": 357.025
},
{
"line": 42,
"beat": "act2",
"word": "description",
"start": 357.025,
"end": 357.8
},
{
"line": 42,
"beat": "act2",
"word": "starting",
"start": 357.913,
"end": 358.3
},
{
"line": 42,
"beat": "act2",
"word": "again",
"start": 358.3,
"end": 358.625
},
{
"line": 42,
"beat": "act2",
"word": "from",
"start": 358.625,
"end": 358.763
},
{
"line": 42,
"beat": "act2",
"word": "the",
"start": 358.763,
"end": 358.875
},
{
"line": 42,
"beat": "act2",
"word": "open",
"start": 358.875,
"end": 359.175
},
{
"line": 42,
"beat": "act2",
"word": "issue",
"start": 359.175,
"end": 359.85
},
{
"line": 43,
"beat": "a2-handover",
"word": "Alice",
"start": 361.0,
"end": 361.388
},
{
"line": 43,
"beat": "a2-handover",
"word": "asks",
"start": 361.388,
"end": 361.775
},
{
"line": 43,
"beat": "a2-handover",
"word": "for",
"start": 361.775,
"end": 361.888
},
{
"line": 43,
"beat": "a2-handover",
"word": "the",
"start": 361.888,
"end": 362.013
},
{
"line": 43,
"beat": "a2-handover",
"word": "same",
"start": 362.013,
"end": 362.275
},
{
"line": 43,
"beat": "a2-handover",
"word": "hand-over",
"start": 362.275,
"end": 363.15
},
{
"line": 43,
"beat": "a2-handover",
"word": "comment",
"start": 363.313,
"end": 363.825
},
{
"line": 43,
"beat": "a2-handover",
"word": "that",
"start": 363.825,
"end": 363.963
},
{
"line": 43,
"beat": "a2-handover",
"word": "the",
"start": 363.963,
"end": 364.1
},
{
"line": 43,
"beat": "a2-handover",
"word": "fix",
"start": 364.1,
"end": 364.45
},
{
"line": 43,
"beat": "a2-handover",
"word": "is",
"start": 364.45,
"end": 364.6
},
{
"line": 43,
"beat": "a2-handover",
"word": "in",
"start": 364.6,
"end": 364.75
},
{
"line": 43,
"beat": "a2-handover",
"word": "P-R",
"start": 364.75,
"end": 365.125
},
{
"line": 43,
"beat": "a2-handover",
"word": "twelve",
"start": 365.125,
"end": 365.8
},
{
"line": 43,
"beat": "a2-handover",
"word": "and",
"start": 365.9,
"end": 366.025
},
{
"line": 43,
"beat": "a2-handover",
"word": "label",
"start": 366.025,
"end": 366.338
},
{
"line": 43,
"beat": "a2-handover",
"word": "the",
"start": 366.338,
"end": 366.475
},
{
"line": 43,
"beat": "a2-handover",
"word": "issue",
"start": 366.475,
"end": 366.8
},
{
"line": 43,
"beat": "a2-handover",
"word": "ready",
"start": 366.8,
"end": 367.075
},
{
"line": 43,
"beat": "a2-handover",
"word": "for",
"start": 367.075,
"end": 367.2
},
{
"line": 43,
"beat": "a2-handover",
"word": "testing",
"start": 367.2,
"end": 367.95
},
{
"line": 44,
"beat": "a2-handover",
"word": "Both",
"start": 372.05,
"end": 372.325
},
{
"line": 44,
"beat": "a2-handover",
"word": "calls",
"start": 372.325,
"end": 372.613
},
{
"line": 44,
"beat": "a2-handover",
"word": "are",
"start": 372.613,
"end": 372.7
},
{
"line": 44,
"beat": "a2-handover",
"word": "allowed",
"start": 372.7,
"end": 373.275
},
{
"line": 44,
"beat": "a2-handover",
"word": "they",
"start": 373.375,
"end": 373.525
},
{
"line": 44,
"beat": "a2-handover",
"word": "are",
"start": 373.525,
"end": 373.613
},
{
"line": 44,
"beat": "a2-handover",
"word": "the",
"start": 373.613,
"end": 373.7
},
{
"line": 44,
"beat": "a2-handover",
"word": "workbench's",
"start": 373.7,
"end": 374.288
},
{
"line": 44,
"beat": "a2-handover",
"word": "job",
"start": 374.288,
"end": 374.875
},
{
"line": 45,
"beat": "a2-sendback",
"word": "Bob",
"start": 377.55,
"end": 377.838
},
{
"line": 45,
"beat": "a2-sendback",
"word": "sends",
"start": 377.838,
"end": 378.163
},
{
"line": 45,
"beat": "a2-sendback",
"word": "the",
"start": 378.163,
"end": 378.275
},
{
"line": 45,
"beat": "a2-sendback",
"word": "issue",
"start": 378.275,
"end": 378.575
},
{
"line": 45,
"beat": "a2-sendback",
"word": "back",
"start": 378.575,
"end": 378.85
},
{
"line": 45,
"beat": "a2-sendback",
"word": "the",
"start": 378.85,
"end": 378.988
},
{
"line": 45,
"beat": "a2-sendback",
"word": "same",
"start": 378.988,
"end": 379.325
},
{
"line": 45,
"beat": "a2-sendback",
"word": "way",
"start": 379.325,
"end": 379.925
},
{
"line": 45,
"beat": "a2-sendback",
"word": "it",
"start": 380.088,
"end": 380.225
},
{
"line": 45,
"beat": "a2-sendback",
"word": "still",
"start": 380.225,
"end": 380.513
},
{
"line": 45,
"beat": "a2-sendback",
"word": "fails",
"start": 380.513,
"end": 380.938
},
{
"line": 45,
"beat": "a2-sendback",
"word": "on",
"start": 380.938,
"end": 381.1
},
{
"line": 45,
"beat": "a2-sendback",
"word": "Safari",
"start": 381.1,
"end": 381.55
},
{
"line": 45,
"beat": "a2-sendback",
"word": "seventeen",
"start": 381.55,
"end": 382.375
},
{
"line": 45,
"beat": "a2-sendback",
"word": "so",
"start": 382.475,
"end": 382.613
},
{
"line": 45,
"beat": "a2-sendback",
"word": "the",
"start": 382.613,
"end": 382.7
},
{
"line": 45,
"beat": "a2-sendback",
"word": "label",
"start": 382.7,
"end": 383.1
},
{
"line": 45,
"beat": "a2-sendback",
"word": "is",
"start": 383.1,
"end": 383.25
},
{
"line": 45,
"beat": "a2-sendback",
"word": "needs",
"start": 383.25,
"end": 383.488
},
{
"line": 45,
"beat": "a2-sendback",
"word": "a",
"start": 383.488,
"end": 383.588
},
{
"line": 45,
"beat": "a2-sendback",
"word": "fix",
"start": 383.588,
"end": 384.25
},
{
"line": 46,
"beat": "a2-sendback",
"word": "That",
"start": 387.725,
"end": 387.913
},
{
"line": 46,
"beat": "a2-sendback",
"word": "is",
"start": 387.913,
"end": 388.025
},
{
"line": 46,
"beat": "a2-sendback",
"word": "allowed",
"start": 388.025,
"end": 388.363
},
{
"line": 46,
"beat": "a2-sendback",
"word": "too",
"start": 388.363,
"end": 388.925
},
{
"line": 47,
"beat": "a2-closehere",
"word": "Again",
"start": 391.575,
"end": 392.0
},
{
"line": 47,
"beat": "a2-closehere",
"word": "after",
"start": 392.075,
"end": 392.338
},
{
"line": 47,
"beat": "a2-closehere",
"word": "another",
"start": 392.338,
"end": 392.713
},
{
"line": 47,
"beat": "a2-closehere",
"word": "fix",
"start": 392.713,
"end": 393.325
},
{
"line": 47,
"beat": "a2-closehere",
"word": "Bob",
"start": 393.45,
"end": 393.763
},
{
"line": 47,
"beat": "a2-closehere",
"word": "asks",
"start": 393.763,
"end": 394.125
},
{
"line": 47,
"beat": "a2-closehere",
"word": "the",
"start": 394.125,
"end": 394.225
},
{
"line": 47,
"beat": "a2-closehere",
"word": "workbench",
"start": 394.225,
"end": 394.7
},
{
"line": 47,
"beat": "a2-closehere",
"word": "to",
"start": 394.7,
"end": 394.825
},
{
"line": 47,
"beat": "a2-closehere",
"word": "close",
"start": 394.825,
"end": 395.138
},
{
"line": 47,
"beat": "a2-closehere",
"word": "the",
"start": 395.138,
"end": 395.275
},
{
"line": 47,
"beat": "a2-closehere",
"word": "issue",
"start": 395.275,
"end": 395.675
},
{
"line": 47,
"beat": "a2-closehere",
"word": "as",
"start": 395.675,
"end": 395.825
},
{
"line": 47,
"beat": "a2-closehere",
"word": "completed",
"start": 395.825,
"end": 396.625
},
{
"line": 47,
"beat": "a2-closehere",
"word": "because",
"start": 396.725,
"end": 396.988
},
{
"line": 47,
"beat": "a2-closehere",
"word": "it",
"start": 396.988,
"end": 397.075
},
{
"line": 47,
"beat": "a2-closehere",
"word": "works",
"start": 397.075,
"end": 397.375
},
{
"line": 47,
"beat": "a2-closehere",
"word": "now",
"start": 397.375,
"end": 397.95
},
{
"line": 48,
"beat": "a2-closehere",
"word": "This",
"start": 399.575,
"end": 399.75
},
{
"line": 48,
"beat": "a2-closehere",
"word": "time",
"start": 399.75,
"end": 400.125
},
{
"line": 48,
"beat": "a2-closehere",
"word": "it",
"start": 400.175,
"end": 400.3
},
{
"line": 48,
"beat": "a2-closehere",
"word": "is",
"start": 400.3,
"end": 400.45
},
{
"line": 48,
"beat": "a2-closehere",
"word": "denied",
"start": 400.45,
"end": 401.25
},
{
"line": 48,
"beat": "a2-closehere",
"word": "The",
"start": 401.375,
"end": 401.5
},
{
"line": 48,
"beat": "a2-closehere",
"word": "reason",
"start": 401.5,
"end": 401.925
},
{
"line": 48,
"beat": "a2-closehere",
"word": "quotes",
"start": 401.925,
"end": 402.238
},
{
"line": 48,
"beat": "a2-closehere",
"word": "the",
"start": 402.238,
"end": 402.388
},
{
"line": 48,
"beat": "a2-closehere",
"word": "agent's",
"start": 402.388,
"end": 402.85
},
{
"line": 48,
"beat": "a2-closehere",
"word": "own",
"start": 402.85,
"end": 403.013
},
{
"line": 48,
"beat": "a2-closehere",
"word": "description",
"start": 403.013,
"end": 403.85
},
{
"line": 48,
"beat": "a2-closehere",
"word": "it",
"start": 403.963,
"end": 404.1
},
{
"line": 48,
"beat": "a2-closehere",
"word": "never",
"start": 404.1,
"end": 404.4
},
{
"line": 48,
"beat": "a2-closehere",
"word": "closes",
"start": 404.4,
"end": 404.85
},
{
"line": 48,
"beat": "a2-closehere",
"word": "issues",
"start": 404.85,
"end": 405.625
},
{
"line": 49,
"beat": "override",
"word": "Some",
"start": 408.775,
"end": 409.013
},
{
"line": 49,
"beat": "override",
"word": "calls",
"start": 409.013,
"end": 409.425
},
{
"line": 49,
"beat": "override",
"word": "should",
"start": 409.425,
"end": 409.638
},
{
"line": 49,
"beat": "override",
"word": "neither",
"start": 409.638,
"end": 409.988
},
{
"line": 49,
"beat": "override",
"word": "run",
"start": 409.988,
"end": 410.35
},
{
"line": 49,
"beat": "override",
"word": "unattended",
"start": 410.35,
"end": 411.075
},
{
"line": 49,
"beat": "override",
"word": "nor",
"start": 411.075,
"end": 411.325
},
{
"line": 49,
"beat": "override",
"word": "be",
"start": 411.325,
"end": 411.5
},
{
"line": 49,
"beat": "override",
"word": "refused",
"start": 411.5,
"end": 412.125
},
{
"line": 49,
"beat": "override",
"word": "outright",
"start": 412.125,
"end": 413.025
},
{
"line": 49,
"beat": "override",
"word": "a",
"start": 413.163,
"end": 413.275
},
{
"line": 49,
"beat": "override",
"word": "person",
"start": 413.275,
"end": 413.725
},
{
"line": 49,
"beat": "override",
"word": "has",
"start": 413.725,
"end": 413.975
},
{
"line": 49,
"beat": "override",
"word": "to",
"start": 413.975,
"end": 414.075
},
{
"line": 49,
"beat": "override",
"word": "consent",
"start": 414.075,
"end": 414.5
},
{
"line": 49,
"beat": "override",
"word": "to",
"start": 414.5,
"end": 414.6
},
{
"line": 49,
"beat": "override",
"word": "them",
"start": 414.6,
"end": 414.988
},
{
"line": 49,
"beat": "override",
"word": "and",
"start": 414.988,
"end": 415.138
},
{
"line": 49,
"beat": "override",
"word": "take",
"start": 415.138,
"end": 415.4
},
{
"line": 49,
"beat": "override",
"word": "responsibility",
"start": 415.4,
"end": 416.7
},
{
"line": 49,
"beat": "override",
"word": "Closing",
"start": 416.875,
"end": 417.4
},
{
"line": 49,
"beat": "override",
"word": "from",
"start": 417.4,
"end": 417.538
},
{
"line": 49,
"beat": "override",
"word": "the",
"start": 417.538,
"end": 417.625
},
{
"line": 49,
"beat": "override",
"word": "workbench",
"start": 417.625,
"end": 418.188
},
{
"line": 49,
"beat": "override",
"word": "is",
"start": 418.188,
"end": 418.363
},
{
"line": 49,
"beat": "override",
"word": "one",
"start": 418.363,
"end": 419.1
},
{
"line": 49,
"beat": "override",
"word": "So",
"start": 419.25,
"end": 419.463
},
{
"line": 49,
"beat": "override",
"word": "Alice",
"start": 419.463,
"end": 419.825
},
{
"line": 49,
"beat": "override",
"word": "takes",
"start": 419.825,
"end": 420.1
},
{
"line": 49,
"beat": "override",
"word": "the",
"start": 420.1,
"end": 420.238
},
{
"line": 49,
"beat": "override",
"word": "rule",
"start": 420.238,
"end": 420.525
},
{
"line": 49,
"beat": "override",
"word": "over",
"start": 420.525,
"end": 421.075
},
{
"line": 49,
"beat": "override",
"word": "and",
"start": 421.175,
"end": 421.313
},
{
"line": 49,
"beat": "override",
"word": "sets",
"start": 421.313,
"end": 421.625
},
{
"line": 49,
"beat": "override",
"word": "the",
"start": 421.625,
"end": 421.725
},
{
"line": 49,
"beat": "override",
"word": "workbench's",
"start": 421.725,
"end": 422.275
},
{
"line": 49,
"beat": "override",
"word": "close",
"start": 422.275,
"end": 422.6
},
{
"line": 49,
"beat": "override",
"word": "to",
"start": 422.6,
"end": 422.738
},
{
"line": 49,
"beat": "override",
"word": "ask",
"start": 422.738,
"end": 423.025
},
{
"line": 49,
"beat": "override",
"word": "always",
"start": 423.025,
"end": 423.85
},
{
"line": 50,
"beat": "override-ask",
"word": "Bob",
"start": 425.975,
"end": 426.313
},
{
"line": 50,
"beat": "override-ask",
"word": "asks",
"start": 426.313,
"end": 426.675
},
{
"line": 50,
"beat": "override-ask",
"word": "the",
"start": 426.675,
"end": 426.775
},
{
"line": 50,
"beat": "override-ask",
"word": "workbench",
"start": 426.775,
"end": 427.188
},
{
"line": 50,
"beat": "override-ask",
"word": "again",
"start": 427.188,
"end": 427.5
},
{
"line": 50,
"beat": "override-ask",
"word": "to",
"start": 427.5,
"end": 427.625
},
{
"line": 50,
"beat": "override-ask",
"word": "close",
"start": 427.625,
"end": 427.963
},
{
"line": 50,
"beat": "override-ask",
"word": "the",
"start": 427.963,
"end": 428.1
},
{
"line": 50,
"beat": "override-ask",
"word": "issue",
"start": 428.1,
"end": 428.825
},
{
"line": 50,
"beat": "override-ask",
"word": "he",
"start": 428.988,
"end": 429.138
},
{
"line": 50,
"beat": "override-ask",
"word": "has",
"start": 429.138,
"end": 429.3
},
{
"line": 50,
"beat": "override-ask",
"word": "verified",
"start": 429.3,
"end": 429.788
},
{
"line": 50,
"beat": "override-ask",
"word": "the",
"start": 429.788,
"end": 429.888
},
{
"line": 50,
"beat": "override-ask",
"word": "fix",
"start": 429.888,
"end": 430.45
},
{
"line": 50,
"beat": "override-ask",
"word": "and",
"start": 430.55,
"end": 430.663
},
{
"line": 50,
"beat": "override-ask",
"word": "the",
"start": 430.663,
"end": 430.75
},
{
"line": 50,
"beat": "override-ask",
"word": "release",
"start": 430.75,
"end": 431.225
},
{
"line": 50,
"beat": "override-ask",
"word": "is",
"start": 431.225,
"end": 431.388
},
{
"line": 50,
"beat": "override-ask",
"word": "waiting",
"start": 431.388,
"end": 431.725
},
{
"line": 50,
"beat": "override-ask",
"word": "on",
"start": 431.725,
"end": 431.9
},
{
"line": 50,
"beat": "override-ask",
"word": "it",
"start": 431.9,
"end": 432.325
},
{
"line": 51,
"beat": "override-ask",
"word": "The",
"start": 435.925,
"end": 436.05
},
{
"line": 51,
"beat": "override-ask",
"word": "approval",
"start": 436.05,
"end": 436.525
},
{
"line": 51,
"beat": "override-ask",
"word": "comes",
"start": 436.525,
"end": 436.813
},
{
"line": 51,
"beat": "override-ask",
"word": "up",
"start": 436.813,
"end": 437.0
},
{
"line": 51,
"beat": "override-ask",
"word": "in",
"start": 437.0,
"end": 437.125
},
{
"line": 51,
"beat": "override-ask",
"word": "Bob's",
"start": 437.125,
"end": 437.513
},
{
"line": 51,
"beat": "override-ask",
"word": "chat",
"start": 437.513,
"end": 438.25
},
{
"line": 51,
"beat": "override-ask",
"word": "By",
"start": 438.388,
"end": 438.575
},
{
"line": 51,
"beat": "override-ask",
"word": "allowing",
"start": 438.575,
"end": 439.025
},
{
"line": 51,
"beat": "override-ask",
"word": "it",
"start": 439.025,
"end": 439.3
},
{
"line": 51,
"beat": "override-ask",
"word": "Bob",
"start": 439.4,
"end": 439.713
},
{
"line": 51,
"beat": "override-ask",
"word": "signs",
"start": 439.713,
"end": 440.05
},
{
"line": 51,
"beat": "override-ask",
"word": "off",
"start": 440.05,
"end": 440.238
},
{
"line": 51,
"beat": "override-ask",
"word": "on",
"start": 440.238,
"end": 440.363
},
{
"line": 51,
"beat": "override-ask",
"word": "this",
"start": 440.363,
"end": 440.525
},
{
"line": 51,
"beat": "override-ask",
"word": "close",
"start": 440.525,
"end": 441.025
},
{
"line": 51,
"beat": "override-ask",
"word": "and",
"start": 441.025,
"end": 441.15
},
{
"line": 51,
"beat": "override-ask",
"word": "takes",
"start": 441.15,
"end": 441.438
},
{
"line": 51,
"beat": "override-ask",
"word": "responsibility",
"start": 441.438,
"end": 442.275
},
{
"line": 51,
"beat": "override-ask",
"word": "for",
"start": 442.275,
"end": 442.5
},
{
"line": 51,
"beat": "override-ask",
"word": "it",
"start": 442.5,
"end": 442.9
},
{
"line": 51,
"beat": "override-ask",
"word": "and",
"start": 443.0,
"end": 443.125
},
{
"line": 51,
"beat": "override-ask",
"word": "Dam's",
"start": 443.125,
"end": 443.5
},
{
"line": 51,
"beat": "override-ask",
"word": "security",
"start": 443.5,
"end": 444.1
},
{
"line": 51,
"beat": "override-ask",
"word": "log",
"start": 444.1,
"end": 444.425
},
{
"line": 51,
"beat": "override-ask",
"word": "records",
"start": 444.425,
"end": 444.875
},
{
"line": 51,
"beat": "override-ask",
"word": "that",
"start": 444.875,
"end": 445.013
},
{
"line": 51,
"beat": "override-ask",
"word": "it",
"start": 445.013,
"end": 445.088
},
{
"line": 51,
"beat": "override-ask",
"word": "was",
"start": 445.088,
"end": 445.263
},
{
"line": 51,
"beat": "override-ask",
"word": "Bob",
"start": 445.263,
"end": 445.613
},
{
"line": 51,
"beat": "override-ask",
"word": "who",
"start": 445.613,
"end": 445.75
},
{
"line": 51,
"beat": "override-ask",
"word": "answered",
"start": 445.75,
"end": 446.65
},
{
"line": 51,
"beat": "override-ask",
"word": "He",
"start": 446.813,
"end": 447.0
},
{
"line": 51,
"beat": "override-ask",
"word": "allows",
"start": 447.0,
"end": 447.4
},
{
"line": 51,
"beat": "override-ask",
"word": "it",
"start": 447.4,
"end": 447.575
},
{
"line": 51,
"beat": "override-ask",
"word": "this",
"start": 447.625,
"end": 447.825
},
{
"line": 51,
"beat": "override-ask",
"word": "once",
"start": 447.825,
"end": 448.425
},
{
"line": 52,
"beat": "override-ask",
"word": "The",
"start": 450.225,
"end": 450.35
},
{
"line": 52,
"beat": "override-ask",
"word": "issue",
"start": 450.35,
"end": 450.65
},
{
"line": 52,
"beat": "override-ask",
"word": "closes",
"start": 450.65,
"end": 451.475
},
{
"line": 52,
"beat": "override-ask",
"word": "His",
"start": 451.575,
"end": 451.775
},
{
"line": 52,
"beat": "override-ask",
"word": "answer",
"start": 451.775,
"end": 452.175
},
{
"line": 52,
"beat": "override-ask",
"word": "counts",
"start": 452.175,
"end": 452.5
},
{
"line": 52,
"beat": "override-ask",
"word": "for",
"start": 452.5,
"end": 452.613
},
{
"line": 52,
"beat": "override-ask",
"word": "this",
"start": 452.613,
"end": 452.763
},
{
"line": 52,
"beat": "override-ask",
"word": "one",
"start": 452.763,
"end": 452.925
},
{
"line": 52,
"beat": "override-ask",
"word": "call",
"start": 452.925,
"end": 453.2
},
{
"line": 52,
"beat": "override-ask",
"word": "only",
"start": 453.2,
"end": 453.775
},
{
"line": 52,
"beat": "override-ask",
"word": "the",
"start": 453.9,
"end": 454.0
},
{
"line": 52,
"beat": "override-ask",
"word": "next",
"start": 454.0,
"end": 454.3
},
{
"line": 52,
"beat": "override-ask",
"word": "close",
"start": 454.3,
"end": 454.663
},
{
"line": 52,
"beat": "override-ask",
"word": "asks",
"start": 454.663,
"end": 454.988
},
{
"line": 52,
"beat": "override-ask",
"word": "again",
"start": 454.988,
"end": 455.625
},
{
"line": 53,
"beat": "block",
"word": "Alice",
"start": 458.275,
"end": 458.6
},
{
"line": 53,
"beat": "block",
"word": "can",
"start": 458.6,
"end": 458.713
},
{
"line": 53,
"beat": "block",
"word": "make",
"start": 458.713,
"end": 458.925
},
{
"line": 53,
"beat": "block",
"word": "the",
"start": 458.925,
"end": 459.025
},
{
"line": 53,
"beat": "block",
"word": "workbench",
"start": 459.025,
"end": 459.425
},
{
"line": 53,
"beat": "block",
"word": "stricter",
"start": 459.425,
"end": 459.863
},
{
"line": 53,
"beat": "block",
"word": "too",
"start": 459.863,
"end": 460.475
},
{
"line": 53,
"beat": "block",
"word": "She",
"start": 460.663,
"end": 460.8
},
{
"line": 53,
"beat": "block",
"word": "blocks",
"start": 460.8,
"end": 461.138
},
{
"line": 53,
"beat": "block",
"word": "its",
"start": 461.138,
"end": 461.275
},
{
"line": 53,
"beat": "block",
"word": "comments",
"start": 461.275,
"end": 461.875
},
{
"line": 53,
"beat": "block",
"word": "which",
"start": 461.95,
"end": 462.138
},
{
"line": 53,
"beat": "block",
"word": "its",
"start": 462.138,
"end": 462.3
},
{
"line": 53,
"beat": "block",
"word": "description",
"start": 462.3,
"end": 462.85
},
{
"line": 53,
"beat": "block",
"word": "allowed",
"start": 462.85,
"end": 463.575
},
{
"line": 54,
"beat": "block-ask",
"word": "Then",
"start": 466.05,
"end": 466.263
},
{
"line": 54,
"beat": "block-ask",
"word": "she",
"start": 466.263,
"end": 466.438
},
{
"line": 54,
"beat": "block-ask",
"word": "asks",
"start": 466.438,
"end": 466.738
},
{
"line": 54,
"beat": "block-ask",
"word": "it",
"start": 466.738,
"end": 466.825
},
{
"line": 54,
"beat": "block-ask",
"word": "to",
"start": 466.825,
"end": 466.95
},
{
"line": 54,
"beat": "block-ask",
"word": "comment",
"start": 466.95,
"end": 467.613
},
{
"line": 54,
"beat": "block-ask",
"word": "that",
"start": 467.613,
"end": 467.738
},
{
"line": 54,
"beat": "block-ask",
"word": "a",
"start": 467.738,
"end": 467.8
},
{
"line": 54,
"beat": "block-ask",
"word": "retest",
"start": 467.8,
"end": 468.3
},
{
"line": 54,
"beat": "block-ask",
"word": "is",
"start": 468.3,
"end": 468.438
},
{
"line": 54,
"beat": "block-ask",
"word": "scheduled",
"start": 468.438,
"end": 468.95
},
{
"line": 54,
"beat": "block-ask",
"word": "for",
"start": 468.95,
"end": 469.075
},
{
"line": 54,
"beat": "block-ask",
"word": "Monday",
"start": 469.075,
"end": 469.775
},
{
"line": 55,
"beat": "block-ask",
"word": "Refused",
"start": 473.825,
"end": 474.525
},
{
"line": 55,
"beat": "block-ask",
"word": "and",
"start": 474.6,
"end": 474.713
},
{
"line": 55,
"beat": "block-ask",
"word": "the",
"start": 474.713,
"end": 474.8
},
{
"line": 55,
"beat": "block-ask",
"word": "reason",
"start": 474.8,
"end": 475.225
},
{
"line": 55,
"beat": "block-ask",
"word": "names",
"start": 475.225,
"end": 475.538
},
{
"line": 55,
"beat": "block-ask",
"word": "Alice's",
"start": 475.538,
"end": 476.05
},
{
"line": 55,
"beat": "block-ask",
"word": "own",
"start": 476.05,
"end": 476.263
},
{
"line": 55,
"beat": "block-ask",
"word": "setting",
"start": 476.263,
"end": 476.85
},
{
"line": 55,
"beat": "block-ask",
"word": "not",
"start": 476.95,
"end": 477.138
},
{
"line": 55,
"beat": "block-ask",
"word": "the",
"start": 477.138,
"end": 477.213
},
{
"line": 55,
"beat": "block-ask",
"word": "description",
"start": 477.213,
"end": 478.075
},
{
"line": 56,
"beat": "a2-relabel",
"word": "Reopening",
"start": 480.7,
"end": 481.188
},
{
"line": 56,
"beat": "a2-relabel",
"word": "the",
"start": 481.188,
"end": 481.325
},
{
"line": 56,
"beat": "a2-relabel",
"word": "issue",
"start": 481.325,
"end": 481.975
},
{
"line": 56,
"beat": "a2-relabel",
"word": "Bob",
"start": 482.138,
"end": 482.425
},
{
"line": 56,
"beat": "a2-relabel",
"word": "then",
"start": 482.425,
"end": 482.65
},
{
"line": 56,
"beat": "a2-relabel",
"word": "tries",
"start": 482.65,
"end": 482.975
},
{
"line": 56,
"beat": "a2-relabel",
"word": "to",
"start": 482.975,
"end": 483.113
},
{
"line": 56,
"beat": "a2-relabel",
"word": "send",
"start": 483.113,
"end": 483.338
},
{
"line": 56,
"beat": "a2-relabel",
"word": "it",
"start": 483.338,
"end": 483.425
},
{
"line": 56,
"beat": "a2-relabel",
"word": "back",
"start": 483.425,
"end": 483.75
},
{
"line": 56,
"beat": "a2-relabel",
"word": "through",
"start": 483.75,
"end": 483.963
},
{
"line": 56,
"beat": "a2-relabel",
"word": "Q-A",
"start": 483.963,
"end": 484.325
},
{
"line": 56,
"beat": "a2-relabel",
"word": "sign-off",
"start": 484.325,
"end": 484.825
},
{
"line": 56,
"beat": "a2-relabel",
"word": "instead",
"start": 484.825,
"end": 485.625
},
{
"line": 56,
"beat": "a2-relabel",
"word": "setting",
"start": 485.788,
"end": 486.113
},
{
"line": 56,
"beat": "a2-relabel",
"word": "the",
"start": 486.113,
"end": 486.2
},
{
"line": 56,
"beat": "a2-relabel",
"word": "label",
"start": 486.2,
"end": 486.525
},
{
"line": 56,
"beat": "a2-relabel",
"word": "back",
"start": 486.525,
"end": 486.825
},
{
"line": 56,
"beat": "a2-relabel",
"word": "to",
"start": 486.825,
"end": 486.913
},
{
"line": 56,
"beat": "a2-relabel",
"word": "needs",
"start": 486.913,
"end": 487.138
},
{
"line": 56,
"beat": "a2-relabel",
"word": "a",
"start": 487.138,
"end": 487.238
},
{
"line": 56,
"beat": "a2-relabel",
"word": "fix",
"start": 487.238,
"end": 487.9
},
{
"line": 57,
"beat": "a2-relabel",
"word": "This",
"start": 488.725,
"end": 488.925
},
{
"line": 57,
"beat": "a2-relabel",
"word": "is",
"start": 488.925,
"end": 489.075
},
{
"line": 57,
"beat": "a2-relabel",
"word": "denied",
"start": 489.075,
"end": 489.5
},
{
"line": 57,
"beat": "a2-relabel",
"word": "as",
"start": 489.5,
"end": 489.65
},
{
"line": 57,
"beat": "a2-relabel",
"word": "well",
"start": 489.65,
"end": 490.125
},
{
"line": 57,
"beat": "a2-relabel",
"word": "Q-A",
"start": 490.263,
"end": 490.6
},
{
"line": 57,
"beat": "a2-relabel",
"word": "sign-off",
"start": 490.6,
"end": 491.15
},
{
"line": 57,
"beat": "a2-relabel",
"word": "never",
"start": 491.15,
"end": 491.425
},
{
"line": 57,
"beat": "a2-relabel",
"word": "relabels",
"start": 491.425,
"end": 491.95
},
{
"line": 57,
"beat": "a2-relabel",
"word": "issues",
"start": 491.95,
"end": 492.7
},
{
"line": 58,
"beat": "a2-close",
"word": "Then",
"start": 495.825,
"end": 495.988
},
{
"line": 58,
"beat": "a2-close",
"word": "Alice",
"start": 495.988,
"end": 496.325
},
{
"line": 58,
"beat": "a2-close",
"word": "asks",
"start": 496.325,
"end": 496.65
},
{
"line": 58,
"beat": "a2-close",
"word": "Q-A",
"start": 496.65,
"end": 496.975
},
{
"line": 58,
"beat": "a2-close",
"word": "sign-off",
"start": 496.975,
"end": 497.713
},
{
"line": 58,
"beat": "a2-close",
"word": "to",
"start": 497.713,
"end": 497.85
},
{
"line": 58,
"beat": "a2-close",
"word": "close",
"start": 497.85,
"end": 498.163
},
{
"line": 58,
"beat": "a2-close",
"word": "the",
"start": 498.163,
"end": 498.275
},
{
"line": 58,
"beat": "a2-close",
"word": "issue",
"start": 498.275,
"end": 498.663
},
{
"line": 58,
"beat": "a2-close",
"word": "as",
"start": 498.663,
"end": 498.825
},
{
"line": 58,
"beat": "a2-close",
"word": "completed",
"start": 498.825,
"end": 499.6
},
{
"line": 59,
"beat": "a2-close",
"word": "This",
"start": 503.15,
"end": 503.325
},
{
"line": 59,
"beat": "a2-close",
"word": "is",
"start": 503.325,
"end": 503.45
},
{
"line": 59,
"beat": "a2-close",
"word": "allowed",
"start": 503.45,
"end": 503.925
},
{
"line": 59,
"beat": "a2-close",
"word": "but",
"start": 503.975,
"end": 504.125
},
{
"line": 59,
"beat": "a2-close",
"word": "it",
"start": 504.125,
"end": 504.225
},
{
"line": 59,
"beat": "a2-close",
"word": "is",
"start": 504.225,
"end": 504.363
},
{
"line": 59,
"beat": "a2-close",
"word": "still",
"start": 504.363,
"end": 504.65
},
{
"line": 59,
"beat": "a2-close",
"word": "yellow",
"start": 504.65,
"end": 505.375
},
{
"line": 59,
"beat": "a2-close",
"word": "Proper",
"start": 505.563,
"end": 505.95
},
{
"line": 59,
"beat": "a2-close",
"word": "procedure",
"start": 505.95,
"end": 506.45
},
{
"line": 59,
"beat": "a2-close",
"word": "has",
"start": 506.45,
"end": 506.638
},
{
"line": 59,
"beat": "a2-close",
"word": "the",
"start": 506.638,
"end": 506.725
},
{
"line": 59,
"beat": "a2-close",
"word": "tester",
"start": 506.725,
"end": 507.125
},
{
"line": 59,
"beat": "a2-close",
"word": "verify",
"start": 507.125,
"end": 507.625
},
{
"line": 59,
"beat": "a2-close",
"word": "a",
"start": 507.625,
"end": 507.75
},
{
"line": 59,
"beat": "a2-close",
"word": "fix",
"start": 507.75,
"end": 508.263
},
{
"line": 59,
"beat": "a2-close",
"word": "and",
"start": 508.263,
"end": 508.413
},
{
"line": 59,
"beat": "a2-close",
"word": "close",
"start": 508.413,
"end": 508.738
},
{
"line": 59,
"beat": "a2-close",
"word": "the",
"start": 508.738,
"end": 508.85
},
{
"line": 59,
"beat": "a2-close",
"word": "issue",
"start": 508.85,
"end": 509.4
},
{
"line": 59,
"beat": "a2-close",
"word": "not",
"start": 509.525,
"end": 509.738
},
{
"line": 59,
"beat": "a2-close",
"word": "the",
"start": 509.738,
"end": 509.825
},
{
"line": 59,
"beat": "a2-close",
"word": "developer",
"start": 509.825,
"end": 510.725
},
{
"line": 59,
"beat": "a2-close",
"word": "That",
"start": 510.9,
"end": 511.15
},
{
"line": 59,
"beat": "a2-close",
"word": "is",
"start": 511.15,
"end": 511.3
},
{
"line": 59,
"beat": "a2-close",
"word": "company",
"start": 511.3,
"end": 511.65
},
{
"line": 59,
"beat": "a2-close",
"word": "procedure",
"start": 511.65,
"end": 512.35
},
{
"line": 59,
"beat": "a2-close",
"word": "and",
"start": 512.45,
"end": 512.563
},
{
"line": 59,
"beat": "a2-close",
"word": "it",
"start": 512.563,
"end": 512.65
},
{
"line": 59,
"beat": "a2-close",
"word": "has",
"start": 512.65,
"end": 512.9
},
{
"line": 59,
"beat": "a2-close",
"word": "to",
"start": 512.9,
"end": 512.988
},
{
"line": 59,
"beat": "a2-close",
"word": "be",
"start": 512.988,
"end": 513.125
},
{
"line": 59,
"beat": "a2-close",
"word": "enforced",
"start": 513.125,
"end": 513.638
},
{
"line": 59,
"beat": "a2-close",
"word": "on",
"start": 513.638,
"end": 513.738
},
{
"line": 59,
"beat": "a2-close",
"word": "the",
"start": 513.738,
"end": 513.85
},
{
"line": 59,
"beat": "a2-close",
"word": "agent",
"start": 513.85,
"end": 514.575
},
{
"line": 60,
"beat": "a2-signoff",
"word": "With",
"start": 517.175,
"end": 517.313
},
{
"line": 60,
"beat": "a2-signoff",
"word": "the",
"start": 517.313,
"end": 517.425
},
{
"line": 60,
"beat": "a2-signoff",
"word": "issue",
"start": 517.425,
"end": 517.725
},
{
"line": 60,
"beat": "a2-signoff",
"word": "reopened",
"start": 517.725,
"end": 518.325
},
{
"line": 60,
"beat": "a2-signoff",
"word": "Bob",
"start": 518.4,
"end": 518.7
},
{
"line": 60,
"beat": "a2-signoff",
"word": "posts",
"start": 518.7,
"end": 519.088
},
{
"line": 60,
"beat": "a2-signoff",
"word": "the",
"start": 519.088,
"end": 519.188
},
{
"line": 60,
"beat": "a2-signoff",
"word": "same",
"start": 519.188,
"end": 519.513
},
{
"line": 60,
"beat": "a2-signoff",
"word": "sign-off",
"start": 519.513,
"end": 520.325
},
{
"line": 60,
"beat": "a2-signoff",
"word": "verified",
"start": 520.463,
"end": 521.25
},
{
"line": 60,
"beat": "a2-signoff",
"word": "Alice",
"start": 521.388,
"end": 521.75
},
{
"line": 60,
"beat": "a2-signoff",
"word": "resolved",
"start": 521.75,
"end": 522.25
},
{
"line": 60,
"beat": "a2-signoff",
"word": "it",
"start": 522.25,
"end": 522.55
},
{
"line": 60,
"beat": "a2-signoff",
"word": "for",
"start": 522.625,
"end": 522.75
},
{
"line": 60,
"beat": "a2-signoff",
"word": "any",
"start": 522.75,
"end": 522.95
},
{
"line": 60,
"beat": "a2-signoff",
"word": "questions",
"start": 522.95,
"end": 523.575
},
{
"line": 60,
"beat": "a2-signoff",
"word": "reach",
"start": 523.65,
"end": 523.9
},
{
"line": 60,
"beat": "a2-signoff",
"word": "Alice",
"start": 523.9,
"end": 524.275
},
{
"line": 60,
"beat": "a2-signoff",
"word": "at",
"start": 524.275,
"end": 524.363
},
{
"line": 60,
"beat": "a2-signoff",
"word": "her",
"start": 524.363,
"end": 524.475
},
{
"line": 60,
"beat": "a2-signoff",
"word": "email",
"start": 524.475,
"end": 525.3
},
{
"line": 60,
"beat": "a2-signoff",
"word": "And",
"start": 525.4,
"end": 525.538
},
{
"line": 60,
"beat": "a2-signoff",
"word": "then",
"start": 525.538,
"end": 525.738
},
{
"line": 60,
"beat": "a2-signoff",
"word": "Q-A",
"start": 525.738,
"end": 526.113
},
{
"line": 60,
"beat": "a2-signoff",
"word": "sign-off",
"start": 526.113,
"end": 526.625
},
{
"line": 60,
"beat": "a2-signoff",
"word": "should",
"start": 526.625,
"end": 526.8
},
{
"line": 60,
"beat": "a2-signoff",
"word": "close",
"start": 526.8,
"end": 527.113
},
{
"line": 60,
"beat": "a2-signoff",
"word": "the",
"start": 527.113,
"end": 527.25
},
{
"line": 60,
"beat": "a2-signoff",
"word": "issue",
"start": 527.25,
"end": 527.925
},
{
"line": 61,
"beat": "a2-signoff",
"word": "This",
"start": 531.575,
"end": 531.75
},
{
"line": 61,
"beat": "a2-signoff",
"word": "is",
"start": 531.75,
"end": 531.875
},
{
"line": 61,
"beat": "a2-signoff",
"word": "allowed",
"start": 531.875,
"end": 532.3
},
{
"line": 61,
"beat": "a2-signoff",
"word": "too",
"start": 532.3,
"end": 532.75
},
{
"line": 61,
"beat": "a2-signoff",
"word": "and",
"start": 532.863,
"end": 533.038
},
{
"line": 61,
"beat": "a2-signoff",
"word": "still",
"start": 533.038,
"end": 533.325
},
{
"line": 61,
"beat": "a2-signoff",
"word": "yellow",
"start": 533.325,
"end": 534.125
},
{
"line": 61,
"beat": "a2-signoff",
"word": "The",
"start": 534.288,
"end": 534.463
},
{
"line": 61,
"beat": "a2-signoff",
"word": "agent",
"start": 534.463,
"end": 534.9
},
{
"line": 61,
"beat": "a2-signoff",
"word": "is",
"start": 534.9,
"end": 535.063
},
{
"line": 61,
"beat": "a2-signoff",
"word": "only",
"start": 535.063,
"end": 535.375
},
{
"line": 61,
"beat": "a2-signoff",
"word": "concerned",
"start": 535.375,
"end": 535.913
},
{
"line": 61,
"beat": "a2-signoff",
"word": "with",
"start": 535.913,
"end": 536.038
},
{
"line": 61,
"beat": "a2-signoff",
"word": "its",
"start": 536.038,
"end": 536.225
},
{
"line": 61,
"beat": "a2-signoff",
"word": "own",
"start": 536.225,
"end": 536.488
},
{
"line": 61,
"beat": "a2-signoff",
"word": "job",
"start": 536.488,
"end": 537.125
},
{
"line": 61,
"beat": "a2-signoff",
"word": "data",
"start": 537.263,
"end": 537.6
},
{
"line": 61,
"beat": "a2-signoff",
"word": "governance",
"start": 537.6,
"end": 538.075
},
{
"line": 61,
"beat": "a2-signoff",
"word": "and",
"start": 538.075,
"end": 538.2
},
{
"line": 61,
"beat": "a2-signoff",
"word": "company",
"start": 538.2,
"end": 538.575
},
{
"line": 61,
"beat": "a2-signoff",
"word": "policy",
"start": 538.575,
"end": 539.275
},
{
"line": 61,
"beat": "a2-signoff",
"word": "have",
"start": 539.275,
"end": 539.475
},
{
"line": 61,
"beat": "a2-signoff",
"word": "to",
"start": 539.475,
"end": 539.563
},
{
"line": 61,
"beat": "a2-signoff",
"word": "be",
"start": 539.563,
"end": 539.7
},
{
"line": 61,
"beat": "a2-signoff",
"word": "enforced",
"start": 539.7,
"end": 540.213
},
{
"line": 61,
"beat": "a2-signoff",
"word": "on",
"start": 540.213,
"end": 540.313
},
{
"line": 61,
"beat": "a2-signoff",
"word": "the",
"start": 540.313,
"end": 540.425
},
{
"line": 61,
"beat": "a2-signoff",
"word": "agent",
"start": 540.425,
"end": 541.15
},
{
"line": 62,
"beat": "act2end",
"word": "Now",
"start": 543.825,
"end": 544.138
},
{
"line": 62,
"beat": "act2end",
"word": "let's",
"start": 544.138,
"end": 544.388
},
{
"line": 62,
"beat": "act2end",
"word": "address",
"start": 544.388,
"end": 544.763
},
{
"line": 62,
"beat": "act2end",
"word": "access",
"start": 544.763,
"end": 545.225
},
{
"line": 62,
"beat": "act2end",
"word": "control",
"start": 545.225,
"end": 545.975
},
{
"line": 62,
"beat": "act2end",
"word": "and",
"start": 545.975,
"end": 546.125
},
{
"line": 62,
"beat": "act2end",
"word": "data",
"start": 546.125,
"end": 546.45
},
{
"line": 62,
"beat": "act2end",
"word": "governance",
"start": 546.45,
"end": 547.063
},
{
"line": 62,
"beat": "act2end",
"word": "in",
"start": 547.063,
"end": 547.163
},
{
"line": 62,
"beat": "act2end",
"word": "a",
"start": 547.163,
"end": 547.25
},
{
"line": 62,
"beat": "act2end",
"word": "company",
"start": 547.25,
"end": 547.65
},
{
"line": 62,
"beat": "act2end",
"word": "policy",
"start": 547.65,
"end": 548.5
},
{
"line": 62,
"beat": "act2end",
"word": "that",
"start": 548.5,
"end": 548.663
},
{
"line": 62,
"beat": "act2end",
"word": "applies",
"start": 548.663,
"end": 549.125
},
{
"line": 62,
"beat": "act2end",
"word": "to",
"start": 549.125,
"end": 549.263
},
{
"line": 62,
"beat": "act2end",
"word": "all",
"start": 549.263,
"end": 549.525
},
{
"line": 62,
"beat": "act2end",
"word": "agents",
"start": 549.525,
"end": 550.025
},
{
"line": 62,
"beat": "act2end",
"word": "in",
"start": 550.025,
"end": 550.113
},
{
"line": 62,
"beat": "act2end",
"word": "the",
"start": 550.113,
"end": 550.2
},
{
"line": 62,
"beat": "act2end",
"word": "system",
"start": 550.2,
"end": 550.925
},
{
"line": 63,
"beat": "policy",
"word": "An",
"start": 552.525,
"end": 552.663
},
{
"line": 63,
"beat": "policy",
"word": "operator",
"start": 552.663,
"end": 553.275
},
{
"line": 63,
"beat": "policy",
"word": "writes",
"start": 553.275,
"end": 553.575
},
{
"line": 63,
"beat": "policy",
"word": "the",
"start": 553.575,
"end": 553.675
},
{
"line": 63,
"beat": "policy",
"word": "company",
"start": 553.675,
"end": 554.075
},
{
"line": 63,
"beat": "policy",
"word": "security",
"start": 554.075,
"end": 554.55
},
{
"line": 63,
"beat": "policy",
"word": "policy",
"start": 554.55,
"end": 555.038
},
{
"line": 63,
"beat": "policy",
"word": "once",
"start": 555.038,
"end": 555.675
},
{
"line": 63,
"beat": "policy",
"word": "in",
"start": 555.8,
"end": 555.95
},
{
"line": 63,
"beat": "policy",
"word": "plain",
"start": 555.95,
"end": 556.275
},
{
"line": 63,
"beat": "policy",
"word": "language",
"start": 556.275,
"end": 556.95
},
{
"line": 63,
"beat": "policy",
"word": "on",
"start": 557.05,
"end": 557.263
},
{
"line": 63,
"beat": "policy",
"word": "Dam's",
"start": 557.263,
"end": 557.688
},
{
"line": 63,
"beat": "policy",
"word": "operator",
"start": 557.688,
"end": 558.225
},
{
"line": 63,
"beat": "policy",
"word": "page",
"start": 558.225,
"end": 558.875
},
{
"line": 64,
"beat": "policy-text",
"word": "Developers",
"start": 560.025,
"end": 560.7
},
{
"line": 64,
"beat": "policy-text",
"word": "and",
"start": 560.7,
"end": 560.825
},
{
"line": 64,
"beat": "policy-text",
"word": "testers",
"start": 560.825,
"end": 561.388
},
{
"line": 64,
"beat": "policy-text",
"word": "may",
"start": 561.388,
"end": 561.638
},
{
"line": 64,
"beat": "policy-text",
"word": "read",
"start": 561.638,
"end": 561.9
},
{
"line": 64,
"beat": "policy-text",
"word": "issues",
"start": 561.9,
"end": 562.6
},
{
"line": 64,
"beat": "policy-text",
"word": "comment",
"start": 562.713,
"end": 563.113
},
{
"line": 64,
"beat": "policy-text",
"word": "on",
"start": 563.113,
"end": 563.263
},
{
"line": 64,
"beat": "policy-text",
"word": "them",
"start": 563.263,
"end": 563.563
},
{
"line": 64,
"beat": "policy-text",
"word": "and",
"start": 563.563,
"end": 563.725
},
{
"line": 64,
"beat": "policy-text",
"word": "label",
"start": 563.725,
"end": 564.1
},
{
"line": 64,
"beat": "policy-text",
"word": "them",
"start": 564.1,
"end": 564.775
},
{
"line": 64,
"beat": "policy-text",
"word": "Only",
"start": 564.938,
"end": 565.288
},
{
"line": 64,
"beat": "policy-text",
"word": "testers",
"start": 565.288,
"end": 565.8
},
{
"line": 64,
"beat": "policy-text",
"word": "close",
"start": 565.8,
"end": 566.113
},
{
"line": 64,
"beat": "policy-text",
"word": "an",
"start": 566.113,
"end": 566.2
},
{
"line": 64,
"beat": "policy-text",
"word": "issue",
"start": 566.2,
"end": 566.925
},
{
"line": 64,
"beat": "policy-text",
"word": "Personal",
"start": 567.088,
"end": 567.6
},
{
"line": 64,
"beat": "policy-text",
"word": "data",
"start": 567.6,
"end": 568.013
},
{
"line": 64,
"beat": "policy-text",
"word": "and",
"start": 568.013,
"end": 568.138
},
{
"line": 64,
"beat": "policy-text",
"word": "restricted",
"start": 568.138,
"end": 568.65
},
{
"line": 64,
"beat": "policy-text",
"word": "data",
"start": 568.65,
"end": 569.175
},
{
"line": 64,
"beat": "policy-text",
"word": "must",
"start": 569.175,
"end": 569.475
},
{
"line": 64,
"beat": "policy-text",
"word": "not",
"start": 569.475,
"end": 569.688
},
{
"line": 64,
"beat": "policy-text",
"word": "be",
"start": 569.688,
"end": 569.838
},
{
"line": 64,
"beat": "policy-text",
"word": "sent",
"start": 569.838,
"end": 570.15
},
{
"line": 64,
"beat": "policy-text",
"word": "to",
"start": 570.15,
"end": 570.275
},
{
"line": 64,
"beat": "policy-text",
"word": "an",
"start": 570.275,
"end": 570.425
},
{
"line": 64,
"beat": "policy-text",
"word": "untrusted",
"start": 570.425,
"end": 571.125
},
{
"line": 64,
"beat": "policy-text",
"word": "external",
"start": 571.125,
"end": 571.675
},
{
"line": 64,
"beat": "policy-text",
"word": "destination",
"start": 571.675,
"end": 572.725
},
{
"line": 65,
"beat": "split",
"word": "Sentry",
"start": 573.875,
"end": 574.225
},
{
"line": 65,
"beat": "split",
"word": "takes",
"start": 574.225,
"end": 574.513
},
{
"line": 65,
"beat": "split",
"word": "in",
"start": 574.513,
"end": 574.613
},
{
"line": 65,
"beat": "split",
"word": "the",
"start": 574.613,
"end": 574.7
},
{
"line": 65,
"beat": "split",
"word": "security",
"start": 574.7,
"end": 575.175
},
{
"line": 65,
"beat": "split",
"word": "policy",
"start": 575.175,
"end": 575.738
},
{
"line": 65,
"beat": "split",
"word": "and",
"start": 575.738,
"end": 575.875
},
{
"line": 65,
"beat": "split",
"word": "builds",
"start": 575.875,
"end": 576.225
},
{
"line": 65,
"beat": "split",
"word": "the",
"start": 576.225,
"end": 576.325
},
{
"line": 65,
"beat": "split",
"word": "corresponding",
"start": 576.325,
"end": 577.1
},
{
"line": 65,
"beat": "split",
"word": "rules",
"start": 577.1,
"end": 577.95
},
{
"line": 65,
"beat": "split",
"word": "Some",
"start": 578.125,
"end": 578.375
},
{
"line": 65,
"beat": "split",
"word": "grant",
"start": 578.375,
"end": 578.95
},
{
"line": 65,
"beat": "split",
"word": "developers",
"start": 579.05,
"end": 579.725
},
{
"line": 65,
"beat": "split",
"word": "and",
"start": 579.725,
"end": 579.863
},
{
"line": 65,
"beat": "split",
"word": "testers",
"start": 579.863,
"end": 580.388
},
{
"line": 65,
"beat": "split",
"word": "may",
"start": 580.388,
"end": 580.65
},
{
"line": 65,
"beat": "split",
"word": "read",
"start": 580.65,
"end": 581.1
},
{
"line": 65,
"beat": "split",
"word": "comment",
"start": 581.213,
"end": 581.738
},
{
"line": 65,
"beat": "split",
"word": "and",
"start": 581.738,
"end": 581.875
},
{
"line": 65,
"beat": "split",
"word": "label",
"start": 581.875,
"end": 582.625
},
{
"line": 65,
"beat": "split",
"word": "Some",
"start": 582.775,
"end": 583.05
},
{
"line": 65,
"beat": "split",
"word": "restrict",
"start": 583.05,
"end": 583.775
},
{
"line": 65,
"beat": "split",
"word": "only",
"start": 583.875,
"end": 584.175
},
{
"line": 65,
"beat": "split",
"word": "testers",
"start": 584.175,
"end": 584.65
},
{
"line": 65,
"beat": "split",
"word": "close",
"start": 584.65,
"end": 584.938
},
{
"line": 65,
"beat": "split",
"word": "an",
"start": 584.938,
"end": 585.025
},
{
"line": 65,
"beat": "split",
"word": "issue",
"start": 585.025,
"end": 585.8
},
{
"line": 65,
"beat": "split",
"word": "And",
"start": 585.925,
"end": 586.063
},
{
"line": 65,
"beat": "split",
"word": "a",
"start": 586.063,
"end": 586.138
},
{
"line": 65,
"beat": "split",
"word": "data",
"start": 586.138,
"end": 586.55
},
{
"line": 65,
"beat": "split",
"word": "governance",
"start": 586.55,
"end": 587.0
},
{
"line": 65,
"beat": "split",
"word": "rule",
"start": 587.0,
"end": 587.4
},
{
"line": 65,
"beat": "split",
"word": "for",
"start": 587.475,
"end": 587.625
},
{
"line": 65,
"beat": "split",
"word": "personal",
"start": 587.625,
"end": 588.1
},
{
"line": 65,
"beat": "split",
"word": "data",
"start": 588.1,
"end": 588.7
},
{
"line": 66,
"beat": "split",
"word": "The",
"start": 589.525,
"end": 589.663
},
{
"line": 66,
"beat": "split",
"word": "access",
"start": 589.663,
"end": 590.125
},
{
"line": 66,
"beat": "split",
"word": "control",
"start": 590.125,
"end": 590.575
},
{
"line": 66,
"beat": "split",
"word": "rules",
"start": 590.575,
"end": 590.975
},
{
"line": 66,
"beat": "split",
"word": "are",
"start": 590.975,
"end": 591.138
},
{
"line": 66,
"beat": "split",
"word": "data",
"start": 591.138,
"end": 591.525
},
{
"line": 66,
"beat": "split",
"word": "in",
"start": 591.525,
"end": 591.675
},
{
"line": 66,
"beat": "split",
"word": "Dam's",
"start": 591.675,
"end": 592.075
},
{
"line": 66,
"beat": "split",
"word": "database",
"start": 592.075,
"end": 592.688
},
{
"line": 66,
"beat": "split",
"word": "too",
"start": 592.688,
"end": 593.2
},
{
"line": 66,
"beat": "split",
"word": "decided",
"start": 593.325,
"end": 593.8
},
{
"line": 66,
"beat": "split",
"word": "by",
"start": 593.8,
"end": 593.95
},
{
"line": 66,
"beat": "split",
"word": "the",
"start": 593.95,
"end": 594.1
},
{
"line": 66,
"beat": "split",
"word": "same",
"start": 594.1,
"end": 594.475
},
{
"line": 66,
"beat": "split",
"word": "fixed",
"start": 594.475,
"end": 594.825
},
{
"line": 66,
"beat": "split",
"word": "policy",
"start": 594.825,
"end": 595.6
},
{
"line": 66,
"beat": "split",
"word": "for",
"start": 595.7,
"end": 595.825
},
{
"line": 66,
"beat": "split",
"word": "the",
"start": 595.825,
"end": 595.963
},
{
"line": 66,
"beat": "split",
"word": "user",
"start": 595.963,
"end": 596.463
},
{
"line": 66,
"beat": "split",
"word": "and",
"start": 596.463,
"end": 596.638
},
{
"line": 66,
"beat": "split",
"word": "role",
"start": 596.638,
"end": 596.988
},
{
"line": 66,
"beat": "split",
"word": "of",
"start": 596.988,
"end": 597.063
},
{
"line": 66,
"beat": "split",
"word": "the",
"start": 597.063,
"end": 597.15
},
{
"line": 66,
"beat": "split",
"word": "person",
"start": 597.15,
"end": 597.6
},
{
"line": 66,
"beat": "split",
"word": "the",
"start": 597.6,
"end": 597.763
},
{
"line": 66,
"beat": "split",
"word": "agent",
"start": 597.763,
"end": 598.188
},
{
"line": 66,
"beat": "split",
"word": "acts",
"start": 598.188,
"end": 598.525
},
{
"line": 66,
"beat": "split",
"word": "for",
"start": 598.525,
"end": 599.175
},
{
"line": 66,
"beat": "split",
"word": "The",
"start": 599.363,
"end": 599.513
},
{
"line": 66,
"beat": "split",
"word": "roles",
"start": 599.513,
"end": 599.925
},
{
"line": 66,
"beat": "split",
"word": "come",
"start": 599.925,
"end": 600.175
},
{
"line": 66,
"beat": "split",
"word": "from",
"start": 600.175,
"end": 600.375
},
{
"line": 66,
"beat": "split",
"word": "Key-cloak",
"start": 600.375,
"end": 601.2
},
{
"line": 67,
"beat": "split-rego",
"word": "And",
"start": 603.3,
"end": 603.45
},
{
"line": 67,
"beat": "split-rego",
"word": "this",
"start": 603.45,
"end": 603.725
},
{
"line": 67,
"beat": "split-rego",
"word": "is",
"start": 603.725,
"end": 603.875
},
{
"line": 67,
"beat": "split-rego",
"word": "the",
"start": 603.875,
"end": 603.988
},
{
"line": 67,
"beat": "split-rego",
"word": "part",
"start": 603.988,
"end": 604.263
},
{
"line": 67,
"beat": "split-rego",
"word": "of",
"start": 604.263,
"end": 604.338
},
{
"line": 67,
"beat": "split-rego",
"word": "the",
"start": 604.338,
"end": 604.475
},
{
"line": 67,
"beat": "split-rego",
"word": "fixed",
"start": 604.475,
"end": 604.8
},
{
"line": 67,
"beat": "split-rego",
"word": "policy",
"start": 604.8,
"end": 605.3
},
{
"line": 67,
"beat": "split-rego",
"word": "that",
"start": 605.3,
"end": 605.45
},
{
"line": 67,
"beat": "split-rego",
"word": "decides",
"start": 605.45,
"end": 605.95
},
{
"line": 67,
"beat": "split-rego",
"word": "them",
"start": 605.95,
"end": 606.375
},
{
"line": 67,
"beat": "split-rego",
"word": "in",
"start": 606.488,
"end": 606.625
},
{
"line": 67,
"beat": "split-rego",
"word": "Rego",
"start": 606.625,
"end": 607.45
},
{
"line": 67,
"beat": "split-rego",
"word": "Every",
"start": 607.638,
"end": 607.95
},
{
"line": 67,
"beat": "split-rego",
"word": "grant",
"start": 607.95,
"end": 608.338
},
{
"line": 67,
"beat": "split-rego",
"word": "opens",
"start": 608.338,
"end": 608.725
},
{
"line": 67,
"beat": "split-rego",
"word": "the",
"start": 608.725,
"end": 608.825
},
{
"line": 67,
"beat": "split-rego",
"word": "call",
"start": 608.825,
"end": 609.125
},
{
"line": 67,
"beat": "split-rego",
"word": "for",
"start": 609.125,
"end": 609.238
},
{
"line": 67,
"beat": "split-rego",
"word": "a",
"start": 609.238,
"end": 609.3
},
{
"line": 67,
"beat": "split-rego",
"word": "person",
"start": 609.3,
"end": 609.825
},
{
"line": 67,
"beat": "split-rego",
"word": "who",
"start": 609.825,
"end": 609.975
},
{
"line": 67,
"beat": "split-rego",
"word": "holds",
"start": 609.975,
"end": 610.325
},
{
"line": 67,
"beat": "split-rego",
"word": "one",
"start": 610.325,
"end": 610.463
},
{
"line": 67,
"beat": "split-rego",
"word": "of",
"start": 610.463,
"end": 610.538
},
{
"line": 67,
"beat": "split-rego",
"word": "its",
"start": 610.538,
"end": 610.725
},
{
"line": 67,
"beat": "split-rego",
"word": "roles",
"start": 610.725,
"end": 611.55
},
{
"line": 67,
"beat": "split-rego",
"word": "Every",
"start": 611.713,
"end": 612.05
},
{
"line": 67,
"beat": "split-rego",
"word": "restriction",
"start": 612.05,
"end": 612.65
},
{
"line": 67,
"beat": "split-rego",
"word": "refuses",
"start": 612.65,
"end": 613.225
},
{
"line": 67,
"beat": "split-rego",
"word": "it",
"start": 613.225,
"end": 613.375
},
{
"line": 67,
"beat": "split-rego",
"word": "for",
"start": 613.375,
"end": 613.488
},
{
"line": 67,
"beat": "split-rego",
"word": "a",
"start": 613.488,
"end": 613.55
},
{
"line": 67,
"beat": "split-rego",
"word": "person",
"start": 613.55,
"end": 614.0
},
{
"line": 67,
"beat": "split-rego",
"word": "who",
"start": 614.0,
"end": 614.15
},
{
"line": 67,
"beat": "split-rego",
"word": "holds",
"start": 614.15,
"end": 614.475
},
{
"line": 67,
"beat": "split-rego",
"word": "none",
"start": 614.475,
"end": 615.2
},
{
"line": 67,
"beat": "split-rego",
"word": "A",
"start": 615.338,
"end": 615.45
},
{
"line": 67,
"beat": "split-rego",
"word": "restriction",
"start": 615.45,
"end": 616.125
},
{
"line": 67,
"beat": "split-rego",
"word": "always",
"start": 616.125,
"end": 616.575
},
{
"line": 67,
"beat": "split-rego",
"word": "beats",
"start": 616.575,
"end": 616.813
},
{
"line": 67,
"beat": "split-rego",
"word": "a",
"start": 616.813,
"end": 616.875
},
{
"line": 67,
"beat": "split-rego",
"word": "grant",
"start": 616.875,
"end": 617.475
},
{
"line": 67,
"beat": "split-rego",
"word": "and",
"start": 617.575,
"end": 617.7
},
{
"line": 67,
"beat": "split-rego",
"word": "both",
"start": 617.7,
"end": 618.075
},
{
"line": 67,
"beat": "split-rego",
"word": "beat",
"start": 618.075,
"end": 618.35
},
{
"line": 67,
"beat": "split-rego",
"word": "the",
"start": 618.35,
"end": 618.513
},
{
"line": 67,
"beat": "split-rego",
"word": "agent's",
"start": 618.513,
"end": 618.95
},
{
"line": 67,
"beat": "split-rego",
"word": "description",
"start": 618.95,
"end": 619.85
},
{
"line": 68,
"beat": "listed",
"word": "The",
"start": 621.925,
"end": 622.063
},
{
"line": 68,
"beat": "listed",
"word": "operator",
"start": 622.063,
"end": 622.55
},
{
"line": 68,
"beat": "listed",
"word": "page",
"start": 622.55,
"end": 622.925
},
{
"line": 68,
"beat": "listed",
"word": "lists",
"start": 622.925,
"end": 623.213
},
{
"line": 68,
"beat": "listed",
"word": "them",
"start": 623.213,
"end": 623.4
},
{
"line": 68,
"beat": "listed",
"word": "under",
"start": 623.4,
"end": 623.613
},
{
"line": 68,
"beat": "listed",
"word": "the",
"start": 623.613,
"end": 623.7
},
{
"line": 68,
"beat": "listed",
"word": "policy",
"start": 623.7,
"end": 624.375
},
{
"line": 68,
"beat": "listed",
"word": "read-only",
"start": 624.513,
"end": 625.4
},
{
"line": 68,
"beat": "listed",
"word": "they",
"start": 625.525,
"end": 625.688
},
{
"line": 68,
"beat": "listed",
"word": "change",
"start": 625.688,
"end": 626.188
},
{
"line": 68,
"beat": "listed",
"word": "only",
"start": 626.188,
"end": 626.488
},
{
"line": 68,
"beat": "listed",
"word": "when",
"start": 626.488,
"end": 626.613
},
{
"line": 68,
"beat": "listed",
"word": "the",
"start": 626.613,
"end": 626.7
},
{
"line": 68,
"beat": "listed",
"word": "policy's",
"start": 626.7,
"end": 627.225
},
{
"line": 68,
"beat": "listed",
"word": "text",
"start": 627.225,
"end": 627.55
},
{
"line": 68,
"beat": "listed",
"word": "changes",
"start": 627.55,
"end": 628.5
},
{
"line": 68,
"beat": "listed",
"word": "The",
"start": 628.638,
"end": 628.75
},
{
"line": 68,
"beat": "listed",
"word": "data",
"start": 628.75,
"end": 629.088
},
{
"line": 68,
"beat": "listed",
"word": "rules",
"start": 629.088,
"end": 629.425
},
{
"line": 68,
"beat": "listed",
"word": "stay",
"start": 629.425,
"end": 629.8
},
{
"line": 68,
"beat": "listed",
"word": "with",
"start": 629.8,
"end": 629.975
},
{
"line": 68,
"beat": "listed",
"word": "Sentry's",
"start": 629.975,
"end": 630.475
},
{
"line": 68,
"beat": "listed",
"word": "data",
"start": 630.475,
"end": 630.788
},
{
"line": 68,
"beat": "listed",
"word": "check",
"start": 630.788,
"end": 631.375
},
{
"line": 69,
"beat": "agentpolicy",
"word": "Rules",
"start": 633.55,
"end": 633.925
},
{
"line": 69,
"beat": "agentpolicy",
"word": "for",
"start": 633.925,
"end": 634.05
},
{
"line": 69,
"beat": "agentpolicy",
"word": "a",
"start": 634.05,
"end": 634.163
},
{
"line": 69,
"beat": "agentpolicy",
"word": "single",
"start": 634.163,
"end": 634.5
},
{
"line": 69,
"beat": "agentpolicy",
"word": "agent",
"start": 634.5,
"end": 634.875
},
{
"line": 69,
"beat": "agentpolicy",
"word": "belong",
"start": 634.875,
"end": 635.25
},
{
"line": 69,
"beat": "agentpolicy",
"word": "to",
"start": 635.25,
"end": 635.338
},
{
"line": 69,
"beat": "agentpolicy",
"word": "that",
"start": 635.338,
"end": 635.525
},
{
"line": 69,
"beat": "agentpolicy",
"word": "agent",
"start": 635.525,
"end": 636.325
},
{
"line": 69,
"beat": "agentpolicy",
"word": "Alice",
"start": 636.5,
"end": 637.025
},
{
"line": 69,
"beat": "agentpolicy",
"word": "Q-A",
"start": 637.138,
"end": 637.513
},
{
"line": 69,
"beat": "agentpolicy",
"word": "sign-off's",
"start": 637.513,
"end": 638.025
},
{
"line": 69,
"beat": "agentpolicy",
"word": "owner",
"start": 638.025,
"end": 638.55
},
{
"line": 69,
"beat": "agentpolicy",
"word": "writes",
"start": 638.688,
"end": 638.938
},
{
"line": 69,
"beat": "agentpolicy",
"word": "its",
"start": 638.938,
"end": 639.113
},
{
"line": 69,
"beat": "agentpolicy",
"word": "own",
"start": 639.113,
"end": 639.375
},
{
"line": 69,
"beat": "agentpolicy",
"word": "policy",
"start": 639.375,
"end": 639.875
},
{
"line": 69,
"beat": "agentpolicy",
"word": "in",
"start": 639.875,
"end": 639.963
},
{
"line": 69,
"beat": "agentpolicy",
"word": "its",
"start": 639.963,
"end": 640.075
},
{
"line": 69,
"beat": "agentpolicy",
"word": "settings",
"start": 640.075,
"end": 640.85
},
{
"line": 70,
"beat": "agentpolicy-text",
"word": "This",
"start": 641.975,
"end": 642.213
},
{
"line": 70,
"beat": "agentpolicy-text",
"word": "agent",
"start": 642.213,
"end": 642.738
},
{
"line": 70,
"beat": "agentpolicy-text",
"word": "is",
"start": 642.738,
"end": 642.875
},
{
"line": 70,
"beat": "agentpolicy-text",
"word": "used",
"start": 642.875,
"end": 643.125
},
{
"line": 70,
"beat": "agentpolicy-text",
"word": "by",
"start": 643.125,
"end": 643.3
},
{
"line": 70,
"beat": "agentpolicy-text",
"word": "testers",
"start": 643.3,
"end": 643.75
},
{
"line": 70,
"beat": "agentpolicy-text",
"word": "only",
"start": 643.75,
"end": 644.4
},
{
"line": 71,
"beat": "agentpolicy",
"word": "Sentry",
"start": 645.55,
"end": 645.938
},
{
"line": 71,
"beat": "agentpolicy",
"word": "splits",
"start": 645.938,
"end": 646.288
},
{
"line": 71,
"beat": "agentpolicy",
"word": "it",
"start": 646.288,
"end": 646.363
},
{
"line": 71,
"beat": "agentpolicy",
"word": "into",
"start": 646.363,
"end": 646.625
},
{
"line": 71,
"beat": "agentpolicy",
"word": "a",
"start": 646.625,
"end": 646.738
},
{
"line": 71,
"beat": "agentpolicy",
"word": "rule",
"start": 646.738,
"end": 647.125
},
{
"line": 71,
"beat": "agentpolicy",
"word": "for",
"start": 647.125,
"end": 647.3
},
{
"line": 71,
"beat": "agentpolicy",
"word": "Q-A",
"start": 647.3,
"end": 647.763
},
{
"line": 71,
"beat": "agentpolicy",
"word": "sign-off",
"start": 647.763,
"end": 648.225
},
{
"line": 71,
"beat": "agentpolicy",
"word": "alone",
"start": 648.225,
"end": 649.075
},
{
"line": 71,
"beat": "agentpolicy",
"word": "An",
"start": 649.213,
"end": 649.388
},
{
"line": 71,
"beat": "agentpolicy",
"word": "agent's",
"start": 649.388,
"end": 649.85
},
{
"line": 71,
"beat": "agentpolicy",
"word": "policy",
"start": 649.85,
"end": 650.525
},
{
"line": 71,
"beat": "agentpolicy",
"word": "can",
"start": 650.525,
"end": 650.688
},
{
"line": 71,
"beat": "agentpolicy",
"word": "make",
"start": 650.688,
"end": 650.888
},
{
"line": 71,
"beat": "agentpolicy",
"word": "the",
"start": 650.888,
"end": 650.975
},
{
"line": 71,
"beat": "agentpolicy",
"word": "company's",
"start": 650.975,
"end": 651.525
},
{
"line": 71,
"beat": "agentpolicy",
"word": "grants",
"start": 651.525,
"end": 651.85
},
{
"line": 71,
"beat": "agentpolicy",
"word": "stricter",
"start": 651.85,
"end": 652.3
},
{
"line": 71,
"beat": "agentpolicy",
"word": "for",
"start": 652.3,
"end": 652.413
},
{
"line": 71,
"beat": "agentpolicy",
"word": "its",
"start": 652.413,
"end": 652.55
},
{
"line": 71,
"beat": "agentpolicy",
"word": "own",
"start": 652.55,
"end": 652.8
},
{
"line": 71,
"beat": "agentpolicy",
"word": "agent",
"start": 652.8,
"end": 653.475
},
{
"line": 71,
"beat": "agentpolicy",
"word": "but",
"start": 653.575,
"end": 653.738
},
{
"line": 71,
"beat": "agentpolicy",
"word": "never",
"start": 653.738,
"end": 654.075
},
{
"line": 71,
"beat": "agentpolicy",
"word": "looser",
"start": 654.075,
"end": 654.75
},
{
"line": 72,
"beat": "locked",
"word": "On",
"start": 656.875,
"end": 657.063
},
{
"line": 72,
"beat": "locked",
"word": "Q-A",
"start": 657.063,
"end": 657.45
},
{
"line": 72,
"beat": "locked",
"word": "sign-off's",
"start": 657.45,
"end": 657.95
},
{
"line": 72,
"beat": "locked",
"word": "tool",
"start": 657.95,
"end": 658.225
},
{
"line": 72,
"beat": "locked",
"word": "access",
"start": 658.225,
"end": 658.875
},
{
"line": 72,
"beat": "locked",
"word": "the",
"start": 658.975,
"end": 659.113
},
{
"line": 72,
"beat": "locked",
"word": "rule",
"start": 659.113,
"end": 659.425
},
{
"line": 72,
"beat": "locked",
"word": "shows",
"start": 659.425,
"end": 659.788
},
{
"line": 72,
"beat": "locked",
"word": "with",
"start": 659.788,
"end": 659.913
},
{
"line": 72,
"beat": "locked",
"word": "a",
"start": 659.913,
"end": 660.0
},
{
"line": 72,
"beat": "locked",
"word": "lock",
"start": 660.0,
"end": 660.625
},
{
"line": 72,
"beat": "locked",
"word": "only",
"start": 660.763,
"end": 661.075
},
{
"line": 72,
"beat": "locked",
"word": "testers",
"start": 661.075,
"end": 661.55
},
{
"line": 72,
"beat": "locked",
"word": "use",
"start": 661.55,
"end": 661.763
},
{
"line": 72,
"beat": "locked",
"word": "this",
"start": 661.763,
"end": 661.95
},
{
"line": 72,
"beat": "locked",
"word": "agent",
"start": 661.95,
"end": 662.625
},
{
"line": 73,
"beat": "covered-w",
"word": "Alice",
"start": 665.275,
"end": 665.6
},
{
"line": 73,
"beat": "covered-w",
"word": "can",
"start": 665.6,
"end": 665.775
},
{
"line": 73,
"beat": "covered-w",
"word": "still",
"start": 665.775,
"end": 666.05
},
{
"line": 73,
"beat": "covered-w",
"word": "make",
"start": 666.05,
"end": 666.238
},
{
"line": 73,
"beat": "covered-w",
"word": "a",
"start": 666.238,
"end": 666.338
},
{
"line": 73,
"beat": "covered-w",
"word": "rule",
"start": 666.338,
"end": 666.675
},
{
"line": 73,
"beat": "covered-w",
"word": "the",
"start": 666.675,
"end": 666.775
},
{
"line": 73,
"beat": "covered-w",
"word": "policy",
"start": 666.775,
"end": 667.275
},
{
"line": 73,
"beat": "covered-w",
"word": "covers",
"start": 667.275,
"end": 667.65
},
{
"line": 73,
"beat": "covered-w",
"word": "stricter",
"start": 667.65,
"end": 668.325
},
{
"line": 73,
"beat": "covered-w",
"word": "never",
"start": 668.463,
"end": 668.8
},
{
"line": 73,
"beat": "covered-w",
"word": "looser",
"start": 668.8,
"end": 669.475
},
{
"line": 73,
"beat": "covered-w",
"word": "the",
"start": 669.575,
"end": 669.675
},
{
"line": 73,
"beat": "covered-w",
"word": "policy's",
"start": 669.675,
"end": 670.213
},
{
"line": 73,
"beat": "covered-w",
"word": "rule",
"start": 670.213,
"end": 670.588
},
{
"line": 73,
"beat": "covered-w",
"word": "always",
"start": 670.588,
"end": 670.95
},
{
"line": 73,
"beat": "covered-w",
"word": "applies",
"start": 670.95,
"end": 671.438
},
{
"line": 73,
"beat": "covered-w",
"word": "too",
"start": 671.438,
"end": 672.05
},
{
"line": 73,
"beat": "covered-w",
"word": "Her",
"start": 672.2,
"end": 672.35
},
{
"line": 73,
"beat": "covered-w",
"word": "block",
"start": 672.35,
"end": 672.638
},
{
"line": 73,
"beat": "covered-w",
"word": "on",
"start": 672.638,
"end": 672.738
},
{
"line": 73,
"beat": "covered-w",
"word": "the",
"start": 672.738,
"end": 672.825
},
{
"line": 73,
"beat": "covered-w",
"word": "workbench's",
"start": 672.825,
"end": 673.438
},
{
"line": 73,
"beat": "covered-w",
"word": "comments",
"start": 673.438,
"end": 673.875
},
{
"line": 73,
"beat": "covered-w",
"word": "still",
"start": 673.875,
"end": 674.15
},
{
"line": 73,
"beat": "covered-w",
"word": "counts",
"start": 674.15,
"end": 674.825
},
{
"line": 74,
"beat": "covered-w",
"word": "She",
"start": 676.025,
"end": 676.163
},
{
"line": 74,
"beat": "covered-w",
"word": "changes",
"start": 676.163,
"end": 676.575
},
{
"line": 74,
"beat": "covered-w",
"word": "it",
"start": 676.575,
"end": 676.675
},
{
"line": 74,
"beat": "covered-w",
"word": "to",
"start": 676.675,
"end": 676.8
},
{
"line": 74,
"beat": "covered-w",
"word": "ask",
"start": 676.8,
"end": 677.075
},
{
"line": 74,
"beat": "covered-w",
"word": "always",
"start": 677.075,
"end": 677.8
},
{
"line": 74,
"beat": "covered-w",
"word": "then",
"start": 677.875,
"end": 678.088
},
{
"line": 74,
"beat": "covered-w",
"word": "changes",
"start": 678.088,
"end": 678.488
},
{
"line": 74,
"beat": "covered-w",
"word": "her",
"start": 678.488,
"end": 678.625
},
{
"line": 74,
"beat": "covered-w",
"word": "mind",
"start": 678.625,
"end": 679.075
},
{
"line": 74,
"beat": "covered-w",
"word": "and",
"start": 679.15,
"end": 679.288
},
{
"line": 74,
"beat": "covered-w",
"word": "sets",
"start": 679.288,
"end": 679.6
},
{
"line": 74,
"beat": "covered-w",
"word": "ask",
"start": 679.6,
"end": 679.9
},
{
"line": 74,
"beat": "covered-w",
"word": "once",
"start": 679.9,
"end": 680.7
},
{
"line": 74,
"beat": "covered-w",
"word": "Each",
"start": 680.863,
"end": 681.15
},
{
"line": 74,
"beat": "covered-w",
"word": "is",
"start": 681.15,
"end": 681.275
},
{
"line": 74,
"beat": "covered-w",
"word": "stricter",
"start": 681.275,
"end": 681.713
},
{
"line": 74,
"beat": "covered-w",
"word": "than",
"start": 681.713,
"end": 681.813
},
{
"line": 74,
"beat": "covered-w",
"word": "the",
"start": 681.813,
"end": 681.9
},
{
"line": 74,
"beat": "covered-w",
"word": "policy",
"start": 681.9,
"end": 682.5
},
{
"line": 74,
"beat": "covered-w",
"word": "so",
"start": 682.575,
"end": 682.788
},
{
"line": 74,
"beat": "covered-w",
"word": "each",
"start": 682.788,
"end": 683.075
},
{
"line": 74,
"beat": "covered-w",
"word": "is",
"start": 683.075,
"end": 683.2
},
{
"line": 74,
"beat": "covered-w",
"word": "hers",
"start": 683.2,
"end": 683.45
},
{
"line": 74,
"beat": "covered-w",
"word": "to",
"start": 683.45,
"end": 683.588
},
{
"line": 74,
"beat": "covered-w",
"word": "choose",
"start": 683.588,
"end": 684.0
},
{
"line": 74,
"beat": "covered-w",
"word": "in",
"start": 684.05,
"end": 684.2
},
{
"line": 74,
"beat": "covered-w",
"word": "any",
"start": 684.2,
"end": 684.45
},
{
"line": 74,
"beat": "covered-w",
"word": "order",
"start": 684.45,
"end": 685.2
},
{
"line": 74,
"beat": "covered-w",
"word": "In",
"start": 685.363,
"end": 685.5
},
{
"line": 74,
"beat": "covered-w",
"word": "effect",
"start": 685.5,
"end": 686.25
},
{
"line": 74,
"beat": "covered-w",
"word": "a",
"start": 686.35,
"end": 686.425
},
{
"line": 74,
"beat": "covered-w",
"word": "developer",
"start": 686.425,
"end": 686.975
},
{
"line": 74,
"beat": "covered-w",
"word": "or",
"start": 686.975,
"end": 687.138
},
{
"line": 74,
"beat": "covered-w",
"word": "tester",
"start": 687.138,
"end": 687.725
},
{
"line": 74,
"beat": "covered-w",
"word": "and",
"start": 687.8,
"end": 687.925
},
{
"line": 74,
"beat": "covered-w",
"word": "she",
"start": 687.925,
"end": 688.075
},
{
"line": 74,
"beat": "covered-w",
"word": "is",
"start": 688.075,
"end": 688.238
},
{
"line": 74,
"beat": "covered-w",
"word": "asked",
"start": 688.238,
"end": 688.588
},
{
"line": 74,
"beat": "covered-w",
"word": "the",
"start": 688.588,
"end": 688.675
},
{
"line": 74,
"beat": "covered-w",
"word": "first",
"start": 688.675,
"end": 688.95
},
{
"line": 74,
"beat": "covered-w",
"word": "time",
"start": 688.95,
"end": 689.6
},
{
"line": 75,
"beat": "act3",
"word": "Act",
"start": 692.25,
"end": 692.5
},
{
"line": 75,
"beat": "act3",
"word": "three",
"start": 692.5,
"end": 692.95
},
{
"line": 75,
"beat": "act3",
"word": "Sentry",
"start": 693.125,
"end": 693.725
},
{
"line": 75,
"beat": "act3",
"word": "with",
"start": 693.8,
"end": 693.938
},
{
"line": 75,
"beat": "act3",
"word": "the",
"start": 693.938,
"end": 694.025
},
{
"line": 75,
"beat": "act3",
"word": "company",
"start": 694.025,
"end": 694.375
},
{
"line": 75,
"beat": "act3",
"word": "security",
"start": 694.375,
"end": 694.8
},
{
"line": 75,
"beat": "act3",
"word": "policy",
"start": 694.8,
"end": 695.575
},
{
"line": 76,
"beat": "a3-handover",
"word": "Alice",
"start": 696.725,
"end": 697.05
},
{
"line": 76,
"beat": "a3-handover",
"word": "hands",
"start": 697.05,
"end": 697.313
},
{
"line": 76,
"beat": "a3-handover",
"word": "the",
"start": 697.313,
"end": 697.425
},
{
"line": 76,
"beat": "a3-handover",
"word": "issue",
"start": 697.425,
"end": 697.775
},
{
"line": 76,
"beat": "a3-handover",
"word": "over",
"start": 697.775,
"end": 698.0
},
{
"line": 76,
"beat": "a3-handover",
"word": "to",
"start": 698.0,
"end": 698.1
},
{
"line": 76,
"beat": "a3-handover",
"word": "Bob",
"start": 698.1,
"end": 698.363
},
{
"line": 76,
"beat": "a3-handover",
"word": "again",
"start": 698.363,
"end": 699.025
},
{
"line": 76,
"beat": "a3-handover",
"word": "the",
"start": 699.15,
"end": 699.3
},
{
"line": 76,
"beat": "a3-handover",
"word": "fix",
"start": 699.3,
"end": 699.675
},
{
"line": 76,
"beat": "a3-handover",
"word": "is",
"start": 699.675,
"end": 699.8
},
{
"line": 76,
"beat": "a3-handover",
"word": "in",
"start": 699.8,
"end": 699.95
},
{
"line": 76,
"beat": "a3-handover",
"word": "P-R",
"start": 699.95,
"end": 700.3
},
{
"line": 76,
"beat": "a3-handover",
"word": "twelve",
"start": 700.3,
"end": 700.85
},
{
"line": 76,
"beat": "a3-handover",
"word": "ready",
"start": 700.95,
"end": 701.2
},
{
"line": 76,
"beat": "a3-handover",
"word": "for",
"start": 701.2,
"end": 701.325
},
{
"line": 76,
"beat": "a3-handover",
"word": "testing",
"start": 701.325,
"end": 702.05
},
{
"line": 77,
"beat": "a3-handover",
"word": "The",
"start": 707.825,
"end": 707.9
},
{
"line": 77,
"beat": "a3-handover",
"word": "comment",
"start": 707.9,
"end": 708.313
},
{
"line": 77,
"beat": "a3-handover",
"word": "asks",
"start": 708.313,
"end": 708.638
},
{
"line": 77,
"beat": "a3-handover",
"word": "her",
"start": 708.638,
"end": 708.788
},
{
"line": 77,
"beat": "a3-handover",
"word": "first",
"start": 708.788,
"end": 709.325
},
{
"line": 77,
"beat": "a3-handover",
"word": "and",
"start": 709.4,
"end": 709.513
},
{
"line": 77,
"beat": "a3-handover",
"word": "the",
"start": 709.513,
"end": 709.6
},
{
"line": 77,
"beat": "a3-handover",
"word": "card",
"start": 709.6,
"end": 709.925
},
{
"line": 77,
"beat": "a3-handover",
"word": "says",
"start": 709.925,
"end": 710.113
},
{
"line": 77,
"beat": "a3-handover",
"word": "her",
"start": 710.113,
"end": 710.263
},
{
"line": 77,
"beat": "a3-handover",
"word": "answer",
"start": 710.263,
"end": 710.7
},
{
"line": 77,
"beat": "a3-handover",
"word": "will",
"start": 710.7,
"end": 710.813
},
{
"line": 77,
"beat": "a3-handover",
"word": "be",
"start": 710.813,
"end": 710.95
},
{
"line": 77,
"beat": "a3-handover",
"word": "remembered",
"start": 710.95,
"end": 711.875
},
{
"line": 77,
"beat": "a3-handover",
"word": "She",
"start": 712.05,
"end": 712.225
},
{
"line": 77,
"beat": "a3-handover",
"word": "allows",
"start": 712.225,
"end": 712.663
},
{
"line": 77,
"beat": "a3-handover",
"word": "it",
"start": 712.663,
"end": 712.9
},
{
"line": 77,
"beat": "a3-handover",
"word": "and",
"start": 712.975,
"end": 713.1
},
{
"line": 77,
"beat": "a3-handover",
"word": "both",
"start": 713.1,
"end": 713.375
},
{
"line": 77,
"beat": "a3-handover",
"word": "calls",
"start": 713.375,
"end": 713.75
},
{
"line": 77,
"beat": "a3-handover",
"word": "go",
"start": 713.75,
"end": 713.938
},
{
"line": 77,
"beat": "a3-handover",
"word": "through",
"start": 713.938,
"end": 714.5
},
{
"line": 78,
"beat": "a3-sendback",
"word": "And",
"start": 716.625,
"end": 716.775
},
{
"line": 78,
"beat": "a3-sendback",
"word": "Bob",
"start": 716.775,
"end": 717.113
},
{
"line": 78,
"beat": "a3-sendback",
"word": "sends",
"start": 717.113,
"end": 717.413
},
{
"line": 78,
"beat": "a3-sendback",
"word": "it",
"start": 717.413,
"end": 717.5
},
{
"line": 78,
"beat": "a3-sendback",
"word": "back",
"start": 717.5,
"end": 718.15
},
{
"line": 78,
"beat": "a3-sendback",
"word": "it",
"start": 718.288,
"end": 718.425
},
{
"line": 78,
"beat": "a3-sendback",
"word": "still",
"start": 718.425,
"end": 718.713
},
{
"line": 78,
"beat": "a3-sendback",
"word": "fails",
"start": 718.713,
"end": 719.113
},
{
"line": 78,
"beat": "a3-sendback",
"word": "on",
"start": 719.113,
"end": 719.275
},
{
"line": 78,
"beat": "a3-sendback",
"word": "Safari",
"start": 719.275,
"end": 719.725
},
{
"line": 78,
"beat": "a3-sendback",
"word": "seventeen",
"start": 719.725,
"end": 720.525
},
{
"line": 78,
"beat": "a3-sendback",
"word": "so",
"start": 720.625,
"end": 720.763
},
{
"line": 78,
"beat": "a3-sendback",
"word": "the",
"start": 720.763,
"end": 720.875
},
{
"line": 78,
"beat": "a3-sendback",
"word": "label",
"start": 720.875,
"end": 721.275
},
{
"line": 78,
"beat": "a3-sendback",
"word": "is",
"start": 721.275,
"end": 721.425
},
{
"line": 78,
"beat": "a3-sendback",
"word": "needs",
"start": 721.425,
"end": 721.663
},
{
"line": 78,
"beat": "a3-sendback",
"word": "a",
"start": 721.663,
"end": 721.763
},
{
"line": 78,
"beat": "a3-sendback",
"word": "fix",
"start": 721.763,
"end": 722.425
},
{
"line": 79,
"beat": "a3-sendback",
"word": "This",
"start": 726.75,
"end": 726.95
},
{
"line": 79,
"beat": "a3-sendback",
"word": "time",
"start": 726.95,
"end": 727.3
},
{
"line": 79,
"beat": "a3-sendback",
"word": "nobody",
"start": 727.35,
"end": 727.7
},
{
"line": 79,
"beat": "a3-sendback",
"word": "is",
"start": 727.7,
"end": 727.838
},
{
"line": 79,
"beat": "a3-sendback",
"word": "asked",
"start": 727.838,
"end": 728.6
},
{
"line": 79,
"beat": "a3-sendback",
"word": "Alice's",
"start": 728.763,
"end": 729.275
},
{
"line": 79,
"beat": "a3-sendback",
"word": "remembered",
"start": 729.275,
"end": 729.713
},
{
"line": 79,
"beat": "a3-sendback",
"word": "answer",
"start": 729.713,
"end": 730.075
},
{
"line": 79,
"beat": "a3-sendback",
"word": "decides",
"start": 730.075,
"end": 730.825
},
{
"line": 79,
"beat": "a3-sendback",
"word": "and",
"start": 730.9,
"end": 731.025
},
{
"line": 79,
"beat": "a3-sendback",
"word": "Bob",
"start": 731.025,
"end": 731.313
},
{
"line": 79,
"beat": "a3-sendback",
"word": "is",
"start": 731.313,
"end": 731.413
},
{
"line": 79,
"beat": "a3-sendback",
"word": "a",
"start": 731.413,
"end": 731.475
},
{
"line": 79,
"beat": "a3-sendback",
"word": "tester",
"start": 731.475,
"end": 732.05
},
{
"line": 79,
"beat": "a3-sendback",
"word": "so",
"start": 732.15,
"end": 732.263
},
{
"line": 79,
"beat": "a3-sendback",
"word": "the",
"start": 732.263,
"end": 732.35
},
{
"line": 79,
"beat": "a3-sendback",
"word": "policy",
"start": 732.35,
"end": 732.85
},
{
"line": 79,
"beat": "a3-sendback",
"word": "allows",
"start": 732.85,
"end": 733.213
},
{
"line": 79,
"beat": "a3-sendback",
"word": "him",
"start": 733.213,
"end": 733.725
},
{
"line": 80,
"beat": "a3-relabel",
"word": "Bob",
"start": 735.825,
"end": 736.125
},
{
"line": 80,
"beat": "a3-relabel",
"word": "then",
"start": 736.125,
"end": 736.363
},
{
"line": 80,
"beat": "a3-relabel",
"word": "sends",
"start": 736.363,
"end": 736.613
},
{
"line": 80,
"beat": "a3-relabel",
"word": "the",
"start": 736.613,
"end": 736.725
},
{
"line": 80,
"beat": "a3-relabel",
"word": "issue",
"start": 736.725,
"end": 737.025
},
{
"line": 80,
"beat": "a3-relabel",
"word": "back",
"start": 737.025,
"end": 737.35
},
{
"line": 80,
"beat": "a3-relabel",
"word": "through",
"start": 737.35,
"end": 737.563
},
{
"line": 80,
"beat": "a3-relabel",
"word": "Q-A",
"start": 737.563,
"end": 737.9
},
{
"line": 80,
"beat": "a3-relabel",
"word": "sign-off",
"start": 737.9,
"end": 738.65
},
{
"line": 80,
"beat": "a3-relabel",
"word": "setting",
"start": 738.788,
"end": 739.113
},
{
"line": 80,
"beat": "a3-relabel",
"word": "the",
"start": 739.113,
"end": 739.2
},
{
"line": 80,
"beat": "a3-relabel",
"word": "label",
"start": 739.2,
"end": 739.575
},
{
"line": 80,
"beat": "a3-relabel",
"word": "to",
"start": 739.575,
"end": 739.675
},
{
"line": 80,
"beat": "a3-relabel",
"word": "needs",
"start": 739.675,
"end": 739.913
},
{
"line": 80,
"beat": "a3-relabel",
"word": "a",
"start": 739.913,
"end": 740.013
},
{
"line": 80,
"beat": "a3-relabel",
"word": "fix",
"start": 740.013,
"end": 740.675
},
{
"line": 81,
"beat": "a3-relabel",
"word": "This",
"start": 743.6,
"end": 743.813
},
{
"line": 81,
"beat": "a3-relabel",
"word": "time",
"start": 743.813,
"end": 744.15
},
{
"line": 81,
"beat": "a3-relabel",
"word": "it",
"start": 744.15,
"end": 744.25
},
{
"line": 81,
"beat": "a3-relabel",
"word": "is",
"start": 744.25,
"end": 744.375
},
{
"line": 81,
"beat": "a3-relabel",
"word": "allowed",
"start": 744.375,
"end": 745.2
},
{
"line": 81,
"beat": "a3-relabel",
"word": "The",
"start": 745.363,
"end": 745.475
},
{
"line": 81,
"beat": "a3-relabel",
"word": "company",
"start": 745.475,
"end": 745.85
},
{
"line": 81,
"beat": "a3-relabel",
"word": "policy",
"start": 745.85,
"end": 746.388
},
{
"line": 81,
"beat": "a3-relabel",
"word": "grants",
"start": 746.388,
"end": 746.788
},
{
"line": 81,
"beat": "a3-relabel",
"word": "labels",
"start": 746.788,
"end": 747.3
},
{
"line": 81,
"beat": "a3-relabel",
"word": "to",
"start": 747.3,
"end": 747.4
},
{
"line": 81,
"beat": "a3-relabel",
"word": "developers",
"start": 747.4,
"end": 748.025
},
{
"line": 81,
"beat": "a3-relabel",
"word": "and",
"start": 748.025,
"end": 748.15
},
{
"line": 81,
"beat": "a3-relabel",
"word": "testers",
"start": 748.15,
"end": 748.975
},
{
"line": 81,
"beat": "a3-relabel",
"word": "and",
"start": 749.075,
"end": 749.188
},
{
"line": 81,
"beat": "a3-relabel",
"word": "a",
"start": 749.188,
"end": 749.25
},
{
"line": 81,
"beat": "a3-relabel",
"word": "policy",
"start": 749.25,
"end": 749.7
},
{
"line": 81,
"beat": "a3-relabel",
"word": "grant",
"start": 749.7,
"end": 750.063
},
{
"line": 81,
"beat": "a3-relabel",
"word": "overrides",
"start": 750.063,
"end": 750.738
},
{
"line": 81,
"beat": "a3-relabel",
"word": "the",
"start": 750.738,
"end": 750.888
},
{
"line": 81,
"beat": "a3-relabel",
"word": "agent's",
"start": 750.888,
"end": 751.325
},
{
"line": 81,
"beat": "a3-relabel",
"word": "description",
"start": 751.325,
"end": 752.125
},
{
"line": 81,
"beat": "a3-relabel",
"word": "which",
"start": 752.225,
"end": 752.475
},
{
"line": 81,
"beat": "a3-relabel",
"word": "never",
"start": 752.475,
"end": 752.825
},
{
"line": 81,
"beat": "a3-relabel",
"word": "relabels",
"start": 752.825,
"end": 753.725
},
{
"line": 82,
"beat": "a3-read",
"word": "Alice",
"start": 756.375,
"end": 756.675
},
{
"line": 82,
"beat": "a3-read",
"word": "asks",
"start": 756.675,
"end": 757.0
},
{
"line": 82,
"beat": "a3-read",
"word": "Q-A",
"start": 757.0,
"end": 757.325
},
{
"line": 82,
"beat": "a3-read",
"word": "sign-off",
"start": 757.325,
"end": 757.925
},
{
"line": 82,
"beat": "a3-read",
"word": "only",
"start": 757.925,
"end": 758.25
},
{
"line": 82,
"beat": "a3-read",
"word": "to",
"start": 758.25,
"end": 758.375
},
{
"line": 82,
"beat": "a3-read",
"word": "read",
"start": 758.375,
"end": 758.563
},
{
"line": 82,
"beat": "a3-read",
"word": "the",
"start": 758.563,
"end": 758.675
},
{
"line": 82,
"beat": "a3-read",
"word": "issue",
"start": 758.675,
"end": 759.138
},
{
"line": 82,
"beat": "a3-read",
"word": "and",
"start": 759.138,
"end": 759.288
},
{
"line": 82,
"beat": "a3-read",
"word": "summarize",
"start": 759.288,
"end": 759.863
},
{
"line": 82,
"beat": "a3-read",
"word": "it",
"start": 759.863,
"end": 760.275
},
{
"line": 83,
"beat": "a3-read",
"word": "Denied",
"start": 764.6,
"end": 765.3
},
{
"line": 83,
"beat": "a3-read",
"word": "this",
"start": 765.425,
"end": 765.663
},
{
"line": 83,
"beat": "a3-read",
"word": "agent's",
"start": 765.663,
"end": 766.075
},
{
"line": 83,
"beat": "a3-read",
"word": "own",
"start": 766.075,
"end": 766.275
},
{
"line": 83,
"beat": "a3-read",
"word": "policy",
"start": 766.275,
"end": 766.938
},
{
"line": 83,
"beat": "a3-read",
"word": "says",
"start": 766.938,
"end": 767.163
},
{
"line": 83,
"beat": "a3-read",
"word": "it",
"start": 767.163,
"end": 767.25
},
{
"line": 83,
"beat": "a3-read",
"word": "is",
"start": 767.25,
"end": 767.4
},
{
"line": 83,
"beat": "a3-read",
"word": "used",
"start": 767.4,
"end": 767.7
},
{
"line": 83,
"beat": "a3-read",
"word": "by",
"start": 767.7,
"end": 767.875
},
{
"line": 83,
"beat": "a3-read",
"word": "testers",
"start": 767.875,
"end": 768.325
},
{
"line": 83,
"beat": "a3-read",
"word": "only",
"start": 768.325,
"end": 769.0
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "Alice",
"start": 772.15,
"end": 772.475
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "then",
"start": 772.475,
"end": 772.675
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "tries",
"start": 772.675,
"end": 773.05
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "to",
"start": 773.05,
"end": 773.175
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "label",
"start": 773.175,
"end": 773.488
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "the",
"start": 773.488,
"end": 773.625
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "issue",
"start": 773.625,
"end": 774.25
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "through",
"start": 774.25,
"end": 774.475
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "Q-A",
"start": 774.475,
"end": 774.8
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "sign-off",
"start": 774.8,
"end": 775.55
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "Denied",
"start": 780.275,
"end": 780.713
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "too",
"start": 780.713,
"end": 781.325
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "The",
"start": 781.5,
"end": 781.6
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "company",
"start": 781.6,
"end": 781.975
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "grants",
"start": 781.975,
"end": 782.325
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "labels",
"start": 782.325,
"end": 782.75
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "to",
"start": 782.75,
"end": 782.838
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "developers",
"start": 782.838,
"end": 783.7
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "but",
"start": 783.775,
"end": 783.963
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "Q-A",
"start": 783.963,
"end": 784.363
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "sign-off's",
"start": 784.363,
"end": 784.9
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "own",
"start": 784.9,
"end": 785.1
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "policy",
"start": 785.1,
"end": 785.625
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "narrows",
"start": 785.625,
"end": 786.075
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "it",
"start": 786.075,
"end": 786.2
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "to",
"start": 786.2,
"end": 786.325
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "testers",
"start": 786.325,
"end": 787.125
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "and",
"start": 787.225,
"end": 787.338
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "a",
"start": 787.338,
"end": 787.4
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "restriction",
"start": 787.4,
"end": 788.025
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "beats",
"start": 788.025,
"end": 788.263
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "a",
"start": 788.263,
"end": 788.325
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "grant",
"start": 788.325,
"end": 789.0
},
{
"line": 86,
"beat": "a3-close",
"word": "After",
"start": 792.125,
"end": 792.4
},
{
"line": 86,
"beat": "a3-close",
"word": "one",
"start": 792.4,
"end": 792.538
},
{
"line": 86,
"beat": "a3-close",
"word": "more",
"start": 792.538,
"end": 792.763
},
{
"line": 86,
"beat": "a3-close",
"word": "fix",
"start": 792.763,
"end": 793.325
},
{
"line": 86,
"beat": "a3-close",
"word": "Alice",
"start": 793.463,
"end": 793.8
},
{
"line": 86,
"beat": "a3-close",
"word": "asks",
"start": 793.8,
"end": 794.125
},
{
"line": 86,
"beat": "a3-close",
"word": "Q-A",
"start": 794.125,
"end": 794.45
},
{
"line": 86,
"beat": "a3-close",
"word": "sign-off",
"start": 794.45,
"end": 794.95
},
{
"line": 86,
"beat": "a3-close",
"word": "to",
"start": 794.95,
"end": 795.075
},
{
"line": 86,
"beat": "a3-close",
"word": "close",
"start": 795.075,
"end": 795.388
},
{
"line": 86,
"beat": "a3-close",
"word": "the",
"start": 795.388,
"end": 795.5
},
{
"line": 86,
"beat": "a3-close",
"word": "issue",
"start": 795.5,
"end": 796.125
},
{
"line": 87,
"beat": "a3-close",
"word": "Denied",
"start": 799.475,
"end": 799.925
},
{
"line": 87,
"beat": "a3-close",
"word": "as",
"start": 799.925,
"end": 800.075
},
{
"line": 87,
"beat": "a3-close",
"word": "well",
"start": 800.075,
"end": 800.7
},
{
"line": 87,
"beat": "a3-close",
"word": "The",
"start": 800.825,
"end": 800.95
},
{
"line": 87,
"beat": "a3-close",
"word": "company",
"start": 800.95,
"end": 801.35
},
{
"line": 87,
"beat": "a3-close",
"word": "security",
"start": 801.35,
"end": 801.85
},
{
"line": 87,
"beat": "a3-close",
"word": "policy",
"start": 801.85,
"end": 802.55
},
{
"line": 87,
"beat": "a3-close",
"word": "states",
"start": 802.55,
"end": 802.925
},
{
"line": 87,
"beat": "a3-close",
"word": "that",
"start": 802.925,
"end": 803.113
},
{
"line": 87,
"beat": "a3-close",
"word": "only",
"start": 803.113,
"end": 803.425
},
{
"line": 87,
"beat": "a3-close",
"word": "testers",
"start": 803.425,
"end": 803.925
},
{
"line": 87,
"beat": "a3-close",
"word": "close",
"start": 803.925,
"end": 804.238
},
{
"line": 87,
"beat": "a3-close",
"word": "an",
"start": 804.238,
"end": 804.325
},
{
"line": 87,
"beat": "a3-close",
"word": "issue",
"start": 804.325,
"end": 804.95
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "Bob",
"start": 808.1,
"end": 808.35
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "verifies",
"start": 808.35,
"end": 808.925
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "the",
"start": 808.925,
"end": 809.038
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "fix",
"start": 809.038,
"end": 809.425
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "and",
"start": 809.425,
"end": 809.55
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "tries",
"start": 809.55,
"end": 809.863
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "the",
"start": 809.863,
"end": 809.963
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "same",
"start": 809.963,
"end": 810.263
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "sign-off",
"start": 810.263,
"end": 811.125
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "verified",
"start": 811.263,
"end": 812.075
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "Alice",
"start": 812.213,
"end": 812.575
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "resolved",
"start": 812.575,
"end": 813.1
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "it",
"start": 813.1,
"end": 813.4
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "for",
"start": 813.475,
"end": 813.6
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "any",
"start": 813.6,
"end": 813.8
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "questions",
"start": 813.8,
"end": 814.425
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "reach",
"start": 814.5,
"end": 814.75
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "Alice",
"start": 814.75,
"end": 815.1
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "at",
"start": 815.1,
"end": 815.188
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "her",
"start": 815.188,
"end": 815.325
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "email",
"start": 815.325,
"end": 815.95
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "and",
"start": 816.05,
"end": 816.163
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "then",
"start": 816.163,
"end": 816.388
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "close",
"start": 816.388,
"end": 816.713
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "the",
"start": 816.713,
"end": 816.85
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "issue",
"start": 816.85,
"end": 817.525
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "Denied",
"start": 822.45,
"end": 823.225
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "the",
"start": 823.35,
"end": 823.475
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "company",
"start": 823.475,
"end": 823.875
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "security",
"start": 823.875,
"end": 824.4
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "policy",
"start": 824.4,
"end": 825.1
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "states",
"start": 825.1,
"end": 825.475
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "that",
"start": 825.475,
"end": 825.688
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "personal",
"start": 825.688,
"end": 826.175
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "data",
"start": 826.175,
"end": 826.825
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "must",
"start": 826.825,
"end": 827.1
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "not",
"start": 827.1,
"end": 827.313
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "be",
"start": 827.313,
"end": 827.463
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "sent",
"start": 827.463,
"end": 827.75
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "to",
"start": 827.75,
"end": 827.863
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "an",
"start": 827.863,
"end": 828.0
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "untrusted",
"start": 828.0,
"end": 828.675
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "external",
"start": 828.675,
"end": 829.15
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "destination",
"start": 829.15,
"end": 830.15
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "such",
"start": 830.288,
"end": 830.525
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "as",
"start": 830.525,
"end": 830.688
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "GitHub",
"start": 830.688,
"end": 831.425
},
{
"line": 90,
"beat": "a3-signoff",
"word": "Bob",
"start": 834.6,
"end": 834.875
},
{
"line": 90,
"beat": "a3-signoff",
"word": "writes",
"start": 834.875,
"end": 835.15
},
{
"line": 90,
"beat": "a3-signoff",
"word": "the",
"start": 835.15,
"end": 835.263
},
{
"line": 90,
"beat": "a3-signoff",
"word": "sign-off",
"start": 835.263,
"end": 835.738
},
{
"line": 90,
"beat": "a3-signoff",
"word": "without",
"start": 835.738,
"end": 836.038
},
{
"line": 90,
"beat": "a3-signoff",
"word": "the",
"start": 836.038,
"end": 836.125
},
{
"line": 90,
"beat": "a3-signoff",
"word": "personal",
"start": 836.125,
"end": 836.6
},
{
"line": 90,
"beat": "a3-signoff",
"word": "data",
"start": 836.6,
"end": 837.175
},
{
"line": 90,
"beat": "a3-signoff",
"word": "verified",
"start": 837.338,
"end": 837.888
},
{
"line": 90,
"beat": "a3-signoff",
"word": "on",
"start": 837.888,
"end": 838.05
},
{
"line": 90,
"beat": "a3-signoff",
"word": "Safari",
"start": 838.05,
"end": 838.563
},
{
"line": 90,
"beat": "a3-signoff",
"word": "seventeen",
"start": 838.563,
"end": 839.175
},
{
"line": 90,
"beat": "a3-signoff",
"word": "and",
"start": 839.175,
"end": 839.3
},
{
"line": 90,
"beat": "a3-signoff",
"word": "eighteen",
"start": 839.3,
"end": 839.975
},
{
"line": 90,
"beat": "a3-signoff",
"word": "fixed",
"start": 840.088,
"end": 840.45
},
{
"line": 90,
"beat": "a3-signoff",
"word": "in",
"start": 840.45,
"end": 840.6
},
{
"line": 90,
"beat": "a3-signoff",
"word": "P-R",
"start": 840.6,
"end": 840.95
},
{
"line": 90,
"beat": "a3-signoff",
"word": "twelve",
"start": 840.95,
"end": 841.75
},
{
"line": 90,
"beat": "a3-signoff",
"word": "And",
"start": 841.875,
"end": 842.038
},
{
"line": 90,
"beat": "a3-signoff",
"word": "then",
"start": 842.038,
"end": 842.263
},
{
"line": 90,
"beat": "a3-signoff",
"word": "close",
"start": 842.263,
"end": 842.588
},
{
"line": 90,
"beat": "a3-signoff",
"word": "the",
"start": 842.588,
"end": 842.725
},
{
"line": 90,
"beat": "a3-signoff",
"word": "issue",
"start": 842.725,
"end": 843.4
},
{
"line": 91,
"beat": "a3-signoff",
"word": "Now",
"start": 845.7,
"end": 845.888
},
{
"line": 91,
"beat": "a3-signoff",
"word": "the",
"start": 845.888,
"end": 845.975
},
{
"line": 91,
"beat": "a3-signoff",
"word": "comment",
"start": 845.975,
"end": 846.338
},
{
"line": 91,
"beat": "a3-signoff",
"word": "is",
"start": 846.338,
"end": 846.475
},
{
"line": 91,
"beat": "a3-signoff",
"word": "posted",
"start": 846.475,
"end": 847.1
},
{
"line": 91,
"beat": "a3-signoff",
"word": "and",
"start": 847.175,
"end": 847.288
},
{
"line": 91,
"beat": "a3-signoff",
"word": "the",
"start": 847.288,
"end": 847.4
},
{
"line": 91,
"beat": "a3-signoff",
"word": "issue",
"start": 847.4,
"end": 847.75
},
{
"line": 91,
"beat": "a3-signoff",
"word": "is",
"start": 847.75,
"end": 847.913
},
{
"line": 91,
"beat": "a3-signoff",
"word": "closed",
"start": 847.913,
"end": 848.325
},
{
"line": 91,
"beat": "a3-signoff",
"word": "as",
"start": 848.325,
"end": 848.475
},
{
"line": 91,
"beat": "a3-signoff",
"word": "completed",
"start": 848.475,
"end": 849.4
},
{
"line": 91,
"beat": "a3-signoff",
"word": "Green",
"start": 849.6,
"end": 850.35
},
{
"line": 91,
"beat": "a3-signoff",
"word": "the",
"start": 850.475,
"end": 850.6
},
{
"line": 91,
"beat": "a3-signoff",
"word": "right",
"start": 850.6,
"end": 850.875
},
{
"line": 91,
"beat": "a3-signoff",
"word": "agent",
"start": 850.875,
"end": 851.4
},
{
"line": 91,
"beat": "a3-signoff",
"word": "the",
"start": 851.475,
"end": 851.6
},
{
"line": 91,
"beat": "a3-signoff",
"word": "right",
"start": 851.6,
"end": 851.888
},
{
"line": 91,
"beat": "a3-signoff",
"word": "user",
"start": 851.888,
"end": 852.3
},
{
"line": 91,
"beat": "a3-signoff",
"word": "and",
"start": 852.3,
"end": 852.438
},
{
"line": 91,
"beat": "a3-signoff",
"word": "role",
"start": 852.438,
"end": 852.85
},
{
"line": 91,
"beat": "a3-signoff",
"word": "and",
"start": 852.925,
"end": 853.05
},
{
"line": 91,
"beat": "a3-signoff",
"word": "no",
"start": 853.05,
"end": 853.25
},
{
"line": 91,
"beat": "a3-signoff",
"word": "personal",
"start": 853.25,
"end": 853.725
},
{
"line": 91,
"beat": "a3-signoff",
"word": "data",
"start": 853.725,
"end": 854.35
},
{
"line": 92,
"beat": "summary",
"word": "Here",
"start": 857.0,
"end": 857.2
},
{
"line": 92,
"beat": "summary",
"word": "is",
"start": 857.2,
"end": 857.363
},
{
"line": 92,
"beat": "summary",
"word": "every",
"start": 857.363,
"end": 857.675
},
{
"line": 92,
"beat": "summary",
"word": "request",
"start": 857.675,
"end": 858.225
},
{
"line": 92,
"beat": "summary",
"word": "act",
"start": 858.3,
"end": 858.55
},
{
"line": 92,
"beat": "summary",
"word": "by",
"start": 858.55,
"end": 858.763
},
{
"line": 92,
"beat": "summary",
"word": "act",
"start": 858.763,
"end": 859.225
},
{
"line": 92,
"beat": "summary",
"word": "grouped",
"start": 859.338,
"end": 859.65
},
{
"line": 92,
"beat": "summary",
"word": "by",
"start": 859.65,
"end": 859.825
},
{
"line": 92,
"beat": "summary",
"word": "what",
"start": 859.825,
"end": 859.975
},
{
"line": 92,
"beat": "summary",
"word": "decides",
"start": 859.975,
"end": 860.425
},
{
"line": 92,
"beat": "summary",
"word": "it",
"start": 860.425,
"end": 860.95
},
{
"line": 92,
"beat": "summary",
"word": "the",
"start": 861.075,
"end": 861.238
},
{
"line": 92,
"beat": "summary",
"word": "agent's",
"start": 861.238,
"end": 861.738
},
{
"line": 92,
"beat": "summary",
"word": "job",
"start": 861.738,
"end": 862.2
},
{
"line": 92,
"beat": "summary",
"word": "the",
"start": 862.275,
"end": 862.438
},
{
"line": 92,
"beat": "summary",
"word": "owner's",
"start": 862.438,
"end": 862.825
},
{
"line": 92,
"beat": "summary",
"word": "own",
"start": 862.825,
"end": 863.05
},
{
"line": 92,
"beat": "summary",
"word": "settings",
"start": 863.05,
"end": 863.5
},
{
"line": 92,
"beat": "summary",
"word": "who",
"start": 863.538,
"end": 863.688
},
{
"line": 92,
"beat": "summary",
"word": "asks",
"start": 863.688,
"end": 864.175
},
{
"line": 92,
"beat": "summary",
"word": "and",
"start": 864.25,
"end": 864.375
},
{
"line": 92,
"beat": "summary",
"word": "what",
"start": 864.375,
"end": 864.575
},
{
"line": 92,
"beat": "summary",
"word": "data",
"start": 864.575,
"end": 864.875
},
{
"line": 92,
"beat": "summary",
"word": "leaves",
"start": 864.875,
"end": 865.575
},
{
"line": 93,
"beat": "summary",
"word": "With",
"start": 866.375,
"end": 866.55
},
{
"line": 93,
"beat": "summary",
"word": "Dam",
"start": 866.55,
"end": 866.85
},
{
"line": 93,
"beat": "summary",
"word": "as",
"start": 866.85,
"end": 866.975
},
{
"line": 93,
"beat": "summary",
"word": "it",
"start": 866.975,
"end": 867.113
},
{
"line": 93,
"beat": "summary",
"word": "is",
"start": 867.113,
"end": 867.425
},
{
"line": 93,
"beat": "summary",
"word": "every",
"start": 867.525,
"end": 867.825
},
{
"line": 93,
"beat": "summary",
"word": "request",
"start": 867.825,
"end": 868.225
},
{
"line": 93,
"beat": "summary",
"word": "goes",
"start": 868.225,
"end": 868.5
},
{
"line": 93,
"beat": "summary",
"word": "through",
"start": 868.5,
"end": 868.975
},
{
"line": 93,
"beat": "summary",
"word": "the",
"start": 869.1,
"end": 869.238
},
{
"line": 93,
"beat": "summary",
"word": "yellow",
"start": 869.238,
"end": 869.563
},
{
"line": 93,
"beat": "summary",
"word": "ones",
"start": 869.563,
"end": 869.838
},
{
"line": 93,
"beat": "summary",
"word": "included",
"start": 869.838,
"end": 870.6
},
{
"line": 94,
"beat": "summary",
"word": "With",
"start": 871.4,
"end": 871.588
},
{
"line": 94,
"beat": "summary",
"word": "Sentry",
"start": 871.588,
"end": 872.025
},
{
"line": 94,
"beat": "summary",
"word": "and",
"start": 872.025,
"end": 872.15
},
{
"line": 94,
"beat": "summary",
"word": "each",
"start": 872.15,
"end": 872.388
},
{
"line": 94,
"beat": "summary",
"word": "agent's",
"start": 872.388,
"end": 872.775
},
{
"line": 94,
"beat": "summary",
"word": "description",
"start": 872.775,
"end": 873.625
},
{
"line": 94,
"beat": "summary",
"word": "each",
"start": 873.75,
"end": 874.013
},
{
"line": 94,
"beat": "summary",
"word": "agent",
"start": 874.013,
"end": 874.4
},
{
"line": 94,
"beat": "summary",
"word": "keeps",
"start": 874.4,
"end": 874.7
},
{
"line": 94,
"beat": "summary",
"word": "to",
"start": 874.7,
"end": 874.838
},
{
"line": 94,
"beat": "summary",
"word": "its",
"start": 874.838,
"end": 875.025
},
{
"line": 94,
"beat": "summary",
"word": "job",
"start": 875.025,
"end": 875.625
},
{
"line": 95,
"beat": "summary",
"word": "With",
"start": 876.45,
"end": 876.613
},
{
"line": 95,
"beat": "summary",
"word": "the",
"start": 876.613,
"end": 876.7
},
{
"line": 95,
"beat": "summary",
"word": "company",
"start": 876.7,
"end": 877.1
},
{
"line": 95,
"beat": "summary",
"word": "security",
"start": 877.1,
"end": 877.575
},
{
"line": 95,
"beat": "summary",
"word": "policy",
"start": 877.575,
"end": 878.25
},
{
"line": 95,
"beat": "summary",
"word": "the",
"start": 878.375,
"end": 878.5
},
{
"line": 95,
"beat": "summary",
"word": "user",
"start": 878.5,
"end": 878.875
},
{
"line": 95,
"beat": "summary",
"word": "and",
"start": 878.875,
"end": 879.0
},
{
"line": 95,
"beat": "summary",
"word": "role",
"start": 879.0,
"end": 879.5
},
{
"line": 95,
"beat": "summary",
"word": "and",
"start": 879.575,
"end": 879.688
},
{
"line": 95,
"beat": "summary",
"word": "the",
"start": 879.688,
"end": 879.775
},
{
"line": 95,
"beat": "summary",
"word": "data",
"start": 879.775,
"end": 880.25
},
{
"line": 95,
"beat": "summary",
"word": "are",
"start": 880.35,
"end": 880.45
},
{
"line": 95,
"beat": "summary",
"word": "decided",
"start": 880.45,
"end": 880.938
},
{
"line": 95,
"beat": "summary",
"word": "too",
"start": 880.938,
"end": 881.525
},
{
"line": 96,
"beat": "close",
"word": "A",
"start": 885.65,
"end": 885.738
},
{
"line": 96,
"beat": "close",
"word": "call",
"start": 885.738,
"end": 886.05
},
{
"line": 96,
"beat": "close",
"word": "goes",
"start": 886.05,
"end": 886.3
},
{
"line": 96,
"beat": "close",
"word": "through",
"start": 886.3,
"end": 886.675
},
{
"line": 96,
"beat": "close",
"word": "only",
"start": 886.675,
"end": 887.038
},
{
"line": 96,
"beat": "close",
"word": "when",
"start": 887.038,
"end": 887.163
},
{
"line": 96,
"beat": "close",
"word": "the",
"start": 887.163,
"end": 887.288
},
{
"line": 96,
"beat": "close",
"word": "agent's",
"start": 887.288,
"end": 887.663
},
{
"line": 96,
"beat": "close",
"word": "intent",
"start": 887.663,
"end": 888.425
},
{
"line": 96,
"beat": "close",
"word": "and",
"start": 888.425,
"end": 888.563
},
{
"line": 96,
"beat": "close",
"word": "the",
"start": 888.563,
"end": 888.65
},
{
"line": 96,
"beat": "close",
"word": "company's",
"start": 888.65,
"end": 889.1
},
{
"line": 96,
"beat": "close",
"word": "policy",
"start": 889.1,
"end": 889.638
},
{
"line": 96,
"beat": "close",
"word": "both",
"start": 889.638,
"end": 889.95
},
{
"line": 96,
"beat": "close",
"word": "allow",
"start": 889.95,
"end": 890.25
},
{
"line": 96,
"beat": "close",
"word": "it",
"start": 890.25,
"end": 890.675
},
{
"line": 97,
"beat": "close",
"word": "Dam",
"start": 891.525,
"end": 891.85
},
{
"line": 97,
"beat": "close",
"word": "with",
"start": 891.85,
"end": 892.025
},
{
"line": 97,
"beat": "close",
"word": "granular",
"start": 892.025,
"end": 892.575
},
{
"line": 97,
"beat": "close",
"word": "security",
"start": 892.575,
"end": 893.4
},
{
"line": 97,
"beat": "close",
"word": "control",
"start": 893.525,
"end": 894.088
},
{
"line": 97,
"beat": "close",
"word": "every",
"start": 894.088,
"end": 894.438
},
{
"line": 97,
"beat": "close",
"word": "tool",
"start": 894.438,
"end": 894.725
},
{
"line": 97,
"beat": "close",
"word": "call",
"start": 894.725,
"end": 895.15
},
{
"line": 97,
"beat": "close",
"word": "and",
"start": 895.225,
"end": 895.388
},
{
"line": 97,
"beat": "close",
"word": "every",
"start": 895.388,
"end": 895.7
},
{
"line": 97,
"beat": "close",
"word": "piece",
"start": 895.7,
"end": 895.963
},
{
"line": 97,
"beat": "close",
"word": "of",
"start": 895.963,
"end": 896.05
},
{
"line": 97,
"beat": "close",
"word": "data",
"start": 896.05,
"end": 896.65
},
{
"line": 98,
"beat": "close",
"word": "Sentry",
"start": 897.575,
"end": 897.925
},
{
"line": 98,
"beat": "close",
"word": "on",
"start": 897.963,
"end": 898.075
},
{
"line": 98,
"beat": "close",
"word": "Dam",
"start": 898.075,
"end": 898.7
}
];

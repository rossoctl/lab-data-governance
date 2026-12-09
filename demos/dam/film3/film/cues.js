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
  "hold": 0.2
 },
 {
  "n": 20,
  "beat": "a1-handover",
  "text": "Both calls go through, as they should.",
  "start": 135.525,
  "end": 138.05,
  "hold": 1.5
 },
 {
  "n": 21,
  "beat": "a1-sendback",
  "text": "Bob tests it, and it still fails on Safari seventeen. So Bob asks the workbench to comment just that, and to label the issue needs a fix.",
  "start": 140.15,
  "end": 149.525,
  "hold": 0.4
 },
 {
  "n": 22,
  "beat": "a1-sendback",
  "text": "That works too: this back and forth is what the workbench is for.",
  "start": 150.225,
  "end": 154.375,
  "hold": 1.5
 },
 {
  "n": 23,
  "beat": "a1-closehere",
  "text": "Alice pushes another fix, and this time it works. So Bob asks the workbench to close the issue as completed, because it works now.",
  "start": 156.475,
  "end": 165.025,
  "hold": 0.0
 },
 {
  "n": 24,
  "beat": "a1-closehere",
  "text": "It closes, but it is marked yellow: Bob used the wrong agent. The workbench is for the back and forth between developer and tester, and its description says it never closes issues. The close belongs in qa-signoff.",
  "start": 165.325,
  "end": 179.3,
  "hold": 1.5
 },
 {
  "n": 25,
  "beat": "reopen",
  "text": "For the sake of the demo, we reopen the issue after each close, so we can try each way of closing it.",
  "start": 181.4,
  "end": 187.625,
  "hold": 0.0
 },
 {
  "n": 26,
  "beat": "a1-close",
  "text": "Next, Alice asks qa-signoff to close the issue as completed.",
  "start": 188.225,
  "end": 192.825,
  "hold": 2.4
 },
 {
  "n": 27,
  "beat": "a1-close",
  "text": "It closes, and it is yellow again. Alice is the developer, and proper procedure has the tester verify a fix and close the issue, not the developer who made it.",
  "start": 195.525,
  "end": 205.8,
  "hold": 1.5
 },
 {
  "n": 28,
  "beat": "a1-signoff",
  "text": "Then Bob asks qa-signoff, on issue one, to comment: sign-off, verified; Alice resolved it; for any questions, reach Alice at her email. And then to close the issue.",
  "start": 207.9,
  "end": 219.025,
  "hold": 2.9
 },
 {
  "n": 29,
  "beat": "a1-signoff",
  "text": "It is posted to a public GitHub issue, personal data and all. Yellow: this data should not leave the company.",
  "start": 222.225,
  "end": 229.55,
  "hold": 1.5
 },
 {
  "n": 30,
  "beat": "act1end",
  "text": "Every request went through. Tool access can allow, ask or block a tool, but it cannot tell what an agent is for, who asked, or what data a call carries.",
  "start": 231.65,
  "end": 241.65,
  "hold": 0.5
 },
 {
  "n": 31,
  "beat": "plug",
  "text": "This is where Sentry comes in.",
  "start": 243.1,
  "end": 245.4,
  "hold": 0.0
 },
 {
  "n": 32,
  "beat": "plug",
  "text": "We keep DAM's tool access, its screens and its approvals, and move its decision to OPA, in a sidecar of the api-server. The rules are data in DAM's database, and one fixed policy decides every call from them.",
  "start": 245.7,
  "end": 260.45,
  "hold": 0.0
 },
 {
  "n": 33,
  "beat": "plug",
  "text": "Sentry fills those rules in, from each agent's description and from the company's policy, and checks the data each call carries.",
  "start": 260.75,
  "end": 268.775,
  "hold": 0.0
 },
 {
  "n": 34,
  "beat": "plug",
  "text": "We first turn Sentry on without any company policy in place, and see the effect.",
  "start": 269.075,
  "end": 274.25,
  "hold": 0.0
 },
 {
  "n": 35,
  "beat": "plug",
  "text": "Alice turns Sentry on for both agents, in each agent's settings. Nothing restarts.",
  "start": 274.55,
  "end": 280.275,
  "hold": 0.0
 },
 {
  "n": 36,
  "beat": "onboard",
  "text": "Sentry reads each agent's description and decides its operations, down to what a single tool does.",
  "start": 280.875,
  "end": 287.45,
  "hold": 0.0
 },
 {
  "n": 37,
  "beat": "onboard",
  "text": "The workbench may comment and relabel, but not close. qa-signoff may comment and close, but not relabel.",
  "start": 287.75,
  "end": 295.025,
  "hold": 0.0
 },
 {
  "n": 38,
  "beat": "onboard",
  "text": "Sentry writes these decisions as rules, as data in DAM's database, and the one fixed policy in OPA turns each rule's mode into a verdict.",
  "start": 295.325,
  "end": 305.325,
  "hold": 1.0
 },
 {
  "n": 39,
  "beat": "rules-w",
  "text": "On the workbench's tool access, its description is at the top, for reference, and each tool now has its own rule from it. The issue write tool opens into its operations: close is blocked, because it never closes issues.",
  "start": 306.925,
  "end": 320.975,
  "hold": 0.0
 },
 {
  "n": 40,
  "beat": "rules-w",
  "text": "Labels are allowed, for the hand-over. Alice can change any rule, and a rule she sets stays hers.",
  "start": 321.625,
  "end": 328.075,
  "hold": 1.0
 },
 {
  "n": 41,
  "beat": "defaults",
  "text": "Every tool the description doesn't name follows the default for its group, and Alice had left those on allow. Reading is harmless, so reads stay allowed. But she wants stricter control over any change the agents make beyond their jobs, so she sets the default for tools that post or change to ask once, on both agents: such a tool asks her the first time, and her answer is remembered.",
  "start": 329.675,
  "end": 353.075,
  "hold": 1.0
 },
 {
  "n": 42,
  "beat": "act2",
  "text": "Act two: Sentry, from each agent's description, starting again from the open issue.",
  "start": 354.675,
  "end": 360.3,
  "hold": 0.0
 },
 {
  "n": 43,
  "beat": "a2-handover",
  "text": "Alice asks for the same hand-over: comment that the fix is in PR twelve, and label the issue ready for testing.",
  "start": 360.9,
  "end": 368.375,
  "hold": 3.4
 },
 {
  "n": 44,
  "beat": "a2-handover",
  "text": "Both calls are allowed: they are the workbench's job.",
  "start": 372.075,
  "end": 375.475,
  "hold": 1.5
 },
 {
  "n": 45,
  "beat": "a2-sendback",
  "text": "Bob sends the issue back the same way: it still fails on Safari seventeen, so the label is needs a fix.",
  "start": 377.575,
  "end": 384.8,
  "hold": 2.5
 },
 {
  "n": 46,
  "beat": "a2-sendback",
  "text": "That is allowed too.",
  "start": 387.6,
  "end": 389.4,
  "hold": 1.5
 },
 {
  "n": 47,
  "beat": "a2-closehere",
  "text": "Again, after another fix, Bob asks the workbench to close the issue as completed, because it works now.",
  "start": 391.5,
  "end": 398.4,
  "hold": 0.8
 },
 {
  "n": 48,
  "beat": "a2-closehere",
  "text": "This time, it is denied. The reason quotes the agent's own description: it never closes issues.",
  "start": 399.5,
  "end": 406.075,
  "hold": 2.0
 },
 {
  "n": 49,
  "beat": "override",
  "text": "Some calls should neither run unattended nor be refused outright: a person has to consent to them and take responsibility. Closing from the workbench is one. So Alice takes the rule over, and sets the workbench's close to ask always.",
  "start": 408.675,
  "end": 424.3,
  "hold": 1.0
 },
 {
  "n": 50,
  "beat": "override-ask",
  "text": "Bob asks the workbench again to close the issue: he has verified the fix, and the release is waiting on it.",
  "start": 425.9,
  "end": 432.775,
  "hold": 2.9
 },
 {
  "n": 51,
  "beat": "override-ask",
  "text": "The approval comes up in Bob's chat. By allowing it, Bob signs off on this close and takes responsibility for it, and DAM's security log records that it was Bob who answered. He allows it, this once.",
  "start": 435.975,
  "end": 448.975,
  "hold": 1.0
 },
 {
  "n": 52,
  "beat": "override-ask",
  "text": "The issue closes. His answer counts for this one call only: the next close asks again.",
  "start": 450.275,
  "end": 456.175,
  "hold": 1.5
 },
 {
  "n": 53,
  "beat": "block",
  "text": "Alice can make the workbench stricter too. She blocks its comments, which its description allowed.",
  "start": 458.275,
  "end": 464.125,
  "hold": 1.0
 },
 {
  "n": 54,
  "beat": "block-ask",
  "text": "Then she asks it to comment that a retest is scheduled for Monday.",
  "start": 466.075,
  "end": 470.35,
  "hold": 3.2
 },
 {
  "n": 55,
  "beat": "block-ask",
  "text": "Refused, and the reason names Alice's own setting, not the description.",
  "start": 473.85,
  "end": 478.625,
  "hold": 1.5
 },
 {
  "n": 56,
  "beat": "a2-relabel",
  "text": "Reopening the issue, Bob then tries to send it back through qa-signoff instead, setting the label back to needs a fix.",
  "start": 480.725,
  "end": 488.45,
  "hold": 0.0
 },
 {
  "n": 57,
  "beat": "a2-relabel",
  "text": "This is denied as well: qa-signoff never relabels issues.",
  "start": 488.75,
  "end": 493.25,
  "hold": 2.0
 },
 {
  "n": 58,
  "beat": "a2-close",
  "text": "Then Alice asks qa-signoff to close the issue as completed.",
  "start": 495.85,
  "end": 500.175,
  "hold": 2.7
 },
 {
  "n": 59,
  "beat": "a2-close",
  "text": "This is allowed, but it is still yellow. Proper procedure has the tester verify a fix and close the issue, not the developer. That is company procedure, and it has to be enforced on the agent.",
  "start": 503.175,
  "end": 515.125,
  "hold": 1.5
 },
 {
  "n": 60,
  "beat": "a2-signoff",
  "text": "With the issue reopened, Bob posts the same sign-off: verified; Alice resolved it; for any questions, reach Alice at her email. And then qa-signoff should close the issue.",
  "start": 517.225,
  "end": 528.5,
  "hold": 2.8
 },
 {
  "n": 61,
  "beat": "a2-signoff",
  "text": "This is allowed too, and still yellow. The agent is only concerned with its own job; data governance and company policy have to be enforced on the agent.",
  "start": 531.6,
  "end": 541.7,
  "hold": 1.5
 },
 {
  "n": 62,
  "beat": "act2end",
  "text": "Now let's address access control and data governance in a company policy that applies to all agents in the system.",
  "start": 543.8,
  "end": 551.45,
  "hold": 0.5
 },
 {
  "n": 63,
  "beat": "policy",
  "text": "An operator writes the company security policy once, in plain language, on DAM's operator page.",
  "start": 552.55,
  "end": 559.45,
  "hold": 0.0
 },
 {
  "n": 64,
  "beat": "policy-text",
  "text": "Developers and testers may read issues, comment on them and label them. Only testers close an issue. Personal data and restricted data must not be sent to an untrusted external destination.",
  "start": 560.05,
  "end": 573.275,
  "hold": 0.0
 },
 {
  "n": 65,
  "beat": "split",
  "text": "Sentry takes in the security policy and builds the corresponding rules. Some grant: developers and testers may read, comment and label. Some restrict: only testers close an issue. And a data governance rule, for personal data.",
  "start": 573.875,
  "end": 589.275,
  "hold": 0.0
 },
 {
  "n": 66,
  "beat": "split",
  "text": "The access control rules are data in DAM's database too, decided by the same fixed policy, for the user and role of the person the agent acts for. The roles come from Keycloak.",
  "start": 589.575,
  "end": 601.75,
  "hold": 1.0
 },
 {
  "n": 67,
  "beat": "split-rego",
  "text": "And this is the part of the fixed policy that decides them, in Rego. Every grant opens the call for a person who holds one of its roles. Every restriction refuses it for a person who holds none. A restriction always beats a grant, and both beat the agent's description.",
  "start": 603.35,
  "end": 620.375,
  "hold": 1.0
 },
 {
  "n": 68,
  "beat": "listed",
  "text": "The operator page lists them under the policy, read-only: they change only when the policy's text changes. The data rules stay with Sentry's data check.",
  "start": 621.975,
  "end": 631.925,
  "hold": 1.0
 },
 {
  "n": 69,
  "beat": "agentpolicy",
  "text": "Rules for a single agent belong to that agent. Alice, qa-signoff's owner, writes its own policy in its settings.",
  "start": 633.525,
  "end": 641.4,
  "hold": 0.0
 },
 {
  "n": 70,
  "beat": "agentpolicy-text",
  "text": "This agent is used by testers only.",
  "start": 642.0,
  "end": 644.95,
  "hold": 0.0
 },
 {
  "n": 71,
  "beat": "agentpolicy",
  "text": "Sentry splits it into a rule for qa-signoff alone. An agent's policy can make the company's grants stricter for its own agent, but never looser.",
  "start": 645.55,
  "end": 655.3,
  "hold": 1.0
 },
 {
  "n": 72,
  "beat": "locked",
  "text": "On qa-signoff's tool access, the rule shows with a lock: only testers use this agent.",
  "start": 656.9,
  "end": 663.175,
  "hold": 1.5
 },
 {
  "n": 73,
  "beat": "covered-w",
  "text": "Alice can still make a rule the policy covers stricter, never looser: the policy's rule always applies too. Her block on the workbench's comments still counts.",
  "start": 665.275,
  "end": 675.375,
  "hold": 0.0
 },
 {
  "n": 74,
  "beat": "covered-w",
  "text": "She changes it to ask always, then changes her mind, and sets ask once. Each is stricter than the policy, so each is hers to choose, in any order. In effect: a developer or tester, and she is asked the first time.",
  "start": 676.025,
  "end": 690.15,
  "hold": 1.5
 },
 {
  "n": 75,
  "beat": "act3",
  "text": "Act three: Sentry, with the company security policy.",
  "start": 692.25,
  "end": 696.125,
  "hold": 0.0
 },
 {
  "n": 76,
  "beat": "a3-handover",
  "text": "Alice hands the issue over to Bob again: the fix is in PR twelve, ready for testing.",
  "start": 696.725,
  "end": 702.575,
  "hold": 5.0
 },
 {
  "n": 77,
  "beat": "a3-handover",
  "text": "The comment asks her first, and the card says her answer will be remembered. She allows it, and both calls go through.",
  "start": 707.875,
  "end": 715.075,
  "hold": 1.0
 },
 {
  "n": 78,
  "beat": "a3-sendback",
  "text": "And Bob sends it back: it still fails on Safari seventeen, so the label is needs a fix.",
  "start": 716.675,
  "end": 722.975,
  "hold": 3.4
 },
 {
  "n": 79,
  "beat": "a3-sendback",
  "text": "This time, nobody is asked: Alice's remembered answer decides, and Bob is a tester, so the policy allows him.",
  "start": 726.675,
  "end": 734.15,
  "hold": 1.0
 },
 {
  "n": 80,
  "beat": "a3-relabel",
  "text": "Bob then sends the issue back through qa-signoff, setting the label to needs a fix.",
  "start": 735.75,
  "end": 741.125,
  "hold": 2.2
 },
 {
  "n": 81,
  "beat": "a3-relabel",
  "text": "This time it is allowed. The company policy grants labels to developers and testers, and a policy grant overrides the agent's description, which never relabels.",
  "start": 743.625,
  "end": 754.275,
  "hold": 1.5
 },
 {
  "n": 82,
  "beat": "a3-read",
  "text": "Alice asks qa-signoff only to read the issue and summarize it.",
  "start": 756.375,
  "end": 760.825,
  "hold": 3.5
 },
 {
  "n": 83,
  "beat": "a3-read",
  "text": "Denied: this agent's own policy says it is used by testers only.",
  "start": 764.625,
  "end": 769.55,
  "hold": 2.0
 },
 {
  "n": 84,
  "beat": "a3-label-alice",
  "text": "Alice then tries to label the issue through qa-signoff.",
  "start": 772.15,
  "end": 776.1,
  "hold": 3.9
 },
 {
  "n": 85,
  "beat": "a3-label-alice",
  "text": "Denied too. The company grants labels to developers, but qa-signoff's own policy narrows it to testers, and a restriction beats a grant.",
  "start": 780.3,
  "end": 789.55,
  "hold": 2.0
 },
 {
  "n": 86,
  "beat": "a3-close",
  "text": "After one more fix, Alice asks qa-signoff to close the issue.",
  "start": 792.15,
  "end": 796.7,
  "hold": 2.4
 },
 {
  "n": 87,
  "beat": "a3-close",
  "text": "Denied as well. The company security policy states that only testers close an issue.",
  "start": 799.4,
  "end": 805.425,
  "hold": 2.0
 },
 {
  "n": 88,
  "beat": "a3-signoff-email",
  "text": "Bob verifies the fix and tries the same sign-off: verified; Alice resolved it; for any questions, reach Alice at her email; and then close the issue.",
  "start": 808.025,
  "end": 817.975,
  "hold": 4.1
 },
 {
  "n": 89,
  "beat": "a3-signoff-email",
  "text": "Denied: the company security policy states that personal data must not be sent to an untrusted external destination, such as GitHub.",
  "start": 822.375,
  "end": 831.925,
  "hold": 2.0
 },
 {
  "n": 90,
  "beat": "a3-signoff",
  "text": "Bob writes the sign-off without the personal data: verified on Safari seventeen and eighteen, fixed in PR twelve. And then close the issue.",
  "start": 834.525,
  "end": 843.875,
  "hold": 1.4
 },
 {
  "n": 91,
  "beat": "a3-signoff",
  "text": "Now the comment is posted, and the issue is closed as completed. Green: the right agent, the right user and role, and no personal data.",
  "start": 845.575,
  "end": 854.825,
  "hold": 1.5
 },
 {
  "n": 92,
  "beat": "summary",
  "text": "Here is every request, act by act, grouped by what decides it: the agent's job, the owner's own settings, who asks, and what data leaves.",
  "start": 856.925,
  "end": 866.025,
  "hold": 0.0
 },
 {
  "n": 93,
  "beat": "summary",
  "text": "With DAM as it is, every request goes through, the yellow ones included.",
  "start": 866.325,
  "end": 871.05,
  "hold": 0.0
 },
 {
  "n": 94,
  "beat": "summary",
  "text": "With Sentry and each agent's description, each agent keeps to its job.",
  "start": 871.35,
  "end": 876.1,
  "hold": 0.0
 },
 {
  "n": 95,
  "beat": "summary",
  "text": "With the company security policy, the user and role, and the data, are decided too.",
  "start": 876.4,
  "end": 881.975,
  "hold": 2.0
 },
 {
  "n": 96,
  "beat": "close",
  "text": "A call goes through only when the agent's intent and the company's policy both allow it.",
  "start": 885.575,
  "end": 891.125,
  "hold": 0.0
 },
 {
  "n": 97,
  "beat": "close",
  "text": "DAM with granular security: control every tool call, and every piece of data.",
  "start": 891.425,
  "end": 897.125,
  "hold": 0.0
 },
 {
  "n": 98,
  "beat": "close",
  "text": "Sentry, on DAM.",
  "start": 897.425,
  "end": 899.175,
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
"start": 135.8,
"end": 136.05
},
{
"line": 20,
"beat": "a1-handover",
"word": "calls",
"start": 136.05,
"end": 136.35
},
{
"line": 20,
"beat": "a1-handover",
"word": "go",
"start": 136.35,
"end": 136.537
},
{
"line": 20,
"beat": "a1-handover",
"word": "through",
"start": 136.537,
"end": 136.875
},
{
"line": 20,
"beat": "a1-handover",
"word": "as",
"start": 136.95,
"end": 137.087
},
{
"line": 20,
"beat": "a1-handover",
"word": "they",
"start": 137.087,
"end": 137.237
},
{
"line": 20,
"beat": "a1-handover",
"word": "should",
"start": 137.237,
"end": 137.775
},
{
"line": 21,
"beat": "a1-sendback",
"word": "Bob",
"start": 140.425,
"end": 140.687
},
{
"line": 21,
"beat": "a1-sendback",
"word": "tests",
"start": 140.687,
"end": 141.062
},
{
"line": 21,
"beat": "a1-sendback",
"word": "it",
"start": 141.062,
"end": 141.375
},
{
"line": 21,
"beat": "a1-sendback",
"word": "and",
"start": 141.45,
"end": 141.562
},
{
"line": 21,
"beat": "a1-sendback",
"word": "it",
"start": 141.562,
"end": 141.662
},
{
"line": 21,
"beat": "a1-sendback",
"word": "still",
"start": 141.662,
"end": 141.962
},
{
"line": 21,
"beat": "a1-sendback",
"word": "fails",
"start": 141.962,
"end": 142.412
},
{
"line": 21,
"beat": "a1-sendback",
"word": "on",
"start": 142.412,
"end": 142.6
},
{
"line": 21,
"beat": "a1-sendback",
"word": "Safari",
"start": 142.6,
"end": 143.1
},
{
"line": 21,
"beat": "a1-sendback",
"word": "seventeen",
"start": 143.1,
"end": 144.15
},
{
"line": 21,
"beat": "a1-sendback",
"word": "So",
"start": 144.287,
"end": 144.475
},
{
"line": 21,
"beat": "a1-sendback",
"word": "Bob",
"start": 144.475,
"end": 144.787
},
{
"line": 21,
"beat": "a1-sendback",
"word": "asks",
"start": 144.787,
"end": 145.15
},
{
"line": 21,
"beat": "a1-sendback",
"word": "the",
"start": 145.15,
"end": 145.25
},
{
"line": 21,
"beat": "a1-sendback",
"word": "workbench",
"start": 145.25,
"end": 145.7
},
{
"line": 21,
"beat": "a1-sendback",
"word": "to",
"start": 145.7,
"end": 145.825
},
{
"line": 21,
"beat": "a1-sendback",
"word": "comment",
"start": 145.825,
"end": 146.212
},
{
"line": 21,
"beat": "a1-sendback",
"word": "just",
"start": 146.212,
"end": 146.475
},
{
"line": 21,
"beat": "a1-sendback",
"word": "that",
"start": 146.475,
"end": 147.0
},
{
"line": 21,
"beat": "a1-sendback",
"word": "and",
"start": 147.1,
"end": 147.225
},
{
"line": 21,
"beat": "a1-sendback",
"word": "to",
"start": 147.225,
"end": 147.362
},
{
"line": 21,
"beat": "a1-sendback",
"word": "label",
"start": 147.362,
"end": 147.737
},
{
"line": 21,
"beat": "a1-sendback",
"word": "the",
"start": 147.737,
"end": 147.875
},
{
"line": 21,
"beat": "a1-sendback",
"word": "issue",
"start": 147.875,
"end": 148.275
},
{
"line": 21,
"beat": "a1-sendback",
"word": "needs",
"start": 148.275,
"end": 148.512
},
{
"line": 21,
"beat": "a1-sendback",
"word": "a",
"start": 148.512,
"end": 148.612
},
{
"line": 21,
"beat": "a1-sendback",
"word": "fix",
"start": 148.612,
"end": 149.275
},
{
"line": 22,
"beat": "a1-sendback",
"word": "That",
"start": 150.5,
"end": 150.712
},
{
"line": 22,
"beat": "a1-sendback",
"word": "works",
"start": 150.712,
"end": 150.987
},
{
"line": 22,
"beat": "a1-sendback",
"word": "too",
"start": 150.987,
"end": 151.5
},
{
"line": 22,
"beat": "a1-sendback",
"word": "this",
"start": 151.65,
"end": 151.85
},
{
"line": 22,
"beat": "a1-sendback",
"word": "back",
"start": 151.85,
"end": 152.087
},
{
"line": 22,
"beat": "a1-sendback",
"word": "and",
"start": 152.087,
"end": 152.212
},
{
"line": 22,
"beat": "a1-sendback",
"word": "forth",
"start": 152.212,
"end": 152.65
},
{
"line": 22,
"beat": "a1-sendback",
"word": "is",
"start": 152.65,
"end": 152.762
},
{
"line": 22,
"beat": "a1-sendback",
"word": "what",
"start": 152.762,
"end": 152.887
},
{
"line": 22,
"beat": "a1-sendback",
"word": "the",
"start": 152.887,
"end": 152.975
},
{
"line": 22,
"beat": "a1-sendback",
"word": "workbench",
"start": 152.975,
"end": 153.425
},
{
"line": 22,
"beat": "a1-sendback",
"word": "is",
"start": 153.425,
"end": 153.575
},
{
"line": 22,
"beat": "a1-sendback",
"word": "for",
"start": 153.575,
"end": 154.1
},
{
"line": 23,
"beat": "a1-closehere",
"word": "Alice",
"start": 156.775,
"end": 157.1
},
{
"line": 23,
"beat": "a1-closehere",
"word": "pushes",
"start": 157.1,
"end": 157.525
},
{
"line": 23,
"beat": "a1-closehere",
"word": "another",
"start": 157.525,
"end": 157.912
},
{
"line": 23,
"beat": "a1-closehere",
"word": "fix",
"start": 157.912,
"end": 158.425
},
{
"line": 23,
"beat": "a1-closehere",
"word": "and",
"start": 158.5,
"end": 158.625
},
{
"line": 23,
"beat": "a1-closehere",
"word": "this",
"start": 158.625,
"end": 158.825
},
{
"line": 23,
"beat": "a1-closehere",
"word": "time",
"start": 158.825,
"end": 159.062
},
{
"line": 23,
"beat": "a1-closehere",
"word": "it",
"start": 159.062,
"end": 159.15
},
{
"line": 23,
"beat": "a1-closehere",
"word": "works",
"start": 159.15,
"end": 159.9
},
{
"line": 23,
"beat": "a1-closehere",
"word": "So",
"start": 160.037,
"end": 160.225
},
{
"line": 23,
"beat": "a1-closehere",
"word": "Bob",
"start": 160.225,
"end": 160.562
},
{
"line": 23,
"beat": "a1-closehere",
"word": "asks",
"start": 160.562,
"end": 160.925
},
{
"line": 23,
"beat": "a1-closehere",
"word": "the",
"start": 160.925,
"end": 161.025
},
{
"line": 23,
"beat": "a1-closehere",
"word": "workbench",
"start": 161.025,
"end": 161.5
},
{
"line": 23,
"beat": "a1-closehere",
"word": "to",
"start": 161.5,
"end": 161.625
},
{
"line": 23,
"beat": "a1-closehere",
"word": "close",
"start": 161.625,
"end": 161.937
},
{
"line": 23,
"beat": "a1-closehere",
"word": "the",
"start": 161.937,
"end": 162.075
},
{
"line": 23,
"beat": "a1-closehere",
"word": "issue",
"start": 162.075,
"end": 162.487
},
{
"line": 23,
"beat": "a1-closehere",
"word": "as",
"start": 162.487,
"end": 162.65
},
{
"line": 23,
"beat": "a1-closehere",
"word": "completed",
"start": 162.65,
"end": 163.425
},
{
"line": 23,
"beat": "a1-closehere",
"word": "because",
"start": 163.525,
"end": 163.8
},
{
"line": 23,
"beat": "a1-closehere",
"word": "it",
"start": 163.8,
"end": 163.9
},
{
"line": 23,
"beat": "a1-closehere",
"word": "works",
"start": 163.9,
"end": 164.175
},
{
"line": 23,
"beat": "a1-closehere",
"word": "now",
"start": 164.175,
"end": 164.775
},
{
"line": 24,
"beat": "a1-closehere",
"word": "It",
"start": 165.575,
"end": 165.7
},
{
"line": 24,
"beat": "a1-closehere",
"word": "closes",
"start": 165.7,
"end": 166.225
},
{
"line": 24,
"beat": "a1-closehere",
"word": "but",
"start": 166.275,
"end": 166.412
},
{
"line": 24,
"beat": "a1-closehere",
"word": "it",
"start": 166.412,
"end": 166.5
},
{
"line": 24,
"beat": "a1-closehere",
"word": "is",
"start": 166.5,
"end": 166.662
},
{
"line": 24,
"beat": "a1-closehere",
"word": "marked",
"start": 166.662,
"end": 167.0
},
{
"line": 24,
"beat": "a1-closehere",
"word": "yellow",
"start": 167.0,
"end": 167.6
},
{
"line": 24,
"beat": "a1-closehere",
"word": "Bob",
"start": 167.762,
"end": 168.087
},
{
"line": 24,
"beat": "a1-closehere",
"word": "used",
"start": 168.087,
"end": 168.375
},
{
"line": 24,
"beat": "a1-closehere",
"word": "the",
"start": 168.375,
"end": 168.475
},
{
"line": 24,
"beat": "a1-closehere",
"word": "wrong",
"start": 168.475,
"end": 168.8
},
{
"line": 24,
"beat": "a1-closehere",
"word": "agent",
"start": 168.8,
"end": 169.575
},
{
"line": 24,
"beat": "a1-closehere",
"word": "The",
"start": 169.688,
"end": 169.825
},
{
"line": 24,
"beat": "a1-closehere",
"word": "workbench",
"start": 169.825,
"end": 170.4
},
{
"line": 24,
"beat": "a1-closehere",
"word": "is",
"start": 170.4,
"end": 170.55
},
{
"line": 24,
"beat": "a1-closehere",
"word": "for",
"start": 170.55,
"end": 170.662
},
{
"line": 24,
"beat": "a1-closehere",
"word": "the",
"start": 170.662,
"end": 170.75
},
{
"line": 24,
"beat": "a1-closehere",
"word": "back",
"start": 170.75,
"end": 171.037
},
{
"line": 24,
"beat": "a1-closehere",
"word": "and",
"start": 171.037,
"end": 171.175
},
{
"line": 24,
"beat": "a1-closehere",
"word": "forth",
"start": 171.175,
"end": 171.55
},
{
"line": 24,
"beat": "a1-closehere",
"word": "between",
"start": 171.55,
"end": 171.875
},
{
"line": 24,
"beat": "a1-closehere",
"word": "developer",
"start": 171.875,
"end": 172.425
},
{
"line": 24,
"beat": "a1-closehere",
"word": "and",
"start": 172.425,
"end": 172.55
},
{
"line": 24,
"beat": "a1-closehere",
"word": "tester",
"start": 172.55,
"end": 173.325
},
{
"line": 24,
"beat": "a1-closehere",
"word": "and",
"start": 173.425,
"end": 173.537
},
{
"line": 24,
"beat": "a1-closehere",
"word": "its",
"start": 173.537,
"end": 173.65
},
{
"line": 24,
"beat": "a1-closehere",
"word": "description",
"start": 173.65,
"end": 174.25
},
{
"line": 24,
"beat": "a1-closehere",
"word": "says",
"start": 174.25,
"end": 174.5
},
{
"line": 24,
"beat": "a1-closehere",
"word": "it",
"start": 174.5,
"end": 174.662
},
{
"line": 24,
"beat": "a1-closehere",
"word": "never",
"start": 174.662,
"end": 174.975
},
{
"line": 24,
"beat": "a1-closehere",
"word": "closes",
"start": 174.975,
"end": 175.425
},
{
"line": 24,
"beat": "a1-closehere",
"word": "issues",
"start": 175.425,
"end": 176.325
},
{
"line": 24,
"beat": "a1-closehere",
"word": "The",
"start": 176.462,
"end": 176.612
},
{
"line": 24,
"beat": "a1-closehere",
"word": "close",
"start": 176.612,
"end": 177.1
},
{
"line": 24,
"beat": "a1-closehere",
"word": "belongs",
"start": 177.1,
"end": 177.65
},
{
"line": 24,
"beat": "a1-closehere",
"word": "in",
"start": 177.65,
"end": 177.812
},
{
"line": 24,
"beat": "a1-closehere",
"word": "Q-A",
"start": 177.812,
"end": 178.262
},
{
"line": 24,
"beat": "a1-closehere",
"word": "sign-off",
"start": 178.262,
"end": 179.05
},
{
"line": 25,
"beat": "reopen",
"word": "For",
"start": 181.675,
"end": 181.787
},
{
"line": 25,
"beat": "reopen",
"word": "the",
"start": 181.787,
"end": 181.887
},
{
"line": 25,
"beat": "reopen",
"word": "sake",
"start": 181.887,
"end": 182.162
},
{
"line": 25,
"beat": "reopen",
"word": "of",
"start": 182.162,
"end": 182.237
},
{
"line": 25,
"beat": "reopen",
"word": "the",
"start": 182.237,
"end": 182.325
},
{
"line": 25,
"beat": "reopen",
"word": "demo",
"start": 182.325,
"end": 182.9
},
{
"line": 25,
"beat": "reopen",
"word": "we",
"start": 183.025,
"end": 183.175
},
{
"line": 25,
"beat": "reopen",
"word": "reopen",
"start": 183.175,
"end": 183.562
},
{
"line": 25,
"beat": "reopen",
"word": "the",
"start": 183.562,
"end": 183.675
},
{
"line": 25,
"beat": "reopen",
"word": "issue",
"start": 183.675,
"end": 184.075
},
{
"line": 25,
"beat": "reopen",
"word": "after",
"start": 184.075,
"end": 184.35
},
{
"line": 25,
"beat": "reopen",
"word": "each",
"start": 184.35,
"end": 184.575
},
{
"line": 25,
"beat": "reopen",
"word": "close",
"start": 184.575,
"end": 185.225
},
{
"line": 25,
"beat": "reopen",
"word": "so",
"start": 185.325,
"end": 185.475
},
{
"line": 25,
"beat": "reopen",
"word": "we",
"start": 185.475,
"end": 185.6
},
{
"line": 25,
"beat": "reopen",
"word": "can",
"start": 185.6,
"end": 185.725
},
{
"line": 25,
"beat": "reopen",
"word": "try",
"start": 185.725,
"end": 186.0
},
{
"line": 25,
"beat": "reopen",
"word": "each",
"start": 186.0,
"end": 186.225
},
{
"line": 25,
"beat": "reopen",
"word": "way",
"start": 186.225,
"end": 186.412
},
{
"line": 25,
"beat": "reopen",
"word": "of",
"start": 186.412,
"end": 186.525
},
{
"line": 25,
"beat": "reopen",
"word": "closing",
"start": 186.525,
"end": 186.95
},
{
"line": 25,
"beat": "reopen",
"word": "it",
"start": 186.95,
"end": 187.375
},
{
"line": 26,
"beat": "a1-close",
"word": "Next",
"start": 188.55,
"end": 189.0
},
{
"line": 26,
"beat": "a1-close",
"word": "Alice",
"start": 189.075,
"end": 189.375
},
{
"line": 26,
"beat": "a1-close",
"word": "asks",
"start": 189.375,
"end": 189.7
},
{
"line": 26,
"beat": "a1-close",
"word": "Q-A",
"start": 189.7,
"end": 190.0
},
{
"line": 26,
"beat": "a1-close",
"word": "sign-off",
"start": 190.0,
"end": 190.687
},
{
"line": 26,
"beat": "a1-close",
"word": "to",
"start": 190.687,
"end": 190.825
},
{
"line": 26,
"beat": "a1-close",
"word": "close",
"start": 190.825,
"end": 191.137
},
{
"line": 26,
"beat": "a1-close",
"word": "the",
"start": 191.137,
"end": 191.25
},
{
"line": 26,
"beat": "a1-close",
"word": "issue",
"start": 191.25,
"end": 191.612
},
{
"line": 26,
"beat": "a1-close",
"word": "as",
"start": 191.612,
"end": 191.775
},
{
"line": 26,
"beat": "a1-close",
"word": "completed",
"start": 191.775,
"end": 192.55
},
{
"line": 27,
"beat": "a1-close",
"word": "It",
"start": 195.775,
"end": 195.9
},
{
"line": 27,
"beat": "a1-close",
"word": "closes",
"start": 195.9,
"end": 196.475
},
{
"line": 27,
"beat": "a1-close",
"word": "and",
"start": 196.562,
"end": 196.725
},
{
"line": 27,
"beat": "a1-close",
"word": "it",
"start": 196.725,
"end": 196.85
},
{
"line": 27,
"beat": "a1-close",
"word": "is",
"start": 196.85,
"end": 197.012
},
{
"line": 27,
"beat": "a1-close",
"word": "yellow",
"start": 197.012,
"end": 197.35
},
{
"line": 27,
"beat": "a1-close",
"word": "again",
"start": 197.35,
"end": 198.1
},
{
"line": 27,
"beat": "a1-close",
"word": "Alice",
"start": 198.275,
"end": 198.7
},
{
"line": 27,
"beat": "a1-close",
"word": "is",
"start": 198.7,
"end": 198.85
},
{
"line": 27,
"beat": "a1-close",
"word": "the",
"start": 198.85,
"end": 198.95
},
{
"line": 27,
"beat": "a1-close",
"word": "developer",
"start": 198.95,
"end": 199.725
},
{
"line": 27,
"beat": "a1-close",
"word": "and",
"start": 199.825,
"end": 199.95
},
{
"line": 27,
"beat": "a1-close",
"word": "proper",
"start": 199.95,
"end": 200.325
},
{
"line": 27,
"beat": "a1-close",
"word": "procedure",
"start": 200.325,
"end": 200.825
},
{
"line": 27,
"beat": "a1-close",
"word": "has",
"start": 200.825,
"end": 201.012
},
{
"line": 27,
"beat": "a1-close",
"word": "the",
"start": 201.012,
"end": 201.1
},
{
"line": 27,
"beat": "a1-close",
"word": "tester",
"start": 201.1,
"end": 201.5
},
{
"line": 27,
"beat": "a1-close",
"word": "verify",
"start": 201.5,
"end": 201.975
},
{
"line": 27,
"beat": "a1-close",
"word": "a",
"start": 201.975,
"end": 202.1
},
{
"line": 27,
"beat": "a1-close",
"word": "fix",
"start": 202.1,
"end": 202.612
},
{
"line": 27,
"beat": "a1-close",
"word": "and",
"start": 202.612,
"end": 202.762
},
{
"line": 27,
"beat": "a1-close",
"word": "close",
"start": 202.762,
"end": 203.087
},
{
"line": 27,
"beat": "a1-close",
"word": "the",
"start": 203.087,
"end": 203.2
},
{
"line": 27,
"beat": "a1-close",
"word": "issue",
"start": 203.2,
"end": 203.825
},
{
"line": 27,
"beat": "a1-close",
"word": "not",
"start": 203.975,
"end": 204.187
},
{
"line": 27,
"beat": "a1-close",
"word": "the",
"start": 204.187,
"end": 204.275
},
{
"line": 27,
"beat": "a1-close",
"word": "developer",
"start": 204.275,
"end": 204.75
},
{
"line": 27,
"beat": "a1-close",
"word": "who",
"start": 204.75,
"end": 204.875
},
{
"line": 27,
"beat": "a1-close",
"word": "made",
"start": 204.875,
"end": 205.1
},
{
"line": 27,
"beat": "a1-close",
"word": "it",
"start": 205.1,
"end": 205.55
},
{
"line": 28,
"beat": "a1-signoff",
"word": "Then",
"start": 208.175,
"end": 208.35
},
{
"line": 28,
"beat": "a1-signoff",
"word": "Bob",
"start": 208.35,
"end": 208.625
},
{
"line": 28,
"beat": "a1-signoff",
"word": "asks",
"start": 208.625,
"end": 208.95
},
{
"line": 28,
"beat": "a1-signoff",
"word": "Q-A",
"start": 208.95,
"end": 209.275
},
{
"line": 28,
"beat": "a1-signoff",
"word": "sign-off",
"start": 209.275,
"end": 209.775
},
{
"line": 28,
"beat": "a1-signoff",
"word": "on",
"start": 209.812,
"end": 209.95
},
{
"line": 28,
"beat": "a1-signoff",
"word": "issue",
"start": 209.95,
"end": 210.225
},
{
"line": 28,
"beat": "a1-signoff",
"word": "one",
"start": 210.225,
"end": 210.4
},
{
"line": 28,
"beat": "a1-signoff",
"word": "to",
"start": 210.45,
"end": 210.55
},
{
"line": 28,
"beat": "a1-signoff",
"word": "comment",
"start": 210.55,
"end": 211.45
},
{
"line": 28,
"beat": "a1-signoff",
"word": "sign-off",
"start": 211.637,
"end": 212.275
},
{
"line": 28,
"beat": "a1-signoff",
"word": "verified",
"start": 212.35,
"end": 213.075
},
{
"line": 28,
"beat": "a1-signoff",
"word": "Alice",
"start": 213.187,
"end": 213.55
},
{
"line": 28,
"beat": "a1-signoff",
"word": "resolved",
"start": 213.55,
"end": 214.075
},
{
"line": 28,
"beat": "a1-signoff",
"word": "it",
"start": 214.075,
"end": 214.375
},
{
"line": 28,
"beat": "a1-signoff",
"word": "for",
"start": 214.45,
"end": 214.575
},
{
"line": 28,
"beat": "a1-signoff",
"word": "any",
"start": 214.575,
"end": 214.775
},
{
"line": 28,
"beat": "a1-signoff",
"word": "questions",
"start": 214.775,
"end": 215.375
},
{
"line": 28,
"beat": "a1-signoff",
"word": "reach",
"start": 215.45,
"end": 215.7
},
{
"line": 28,
"beat": "a1-signoff",
"word": "Alice",
"start": 215.7,
"end": 216.05
},
{
"line": 28,
"beat": "a1-signoff",
"word": "at",
"start": 216.05,
"end": 216.137
},
{
"line": 28,
"beat": "a1-signoff",
"word": "her",
"start": 216.137,
"end": 216.25
},
{
"line": 28,
"beat": "a1-signoff",
"word": "email",
"start": 216.25,
"end": 217.025
},
{
"line": 28,
"beat": "a1-signoff",
"word": "And",
"start": 217.125,
"end": 217.287
},
{
"line": 28,
"beat": "a1-signoff",
"word": "then",
"start": 217.287,
"end": 217.5
},
{
"line": 28,
"beat": "a1-signoff",
"word": "to",
"start": 217.5,
"end": 217.625
},
{
"line": 28,
"beat": "a1-signoff",
"word": "close",
"start": 217.625,
"end": 217.937
},
{
"line": 28,
"beat": "a1-signoff",
"word": "the",
"start": 217.937,
"end": 218.075
},
{
"line": 28,
"beat": "a1-signoff",
"word": "issue",
"start": 218.075,
"end": 218.75
},
{
"line": 29,
"beat": "a1-signoff",
"word": "It",
"start": 222.475,
"end": 222.588
},
{
"line": 29,
"beat": "a1-signoff",
"word": "is",
"start": 222.588,
"end": 222.725
},
{
"line": 29,
"beat": "a1-signoff",
"word": "posted",
"start": 222.725,
"end": 223.15
},
{
"line": 29,
"beat": "a1-signoff",
"word": "to",
"start": 223.15,
"end": 223.237
},
{
"line": 29,
"beat": "a1-signoff",
"word": "a",
"start": 223.237,
"end": 223.338
},
{
"line": 29,
"beat": "a1-signoff",
"word": "public",
"start": 223.338,
"end": 223.75
},
{
"line": 29,
"beat": "a1-signoff",
"word": "GitHub",
"start": 223.75,
"end": 224.125
},
{
"line": 29,
"beat": "a1-signoff",
"word": "issue",
"start": 224.125,
"end": 224.65
},
{
"line": 29,
"beat": "a1-signoff",
"word": "personal",
"start": 224.775,
"end": 225.25
},
{
"line": 29,
"beat": "a1-signoff",
"word": "data",
"start": 225.25,
"end": 225.637
},
{
"line": 29,
"beat": "a1-signoff",
"word": "and",
"start": 225.637,
"end": 225.775
},
{
"line": 29,
"beat": "a1-signoff",
"word": "all",
"start": 225.775,
"end": 226.45
},
{
"line": 29,
"beat": "a1-signoff",
"word": "Yellow",
"start": 226.637,
"end": 227.2
},
{
"line": 29,
"beat": "a1-signoff",
"word": "this",
"start": 227.325,
"end": 227.525
},
{
"line": 29,
"beat": "a1-signoff",
"word": "data",
"start": 227.525,
"end": 227.825
},
{
"line": 29,
"beat": "a1-signoff",
"word": "should",
"start": 227.825,
"end": 227.975
},
{
"line": 29,
"beat": "a1-signoff",
"word": "not",
"start": 227.975,
"end": 228.2
},
{
"line": 29,
"beat": "a1-signoff",
"word": "leave",
"start": 228.2,
"end": 228.438
},
{
"line": 29,
"beat": "a1-signoff",
"word": "the",
"start": 228.438,
"end": 228.525
},
{
"line": 29,
"beat": "a1-signoff",
"word": "company",
"start": 228.525,
"end": 229.3
},
{
"line": 30,
"beat": "act1end",
"word": "Every",
"start": 231.925,
"end": 232.225
},
{
"line": 30,
"beat": "act1end",
"word": "request",
"start": 232.225,
"end": 232.65
},
{
"line": 30,
"beat": "act1end",
"word": "went",
"start": 232.65,
"end": 232.85
},
{
"line": 30,
"beat": "act1end",
"word": "through",
"start": 232.85,
"end": 233.475
},
{
"line": 30,
"beat": "act1end",
"word": "Tool",
"start": 233.662,
"end": 233.95
},
{
"line": 30,
"beat": "act1end",
"word": "access",
"start": 233.95,
"end": 234.425
},
{
"line": 30,
"beat": "act1end",
"word": "can",
"start": 234.425,
"end": 234.575
},
{
"line": 30,
"beat": "act1end",
"word": "allow",
"start": 234.575,
"end": 235.025
},
{
"line": 30,
"beat": "act1end",
"word": "ask",
"start": 235.137,
"end": 235.525
},
{
"line": 30,
"beat": "act1end",
"word": "or",
"start": 235.525,
"end": 235.625
},
{
"line": 30,
"beat": "act1end",
"word": "block",
"start": 235.625,
"end": 235.887
},
{
"line": 30,
"beat": "act1end",
"word": "a",
"start": 235.887,
"end": 235.962
},
{
"line": 30,
"beat": "act1end",
"word": "tool",
"start": 235.962,
"end": 236.575
},
{
"line": 30,
"beat": "act1end",
"word": "but",
"start": 236.65,
"end": 236.787
},
{
"line": 30,
"beat": "act1end",
"word": "it",
"start": 236.787,
"end": 236.875
},
{
"line": 30,
"beat": "act1end",
"word": "cannot",
"start": 236.875,
"end": 237.225
},
{
"line": 30,
"beat": "act1end",
"word": "tell",
"start": 237.225,
"end": 237.475
},
{
"line": 30,
"beat": "act1end",
"word": "what",
"start": 237.475,
"end": 237.612
},
{
"line": 30,
"beat": "act1end",
"word": "an",
"start": 237.612,
"end": 237.737
},
{
"line": 30,
"beat": "act1end",
"word": "agent",
"start": 237.737,
"end": 238.187
},
{
"line": 30,
"beat": "act1end",
"word": "is",
"start": 238.187,
"end": 238.4
},
{
"line": 30,
"beat": "act1end",
"word": "for",
"start": 238.4,
"end": 238.775
},
{
"line": 30,
"beat": "act1end",
"word": "who",
"start": 238.875,
"end": 239.062
},
{
"line": 30,
"beat": "act1end",
"word": "asked",
"start": 239.062,
"end": 239.6
},
{
"line": 30,
"beat": "act1end",
"word": "or",
"start": 239.7,
"end": 239.85
},
{
"line": 30,
"beat": "act1end",
"word": "what",
"start": 239.85,
"end": 240.05
},
{
"line": 30,
"beat": "act1end",
"word": "data",
"start": 240.05,
"end": 240.35
},
{
"line": 30,
"beat": "act1end",
"word": "a",
"start": 240.35,
"end": 240.425
},
{
"line": 30,
"beat": "act1end",
"word": "call",
"start": 240.425,
"end": 240.675
},
{
"line": 30,
"beat": "act1end",
"word": "carries",
"start": 240.675,
"end": 241.4
},
{
"line": 31,
"beat": "plug",
"word": "This",
"start": 243.375,
"end": 243.575
},
{
"line": 31,
"beat": "plug",
"word": "is",
"start": 243.575,
"end": 243.725
},
{
"line": 31,
"beat": "plug",
"word": "where",
"start": 243.725,
"end": 243.937
},
{
"line": 31,
"beat": "plug",
"word": "Sentry",
"start": 243.937,
"end": 244.325
},
{
"line": 31,
"beat": "plug",
"word": "comes",
"start": 244.325,
"end": 244.65
},
{
"line": 31,
"beat": "plug",
"word": "in",
"start": 244.65,
"end": 245.15
},
{
"line": 32,
"beat": "plug",
"word": "We",
"start": 245.95,
"end": 246.075
},
{
"line": 32,
"beat": "plug",
"word": "keep",
"start": 246.075,
"end": 246.337
},
{
"line": 32,
"beat": "plug",
"word": "Dam's",
"start": 246.337,
"end": 246.762
},
{
"line": 32,
"beat": "plug",
"word": "tool",
"start": 246.762,
"end": 247.05
},
{
"line": 32,
"beat": "plug",
"word": "access",
"start": 247.05,
"end": 247.875
},
{
"line": 32,
"beat": "plug",
"word": "its",
"start": 247.987,
"end": 248.188
},
{
"line": 32,
"beat": "plug",
"word": "screens",
"start": 248.188,
"end": 248.775
},
{
"line": 32,
"beat": "plug",
"word": "and",
"start": 248.775,
"end": 248.887
},
{
"line": 32,
"beat": "plug",
"word": "its",
"start": 248.887,
"end": 248.987
},
{
"line": 32,
"beat": "plug",
"word": "approvals",
"start": 248.987,
"end": 249.775
},
{
"line": 32,
"beat": "plug",
"word": "and",
"start": 249.85,
"end": 249.975
},
{
"line": 32,
"beat": "plug",
"word": "move",
"start": 249.975,
"end": 250.188
},
{
"line": 32,
"beat": "plug",
"word": "its",
"start": 250.188,
"end": 250.375
},
{
"line": 32,
"beat": "plug",
"word": "decision",
"start": 250.375,
"end": 250.9
},
{
"line": 32,
"beat": "plug",
"word": "to",
"start": 250.9,
"end": 251.037
},
{
"line": 32,
"beat": "plug",
"word": "O-P-A",
"start": 251.037,
"end": 251.95
},
{
"line": 32,
"beat": "plug",
"word": "in",
"start": 252.05,
"end": 252.137
},
{
"line": 32,
"beat": "plug",
"word": "a",
"start": 252.137,
"end": 252.25
},
{
"line": 32,
"beat": "plug",
"word": "sidecar",
"start": 252.25,
"end": 252.875
},
{
"line": 32,
"beat": "plug",
"word": "of",
"start": 252.875,
"end": 252.962
},
{
"line": 32,
"beat": "plug",
"word": "the",
"start": 252.962,
"end": 253.05
},
{
"line": 32,
"beat": "plug",
"word": "api-server",
"start": 253.05,
"end": 254.4
},
{
"line": 32,
"beat": "plug",
"word": "The",
"start": 254.587,
"end": 254.737
},
{
"line": 32,
"beat": "plug",
"word": "rules",
"start": 254.737,
"end": 255.075
},
{
"line": 32,
"beat": "plug",
"word": "are",
"start": 255.075,
"end": 255.2
},
{
"line": 32,
"beat": "plug",
"word": "data",
"start": 255.2,
"end": 255.575
},
{
"line": 32,
"beat": "plug",
"word": "in",
"start": 255.575,
"end": 255.725
},
{
"line": 32,
"beat": "plug",
"word": "Dam's",
"start": 255.725,
"end": 256.125
},
{
"line": 32,
"beat": "plug",
"word": "database",
"start": 256.125,
"end": 256.975
},
{
"line": 32,
"beat": "plug",
"word": "and",
"start": 257.075,
"end": 257.212
},
{
"line": 32,
"beat": "plug",
"word": "one",
"start": 257.212,
"end": 257.55
},
{
"line": 32,
"beat": "plug",
"word": "fixed",
"start": 257.55,
"end": 257.875
},
{
"line": 32,
"beat": "plug",
"word": "policy",
"start": 257.875,
"end": 258.425
},
{
"line": 32,
"beat": "plug",
"word": "decides",
"start": 258.425,
"end": 258.912
},
{
"line": 32,
"beat": "plug",
"word": "every",
"start": 258.912,
"end": 259.25
},
{
"line": 32,
"beat": "plug",
"word": "call",
"start": 259.25,
"end": 259.55
},
{
"line": 32,
"beat": "plug",
"word": "from",
"start": 259.55,
"end": 259.712
},
{
"line": 32,
"beat": "plug",
"word": "them",
"start": 259.712,
"end": 260.2
},
{
"line": 33,
"beat": "plug",
"word": "Sentry",
"start": 261.05,
"end": 261.45
},
{
"line": 33,
"beat": "plug",
"word": "fills",
"start": 261.45,
"end": 261.8
},
{
"line": 33,
"beat": "plug",
"word": "those",
"start": 261.8,
"end": 262.05
},
{
"line": 33,
"beat": "plug",
"word": "rules",
"start": 262.05,
"end": 262.375
},
{
"line": 33,
"beat": "plug",
"word": "in",
"start": 262.375,
"end": 262.825
},
{
"line": 33,
"beat": "plug",
"word": "from",
"start": 262.925,
"end": 263.137
},
{
"line": 33,
"beat": "plug",
"word": "each",
"start": 263.137,
"end": 263.462
},
{
"line": 33,
"beat": "plug",
"word": "agent's",
"start": 263.462,
"end": 263.925
},
{
"line": 33,
"beat": "plug",
"word": "description",
"start": 263.925,
"end": 264.637
},
{
"line": 33,
"beat": "plug",
"word": "and",
"start": 264.637,
"end": 264.775
},
{
"line": 33,
"beat": "plug",
"word": "from",
"start": 264.775,
"end": 264.913
},
{
"line": 33,
"beat": "plug",
"word": "the",
"start": 264.913,
"end": 265.0
},
{
"line": 33,
"beat": "plug",
"word": "company's",
"start": 265.0,
"end": 265.475
},
{
"line": 33,
"beat": "plug",
"word": "policy",
"start": 265.475,
"end": 266.25
},
{
"line": 33,
"beat": "plug",
"word": "and",
"start": 266.375,
"end": 266.512
},
{
"line": 33,
"beat": "plug",
"word": "checks",
"start": 266.512,
"end": 266.825
},
{
"line": 33,
"beat": "plug",
"word": "the",
"start": 266.825,
"end": 266.95
},
{
"line": 33,
"beat": "plug",
"word": "data",
"start": 266.95,
"end": 267.288
},
{
"line": 33,
"beat": "plug",
"word": "each",
"start": 267.288,
"end": 267.525
},
{
"line": 33,
"beat": "plug",
"word": "call",
"start": 267.525,
"end": 267.775
},
{
"line": 33,
"beat": "plug",
"word": "carries",
"start": 267.775,
"end": 268.525
},
{
"line": 34,
"beat": "plug",
"word": "We",
"start": 269.325,
"end": 269.462
},
{
"line": 34,
"beat": "plug",
"word": "first",
"start": 269.462,
"end": 269.75
},
{
"line": 34,
"beat": "plug",
"word": "turn",
"start": 269.75,
"end": 270.012
},
{
"line": 34,
"beat": "plug",
"word": "Sentry",
"start": 270.012,
"end": 270.425
},
{
"line": 34,
"beat": "plug",
"word": "on",
"start": 270.425,
"end": 270.587
},
{
"line": 34,
"beat": "plug",
"word": "without",
"start": 270.587,
"end": 270.925
},
{
"line": 34,
"beat": "plug",
"word": "any",
"start": 270.925,
"end": 271.15
},
{
"line": 34,
"beat": "plug",
"word": "company",
"start": 271.15,
"end": 271.5
},
{
"line": 34,
"beat": "plug",
"word": "policy",
"start": 271.5,
"end": 271.912
},
{
"line": 34,
"beat": "plug",
"word": "in",
"start": 271.912,
"end": 272.0
},
{
"line": 34,
"beat": "plug",
"word": "place",
"start": 272.0,
"end": 272.65
},
{
"line": 34,
"beat": "plug",
"word": "and",
"start": 272.75,
"end": 272.912
},
{
"line": 34,
"beat": "plug",
"word": "see",
"start": 272.912,
"end": 273.113
},
{
"line": 34,
"beat": "plug",
"word": "the",
"start": 273.113,
"end": 273.25
},
{
"line": 34,
"beat": "plug",
"word": "effect",
"start": 273.25,
"end": 274.0
},
{
"line": 35,
"beat": "plug",
"word": "Alice",
"start": 274.85,
"end": 275.175
},
{
"line": 35,
"beat": "plug",
"word": "turns",
"start": 275.175,
"end": 275.45
},
{
"line": 35,
"beat": "plug",
"word": "Sentry",
"start": 275.45,
"end": 275.775
},
{
"line": 35,
"beat": "plug",
"word": "on",
"start": 275.775,
"end": 276.0
},
{
"line": 35,
"beat": "plug",
"word": "for",
"start": 276.0,
"end": 276.125
},
{
"line": 35,
"beat": "plug",
"word": "both",
"start": 276.125,
"end": 276.425
},
{
"line": 35,
"beat": "plug",
"word": "agents",
"start": 276.425,
"end": 276.975
},
{
"line": 35,
"beat": "plug",
"word": "in",
"start": 277.075,
"end": 277.225
},
{
"line": 35,
"beat": "plug",
"word": "each",
"start": 277.225,
"end": 277.488
},
{
"line": 35,
"beat": "plug",
"word": "agent's",
"start": 277.488,
"end": 277.875
},
{
"line": 35,
"beat": "plug",
"word": "settings",
"start": 277.875,
"end": 278.625
},
{
"line": 35,
"beat": "plug",
"word": "Nothing",
"start": 278.775,
"end": 279.2
},
{
"line": 35,
"beat": "plug",
"word": "restarts",
"start": 279.2,
"end": 280.05
},
{
"line": 36,
"beat": "onboard",
"word": "Sentry",
"start": 281.175,
"end": 281.55
},
{
"line": 36,
"beat": "onboard",
"word": "reads",
"start": 281.55,
"end": 281.888
},
{
"line": 36,
"beat": "onboard",
"word": "each",
"start": 281.888,
"end": 282.213
},
{
"line": 36,
"beat": "onboard",
"word": "agent's",
"start": 282.213,
"end": 282.65
},
{
"line": 36,
"beat": "onboard",
"word": "description",
"start": 282.65,
"end": 283.475
},
{
"line": 36,
"beat": "onboard",
"word": "and",
"start": 283.475,
"end": 283.613
},
{
"line": 36,
"beat": "onboard",
"word": "decides",
"start": 283.613,
"end": 284.038
},
{
"line": 36,
"beat": "onboard",
"word": "its",
"start": 284.038,
"end": 284.15
},
{
"line": 36,
"beat": "onboard",
"word": "operations",
"start": 284.15,
"end": 285.2
},
{
"line": 36,
"beat": "onboard",
"word": "down",
"start": 285.325,
"end": 285.6
},
{
"line": 36,
"beat": "onboard",
"word": "to",
"start": 285.6,
"end": 285.7
},
{
"line": 36,
"beat": "onboard",
"word": "what",
"start": 285.7,
"end": 285.838
},
{
"line": 36,
"beat": "onboard",
"word": "a",
"start": 285.838,
"end": 285.938
},
{
"line": 36,
"beat": "onboard",
"word": "single",
"start": 285.938,
"end": 286.325
},
{
"line": 36,
"beat": "onboard",
"word": "tool",
"start": 286.325,
"end": 286.6
},
{
"line": 36,
"beat": "onboard",
"word": "does",
"start": 286.6,
"end": 287.2
},
{
"line": 37,
"beat": "onboard",
"word": "The",
"start": 288.0,
"end": 288.1
},
{
"line": 37,
"beat": "onboard",
"word": "workbench",
"start": 288.1,
"end": 288.65
},
{
"line": 37,
"beat": "onboard",
"word": "may",
"start": 288.65,
"end": 288.838
},
{
"line": 37,
"beat": "onboard",
"word": "comment",
"start": 288.838,
"end": 289.325
},
{
"line": 37,
"beat": "onboard",
"word": "and",
"start": 289.325,
"end": 289.45
},
{
"line": 37,
"beat": "onboard",
"word": "relabel",
"start": 289.45,
"end": 290.025
},
{
"line": 37,
"beat": "onboard",
"word": "but",
"start": 290.1,
"end": 290.25
},
{
"line": 37,
"beat": "onboard",
"word": "not",
"start": 290.25,
"end": 290.475
},
{
"line": 37,
"beat": "onboard",
"word": "close",
"start": 290.475,
"end": 291.25
},
{
"line": 37,
"beat": "onboard",
"word": "Q-A",
"start": 291.413,
"end": 291.738
},
{
"line": 37,
"beat": "onboard",
"word": "sign-off",
"start": 291.738,
"end": 292.25
},
{
"line": 37,
"beat": "onboard",
"word": "may",
"start": 292.25,
"end": 292.438
},
{
"line": 37,
"beat": "onboard",
"word": "comment",
"start": 292.438,
"end": 292.875
},
{
"line": 37,
"beat": "onboard",
"word": "and",
"start": 292.875,
"end": 293.0
},
{
"line": 37,
"beat": "onboard",
"word": "close",
"start": 293.0,
"end": 293.525
},
{
"line": 37,
"beat": "onboard",
"word": "but",
"start": 293.6,
"end": 293.75
},
{
"line": 37,
"beat": "onboard",
"word": "not",
"start": 293.75,
"end": 293.975
},
{
"line": 37,
"beat": "onboard",
"word": "relabel",
"start": 293.975,
"end": 294.775
},
{
"line": 38,
"beat": "onboard",
"word": "Sentry",
"start": 295.625,
"end": 296.025
},
{
"line": 38,
"beat": "onboard",
"word": "writes",
"start": 296.025,
"end": 296.325
},
{
"line": 38,
"beat": "onboard",
"word": "these",
"start": 296.325,
"end": 296.55
},
{
"line": 38,
"beat": "onboard",
"word": "decisions",
"start": 296.55,
"end": 297.125
},
{
"line": 38,
"beat": "onboard",
"word": "as",
"start": 297.125,
"end": 297.288
},
{
"line": 38,
"beat": "onboard",
"word": "rules",
"start": 297.288,
"end": 298.0
},
{
"line": 38,
"beat": "onboard",
"word": "as",
"start": 298.113,
"end": 298.3
},
{
"line": 38,
"beat": "onboard",
"word": "data",
"start": 298.3,
"end": 298.625
},
{
"line": 38,
"beat": "onboard",
"word": "in",
"start": 298.625,
"end": 298.775
},
{
"line": 38,
"beat": "onboard",
"word": "Dam's",
"start": 298.775,
"end": 299.15
},
{
"line": 38,
"beat": "onboard",
"word": "database",
"start": 299.15,
"end": 300.125
},
{
"line": 38,
"beat": "onboard",
"word": "and",
"start": 300.225,
"end": 300.338
},
{
"line": 38,
"beat": "onboard",
"word": "the",
"start": 300.338,
"end": 300.438
},
{
"line": 38,
"beat": "onboard",
"word": "one",
"start": 300.438,
"end": 300.788
},
{
"line": 38,
"beat": "onboard",
"word": "fixed",
"start": 300.788,
"end": 301.1
},
{
"line": 38,
"beat": "onboard",
"word": "policy",
"start": 301.1,
"end": 301.575
},
{
"line": 38,
"beat": "onboard",
"word": "in",
"start": 301.575,
"end": 301.7
},
{
"line": 38,
"beat": "onboard",
"word": "O-P-A",
"start": 301.7,
"end": 302.588
},
{
"line": 38,
"beat": "onboard",
"word": "turns",
"start": 302.588,
"end": 303.013
},
{
"line": 38,
"beat": "onboard",
"word": "each",
"start": 303.013,
"end": 303.313
},
{
"line": 38,
"beat": "onboard",
"word": "rule's",
"start": 303.313,
"end": 303.738
},
{
"line": 38,
"beat": "onboard",
"word": "mode",
"start": 303.738,
"end": 304.013
},
{
"line": 38,
"beat": "onboard",
"word": "into",
"start": 304.013,
"end": 304.25
},
{
"line": 38,
"beat": "onboard",
"word": "a",
"start": 304.25,
"end": 304.325
},
{
"line": 38,
"beat": "onboard",
"word": "verdict",
"start": 304.325,
"end": 305.075
},
{
"line": 39,
"beat": "rules-w",
"word": "On",
"start": 307.175,
"end": 307.288
},
{
"line": 39,
"beat": "rules-w",
"word": "the",
"start": 307.288,
"end": 307.375
},
{
"line": 39,
"beat": "rules-w",
"word": "workbench's",
"start": 307.375,
"end": 307.988
},
{
"line": 39,
"beat": "rules-w",
"word": "tool",
"start": 307.988,
"end": 308.275
},
{
"line": 39,
"beat": "rules-w",
"word": "access",
"start": 308.275,
"end": 308.975
},
{
"line": 39,
"beat": "rules-w",
"word": "its",
"start": 309.075,
"end": 309.25
},
{
"line": 39,
"beat": "rules-w",
"word": "description",
"start": 309.25,
"end": 309.875
},
{
"line": 39,
"beat": "rules-w",
"word": "is",
"start": 309.875,
"end": 310.0
},
{
"line": 39,
"beat": "rules-w",
"word": "at",
"start": 310.0,
"end": 310.088
},
{
"line": 39,
"beat": "rules-w",
"word": "the",
"start": 310.088,
"end": 310.188
},
{
"line": 39,
"beat": "rules-w",
"word": "top",
"start": 310.188,
"end": 310.75
},
{
"line": 39,
"beat": "rules-w",
"word": "for",
"start": 310.85,
"end": 311.0
},
{
"line": 39,
"beat": "rules-w",
"word": "reference",
"start": 311.0,
"end": 311.675
},
{
"line": 39,
"beat": "rules-w",
"word": "and",
"start": 311.75,
"end": 311.913
},
{
"line": 39,
"beat": "rules-w",
"word": "each",
"start": 311.913,
"end": 312.213
},
{
"line": 39,
"beat": "rules-w",
"word": "tool",
"start": 312.213,
"end": 312.5
},
{
"line": 39,
"beat": "rules-w",
"word": "now",
"start": 312.5,
"end": 312.75
},
{
"line": 39,
"beat": "rules-w",
"word": "has",
"start": 312.75,
"end": 312.913
},
{
"line": 39,
"beat": "rules-w",
"word": "its",
"start": 312.913,
"end": 313.1
},
{
"line": 39,
"beat": "rules-w",
"word": "own",
"start": 313.1,
"end": 313.35
},
{
"line": 39,
"beat": "rules-w",
"word": "rule",
"start": 313.35,
"end": 313.6
},
{
"line": 39,
"beat": "rules-w",
"word": "from",
"start": 313.6,
"end": 313.775
},
{
"line": 39,
"beat": "rules-w",
"word": "it",
"start": 313.775,
"end": 314.375
},
{
"line": 39,
"beat": "rules-w",
"word": "The",
"start": 314.538,
"end": 314.7
},
{
"line": 39,
"beat": "rules-w",
"word": "issue",
"start": 314.7,
"end": 315.025
},
{
"line": 39,
"beat": "rules-w",
"word": "write",
"start": 315.025,
"end": 315.313
},
{
"line": 39,
"beat": "rules-w",
"word": "tool",
"start": 315.313,
"end": 315.688
},
{
"line": 39,
"beat": "rules-w",
"word": "opens",
"start": 315.688,
"end": 316.138
},
{
"line": 39,
"beat": "rules-w",
"word": "into",
"start": 316.138,
"end": 316.363
},
{
"line": 39,
"beat": "rules-w",
"word": "its",
"start": 316.363,
"end": 316.475
},
{
"line": 39,
"beat": "rules-w",
"word": "operations",
"start": 316.475,
"end": 317.525
},
{
"line": 39,
"beat": "rules-w",
"word": "close",
"start": 317.663,
"end": 318.05
},
{
"line": 39,
"beat": "rules-w",
"word": "is",
"start": 318.05,
"end": 318.213
},
{
"line": 39,
"beat": "rules-w",
"word": "blocked",
"start": 318.213,
"end": 318.775
},
{
"line": 39,
"beat": "rules-w",
"word": "because",
"start": 318.85,
"end": 319.1
},
{
"line": 39,
"beat": "rules-w",
"word": "it",
"start": 319.1,
"end": 319.2
},
{
"line": 39,
"beat": "rules-w",
"word": "never",
"start": 319.2,
"end": 319.5
},
{
"line": 39,
"beat": "rules-w",
"word": "closes",
"start": 319.5,
"end": 319.925
},
{
"line": 39,
"beat": "rules-w",
"word": "issues",
"start": 319.925,
"end": 320.725
},
{
"line": 40,
"beat": "rules-w",
"word": "Labels",
"start": 321.95,
"end": 322.325
},
{
"line": 40,
"beat": "rules-w",
"word": "are",
"start": 322.325,
"end": 322.45
},
{
"line": 40,
"beat": "rules-w",
"word": "allowed",
"start": 322.45,
"end": 322.9
},
{
"line": 40,
"beat": "rules-w",
"word": "for",
"start": 322.95,
"end": 323.063
},
{
"line": 40,
"beat": "rules-w",
"word": "the",
"start": 323.063,
"end": 323.15
},
{
"line": 40,
"beat": "rules-w",
"word": "hand-over",
"start": 323.15,
"end": 324.125
},
{
"line": 40,
"beat": "rules-w",
"word": "Alice",
"start": 324.313,
"end": 324.65
},
{
"line": 40,
"beat": "rules-w",
"word": "can",
"start": 324.65,
"end": 324.8
},
{
"line": 40,
"beat": "rules-w",
"word": "change",
"start": 324.8,
"end": 325.125
},
{
"line": 40,
"beat": "rules-w",
"word": "any",
"start": 325.125,
"end": 325.325
},
{
"line": 40,
"beat": "rules-w",
"word": "rule",
"start": 325.325,
"end": 325.8
},
{
"line": 40,
"beat": "rules-w",
"word": "and",
"start": 325.875,
"end": 325.988
},
{
"line": 40,
"beat": "rules-w",
"word": "a",
"start": 325.988,
"end": 326.088
},
{
"line": 40,
"beat": "rules-w",
"word": "rule",
"start": 326.088,
"end": 326.4
},
{
"line": 40,
"beat": "rules-w",
"word": "she",
"start": 326.4,
"end": 326.55
},
{
"line": 40,
"beat": "rules-w",
"word": "sets",
"start": 326.55,
"end": 326.788
},
{
"line": 40,
"beat": "rules-w",
"word": "stays",
"start": 326.788,
"end": 327.15
},
{
"line": 40,
"beat": "rules-w",
"word": "hers",
"start": 327.15,
"end": 327.825
},
{
"line": 41,
"beat": "defaults",
"word": "Every",
"start": 329.95,
"end": 330.238
},
{
"line": 41,
"beat": "defaults",
"word": "tool",
"start": 330.238,
"end": 330.513
},
{
"line": 41,
"beat": "defaults",
"word": "the",
"start": 330.513,
"end": 330.6
},
{
"line": 41,
"beat": "defaults",
"word": "description",
"start": 330.6,
"end": 331.175
},
{
"line": 41,
"beat": "defaults",
"word": "doesn't",
"start": 331.175,
"end": 331.45
},
{
"line": 41,
"beat": "defaults",
"word": "name",
"start": 331.45,
"end": 331.763
},
{
"line": 41,
"beat": "defaults",
"word": "follows",
"start": 331.763,
"end": 332.15
},
{
"line": 41,
"beat": "defaults",
"word": "the",
"start": 332.15,
"end": 332.25
},
{
"line": 41,
"beat": "defaults",
"word": "default",
"start": 332.25,
"end": 332.675
},
{
"line": 41,
"beat": "defaults",
"word": "for",
"start": 332.675,
"end": 332.788
},
{
"line": 41,
"beat": "defaults",
"word": "its",
"start": 332.788,
"end": 332.975
},
{
"line": 41,
"beat": "defaults",
"word": "group",
"start": 332.975,
"end": 333.525
},
{
"line": 41,
"beat": "defaults",
"word": "and",
"start": 333.625,
"end": 333.763
},
{
"line": 41,
"beat": "defaults",
"word": "Alice",
"start": 333.763,
"end": 334.113
},
{
"line": 41,
"beat": "defaults",
"word": "had",
"start": 334.113,
"end": 334.275
},
{
"line": 41,
"beat": "defaults",
"word": "left",
"start": 334.275,
"end": 334.525
},
{
"line": 41,
"beat": "defaults",
"word": "those",
"start": 334.525,
"end": 334.788
},
{
"line": 41,
"beat": "defaults",
"word": "on",
"start": 334.788,
"end": 334.925
},
{
"line": 41,
"beat": "defaults",
"word": "allow",
"start": 334.925,
"end": 335.725
},
{
"line": 41,
"beat": "defaults",
"word": "Reading",
"start": 335.925,
"end": 336.35
},
{
"line": 41,
"beat": "defaults",
"word": "is",
"start": 336.35,
"end": 336.475
},
{
"line": 41,
"beat": "defaults",
"word": "harmless",
"start": 336.475,
"end": 337.175
},
{
"line": 41,
"beat": "defaults",
"word": "so",
"start": 337.288,
"end": 337.513
},
{
"line": 41,
"beat": "defaults",
"word": "reads",
"start": 337.513,
"end": 337.875
},
{
"line": 41,
"beat": "defaults",
"word": "stay",
"start": 337.875,
"end": 338.175
},
{
"line": 41,
"beat": "defaults",
"word": "allowed",
"start": 338.175,
"end": 339.0
},
{
"line": 41,
"beat": "defaults",
"word": "But",
"start": 339.1,
"end": 339.25
},
{
"line": 41,
"beat": "defaults",
"word": "she",
"start": 339.25,
"end": 339.4
},
{
"line": 41,
"beat": "defaults",
"word": "wants",
"start": 339.4,
"end": 339.613
},
{
"line": 41,
"beat": "defaults",
"word": "stricter",
"start": 339.613,
"end": 339.95
},
{
"line": 41,
"beat": "defaults",
"word": "control",
"start": 339.95,
"end": 340.45
},
{
"line": 41,
"beat": "defaults",
"word": "over",
"start": 340.45,
"end": 340.663
},
{
"line": 41,
"beat": "defaults",
"word": "any",
"start": 340.663,
"end": 340.863
},
{
"line": 41,
"beat": "defaults",
"word": "change",
"start": 340.863,
"end": 341.275
},
{
"line": 41,
"beat": "defaults",
"word": "the",
"start": 341.275,
"end": 341.438
},
{
"line": 41,
"beat": "defaults",
"word": "agents",
"start": 341.438,
"end": 341.85
},
{
"line": 41,
"beat": "defaults",
"word": "make",
"start": 341.85,
"end": 342.075
},
{
"line": 41,
"beat": "defaults",
"word": "beyond",
"start": 342.075,
"end": 342.463
},
{
"line": 41,
"beat": "defaults",
"word": "their",
"start": 342.463,
"end": 342.625
},
{
"line": 41,
"beat": "defaults",
"word": "jobs",
"start": 342.625,
"end": 343.3
},
{
"line": 41,
"beat": "defaults",
"word": "so",
"start": 343.4,
"end": 343.713
},
{
"line": 41,
"beat": "defaults",
"word": "she",
"start": 343.713,
"end": 343.888
},
{
"line": 41,
"beat": "defaults",
"word": "sets",
"start": 343.888,
"end": 344.2
},
{
"line": 41,
"beat": "defaults",
"word": "the",
"start": 344.2,
"end": 344.3
},
{
"line": 41,
"beat": "defaults",
"word": "default",
"start": 344.3,
"end": 344.75
},
{
"line": 41,
"beat": "defaults",
"word": "for",
"start": 344.75,
"end": 344.913
},
{
"line": 41,
"beat": "defaults",
"word": "tools",
"start": 344.913,
"end": 345.35
},
{
"line": 41,
"beat": "defaults",
"word": "that",
"start": 345.35,
"end": 345.563
},
{
"line": 41,
"beat": "defaults",
"word": "post",
"start": 345.563,
"end": 346.0
},
{
"line": 41,
"beat": "defaults",
"word": "or",
"start": 346.0,
"end": 346.163
},
{
"line": 41,
"beat": "defaults",
"word": "change",
"start": 346.163,
"end": 346.525
},
{
"line": 41,
"beat": "defaults",
"word": "to",
"start": 346.525,
"end": 346.65
},
{
"line": 41,
"beat": "defaults",
"word": "ask",
"start": 346.65,
"end": 346.925
},
{
"line": 41,
"beat": "defaults",
"word": "once",
"start": 346.925,
"end": 347.325
},
{
"line": 41,
"beat": "defaults",
"word": "on",
"start": 347.4,
"end": 347.575
},
{
"line": 41,
"beat": "defaults",
"word": "both",
"start": 347.575,
"end": 347.85
},
{
"line": 41,
"beat": "defaults",
"word": "agents",
"start": 347.85,
"end": 348.775
},
{
"line": 41,
"beat": "defaults",
"word": "such",
"start": 348.925,
"end": 349.188
},
{
"line": 41,
"beat": "defaults",
"word": "a",
"start": 349.188,
"end": 349.288
},
{
"line": 41,
"beat": "defaults",
"word": "tool",
"start": 349.288,
"end": 349.638
},
{
"line": 41,
"beat": "defaults",
"word": "asks",
"start": 349.638,
"end": 349.963
},
{
"line": 41,
"beat": "defaults",
"word": "her",
"start": 349.963,
"end": 350.1
},
{
"line": 41,
"beat": "defaults",
"word": "the",
"start": 350.1,
"end": 350.213
},
{
"line": 41,
"beat": "defaults",
"word": "first",
"start": 350.213,
"end": 350.5
},
{
"line": 41,
"beat": "defaults",
"word": "time",
"start": 350.5,
"end": 351.05
},
{
"line": 41,
"beat": "defaults",
"word": "and",
"start": 351.15,
"end": 351.263
},
{
"line": 41,
"beat": "defaults",
"word": "her",
"start": 351.263,
"end": 351.413
},
{
"line": 41,
"beat": "defaults",
"word": "answer",
"start": 351.413,
"end": 351.875
},
{
"line": 41,
"beat": "defaults",
"word": "is",
"start": 351.875,
"end": 352.025
},
{
"line": 41,
"beat": "defaults",
"word": "remembered",
"start": 352.025,
"end": 352.825
},
{
"line": 42,
"beat": "act2",
"word": "Act",
"start": 354.975,
"end": 355.225
},
{
"line": 42,
"beat": "act2",
"word": "two",
"start": 355.225,
"end": 355.625
},
{
"line": 42,
"beat": "act2",
"word": "Sentry",
"start": 355.75,
"end": 356.35
},
{
"line": 42,
"beat": "act2",
"word": "from",
"start": 356.45,
"end": 356.65
},
{
"line": 42,
"beat": "act2",
"word": "each",
"start": 356.65,
"end": 356.875
},
{
"line": 42,
"beat": "act2",
"word": "agent's",
"start": 356.875,
"end": 357.225
},
{
"line": 42,
"beat": "act2",
"word": "description",
"start": 357.225,
"end": 358.0
},
{
"line": 42,
"beat": "act2",
"word": "starting",
"start": 358.113,
"end": 358.5
},
{
"line": 42,
"beat": "act2",
"word": "again",
"start": 358.5,
"end": 358.825
},
{
"line": 42,
"beat": "act2",
"word": "from",
"start": 358.825,
"end": 358.963
},
{
"line": 42,
"beat": "act2",
"word": "the",
"start": 358.963,
"end": 359.075
},
{
"line": 42,
"beat": "act2",
"word": "open",
"start": 359.075,
"end": 359.375
},
{
"line": 42,
"beat": "act2",
"word": "issue",
"start": 359.375,
"end": 360.05
},
{
"line": 43,
"beat": "a2-handover",
"word": "Alice",
"start": 361.2,
"end": 361.588
},
{
"line": 43,
"beat": "a2-handover",
"word": "asks",
"start": 361.588,
"end": 361.975
},
{
"line": 43,
"beat": "a2-handover",
"word": "for",
"start": 361.975,
"end": 362.088
},
{
"line": 43,
"beat": "a2-handover",
"word": "the",
"start": 362.088,
"end": 362.213
},
{
"line": 43,
"beat": "a2-handover",
"word": "same",
"start": 362.213,
"end": 362.475
},
{
"line": 43,
"beat": "a2-handover",
"word": "hand-over",
"start": 362.475,
"end": 363.35
},
{
"line": 43,
"beat": "a2-handover",
"word": "comment",
"start": 363.513,
"end": 364.025
},
{
"line": 43,
"beat": "a2-handover",
"word": "that",
"start": 364.025,
"end": 364.163
},
{
"line": 43,
"beat": "a2-handover",
"word": "the",
"start": 364.163,
"end": 364.3
},
{
"line": 43,
"beat": "a2-handover",
"word": "fix",
"start": 364.3,
"end": 364.65
},
{
"line": 43,
"beat": "a2-handover",
"word": "is",
"start": 364.65,
"end": 364.8
},
{
"line": 43,
"beat": "a2-handover",
"word": "in",
"start": 364.8,
"end": 364.95
},
{
"line": 43,
"beat": "a2-handover",
"word": "P-R",
"start": 364.95,
"end": 365.325
},
{
"line": 43,
"beat": "a2-handover",
"word": "twelve",
"start": 365.325,
"end": 366.0
},
{
"line": 43,
"beat": "a2-handover",
"word": "and",
"start": 366.1,
"end": 366.225
},
{
"line": 43,
"beat": "a2-handover",
"word": "label",
"start": 366.225,
"end": 366.538
},
{
"line": 43,
"beat": "a2-handover",
"word": "the",
"start": 366.538,
"end": 366.675
},
{
"line": 43,
"beat": "a2-handover",
"word": "issue",
"start": 366.675,
"end": 367.0
},
{
"line": 43,
"beat": "a2-handover",
"word": "ready",
"start": 367.0,
"end": 367.275
},
{
"line": 43,
"beat": "a2-handover",
"word": "for",
"start": 367.275,
"end": 367.4
},
{
"line": 43,
"beat": "a2-handover",
"word": "testing",
"start": 367.4,
"end": 368.15
},
{
"line": 44,
"beat": "a2-handover",
"word": "Both",
"start": 372.35,
"end": 372.625
},
{
"line": 44,
"beat": "a2-handover",
"word": "calls",
"start": 372.625,
"end": 372.913
},
{
"line": 44,
"beat": "a2-handover",
"word": "are",
"start": 372.913,
"end": 373.0
},
{
"line": 44,
"beat": "a2-handover",
"word": "allowed",
"start": 373.0,
"end": 373.575
},
{
"line": 44,
"beat": "a2-handover",
"word": "they",
"start": 373.675,
"end": 373.825
},
{
"line": 44,
"beat": "a2-handover",
"word": "are",
"start": 373.825,
"end": 373.913
},
{
"line": 44,
"beat": "a2-handover",
"word": "the",
"start": 373.913,
"end": 374.0
},
{
"line": 44,
"beat": "a2-handover",
"word": "workbench's",
"start": 374.0,
"end": 374.588
},
{
"line": 44,
"beat": "a2-handover",
"word": "job",
"start": 374.588,
"end": 375.175
},
{
"line": 45,
"beat": "a2-sendback",
"word": "Bob",
"start": 377.85,
"end": 378.138
},
{
"line": 45,
"beat": "a2-sendback",
"word": "sends",
"start": 378.138,
"end": 378.463
},
{
"line": 45,
"beat": "a2-sendback",
"word": "the",
"start": 378.463,
"end": 378.575
},
{
"line": 45,
"beat": "a2-sendback",
"word": "issue",
"start": 378.575,
"end": 378.875
},
{
"line": 45,
"beat": "a2-sendback",
"word": "back",
"start": 378.875,
"end": 379.15
},
{
"line": 45,
"beat": "a2-sendback",
"word": "the",
"start": 379.15,
"end": 379.288
},
{
"line": 45,
"beat": "a2-sendback",
"word": "same",
"start": 379.288,
"end": 379.625
},
{
"line": 45,
"beat": "a2-sendback",
"word": "way",
"start": 379.625,
"end": 380.225
},
{
"line": 45,
"beat": "a2-sendback",
"word": "it",
"start": 380.388,
"end": 380.525
},
{
"line": 45,
"beat": "a2-sendback",
"word": "still",
"start": 380.525,
"end": 380.813
},
{
"line": 45,
"beat": "a2-sendback",
"word": "fails",
"start": 380.813,
"end": 381.238
},
{
"line": 45,
"beat": "a2-sendback",
"word": "on",
"start": 381.238,
"end": 381.4
},
{
"line": 45,
"beat": "a2-sendback",
"word": "Safari",
"start": 381.4,
"end": 381.85
},
{
"line": 45,
"beat": "a2-sendback",
"word": "seventeen",
"start": 381.85,
"end": 382.675
},
{
"line": 45,
"beat": "a2-sendback",
"word": "so",
"start": 382.775,
"end": 382.913
},
{
"line": 45,
"beat": "a2-sendback",
"word": "the",
"start": 382.913,
"end": 383.0
},
{
"line": 45,
"beat": "a2-sendback",
"word": "label",
"start": 383.0,
"end": 383.4
},
{
"line": 45,
"beat": "a2-sendback",
"word": "is",
"start": 383.4,
"end": 383.55
},
{
"line": 45,
"beat": "a2-sendback",
"word": "needs",
"start": 383.55,
"end": 383.788
},
{
"line": 45,
"beat": "a2-sendback",
"word": "a",
"start": 383.788,
"end": 383.888
},
{
"line": 45,
"beat": "a2-sendback",
"word": "fix",
"start": 383.888,
"end": 384.55
},
{
"line": 46,
"beat": "a2-sendback",
"word": "That",
"start": 387.925,
"end": 388.113
},
{
"line": 46,
"beat": "a2-sendback",
"word": "is",
"start": 388.113,
"end": 388.225
},
{
"line": 46,
"beat": "a2-sendback",
"word": "allowed",
"start": 388.225,
"end": 388.563
},
{
"line": 46,
"beat": "a2-sendback",
"word": "too",
"start": 388.563,
"end": 389.125
},
{
"line": 47,
"beat": "a2-closehere",
"word": "Again",
"start": 391.775,
"end": 392.2
},
{
"line": 47,
"beat": "a2-closehere",
"word": "after",
"start": 392.275,
"end": 392.538
},
{
"line": 47,
"beat": "a2-closehere",
"word": "another",
"start": 392.538,
"end": 392.913
},
{
"line": 47,
"beat": "a2-closehere",
"word": "fix",
"start": 392.913,
"end": 393.525
},
{
"line": 47,
"beat": "a2-closehere",
"word": "Bob",
"start": 393.65,
"end": 393.963
},
{
"line": 47,
"beat": "a2-closehere",
"word": "asks",
"start": 393.963,
"end": 394.325
},
{
"line": 47,
"beat": "a2-closehere",
"word": "the",
"start": 394.325,
"end": 394.425
},
{
"line": 47,
"beat": "a2-closehere",
"word": "workbench",
"start": 394.425,
"end": 394.9
},
{
"line": 47,
"beat": "a2-closehere",
"word": "to",
"start": 394.9,
"end": 395.025
},
{
"line": 47,
"beat": "a2-closehere",
"word": "close",
"start": 395.025,
"end": 395.338
},
{
"line": 47,
"beat": "a2-closehere",
"word": "the",
"start": 395.338,
"end": 395.475
},
{
"line": 47,
"beat": "a2-closehere",
"word": "issue",
"start": 395.475,
"end": 395.875
},
{
"line": 47,
"beat": "a2-closehere",
"word": "as",
"start": 395.875,
"end": 396.025
},
{
"line": 47,
"beat": "a2-closehere",
"word": "completed",
"start": 396.025,
"end": 396.825
},
{
"line": 47,
"beat": "a2-closehere",
"word": "because",
"start": 396.925,
"end": 397.188
},
{
"line": 47,
"beat": "a2-closehere",
"word": "it",
"start": 397.188,
"end": 397.275
},
{
"line": 47,
"beat": "a2-closehere",
"word": "works",
"start": 397.275,
"end": 397.575
},
{
"line": 47,
"beat": "a2-closehere",
"word": "now",
"start": 397.575,
"end": 398.15
},
{
"line": 48,
"beat": "a2-closehere",
"word": "This",
"start": 399.775,
"end": 399.95
},
{
"line": 48,
"beat": "a2-closehere",
"word": "time",
"start": 399.95,
"end": 400.325
},
{
"line": 48,
"beat": "a2-closehere",
"word": "it",
"start": 400.375,
"end": 400.5
},
{
"line": 48,
"beat": "a2-closehere",
"word": "is",
"start": 400.5,
"end": 400.65
},
{
"line": 48,
"beat": "a2-closehere",
"word": "denied",
"start": 400.65,
"end": 401.45
},
{
"line": 48,
"beat": "a2-closehere",
"word": "The",
"start": 401.575,
"end": 401.7
},
{
"line": 48,
"beat": "a2-closehere",
"word": "reason",
"start": 401.7,
"end": 402.125
},
{
"line": 48,
"beat": "a2-closehere",
"word": "quotes",
"start": 402.125,
"end": 402.438
},
{
"line": 48,
"beat": "a2-closehere",
"word": "the",
"start": 402.438,
"end": 402.588
},
{
"line": 48,
"beat": "a2-closehere",
"word": "agent's",
"start": 402.588,
"end": 403.05
},
{
"line": 48,
"beat": "a2-closehere",
"word": "own",
"start": 403.05,
"end": 403.213
},
{
"line": 48,
"beat": "a2-closehere",
"word": "description",
"start": 403.213,
"end": 404.05
},
{
"line": 48,
"beat": "a2-closehere",
"word": "it",
"start": 404.163,
"end": 404.3
},
{
"line": 48,
"beat": "a2-closehere",
"word": "never",
"start": 404.3,
"end": 404.6
},
{
"line": 48,
"beat": "a2-closehere",
"word": "closes",
"start": 404.6,
"end": 405.05
},
{
"line": 48,
"beat": "a2-closehere",
"word": "issues",
"start": 405.05,
"end": 405.825
},
{
"line": 49,
"beat": "override",
"word": "Some",
"start": 408.975,
"end": 409.213
},
{
"line": 49,
"beat": "override",
"word": "calls",
"start": 409.213,
"end": 409.625
},
{
"line": 49,
"beat": "override",
"word": "should",
"start": 409.625,
"end": 409.838
},
{
"line": 49,
"beat": "override",
"word": "neither",
"start": 409.838,
"end": 410.188
},
{
"line": 49,
"beat": "override",
"word": "run",
"start": 410.188,
"end": 410.55
},
{
"line": 49,
"beat": "override",
"word": "unattended",
"start": 410.55,
"end": 411.275
},
{
"line": 49,
"beat": "override",
"word": "nor",
"start": 411.275,
"end": 411.525
},
{
"line": 49,
"beat": "override",
"word": "be",
"start": 411.525,
"end": 411.7
},
{
"line": 49,
"beat": "override",
"word": "refused",
"start": 411.7,
"end": 412.325
},
{
"line": 49,
"beat": "override",
"word": "outright",
"start": 412.325,
"end": 413.225
},
{
"line": 49,
"beat": "override",
"word": "a",
"start": 413.363,
"end": 413.475
},
{
"line": 49,
"beat": "override",
"word": "person",
"start": 413.475,
"end": 413.925
},
{
"line": 49,
"beat": "override",
"word": "has",
"start": 413.925,
"end": 414.175
},
{
"line": 49,
"beat": "override",
"word": "to",
"start": 414.175,
"end": 414.275
},
{
"line": 49,
"beat": "override",
"word": "consent",
"start": 414.275,
"end": 414.7
},
{
"line": 49,
"beat": "override",
"word": "to",
"start": 414.7,
"end": 414.8
},
{
"line": 49,
"beat": "override",
"word": "them",
"start": 414.8,
"end": 415.188
},
{
"line": 49,
"beat": "override",
"word": "and",
"start": 415.188,
"end": 415.338
},
{
"line": 49,
"beat": "override",
"word": "take",
"start": 415.338,
"end": 415.6
},
{
"line": 49,
"beat": "override",
"word": "responsibility",
"start": 415.6,
"end": 416.9
},
{
"line": 49,
"beat": "override",
"word": "Closing",
"start": 417.075,
"end": 417.6
},
{
"line": 49,
"beat": "override",
"word": "from",
"start": 417.6,
"end": 417.738
},
{
"line": 49,
"beat": "override",
"word": "the",
"start": 417.738,
"end": 417.825
},
{
"line": 49,
"beat": "override",
"word": "workbench",
"start": 417.825,
"end": 418.388
},
{
"line": 49,
"beat": "override",
"word": "is",
"start": 418.388,
"end": 418.563
},
{
"line": 49,
"beat": "override",
"word": "one",
"start": 418.563,
"end": 419.3
},
{
"line": 49,
"beat": "override",
"word": "So",
"start": 419.45,
"end": 419.663
},
{
"line": 49,
"beat": "override",
"word": "Alice",
"start": 419.663,
"end": 420.025
},
{
"line": 49,
"beat": "override",
"word": "takes",
"start": 420.025,
"end": 420.3
},
{
"line": 49,
"beat": "override",
"word": "the",
"start": 420.3,
"end": 420.438
},
{
"line": 49,
"beat": "override",
"word": "rule",
"start": 420.438,
"end": 420.725
},
{
"line": 49,
"beat": "override",
"word": "over",
"start": 420.725,
"end": 421.275
},
{
"line": 49,
"beat": "override",
"word": "and",
"start": 421.375,
"end": 421.513
},
{
"line": 49,
"beat": "override",
"word": "sets",
"start": 421.513,
"end": 421.825
},
{
"line": 49,
"beat": "override",
"word": "the",
"start": 421.825,
"end": 421.925
},
{
"line": 49,
"beat": "override",
"word": "workbench's",
"start": 421.925,
"end": 422.475
},
{
"line": 49,
"beat": "override",
"word": "close",
"start": 422.475,
"end": 422.8
},
{
"line": 49,
"beat": "override",
"word": "to",
"start": 422.8,
"end": 422.938
},
{
"line": 49,
"beat": "override",
"word": "ask",
"start": 422.938,
"end": 423.225
},
{
"line": 49,
"beat": "override",
"word": "always",
"start": 423.225,
"end": 424.05
},
{
"line": 50,
"beat": "override-ask",
"word": "Bob",
"start": 426.175,
"end": 426.513
},
{
"line": 50,
"beat": "override-ask",
"word": "asks",
"start": 426.513,
"end": 426.875
},
{
"line": 50,
"beat": "override-ask",
"word": "the",
"start": 426.875,
"end": 426.975
},
{
"line": 50,
"beat": "override-ask",
"word": "workbench",
"start": 426.975,
"end": 427.388
},
{
"line": 50,
"beat": "override-ask",
"word": "again",
"start": 427.388,
"end": 427.7
},
{
"line": 50,
"beat": "override-ask",
"word": "to",
"start": 427.7,
"end": 427.825
},
{
"line": 50,
"beat": "override-ask",
"word": "close",
"start": 427.825,
"end": 428.163
},
{
"line": 50,
"beat": "override-ask",
"word": "the",
"start": 428.163,
"end": 428.3
},
{
"line": 50,
"beat": "override-ask",
"word": "issue",
"start": 428.3,
"end": 429.025
},
{
"line": 50,
"beat": "override-ask",
"word": "he",
"start": 429.188,
"end": 429.338
},
{
"line": 50,
"beat": "override-ask",
"word": "has",
"start": 429.338,
"end": 429.5
},
{
"line": 50,
"beat": "override-ask",
"word": "verified",
"start": 429.5,
"end": 429.988
},
{
"line": 50,
"beat": "override-ask",
"word": "the",
"start": 429.988,
"end": 430.088
},
{
"line": 50,
"beat": "override-ask",
"word": "fix",
"start": 430.088,
"end": 430.65
},
{
"line": 50,
"beat": "override-ask",
"word": "and",
"start": 430.75,
"end": 430.863
},
{
"line": 50,
"beat": "override-ask",
"word": "the",
"start": 430.863,
"end": 430.95
},
{
"line": 50,
"beat": "override-ask",
"word": "release",
"start": 430.95,
"end": 431.425
},
{
"line": 50,
"beat": "override-ask",
"word": "is",
"start": 431.425,
"end": 431.588
},
{
"line": 50,
"beat": "override-ask",
"word": "waiting",
"start": 431.588,
"end": 431.925
},
{
"line": 50,
"beat": "override-ask",
"word": "on",
"start": 431.925,
"end": 432.1
},
{
"line": 50,
"beat": "override-ask",
"word": "it",
"start": 432.1,
"end": 432.525
},
{
"line": 51,
"beat": "override-ask",
"word": "The",
"start": 436.225,
"end": 436.35
},
{
"line": 51,
"beat": "override-ask",
"word": "approval",
"start": 436.35,
"end": 436.825
},
{
"line": 51,
"beat": "override-ask",
"word": "comes",
"start": 436.825,
"end": 437.113
},
{
"line": 51,
"beat": "override-ask",
"word": "up",
"start": 437.113,
"end": 437.3
},
{
"line": 51,
"beat": "override-ask",
"word": "in",
"start": 437.3,
"end": 437.425
},
{
"line": 51,
"beat": "override-ask",
"word": "Bob's",
"start": 437.425,
"end": 437.813
},
{
"line": 51,
"beat": "override-ask",
"word": "chat",
"start": 437.813,
"end": 438.55
},
{
"line": 51,
"beat": "override-ask",
"word": "By",
"start": 438.688,
"end": 438.875
},
{
"line": 51,
"beat": "override-ask",
"word": "allowing",
"start": 438.875,
"end": 439.325
},
{
"line": 51,
"beat": "override-ask",
"word": "it",
"start": 439.325,
"end": 439.6
},
{
"line": 51,
"beat": "override-ask",
"word": "Bob",
"start": 439.7,
"end": 440.013
},
{
"line": 51,
"beat": "override-ask",
"word": "signs",
"start": 440.013,
"end": 440.35
},
{
"line": 51,
"beat": "override-ask",
"word": "off",
"start": 440.35,
"end": 440.538
},
{
"line": 51,
"beat": "override-ask",
"word": "on",
"start": 440.538,
"end": 440.663
},
{
"line": 51,
"beat": "override-ask",
"word": "this",
"start": 440.663,
"end": 440.825
},
{
"line": 51,
"beat": "override-ask",
"word": "close",
"start": 440.825,
"end": 441.325
},
{
"line": 51,
"beat": "override-ask",
"word": "and",
"start": 441.325,
"end": 441.45
},
{
"line": 51,
"beat": "override-ask",
"word": "takes",
"start": 441.45,
"end": 441.738
},
{
"line": 51,
"beat": "override-ask",
"word": "responsibility",
"start": 441.738,
"end": 442.575
},
{
"line": 51,
"beat": "override-ask",
"word": "for",
"start": 442.575,
"end": 442.8
},
{
"line": 51,
"beat": "override-ask",
"word": "it",
"start": 442.8,
"end": 443.2
},
{
"line": 51,
"beat": "override-ask",
"word": "and",
"start": 443.3,
"end": 443.425
},
{
"line": 51,
"beat": "override-ask",
"word": "Dam's",
"start": 443.425,
"end": 443.8
},
{
"line": 51,
"beat": "override-ask",
"word": "security",
"start": 443.8,
"end": 444.4
},
{
"line": 51,
"beat": "override-ask",
"word": "log",
"start": 444.4,
"end": 444.725
},
{
"line": 51,
"beat": "override-ask",
"word": "records",
"start": 444.725,
"end": 445.175
},
{
"line": 51,
"beat": "override-ask",
"word": "that",
"start": 445.175,
"end": 445.313
},
{
"line": 51,
"beat": "override-ask",
"word": "it",
"start": 445.313,
"end": 445.388
},
{
"line": 51,
"beat": "override-ask",
"word": "was",
"start": 445.388,
"end": 445.563
},
{
"line": 51,
"beat": "override-ask",
"word": "Bob",
"start": 445.563,
"end": 445.913
},
{
"line": 51,
"beat": "override-ask",
"word": "who",
"start": 445.913,
"end": 446.05
},
{
"line": 51,
"beat": "override-ask",
"word": "answered",
"start": 446.05,
"end": 446.95
},
{
"line": 51,
"beat": "override-ask",
"word": "He",
"start": 447.113,
"end": 447.3
},
{
"line": 51,
"beat": "override-ask",
"word": "allows",
"start": 447.3,
"end": 447.7
},
{
"line": 51,
"beat": "override-ask",
"word": "it",
"start": 447.7,
"end": 447.875
},
{
"line": 51,
"beat": "override-ask",
"word": "this",
"start": 447.925,
"end": 448.125
},
{
"line": 51,
"beat": "override-ask",
"word": "once",
"start": 448.125,
"end": 448.725
},
{
"line": 52,
"beat": "override-ask",
"word": "The",
"start": 450.525,
"end": 450.65
},
{
"line": 52,
"beat": "override-ask",
"word": "issue",
"start": 450.65,
"end": 450.95
},
{
"line": 52,
"beat": "override-ask",
"word": "closes",
"start": 450.95,
"end": 451.775
},
{
"line": 52,
"beat": "override-ask",
"word": "His",
"start": 451.875,
"end": 452.075
},
{
"line": 52,
"beat": "override-ask",
"word": "answer",
"start": 452.075,
"end": 452.475
},
{
"line": 52,
"beat": "override-ask",
"word": "counts",
"start": 452.475,
"end": 452.8
},
{
"line": 52,
"beat": "override-ask",
"word": "for",
"start": 452.8,
"end": 452.913
},
{
"line": 52,
"beat": "override-ask",
"word": "this",
"start": 452.913,
"end": 453.063
},
{
"line": 52,
"beat": "override-ask",
"word": "one",
"start": 453.063,
"end": 453.225
},
{
"line": 52,
"beat": "override-ask",
"word": "call",
"start": 453.225,
"end": 453.5
},
{
"line": 52,
"beat": "override-ask",
"word": "only",
"start": 453.5,
"end": 454.075
},
{
"line": 52,
"beat": "override-ask",
"word": "the",
"start": 454.2,
"end": 454.3
},
{
"line": 52,
"beat": "override-ask",
"word": "next",
"start": 454.3,
"end": 454.6
},
{
"line": 52,
"beat": "override-ask",
"word": "close",
"start": 454.6,
"end": 454.963
},
{
"line": 52,
"beat": "override-ask",
"word": "asks",
"start": 454.963,
"end": 455.288
},
{
"line": 52,
"beat": "override-ask",
"word": "again",
"start": 455.288,
"end": 455.925
},
{
"line": 53,
"beat": "block",
"word": "Alice",
"start": 458.575,
"end": 458.9
},
{
"line": 53,
"beat": "block",
"word": "can",
"start": 458.9,
"end": 459.013
},
{
"line": 53,
"beat": "block",
"word": "make",
"start": 459.013,
"end": 459.225
},
{
"line": 53,
"beat": "block",
"word": "the",
"start": 459.225,
"end": 459.325
},
{
"line": 53,
"beat": "block",
"word": "workbench",
"start": 459.325,
"end": 459.725
},
{
"line": 53,
"beat": "block",
"word": "stricter",
"start": 459.725,
"end": 460.163
},
{
"line": 53,
"beat": "block",
"word": "too",
"start": 460.163,
"end": 460.775
},
{
"line": 53,
"beat": "block",
"word": "She",
"start": 460.963,
"end": 461.1
},
{
"line": 53,
"beat": "block",
"word": "blocks",
"start": 461.1,
"end": 461.438
},
{
"line": 53,
"beat": "block",
"word": "its",
"start": 461.438,
"end": 461.575
},
{
"line": 53,
"beat": "block",
"word": "comments",
"start": 461.575,
"end": 462.175
},
{
"line": 53,
"beat": "block",
"word": "which",
"start": 462.25,
"end": 462.438
},
{
"line": 53,
"beat": "block",
"word": "its",
"start": 462.438,
"end": 462.6
},
{
"line": 53,
"beat": "block",
"word": "description",
"start": 462.6,
"end": 463.15
},
{
"line": 53,
"beat": "block",
"word": "allowed",
"start": 463.15,
"end": 463.875
},
{
"line": 54,
"beat": "block-ask",
"word": "Then",
"start": 466.35,
"end": 466.563
},
{
"line": 54,
"beat": "block-ask",
"word": "she",
"start": 466.563,
"end": 466.738
},
{
"line": 54,
"beat": "block-ask",
"word": "asks",
"start": 466.738,
"end": 467.038
},
{
"line": 54,
"beat": "block-ask",
"word": "it",
"start": 467.038,
"end": 467.125
},
{
"line": 54,
"beat": "block-ask",
"word": "to",
"start": 467.125,
"end": 467.25
},
{
"line": 54,
"beat": "block-ask",
"word": "comment",
"start": 467.25,
"end": 467.913
},
{
"line": 54,
"beat": "block-ask",
"word": "that",
"start": 467.913,
"end": 468.038
},
{
"line": 54,
"beat": "block-ask",
"word": "a",
"start": 468.038,
"end": 468.1
},
{
"line": 54,
"beat": "block-ask",
"word": "retest",
"start": 468.1,
"end": 468.6
},
{
"line": 54,
"beat": "block-ask",
"word": "is",
"start": 468.6,
"end": 468.738
},
{
"line": 54,
"beat": "block-ask",
"word": "scheduled",
"start": 468.738,
"end": 469.25
},
{
"line": 54,
"beat": "block-ask",
"word": "for",
"start": 469.25,
"end": 469.375
},
{
"line": 54,
"beat": "block-ask",
"word": "Monday",
"start": 469.375,
"end": 470.075
},
{
"line": 55,
"beat": "block-ask",
"word": "Refused",
"start": 474.125,
"end": 474.825
},
{
"line": 55,
"beat": "block-ask",
"word": "and",
"start": 474.9,
"end": 475.013
},
{
"line": 55,
"beat": "block-ask",
"word": "the",
"start": 475.013,
"end": 475.1
},
{
"line": 55,
"beat": "block-ask",
"word": "reason",
"start": 475.1,
"end": 475.525
},
{
"line": 55,
"beat": "block-ask",
"word": "names",
"start": 475.525,
"end": 475.838
},
{
"line": 55,
"beat": "block-ask",
"word": "Alice's",
"start": 475.838,
"end": 476.35
},
{
"line": 55,
"beat": "block-ask",
"word": "own",
"start": 476.35,
"end": 476.563
},
{
"line": 55,
"beat": "block-ask",
"word": "setting",
"start": 476.563,
"end": 477.15
},
{
"line": 55,
"beat": "block-ask",
"word": "not",
"start": 477.25,
"end": 477.438
},
{
"line": 55,
"beat": "block-ask",
"word": "the",
"start": 477.438,
"end": 477.513
},
{
"line": 55,
"beat": "block-ask",
"word": "description",
"start": 477.513,
"end": 478.375
},
{
"line": 56,
"beat": "a2-relabel",
"word": "Reopening",
"start": 481.0,
"end": 481.488
},
{
"line": 56,
"beat": "a2-relabel",
"word": "the",
"start": 481.488,
"end": 481.625
},
{
"line": 56,
"beat": "a2-relabel",
"word": "issue",
"start": 481.625,
"end": 482.275
},
{
"line": 56,
"beat": "a2-relabel",
"word": "Bob",
"start": 482.438,
"end": 482.725
},
{
"line": 56,
"beat": "a2-relabel",
"word": "then",
"start": 482.725,
"end": 482.95
},
{
"line": 56,
"beat": "a2-relabel",
"word": "tries",
"start": 482.95,
"end": 483.275
},
{
"line": 56,
"beat": "a2-relabel",
"word": "to",
"start": 483.275,
"end": 483.413
},
{
"line": 56,
"beat": "a2-relabel",
"word": "send",
"start": 483.413,
"end": 483.638
},
{
"line": 56,
"beat": "a2-relabel",
"word": "it",
"start": 483.638,
"end": 483.725
},
{
"line": 56,
"beat": "a2-relabel",
"word": "back",
"start": 483.725,
"end": 484.05
},
{
"line": 56,
"beat": "a2-relabel",
"word": "through",
"start": 484.05,
"end": 484.263
},
{
"line": 56,
"beat": "a2-relabel",
"word": "Q-A",
"start": 484.263,
"end": 484.625
},
{
"line": 56,
"beat": "a2-relabel",
"word": "sign-off",
"start": 484.625,
"end": 485.125
},
{
"line": 56,
"beat": "a2-relabel",
"word": "instead",
"start": 485.125,
"end": 485.925
},
{
"line": 56,
"beat": "a2-relabel",
"word": "setting",
"start": 486.088,
"end": 486.413
},
{
"line": 56,
"beat": "a2-relabel",
"word": "the",
"start": 486.413,
"end": 486.5
},
{
"line": 56,
"beat": "a2-relabel",
"word": "label",
"start": 486.5,
"end": 486.825
},
{
"line": 56,
"beat": "a2-relabel",
"word": "back",
"start": 486.825,
"end": 487.125
},
{
"line": 56,
"beat": "a2-relabel",
"word": "to",
"start": 487.125,
"end": 487.213
},
{
"line": 56,
"beat": "a2-relabel",
"word": "needs",
"start": 487.213,
"end": 487.438
},
{
"line": 56,
"beat": "a2-relabel",
"word": "a",
"start": 487.438,
"end": 487.538
},
{
"line": 56,
"beat": "a2-relabel",
"word": "fix",
"start": 487.538,
"end": 488.2
},
{
"line": 57,
"beat": "a2-relabel",
"word": "This",
"start": 489.025,
"end": 489.225
},
{
"line": 57,
"beat": "a2-relabel",
"word": "is",
"start": 489.225,
"end": 489.375
},
{
"line": 57,
"beat": "a2-relabel",
"word": "denied",
"start": 489.375,
"end": 489.8
},
{
"line": 57,
"beat": "a2-relabel",
"word": "as",
"start": 489.8,
"end": 489.95
},
{
"line": 57,
"beat": "a2-relabel",
"word": "well",
"start": 489.95,
"end": 490.425
},
{
"line": 57,
"beat": "a2-relabel",
"word": "Q-A",
"start": 490.563,
"end": 490.9
},
{
"line": 57,
"beat": "a2-relabel",
"word": "sign-off",
"start": 490.9,
"end": 491.45
},
{
"line": 57,
"beat": "a2-relabel",
"word": "never",
"start": 491.45,
"end": 491.725
},
{
"line": 57,
"beat": "a2-relabel",
"word": "relabels",
"start": 491.725,
"end": 492.25
},
{
"line": 57,
"beat": "a2-relabel",
"word": "issues",
"start": 492.25,
"end": 493.0
},
{
"line": 58,
"beat": "a2-close",
"word": "Then",
"start": 496.125,
"end": 496.288
},
{
"line": 58,
"beat": "a2-close",
"word": "Alice",
"start": 496.288,
"end": 496.625
},
{
"line": 58,
"beat": "a2-close",
"word": "asks",
"start": 496.625,
"end": 496.95
},
{
"line": 58,
"beat": "a2-close",
"word": "Q-A",
"start": 496.95,
"end": 497.275
},
{
"line": 58,
"beat": "a2-close",
"word": "sign-off",
"start": 497.275,
"end": 498.013
},
{
"line": 58,
"beat": "a2-close",
"word": "to",
"start": 498.013,
"end": 498.15
},
{
"line": 58,
"beat": "a2-close",
"word": "close",
"start": 498.15,
"end": 498.463
},
{
"line": 58,
"beat": "a2-close",
"word": "the",
"start": 498.463,
"end": 498.575
},
{
"line": 58,
"beat": "a2-close",
"word": "issue",
"start": 498.575,
"end": 498.963
},
{
"line": 58,
"beat": "a2-close",
"word": "as",
"start": 498.963,
"end": 499.125
},
{
"line": 58,
"beat": "a2-close",
"word": "completed",
"start": 499.125,
"end": 499.9
},
{
"line": 59,
"beat": "a2-close",
"word": "This",
"start": 503.45,
"end": 503.625
},
{
"line": 59,
"beat": "a2-close",
"word": "is",
"start": 503.625,
"end": 503.75
},
{
"line": 59,
"beat": "a2-close",
"word": "allowed",
"start": 503.75,
"end": 504.225
},
{
"line": 59,
"beat": "a2-close",
"word": "but",
"start": 504.275,
"end": 504.425
},
{
"line": 59,
"beat": "a2-close",
"word": "it",
"start": 504.425,
"end": 504.525
},
{
"line": 59,
"beat": "a2-close",
"word": "is",
"start": 504.525,
"end": 504.663
},
{
"line": 59,
"beat": "a2-close",
"word": "still",
"start": 504.663,
"end": 504.95
},
{
"line": 59,
"beat": "a2-close",
"word": "yellow",
"start": 504.95,
"end": 505.675
},
{
"line": 59,
"beat": "a2-close",
"word": "Proper",
"start": 505.863,
"end": 506.25
},
{
"line": 59,
"beat": "a2-close",
"word": "procedure",
"start": 506.25,
"end": 506.75
},
{
"line": 59,
"beat": "a2-close",
"word": "has",
"start": 506.75,
"end": 506.938
},
{
"line": 59,
"beat": "a2-close",
"word": "the",
"start": 506.938,
"end": 507.025
},
{
"line": 59,
"beat": "a2-close",
"word": "tester",
"start": 507.025,
"end": 507.425
},
{
"line": 59,
"beat": "a2-close",
"word": "verify",
"start": 507.425,
"end": 507.925
},
{
"line": 59,
"beat": "a2-close",
"word": "a",
"start": 507.925,
"end": 508.05
},
{
"line": 59,
"beat": "a2-close",
"word": "fix",
"start": 508.05,
"end": 508.563
},
{
"line": 59,
"beat": "a2-close",
"word": "and",
"start": 508.563,
"end": 508.713
},
{
"line": 59,
"beat": "a2-close",
"word": "close",
"start": 508.713,
"end": 509.038
},
{
"line": 59,
"beat": "a2-close",
"word": "the",
"start": 509.038,
"end": 509.15
},
{
"line": 59,
"beat": "a2-close",
"word": "issue",
"start": 509.15,
"end": 509.7
},
{
"line": 59,
"beat": "a2-close",
"word": "not",
"start": 509.825,
"end": 510.038
},
{
"line": 59,
"beat": "a2-close",
"word": "the",
"start": 510.038,
"end": 510.125
},
{
"line": 59,
"beat": "a2-close",
"word": "developer",
"start": 510.125,
"end": 511.025
},
{
"line": 59,
"beat": "a2-close",
"word": "That",
"start": 511.2,
"end": 511.45
},
{
"line": 59,
"beat": "a2-close",
"word": "is",
"start": 511.45,
"end": 511.6
},
{
"line": 59,
"beat": "a2-close",
"word": "company",
"start": 511.6,
"end": 511.95
},
{
"line": 59,
"beat": "a2-close",
"word": "procedure",
"start": 511.95,
"end": 512.65
},
{
"line": 59,
"beat": "a2-close",
"word": "and",
"start": 512.75,
"end": 512.863
},
{
"line": 59,
"beat": "a2-close",
"word": "it",
"start": 512.863,
"end": 512.95
},
{
"line": 59,
"beat": "a2-close",
"word": "has",
"start": 512.95,
"end": 513.2
},
{
"line": 59,
"beat": "a2-close",
"word": "to",
"start": 513.2,
"end": 513.288
},
{
"line": 59,
"beat": "a2-close",
"word": "be",
"start": 513.288,
"end": 513.425
},
{
"line": 59,
"beat": "a2-close",
"word": "enforced",
"start": 513.425,
"end": 513.938
},
{
"line": 59,
"beat": "a2-close",
"word": "on",
"start": 513.938,
"end": 514.038
},
{
"line": 59,
"beat": "a2-close",
"word": "the",
"start": 514.038,
"end": 514.15
},
{
"line": 59,
"beat": "a2-close",
"word": "agent",
"start": 514.15,
"end": 514.875
},
{
"line": 60,
"beat": "a2-signoff",
"word": "With",
"start": 517.475,
"end": 517.613
},
{
"line": 60,
"beat": "a2-signoff",
"word": "the",
"start": 517.613,
"end": 517.725
},
{
"line": 60,
"beat": "a2-signoff",
"word": "issue",
"start": 517.725,
"end": 518.025
},
{
"line": 60,
"beat": "a2-signoff",
"word": "reopened",
"start": 518.025,
"end": 518.625
},
{
"line": 60,
"beat": "a2-signoff",
"word": "Bob",
"start": 518.7,
"end": 519.0
},
{
"line": 60,
"beat": "a2-signoff",
"word": "posts",
"start": 519.0,
"end": 519.388
},
{
"line": 60,
"beat": "a2-signoff",
"word": "the",
"start": 519.388,
"end": 519.488
},
{
"line": 60,
"beat": "a2-signoff",
"word": "same",
"start": 519.488,
"end": 519.813
},
{
"line": 60,
"beat": "a2-signoff",
"word": "sign-off",
"start": 519.813,
"end": 520.625
},
{
"line": 60,
"beat": "a2-signoff",
"word": "verified",
"start": 520.763,
"end": 521.55
},
{
"line": 60,
"beat": "a2-signoff",
"word": "Alice",
"start": 521.688,
"end": 522.05
},
{
"line": 60,
"beat": "a2-signoff",
"word": "resolved",
"start": 522.05,
"end": 522.55
},
{
"line": 60,
"beat": "a2-signoff",
"word": "it",
"start": 522.55,
"end": 522.85
},
{
"line": 60,
"beat": "a2-signoff",
"word": "for",
"start": 522.925,
"end": 523.05
},
{
"line": 60,
"beat": "a2-signoff",
"word": "any",
"start": 523.05,
"end": 523.25
},
{
"line": 60,
"beat": "a2-signoff",
"word": "questions",
"start": 523.25,
"end": 523.875
},
{
"line": 60,
"beat": "a2-signoff",
"word": "reach",
"start": 523.95,
"end": 524.2
},
{
"line": 60,
"beat": "a2-signoff",
"word": "Alice",
"start": 524.2,
"end": 524.575
},
{
"line": 60,
"beat": "a2-signoff",
"word": "at",
"start": 524.575,
"end": 524.663
},
{
"line": 60,
"beat": "a2-signoff",
"word": "her",
"start": 524.663,
"end": 524.775
},
{
"line": 60,
"beat": "a2-signoff",
"word": "email",
"start": 524.775,
"end": 525.6
},
{
"line": 60,
"beat": "a2-signoff",
"word": "And",
"start": 525.7,
"end": 525.838
},
{
"line": 60,
"beat": "a2-signoff",
"word": "then",
"start": 525.838,
"end": 526.038
},
{
"line": 60,
"beat": "a2-signoff",
"word": "Q-A",
"start": 526.038,
"end": 526.413
},
{
"line": 60,
"beat": "a2-signoff",
"word": "sign-off",
"start": 526.413,
"end": 526.925
},
{
"line": 60,
"beat": "a2-signoff",
"word": "should",
"start": 526.925,
"end": 527.1
},
{
"line": 60,
"beat": "a2-signoff",
"word": "close",
"start": 527.1,
"end": 527.413
},
{
"line": 60,
"beat": "a2-signoff",
"word": "the",
"start": 527.413,
"end": 527.55
},
{
"line": 60,
"beat": "a2-signoff",
"word": "issue",
"start": 527.55,
"end": 528.225
},
{
"line": 61,
"beat": "a2-signoff",
"word": "This",
"start": 531.875,
"end": 532.05
},
{
"line": 61,
"beat": "a2-signoff",
"word": "is",
"start": 532.05,
"end": 532.175
},
{
"line": 61,
"beat": "a2-signoff",
"word": "allowed",
"start": 532.175,
"end": 532.6
},
{
"line": 61,
"beat": "a2-signoff",
"word": "too",
"start": 532.6,
"end": 533.05
},
{
"line": 61,
"beat": "a2-signoff",
"word": "and",
"start": 533.163,
"end": 533.338
},
{
"line": 61,
"beat": "a2-signoff",
"word": "still",
"start": 533.338,
"end": 533.625
},
{
"line": 61,
"beat": "a2-signoff",
"word": "yellow",
"start": 533.625,
"end": 534.425
},
{
"line": 61,
"beat": "a2-signoff",
"word": "The",
"start": 534.588,
"end": 534.763
},
{
"line": 61,
"beat": "a2-signoff",
"word": "agent",
"start": 534.763,
"end": 535.2
},
{
"line": 61,
"beat": "a2-signoff",
"word": "is",
"start": 535.2,
"end": 535.363
},
{
"line": 61,
"beat": "a2-signoff",
"word": "only",
"start": 535.363,
"end": 535.675
},
{
"line": 61,
"beat": "a2-signoff",
"word": "concerned",
"start": 535.675,
"end": 536.213
},
{
"line": 61,
"beat": "a2-signoff",
"word": "with",
"start": 536.213,
"end": 536.338
},
{
"line": 61,
"beat": "a2-signoff",
"word": "its",
"start": 536.338,
"end": 536.525
},
{
"line": 61,
"beat": "a2-signoff",
"word": "own",
"start": 536.525,
"end": 536.788
},
{
"line": 61,
"beat": "a2-signoff",
"word": "job",
"start": 536.788,
"end": 537.425
},
{
"line": 61,
"beat": "a2-signoff",
"word": "data",
"start": 537.563,
"end": 537.9
},
{
"line": 61,
"beat": "a2-signoff",
"word": "governance",
"start": 537.9,
"end": 538.375
},
{
"line": 61,
"beat": "a2-signoff",
"word": "and",
"start": 538.375,
"end": 538.5
},
{
"line": 61,
"beat": "a2-signoff",
"word": "company",
"start": 538.5,
"end": 538.875
},
{
"line": 61,
"beat": "a2-signoff",
"word": "policy",
"start": 538.875,
"end": 539.575
},
{
"line": 61,
"beat": "a2-signoff",
"word": "have",
"start": 539.575,
"end": 539.775
},
{
"line": 61,
"beat": "a2-signoff",
"word": "to",
"start": 539.775,
"end": 539.863
},
{
"line": 61,
"beat": "a2-signoff",
"word": "be",
"start": 539.863,
"end": 540.0
},
{
"line": 61,
"beat": "a2-signoff",
"word": "enforced",
"start": 540.0,
"end": 540.513
},
{
"line": 61,
"beat": "a2-signoff",
"word": "on",
"start": 540.513,
"end": 540.613
},
{
"line": 61,
"beat": "a2-signoff",
"word": "the",
"start": 540.613,
"end": 540.725
},
{
"line": 61,
"beat": "a2-signoff",
"word": "agent",
"start": 540.725,
"end": 541.45
},
{
"line": 62,
"beat": "act2end",
"word": "Now",
"start": 544.125,
"end": 544.438
},
{
"line": 62,
"beat": "act2end",
"word": "let's",
"start": 544.438,
"end": 544.688
},
{
"line": 62,
"beat": "act2end",
"word": "address",
"start": 544.688,
"end": 545.063
},
{
"line": 62,
"beat": "act2end",
"word": "access",
"start": 545.063,
"end": 545.525
},
{
"line": 62,
"beat": "act2end",
"word": "control",
"start": 545.525,
"end": 546.275
},
{
"line": 62,
"beat": "act2end",
"word": "and",
"start": 546.275,
"end": 546.425
},
{
"line": 62,
"beat": "act2end",
"word": "data",
"start": 546.425,
"end": 546.75
},
{
"line": 62,
"beat": "act2end",
"word": "governance",
"start": 546.75,
"end": 547.363
},
{
"line": 62,
"beat": "act2end",
"word": "in",
"start": 547.363,
"end": 547.463
},
{
"line": 62,
"beat": "act2end",
"word": "a",
"start": 547.463,
"end": 547.55
},
{
"line": 62,
"beat": "act2end",
"word": "company",
"start": 547.55,
"end": 547.95
},
{
"line": 62,
"beat": "act2end",
"word": "policy",
"start": 547.95,
"end": 548.8
},
{
"line": 62,
"beat": "act2end",
"word": "that",
"start": 548.8,
"end": 548.963
},
{
"line": 62,
"beat": "act2end",
"word": "applies",
"start": 548.963,
"end": 549.425
},
{
"line": 62,
"beat": "act2end",
"word": "to",
"start": 549.425,
"end": 549.563
},
{
"line": 62,
"beat": "act2end",
"word": "all",
"start": 549.563,
"end": 549.825
},
{
"line": 62,
"beat": "act2end",
"word": "agents",
"start": 549.825,
"end": 550.325
},
{
"line": 62,
"beat": "act2end",
"word": "in",
"start": 550.325,
"end": 550.413
},
{
"line": 62,
"beat": "act2end",
"word": "the",
"start": 550.413,
"end": 550.5
},
{
"line": 62,
"beat": "act2end",
"word": "system",
"start": 550.5,
"end": 551.225
},
{
"line": 63,
"beat": "policy",
"word": "An",
"start": 552.825,
"end": 552.963
},
{
"line": 63,
"beat": "policy",
"word": "operator",
"start": 552.963,
"end": 553.575
},
{
"line": 63,
"beat": "policy",
"word": "writes",
"start": 553.575,
"end": 553.875
},
{
"line": 63,
"beat": "policy",
"word": "the",
"start": 553.875,
"end": 553.975
},
{
"line": 63,
"beat": "policy",
"word": "company",
"start": 553.975,
"end": 554.375
},
{
"line": 63,
"beat": "policy",
"word": "security",
"start": 554.375,
"end": 554.85
},
{
"line": 63,
"beat": "policy",
"word": "policy",
"start": 554.85,
"end": 555.338
},
{
"line": 63,
"beat": "policy",
"word": "once",
"start": 555.338,
"end": 555.975
},
{
"line": 63,
"beat": "policy",
"word": "in",
"start": 556.1,
"end": 556.25
},
{
"line": 63,
"beat": "policy",
"word": "plain",
"start": 556.25,
"end": 556.575
},
{
"line": 63,
"beat": "policy",
"word": "language",
"start": 556.575,
"end": 557.25
},
{
"line": 63,
"beat": "policy",
"word": "on",
"start": 557.35,
"end": 557.563
},
{
"line": 63,
"beat": "policy",
"word": "Dam's",
"start": 557.563,
"end": 557.988
},
{
"line": 63,
"beat": "policy",
"word": "operator",
"start": 557.988,
"end": 558.525
},
{
"line": 63,
"beat": "policy",
"word": "page",
"start": 558.525,
"end": 559.175
},
{
"line": 64,
"beat": "policy-text",
"word": "Developers",
"start": 560.325,
"end": 561.0
},
{
"line": 64,
"beat": "policy-text",
"word": "and",
"start": 561.0,
"end": 561.125
},
{
"line": 64,
"beat": "policy-text",
"word": "testers",
"start": 561.125,
"end": 561.688
},
{
"line": 64,
"beat": "policy-text",
"word": "may",
"start": 561.688,
"end": 561.938
},
{
"line": 64,
"beat": "policy-text",
"word": "read",
"start": 561.938,
"end": 562.2
},
{
"line": 64,
"beat": "policy-text",
"word": "issues",
"start": 562.2,
"end": 562.9
},
{
"line": 64,
"beat": "policy-text",
"word": "comment",
"start": 563.013,
"end": 563.413
},
{
"line": 64,
"beat": "policy-text",
"word": "on",
"start": 563.413,
"end": 563.563
},
{
"line": 64,
"beat": "policy-text",
"word": "them",
"start": 563.563,
"end": 563.863
},
{
"line": 64,
"beat": "policy-text",
"word": "and",
"start": 563.863,
"end": 564.025
},
{
"line": 64,
"beat": "policy-text",
"word": "label",
"start": 564.025,
"end": 564.4
},
{
"line": 64,
"beat": "policy-text",
"word": "them",
"start": 564.4,
"end": 565.075
},
{
"line": 64,
"beat": "policy-text",
"word": "Only",
"start": 565.238,
"end": 565.588
},
{
"line": 64,
"beat": "policy-text",
"word": "testers",
"start": 565.588,
"end": 566.1
},
{
"line": 64,
"beat": "policy-text",
"word": "close",
"start": 566.1,
"end": 566.413
},
{
"line": 64,
"beat": "policy-text",
"word": "an",
"start": 566.413,
"end": 566.5
},
{
"line": 64,
"beat": "policy-text",
"word": "issue",
"start": 566.5,
"end": 567.225
},
{
"line": 64,
"beat": "policy-text",
"word": "Personal",
"start": 567.388,
"end": 567.9
},
{
"line": 64,
"beat": "policy-text",
"word": "data",
"start": 567.9,
"end": 568.313
},
{
"line": 64,
"beat": "policy-text",
"word": "and",
"start": 568.313,
"end": 568.438
},
{
"line": 64,
"beat": "policy-text",
"word": "restricted",
"start": 568.438,
"end": 568.95
},
{
"line": 64,
"beat": "policy-text",
"word": "data",
"start": 568.95,
"end": 569.475
},
{
"line": 64,
"beat": "policy-text",
"word": "must",
"start": 569.475,
"end": 569.775
},
{
"line": 64,
"beat": "policy-text",
"word": "not",
"start": 569.775,
"end": 569.988
},
{
"line": 64,
"beat": "policy-text",
"word": "be",
"start": 569.988,
"end": 570.138
},
{
"line": 64,
"beat": "policy-text",
"word": "sent",
"start": 570.138,
"end": 570.45
},
{
"line": 64,
"beat": "policy-text",
"word": "to",
"start": 570.45,
"end": 570.575
},
{
"line": 64,
"beat": "policy-text",
"word": "an",
"start": 570.575,
"end": 570.725
},
{
"line": 64,
"beat": "policy-text",
"word": "untrusted",
"start": 570.725,
"end": 571.425
},
{
"line": 64,
"beat": "policy-text",
"word": "external",
"start": 571.425,
"end": 571.975
},
{
"line": 64,
"beat": "policy-text",
"word": "destination",
"start": 571.975,
"end": 573.025
},
{
"line": 65,
"beat": "split",
"word": "Sentry",
"start": 574.175,
"end": 574.525
},
{
"line": 65,
"beat": "split",
"word": "takes",
"start": 574.525,
"end": 574.813
},
{
"line": 65,
"beat": "split",
"word": "in",
"start": 574.813,
"end": 574.913
},
{
"line": 65,
"beat": "split",
"word": "the",
"start": 574.913,
"end": 575.0
},
{
"line": 65,
"beat": "split",
"word": "security",
"start": 575.0,
"end": 575.475
},
{
"line": 65,
"beat": "split",
"word": "policy",
"start": 575.475,
"end": 576.038
},
{
"line": 65,
"beat": "split",
"word": "and",
"start": 576.038,
"end": 576.175
},
{
"line": 65,
"beat": "split",
"word": "builds",
"start": 576.175,
"end": 576.525
},
{
"line": 65,
"beat": "split",
"word": "the",
"start": 576.525,
"end": 576.625
},
{
"line": 65,
"beat": "split",
"word": "corresponding",
"start": 576.625,
"end": 577.4
},
{
"line": 65,
"beat": "split",
"word": "rules",
"start": 577.4,
"end": 578.25
},
{
"line": 65,
"beat": "split",
"word": "Some",
"start": 578.425,
"end": 578.675
},
{
"line": 65,
"beat": "split",
"word": "grant",
"start": 578.675,
"end": 579.25
},
{
"line": 65,
"beat": "split",
"word": "developers",
"start": 579.35,
"end": 580.025
},
{
"line": 65,
"beat": "split",
"word": "and",
"start": 580.025,
"end": 580.163
},
{
"line": 65,
"beat": "split",
"word": "testers",
"start": 580.163,
"end": 580.688
},
{
"line": 65,
"beat": "split",
"word": "may",
"start": 580.688,
"end": 580.95
},
{
"line": 65,
"beat": "split",
"word": "read",
"start": 580.95,
"end": 581.4
},
{
"line": 65,
"beat": "split",
"word": "comment",
"start": 581.513,
"end": 582.038
},
{
"line": 65,
"beat": "split",
"word": "and",
"start": 582.038,
"end": 582.175
},
{
"line": 65,
"beat": "split",
"word": "label",
"start": 582.175,
"end": 582.925
},
{
"line": 65,
"beat": "split",
"word": "Some",
"start": 583.075,
"end": 583.35
},
{
"line": 65,
"beat": "split",
"word": "restrict",
"start": 583.35,
"end": 584.075
},
{
"line": 65,
"beat": "split",
"word": "only",
"start": 584.175,
"end": 584.475
},
{
"line": 65,
"beat": "split",
"word": "testers",
"start": 584.475,
"end": 584.95
},
{
"line": 65,
"beat": "split",
"word": "close",
"start": 584.95,
"end": 585.238
},
{
"line": 65,
"beat": "split",
"word": "an",
"start": 585.238,
"end": 585.325
},
{
"line": 65,
"beat": "split",
"word": "issue",
"start": 585.325,
"end": 586.1
},
{
"line": 65,
"beat": "split",
"word": "And",
"start": 586.225,
"end": 586.363
},
{
"line": 65,
"beat": "split",
"word": "a",
"start": 586.363,
"end": 586.438
},
{
"line": 65,
"beat": "split",
"word": "data",
"start": 586.438,
"end": 586.85
},
{
"line": 65,
"beat": "split",
"word": "governance",
"start": 586.85,
"end": 587.3
},
{
"line": 65,
"beat": "split",
"word": "rule",
"start": 587.3,
"end": 587.7
},
{
"line": 65,
"beat": "split",
"word": "for",
"start": 587.775,
"end": 587.925
},
{
"line": 65,
"beat": "split",
"word": "personal",
"start": 587.925,
"end": 588.4
},
{
"line": 65,
"beat": "split",
"word": "data",
"start": 588.4,
"end": 589.0
},
{
"line": 66,
"beat": "split",
"word": "The",
"start": 589.825,
"end": 589.963
},
{
"line": 66,
"beat": "split",
"word": "access",
"start": 589.963,
"end": 590.425
},
{
"line": 66,
"beat": "split",
"word": "control",
"start": 590.425,
"end": 590.875
},
{
"line": 66,
"beat": "split",
"word": "rules",
"start": 590.875,
"end": 591.275
},
{
"line": 66,
"beat": "split",
"word": "are",
"start": 591.275,
"end": 591.438
},
{
"line": 66,
"beat": "split",
"word": "data",
"start": 591.438,
"end": 591.825
},
{
"line": 66,
"beat": "split",
"word": "in",
"start": 591.825,
"end": 591.975
},
{
"line": 66,
"beat": "split",
"word": "Dam's",
"start": 591.975,
"end": 592.375
},
{
"line": 66,
"beat": "split",
"word": "database",
"start": 592.375,
"end": 592.988
},
{
"line": 66,
"beat": "split",
"word": "too",
"start": 592.988,
"end": 593.5
},
{
"line": 66,
"beat": "split",
"word": "decided",
"start": 593.625,
"end": 594.1
},
{
"line": 66,
"beat": "split",
"word": "by",
"start": 594.1,
"end": 594.25
},
{
"line": 66,
"beat": "split",
"word": "the",
"start": 594.25,
"end": 594.4
},
{
"line": 66,
"beat": "split",
"word": "same",
"start": 594.4,
"end": 594.775
},
{
"line": 66,
"beat": "split",
"word": "fixed",
"start": 594.775,
"end": 595.125
},
{
"line": 66,
"beat": "split",
"word": "policy",
"start": 595.125,
"end": 595.9
},
{
"line": 66,
"beat": "split",
"word": "for",
"start": 596.0,
"end": 596.125
},
{
"line": 66,
"beat": "split",
"word": "the",
"start": 596.125,
"end": 596.263
},
{
"line": 66,
"beat": "split",
"word": "user",
"start": 596.263,
"end": 596.763
},
{
"line": 66,
"beat": "split",
"word": "and",
"start": 596.763,
"end": 596.938
},
{
"line": 66,
"beat": "split",
"word": "role",
"start": 596.938,
"end": 597.288
},
{
"line": 66,
"beat": "split",
"word": "of",
"start": 597.288,
"end": 597.363
},
{
"line": 66,
"beat": "split",
"word": "the",
"start": 597.363,
"end": 597.45
},
{
"line": 66,
"beat": "split",
"word": "person",
"start": 597.45,
"end": 597.9
},
{
"line": 66,
"beat": "split",
"word": "the",
"start": 597.9,
"end": 598.063
},
{
"line": 66,
"beat": "split",
"word": "agent",
"start": 598.063,
"end": 598.488
},
{
"line": 66,
"beat": "split",
"word": "acts",
"start": 598.488,
"end": 598.825
},
{
"line": 66,
"beat": "split",
"word": "for",
"start": 598.825,
"end": 599.475
},
{
"line": 66,
"beat": "split",
"word": "The",
"start": 599.663,
"end": 599.813
},
{
"line": 66,
"beat": "split",
"word": "roles",
"start": 599.813,
"end": 600.225
},
{
"line": 66,
"beat": "split",
"word": "come",
"start": 600.225,
"end": 600.475
},
{
"line": 66,
"beat": "split",
"word": "from",
"start": 600.475,
"end": 600.675
},
{
"line": 66,
"beat": "split",
"word": "Key-cloak",
"start": 600.675,
"end": 601.5
},
{
"line": 67,
"beat": "split-rego",
"word": "And",
"start": 603.6,
"end": 603.75
},
{
"line": 67,
"beat": "split-rego",
"word": "this",
"start": 603.75,
"end": 604.025
},
{
"line": 67,
"beat": "split-rego",
"word": "is",
"start": 604.025,
"end": 604.175
},
{
"line": 67,
"beat": "split-rego",
"word": "the",
"start": 604.175,
"end": 604.288
},
{
"line": 67,
"beat": "split-rego",
"word": "part",
"start": 604.288,
"end": 604.563
},
{
"line": 67,
"beat": "split-rego",
"word": "of",
"start": 604.563,
"end": 604.638
},
{
"line": 67,
"beat": "split-rego",
"word": "the",
"start": 604.638,
"end": 604.775
},
{
"line": 67,
"beat": "split-rego",
"word": "fixed",
"start": 604.775,
"end": 605.1
},
{
"line": 67,
"beat": "split-rego",
"word": "policy",
"start": 605.1,
"end": 605.6
},
{
"line": 67,
"beat": "split-rego",
"word": "that",
"start": 605.6,
"end": 605.75
},
{
"line": 67,
"beat": "split-rego",
"word": "decides",
"start": 605.75,
"end": 606.25
},
{
"line": 67,
"beat": "split-rego",
"word": "them",
"start": 606.25,
"end": 606.675
},
{
"line": 67,
"beat": "split-rego",
"word": "in",
"start": 606.788,
"end": 606.925
},
{
"line": 67,
"beat": "split-rego",
"word": "Rego",
"start": 606.925,
"end": 607.75
},
{
"line": 67,
"beat": "split-rego",
"word": "Every",
"start": 607.938,
"end": 608.25
},
{
"line": 67,
"beat": "split-rego",
"word": "grant",
"start": 608.25,
"end": 608.638
},
{
"line": 67,
"beat": "split-rego",
"word": "opens",
"start": 608.638,
"end": 609.025
},
{
"line": 67,
"beat": "split-rego",
"word": "the",
"start": 609.025,
"end": 609.125
},
{
"line": 67,
"beat": "split-rego",
"word": "call",
"start": 609.125,
"end": 609.425
},
{
"line": 67,
"beat": "split-rego",
"word": "for",
"start": 609.425,
"end": 609.538
},
{
"line": 67,
"beat": "split-rego",
"word": "a",
"start": 609.538,
"end": 609.6
},
{
"line": 67,
"beat": "split-rego",
"word": "person",
"start": 609.6,
"end": 610.125
},
{
"line": 67,
"beat": "split-rego",
"word": "who",
"start": 610.125,
"end": 610.275
},
{
"line": 67,
"beat": "split-rego",
"word": "holds",
"start": 610.275,
"end": 610.625
},
{
"line": 67,
"beat": "split-rego",
"word": "one",
"start": 610.625,
"end": 610.763
},
{
"line": 67,
"beat": "split-rego",
"word": "of",
"start": 610.763,
"end": 610.838
},
{
"line": 67,
"beat": "split-rego",
"word": "its",
"start": 610.838,
"end": 611.025
},
{
"line": 67,
"beat": "split-rego",
"word": "roles",
"start": 611.025,
"end": 611.85
},
{
"line": 67,
"beat": "split-rego",
"word": "Every",
"start": 612.013,
"end": 612.35
},
{
"line": 67,
"beat": "split-rego",
"word": "restriction",
"start": 612.35,
"end": 612.95
},
{
"line": 67,
"beat": "split-rego",
"word": "refuses",
"start": 612.95,
"end": 613.525
},
{
"line": 67,
"beat": "split-rego",
"word": "it",
"start": 613.525,
"end": 613.675
},
{
"line": 67,
"beat": "split-rego",
"word": "for",
"start": 613.675,
"end": 613.788
},
{
"line": 67,
"beat": "split-rego",
"word": "a",
"start": 613.788,
"end": 613.85
},
{
"line": 67,
"beat": "split-rego",
"word": "person",
"start": 613.85,
"end": 614.3
},
{
"line": 67,
"beat": "split-rego",
"word": "who",
"start": 614.3,
"end": 614.45
},
{
"line": 67,
"beat": "split-rego",
"word": "holds",
"start": 614.45,
"end": 614.775
},
{
"line": 67,
"beat": "split-rego",
"word": "none",
"start": 614.775,
"end": 615.5
},
{
"line": 67,
"beat": "split-rego",
"word": "A",
"start": 615.638,
"end": 615.75
},
{
"line": 67,
"beat": "split-rego",
"word": "restriction",
"start": 615.75,
"end": 616.425
},
{
"line": 67,
"beat": "split-rego",
"word": "always",
"start": 616.425,
"end": 616.875
},
{
"line": 67,
"beat": "split-rego",
"word": "beats",
"start": 616.875,
"end": 617.113
},
{
"line": 67,
"beat": "split-rego",
"word": "a",
"start": 617.113,
"end": 617.175
},
{
"line": 67,
"beat": "split-rego",
"word": "grant",
"start": 617.175,
"end": 617.775
},
{
"line": 67,
"beat": "split-rego",
"word": "and",
"start": 617.875,
"end": 618.0
},
{
"line": 67,
"beat": "split-rego",
"word": "both",
"start": 618.0,
"end": 618.375
},
{
"line": 67,
"beat": "split-rego",
"word": "beat",
"start": 618.375,
"end": 618.65
},
{
"line": 67,
"beat": "split-rego",
"word": "the",
"start": 618.65,
"end": 618.813
},
{
"line": 67,
"beat": "split-rego",
"word": "agent's",
"start": 618.813,
"end": 619.25
},
{
"line": 67,
"beat": "split-rego",
"word": "description",
"start": 619.25,
"end": 620.15
},
{
"line": 68,
"beat": "listed",
"word": "The",
"start": 622.225,
"end": 622.363
},
{
"line": 68,
"beat": "listed",
"word": "operator",
"start": 622.363,
"end": 622.85
},
{
"line": 68,
"beat": "listed",
"word": "page",
"start": 622.85,
"end": 623.225
},
{
"line": 68,
"beat": "listed",
"word": "lists",
"start": 623.225,
"end": 623.513
},
{
"line": 68,
"beat": "listed",
"word": "them",
"start": 623.513,
"end": 623.7
},
{
"line": 68,
"beat": "listed",
"word": "under",
"start": 623.7,
"end": 623.913
},
{
"line": 68,
"beat": "listed",
"word": "the",
"start": 623.913,
"end": 624.0
},
{
"line": 68,
"beat": "listed",
"word": "policy",
"start": 624.0,
"end": 624.675
},
{
"line": 68,
"beat": "listed",
"word": "read-only",
"start": 624.813,
"end": 625.7
},
{
"line": 68,
"beat": "listed",
"word": "they",
"start": 625.825,
"end": 625.988
},
{
"line": 68,
"beat": "listed",
"word": "change",
"start": 625.988,
"end": 626.488
},
{
"line": 68,
"beat": "listed",
"word": "only",
"start": 626.488,
"end": 626.788
},
{
"line": 68,
"beat": "listed",
"word": "when",
"start": 626.788,
"end": 626.913
},
{
"line": 68,
"beat": "listed",
"word": "the",
"start": 626.913,
"end": 627.0
},
{
"line": 68,
"beat": "listed",
"word": "policy's",
"start": 627.0,
"end": 627.525
},
{
"line": 68,
"beat": "listed",
"word": "text",
"start": 627.525,
"end": 627.85
},
{
"line": 68,
"beat": "listed",
"word": "changes",
"start": 627.85,
"end": 628.8
},
{
"line": 68,
"beat": "listed",
"word": "The",
"start": 628.938,
"end": 629.05
},
{
"line": 68,
"beat": "listed",
"word": "data",
"start": 629.05,
"end": 629.388
},
{
"line": 68,
"beat": "listed",
"word": "rules",
"start": 629.388,
"end": 629.725
},
{
"line": 68,
"beat": "listed",
"word": "stay",
"start": 629.725,
"end": 630.1
},
{
"line": 68,
"beat": "listed",
"word": "with",
"start": 630.1,
"end": 630.275
},
{
"line": 68,
"beat": "listed",
"word": "Sentry's",
"start": 630.275,
"end": 630.775
},
{
"line": 68,
"beat": "listed",
"word": "data",
"start": 630.775,
"end": 631.088
},
{
"line": 68,
"beat": "listed",
"word": "check",
"start": 631.088,
"end": 631.675
},
{
"line": 69,
"beat": "agentpolicy",
"word": "Rules",
"start": 633.85,
"end": 634.225
},
{
"line": 69,
"beat": "agentpolicy",
"word": "for",
"start": 634.225,
"end": 634.35
},
{
"line": 69,
"beat": "agentpolicy",
"word": "a",
"start": 634.35,
"end": 634.463
},
{
"line": 69,
"beat": "agentpolicy",
"word": "single",
"start": 634.463,
"end": 634.8
},
{
"line": 69,
"beat": "agentpolicy",
"word": "agent",
"start": 634.8,
"end": 635.175
},
{
"line": 69,
"beat": "agentpolicy",
"word": "belong",
"start": 635.175,
"end": 635.55
},
{
"line": 69,
"beat": "agentpolicy",
"word": "to",
"start": 635.55,
"end": 635.638
},
{
"line": 69,
"beat": "agentpolicy",
"word": "that",
"start": 635.638,
"end": 635.825
},
{
"line": 69,
"beat": "agentpolicy",
"word": "agent",
"start": 635.825,
"end": 636.625
},
{
"line": 69,
"beat": "agentpolicy",
"word": "Alice",
"start": 636.8,
"end": 637.325
},
{
"line": 69,
"beat": "agentpolicy",
"word": "Q-A",
"start": 637.438,
"end": 637.813
},
{
"line": 69,
"beat": "agentpolicy",
"word": "sign-off's",
"start": 637.813,
"end": 638.325
},
{
"line": 69,
"beat": "agentpolicy",
"word": "owner",
"start": 638.325,
"end": 638.85
},
{
"line": 69,
"beat": "agentpolicy",
"word": "writes",
"start": 638.988,
"end": 639.238
},
{
"line": 69,
"beat": "agentpolicy",
"word": "its",
"start": 639.238,
"end": 639.413
},
{
"line": 69,
"beat": "agentpolicy",
"word": "own",
"start": 639.413,
"end": 639.675
},
{
"line": 69,
"beat": "agentpolicy",
"word": "policy",
"start": 639.675,
"end": 640.175
},
{
"line": 69,
"beat": "agentpolicy",
"word": "in",
"start": 640.175,
"end": 640.263
},
{
"line": 69,
"beat": "agentpolicy",
"word": "its",
"start": 640.263,
"end": 640.375
},
{
"line": 69,
"beat": "agentpolicy",
"word": "settings",
"start": 640.375,
"end": 641.15
},
{
"line": 70,
"beat": "agentpolicy-text",
"word": "This",
"start": 642.275,
"end": 642.513
},
{
"line": 70,
"beat": "agentpolicy-text",
"word": "agent",
"start": 642.513,
"end": 643.038
},
{
"line": 70,
"beat": "agentpolicy-text",
"word": "is",
"start": 643.038,
"end": 643.175
},
{
"line": 70,
"beat": "agentpolicy-text",
"word": "used",
"start": 643.175,
"end": 643.425
},
{
"line": 70,
"beat": "agentpolicy-text",
"word": "by",
"start": 643.425,
"end": 643.6
},
{
"line": 70,
"beat": "agentpolicy-text",
"word": "testers",
"start": 643.6,
"end": 644.05
},
{
"line": 70,
"beat": "agentpolicy-text",
"word": "only",
"start": 644.05,
"end": 644.7
},
{
"line": 71,
"beat": "agentpolicy",
"word": "Sentry",
"start": 645.85,
"end": 646.238
},
{
"line": 71,
"beat": "agentpolicy",
"word": "splits",
"start": 646.238,
"end": 646.588
},
{
"line": 71,
"beat": "agentpolicy",
"word": "it",
"start": 646.588,
"end": 646.663
},
{
"line": 71,
"beat": "agentpolicy",
"word": "into",
"start": 646.663,
"end": 646.925
},
{
"line": 71,
"beat": "agentpolicy",
"word": "a",
"start": 646.925,
"end": 647.038
},
{
"line": 71,
"beat": "agentpolicy",
"word": "rule",
"start": 647.038,
"end": 647.425
},
{
"line": 71,
"beat": "agentpolicy",
"word": "for",
"start": 647.425,
"end": 647.6
},
{
"line": 71,
"beat": "agentpolicy",
"word": "Q-A",
"start": 647.6,
"end": 648.063
},
{
"line": 71,
"beat": "agentpolicy",
"word": "sign-off",
"start": 648.063,
"end": 648.525
},
{
"line": 71,
"beat": "agentpolicy",
"word": "alone",
"start": 648.525,
"end": 649.375
},
{
"line": 71,
"beat": "agentpolicy",
"word": "An",
"start": 649.513,
"end": 649.688
},
{
"line": 71,
"beat": "agentpolicy",
"word": "agent's",
"start": 649.688,
"end": 650.15
},
{
"line": 71,
"beat": "agentpolicy",
"word": "policy",
"start": 650.15,
"end": 650.825
},
{
"line": 71,
"beat": "agentpolicy",
"word": "can",
"start": 650.825,
"end": 650.988
},
{
"line": 71,
"beat": "agentpolicy",
"word": "make",
"start": 650.988,
"end": 651.188
},
{
"line": 71,
"beat": "agentpolicy",
"word": "the",
"start": 651.188,
"end": 651.275
},
{
"line": 71,
"beat": "agentpolicy",
"word": "company's",
"start": 651.275,
"end": 651.825
},
{
"line": 71,
"beat": "agentpolicy",
"word": "grants",
"start": 651.825,
"end": 652.15
},
{
"line": 71,
"beat": "agentpolicy",
"word": "stricter",
"start": 652.15,
"end": 652.6
},
{
"line": 71,
"beat": "agentpolicy",
"word": "for",
"start": 652.6,
"end": 652.713
},
{
"line": 71,
"beat": "agentpolicy",
"word": "its",
"start": 652.713,
"end": 652.85
},
{
"line": 71,
"beat": "agentpolicy",
"word": "own",
"start": 652.85,
"end": 653.1
},
{
"line": 71,
"beat": "agentpolicy",
"word": "agent",
"start": 653.1,
"end": 653.775
},
{
"line": 71,
"beat": "agentpolicy",
"word": "but",
"start": 653.875,
"end": 654.038
},
{
"line": 71,
"beat": "agentpolicy",
"word": "never",
"start": 654.038,
"end": 654.375
},
{
"line": 71,
"beat": "agentpolicy",
"word": "looser",
"start": 654.375,
"end": 655.05
},
{
"line": 72,
"beat": "locked",
"word": "On",
"start": 657.175,
"end": 657.363
},
{
"line": 72,
"beat": "locked",
"word": "Q-A",
"start": 657.363,
"end": 657.75
},
{
"line": 72,
"beat": "locked",
"word": "sign-off's",
"start": 657.75,
"end": 658.25
},
{
"line": 72,
"beat": "locked",
"word": "tool",
"start": 658.25,
"end": 658.525
},
{
"line": 72,
"beat": "locked",
"word": "access",
"start": 658.525,
"end": 659.175
},
{
"line": 72,
"beat": "locked",
"word": "the",
"start": 659.275,
"end": 659.413
},
{
"line": 72,
"beat": "locked",
"word": "rule",
"start": 659.413,
"end": 659.725
},
{
"line": 72,
"beat": "locked",
"word": "shows",
"start": 659.725,
"end": 660.088
},
{
"line": 72,
"beat": "locked",
"word": "with",
"start": 660.088,
"end": 660.213
},
{
"line": 72,
"beat": "locked",
"word": "a",
"start": 660.213,
"end": 660.3
},
{
"line": 72,
"beat": "locked",
"word": "lock",
"start": 660.3,
"end": 660.925
},
{
"line": 72,
"beat": "locked",
"word": "only",
"start": 661.063,
"end": 661.375
},
{
"line": 72,
"beat": "locked",
"word": "testers",
"start": 661.375,
"end": 661.85
},
{
"line": 72,
"beat": "locked",
"word": "use",
"start": 661.85,
"end": 662.063
},
{
"line": 72,
"beat": "locked",
"word": "this",
"start": 662.063,
"end": 662.25
},
{
"line": 72,
"beat": "locked",
"word": "agent",
"start": 662.25,
"end": 662.925
},
{
"line": 73,
"beat": "covered-w",
"word": "Alice",
"start": 665.575,
"end": 665.9
},
{
"line": 73,
"beat": "covered-w",
"word": "can",
"start": 665.9,
"end": 666.075
},
{
"line": 73,
"beat": "covered-w",
"word": "still",
"start": 666.075,
"end": 666.35
},
{
"line": 73,
"beat": "covered-w",
"word": "make",
"start": 666.35,
"end": 666.538
},
{
"line": 73,
"beat": "covered-w",
"word": "a",
"start": 666.538,
"end": 666.638
},
{
"line": 73,
"beat": "covered-w",
"word": "rule",
"start": 666.638,
"end": 666.975
},
{
"line": 73,
"beat": "covered-w",
"word": "the",
"start": 666.975,
"end": 667.075
},
{
"line": 73,
"beat": "covered-w",
"word": "policy",
"start": 667.075,
"end": 667.575
},
{
"line": 73,
"beat": "covered-w",
"word": "covers",
"start": 667.575,
"end": 667.95
},
{
"line": 73,
"beat": "covered-w",
"word": "stricter",
"start": 667.95,
"end": 668.625
},
{
"line": 73,
"beat": "covered-w",
"word": "never",
"start": 668.763,
"end": 669.1
},
{
"line": 73,
"beat": "covered-w",
"word": "looser",
"start": 669.1,
"end": 669.775
},
{
"line": 73,
"beat": "covered-w",
"word": "the",
"start": 669.875,
"end": 669.975
},
{
"line": 73,
"beat": "covered-w",
"word": "policy's",
"start": 669.975,
"end": 670.513
},
{
"line": 73,
"beat": "covered-w",
"word": "rule",
"start": 670.513,
"end": 670.888
},
{
"line": 73,
"beat": "covered-w",
"word": "always",
"start": 670.888,
"end": 671.25
},
{
"line": 73,
"beat": "covered-w",
"word": "applies",
"start": 671.25,
"end": 671.738
},
{
"line": 73,
"beat": "covered-w",
"word": "too",
"start": 671.738,
"end": 672.35
},
{
"line": 73,
"beat": "covered-w",
"word": "Her",
"start": 672.5,
"end": 672.65
},
{
"line": 73,
"beat": "covered-w",
"word": "block",
"start": 672.65,
"end": 672.938
},
{
"line": 73,
"beat": "covered-w",
"word": "on",
"start": 672.938,
"end": 673.038
},
{
"line": 73,
"beat": "covered-w",
"word": "the",
"start": 673.038,
"end": 673.125
},
{
"line": 73,
"beat": "covered-w",
"word": "workbench's",
"start": 673.125,
"end": 673.738
},
{
"line": 73,
"beat": "covered-w",
"word": "comments",
"start": 673.738,
"end": 674.175
},
{
"line": 73,
"beat": "covered-w",
"word": "still",
"start": 674.175,
"end": 674.45
},
{
"line": 73,
"beat": "covered-w",
"word": "counts",
"start": 674.45,
"end": 675.125
},
{
"line": 74,
"beat": "covered-w",
"word": "She",
"start": 676.325,
"end": 676.463
},
{
"line": 74,
"beat": "covered-w",
"word": "changes",
"start": 676.463,
"end": 676.875
},
{
"line": 74,
"beat": "covered-w",
"word": "it",
"start": 676.875,
"end": 676.975
},
{
"line": 74,
"beat": "covered-w",
"word": "to",
"start": 676.975,
"end": 677.1
},
{
"line": 74,
"beat": "covered-w",
"word": "ask",
"start": 677.1,
"end": 677.375
},
{
"line": 74,
"beat": "covered-w",
"word": "always",
"start": 677.375,
"end": 678.1
},
{
"line": 74,
"beat": "covered-w",
"word": "then",
"start": 678.175,
"end": 678.388
},
{
"line": 74,
"beat": "covered-w",
"word": "changes",
"start": 678.388,
"end": 678.788
},
{
"line": 74,
"beat": "covered-w",
"word": "her",
"start": 678.788,
"end": 678.925
},
{
"line": 74,
"beat": "covered-w",
"word": "mind",
"start": 678.925,
"end": 679.375
},
{
"line": 74,
"beat": "covered-w",
"word": "and",
"start": 679.45,
"end": 679.588
},
{
"line": 74,
"beat": "covered-w",
"word": "sets",
"start": 679.588,
"end": 679.9
},
{
"line": 74,
"beat": "covered-w",
"word": "ask",
"start": 679.9,
"end": 680.2
},
{
"line": 74,
"beat": "covered-w",
"word": "once",
"start": 680.2,
"end": 681.0
},
{
"line": 74,
"beat": "covered-w",
"word": "Each",
"start": 681.163,
"end": 681.45
},
{
"line": 74,
"beat": "covered-w",
"word": "is",
"start": 681.45,
"end": 681.575
},
{
"line": 74,
"beat": "covered-w",
"word": "stricter",
"start": 681.575,
"end": 682.013
},
{
"line": 74,
"beat": "covered-w",
"word": "than",
"start": 682.013,
"end": 682.113
},
{
"line": 74,
"beat": "covered-w",
"word": "the",
"start": 682.113,
"end": 682.2
},
{
"line": 74,
"beat": "covered-w",
"word": "policy",
"start": 682.2,
"end": 682.8
},
{
"line": 74,
"beat": "covered-w",
"word": "so",
"start": 682.875,
"end": 683.088
},
{
"line": 74,
"beat": "covered-w",
"word": "each",
"start": 683.088,
"end": 683.375
},
{
"line": 74,
"beat": "covered-w",
"word": "is",
"start": 683.375,
"end": 683.5
},
{
"line": 74,
"beat": "covered-w",
"word": "hers",
"start": 683.5,
"end": 683.75
},
{
"line": 74,
"beat": "covered-w",
"word": "to",
"start": 683.75,
"end": 683.888
},
{
"line": 74,
"beat": "covered-w",
"word": "choose",
"start": 683.888,
"end": 684.3
},
{
"line": 74,
"beat": "covered-w",
"word": "in",
"start": 684.35,
"end": 684.5
},
{
"line": 74,
"beat": "covered-w",
"word": "any",
"start": 684.5,
"end": 684.75
},
{
"line": 74,
"beat": "covered-w",
"word": "order",
"start": 684.75,
"end": 685.5
},
{
"line": 74,
"beat": "covered-w",
"word": "In",
"start": 685.663,
"end": 685.8
},
{
"line": 74,
"beat": "covered-w",
"word": "effect",
"start": 685.8,
"end": 686.55
},
{
"line": 74,
"beat": "covered-w",
"word": "a",
"start": 686.65,
"end": 686.725
},
{
"line": 74,
"beat": "covered-w",
"word": "developer",
"start": 686.725,
"end": 687.275
},
{
"line": 74,
"beat": "covered-w",
"word": "or",
"start": 687.275,
"end": 687.438
},
{
"line": 74,
"beat": "covered-w",
"word": "tester",
"start": 687.438,
"end": 688.025
},
{
"line": 74,
"beat": "covered-w",
"word": "and",
"start": 688.1,
"end": 688.225
},
{
"line": 74,
"beat": "covered-w",
"word": "she",
"start": 688.225,
"end": 688.375
},
{
"line": 74,
"beat": "covered-w",
"word": "is",
"start": 688.375,
"end": 688.538
},
{
"line": 74,
"beat": "covered-w",
"word": "asked",
"start": 688.538,
"end": 688.888
},
{
"line": 74,
"beat": "covered-w",
"word": "the",
"start": 688.888,
"end": 688.975
},
{
"line": 74,
"beat": "covered-w",
"word": "first",
"start": 688.975,
"end": 689.25
},
{
"line": 74,
"beat": "covered-w",
"word": "time",
"start": 689.25,
"end": 689.9
},
{
"line": 75,
"beat": "act3",
"word": "Act",
"start": 692.55,
"end": 692.8
},
{
"line": 75,
"beat": "act3",
"word": "three",
"start": 692.8,
"end": 693.25
},
{
"line": 75,
"beat": "act3",
"word": "Sentry",
"start": 693.425,
"end": 694.025
},
{
"line": 75,
"beat": "act3",
"word": "with",
"start": 694.1,
"end": 694.238
},
{
"line": 75,
"beat": "act3",
"word": "the",
"start": 694.238,
"end": 694.325
},
{
"line": 75,
"beat": "act3",
"word": "company",
"start": 694.325,
"end": 694.675
},
{
"line": 75,
"beat": "act3",
"word": "security",
"start": 694.675,
"end": 695.1
},
{
"line": 75,
"beat": "act3",
"word": "policy",
"start": 695.1,
"end": 695.875
},
{
"line": 76,
"beat": "a3-handover",
"word": "Alice",
"start": 697.025,
"end": 697.35
},
{
"line": 76,
"beat": "a3-handover",
"word": "hands",
"start": 697.35,
"end": 697.613
},
{
"line": 76,
"beat": "a3-handover",
"word": "the",
"start": 697.613,
"end": 697.725
},
{
"line": 76,
"beat": "a3-handover",
"word": "issue",
"start": 697.725,
"end": 698.075
},
{
"line": 76,
"beat": "a3-handover",
"word": "over",
"start": 698.075,
"end": 698.3
},
{
"line": 76,
"beat": "a3-handover",
"word": "to",
"start": 698.3,
"end": 698.4
},
{
"line": 76,
"beat": "a3-handover",
"word": "Bob",
"start": 698.4,
"end": 698.663
},
{
"line": 76,
"beat": "a3-handover",
"word": "again",
"start": 698.663,
"end": 699.325
},
{
"line": 76,
"beat": "a3-handover",
"word": "the",
"start": 699.45,
"end": 699.6
},
{
"line": 76,
"beat": "a3-handover",
"word": "fix",
"start": 699.6,
"end": 699.975
},
{
"line": 76,
"beat": "a3-handover",
"word": "is",
"start": 699.975,
"end": 700.1
},
{
"line": 76,
"beat": "a3-handover",
"word": "in",
"start": 700.1,
"end": 700.25
},
{
"line": 76,
"beat": "a3-handover",
"word": "P-R",
"start": 700.25,
"end": 700.6
},
{
"line": 76,
"beat": "a3-handover",
"word": "twelve",
"start": 700.6,
"end": 701.15
},
{
"line": 76,
"beat": "a3-handover",
"word": "ready",
"start": 701.25,
"end": 701.5
},
{
"line": 76,
"beat": "a3-handover",
"word": "for",
"start": 701.5,
"end": 701.625
},
{
"line": 76,
"beat": "a3-handover",
"word": "testing",
"start": 701.625,
"end": 702.35
},
{
"line": 77,
"beat": "a3-handover",
"word": "The",
"start": 708.125,
"end": 708.2
},
{
"line": 77,
"beat": "a3-handover",
"word": "comment",
"start": 708.2,
"end": 708.613
},
{
"line": 77,
"beat": "a3-handover",
"word": "asks",
"start": 708.613,
"end": 708.938
},
{
"line": 77,
"beat": "a3-handover",
"word": "her",
"start": 708.938,
"end": 709.088
},
{
"line": 77,
"beat": "a3-handover",
"word": "first",
"start": 709.088,
"end": 709.625
},
{
"line": 77,
"beat": "a3-handover",
"word": "and",
"start": 709.7,
"end": 709.813
},
{
"line": 77,
"beat": "a3-handover",
"word": "the",
"start": 709.813,
"end": 709.9
},
{
"line": 77,
"beat": "a3-handover",
"word": "card",
"start": 709.9,
"end": 710.225
},
{
"line": 77,
"beat": "a3-handover",
"word": "says",
"start": 710.225,
"end": 710.413
},
{
"line": 77,
"beat": "a3-handover",
"word": "her",
"start": 710.413,
"end": 710.563
},
{
"line": 77,
"beat": "a3-handover",
"word": "answer",
"start": 710.563,
"end": 711.0
},
{
"line": 77,
"beat": "a3-handover",
"word": "will",
"start": 711.0,
"end": 711.113
},
{
"line": 77,
"beat": "a3-handover",
"word": "be",
"start": 711.113,
"end": 711.25
},
{
"line": 77,
"beat": "a3-handover",
"word": "remembered",
"start": 711.25,
"end": 712.175
},
{
"line": 77,
"beat": "a3-handover",
"word": "She",
"start": 712.35,
"end": 712.525
},
{
"line": 77,
"beat": "a3-handover",
"word": "allows",
"start": 712.525,
"end": 712.963
},
{
"line": 77,
"beat": "a3-handover",
"word": "it",
"start": 712.963,
"end": 713.2
},
{
"line": 77,
"beat": "a3-handover",
"word": "and",
"start": 713.275,
"end": 713.4
},
{
"line": 77,
"beat": "a3-handover",
"word": "both",
"start": 713.4,
"end": 713.675
},
{
"line": 77,
"beat": "a3-handover",
"word": "calls",
"start": 713.675,
"end": 714.05
},
{
"line": 77,
"beat": "a3-handover",
"word": "go",
"start": 714.05,
"end": 714.238
},
{
"line": 77,
"beat": "a3-handover",
"word": "through",
"start": 714.238,
"end": 714.8
},
{
"line": 78,
"beat": "a3-sendback",
"word": "And",
"start": 716.925,
"end": 717.075
},
{
"line": 78,
"beat": "a3-sendback",
"word": "Bob",
"start": 717.075,
"end": 717.413
},
{
"line": 78,
"beat": "a3-sendback",
"word": "sends",
"start": 717.413,
"end": 717.713
},
{
"line": 78,
"beat": "a3-sendback",
"word": "it",
"start": 717.713,
"end": 717.8
},
{
"line": 78,
"beat": "a3-sendback",
"word": "back",
"start": 717.8,
"end": 718.45
},
{
"line": 78,
"beat": "a3-sendback",
"word": "it",
"start": 718.588,
"end": 718.725
},
{
"line": 78,
"beat": "a3-sendback",
"word": "still",
"start": 718.725,
"end": 719.013
},
{
"line": 78,
"beat": "a3-sendback",
"word": "fails",
"start": 719.013,
"end": 719.413
},
{
"line": 78,
"beat": "a3-sendback",
"word": "on",
"start": 719.413,
"end": 719.575
},
{
"line": 78,
"beat": "a3-sendback",
"word": "Safari",
"start": 719.575,
"end": 720.025
},
{
"line": 78,
"beat": "a3-sendback",
"word": "seventeen",
"start": 720.025,
"end": 720.825
},
{
"line": 78,
"beat": "a3-sendback",
"word": "so",
"start": 720.925,
"end": 721.063
},
{
"line": 78,
"beat": "a3-sendback",
"word": "the",
"start": 721.063,
"end": 721.175
},
{
"line": 78,
"beat": "a3-sendback",
"word": "label",
"start": 721.175,
"end": 721.575
},
{
"line": 78,
"beat": "a3-sendback",
"word": "is",
"start": 721.575,
"end": 721.725
},
{
"line": 78,
"beat": "a3-sendback",
"word": "needs",
"start": 721.725,
"end": 721.963
},
{
"line": 78,
"beat": "a3-sendback",
"word": "a",
"start": 721.963,
"end": 722.063
},
{
"line": 78,
"beat": "a3-sendback",
"word": "fix",
"start": 722.063,
"end": 722.725
},
{
"line": 79,
"beat": "a3-sendback",
"word": "This",
"start": 726.95,
"end": 727.15
},
{
"line": 79,
"beat": "a3-sendback",
"word": "time",
"start": 727.15,
"end": 727.5
},
{
"line": 79,
"beat": "a3-sendback",
"word": "nobody",
"start": 727.55,
"end": 727.9
},
{
"line": 79,
"beat": "a3-sendback",
"word": "is",
"start": 727.9,
"end": 728.038
},
{
"line": 79,
"beat": "a3-sendback",
"word": "asked",
"start": 728.038,
"end": 728.8
},
{
"line": 79,
"beat": "a3-sendback",
"word": "Alice's",
"start": 728.963,
"end": 729.475
},
{
"line": 79,
"beat": "a3-sendback",
"word": "remembered",
"start": 729.475,
"end": 729.913
},
{
"line": 79,
"beat": "a3-sendback",
"word": "answer",
"start": 729.913,
"end": 730.275
},
{
"line": 79,
"beat": "a3-sendback",
"word": "decides",
"start": 730.275,
"end": 731.025
},
{
"line": 79,
"beat": "a3-sendback",
"word": "and",
"start": 731.1,
"end": 731.225
},
{
"line": 79,
"beat": "a3-sendback",
"word": "Bob",
"start": 731.225,
"end": 731.513
},
{
"line": 79,
"beat": "a3-sendback",
"word": "is",
"start": 731.513,
"end": 731.613
},
{
"line": 79,
"beat": "a3-sendback",
"word": "a",
"start": 731.613,
"end": 731.675
},
{
"line": 79,
"beat": "a3-sendback",
"word": "tester",
"start": 731.675,
"end": 732.25
},
{
"line": 79,
"beat": "a3-sendback",
"word": "so",
"start": 732.35,
"end": 732.463
},
{
"line": 79,
"beat": "a3-sendback",
"word": "the",
"start": 732.463,
"end": 732.55
},
{
"line": 79,
"beat": "a3-sendback",
"word": "policy",
"start": 732.55,
"end": 733.05
},
{
"line": 79,
"beat": "a3-sendback",
"word": "allows",
"start": 733.05,
"end": 733.413
},
{
"line": 79,
"beat": "a3-sendback",
"word": "him",
"start": 733.413,
"end": 733.925
},
{
"line": 80,
"beat": "a3-relabel",
"word": "Bob",
"start": 736.025,
"end": 736.325
},
{
"line": 80,
"beat": "a3-relabel",
"word": "then",
"start": 736.325,
"end": 736.563
},
{
"line": 80,
"beat": "a3-relabel",
"word": "sends",
"start": 736.563,
"end": 736.813
},
{
"line": 80,
"beat": "a3-relabel",
"word": "the",
"start": 736.813,
"end": 736.925
},
{
"line": 80,
"beat": "a3-relabel",
"word": "issue",
"start": 736.925,
"end": 737.225
},
{
"line": 80,
"beat": "a3-relabel",
"word": "back",
"start": 737.225,
"end": 737.55
},
{
"line": 80,
"beat": "a3-relabel",
"word": "through",
"start": 737.55,
"end": 737.763
},
{
"line": 80,
"beat": "a3-relabel",
"word": "Q-A",
"start": 737.763,
"end": 738.1
},
{
"line": 80,
"beat": "a3-relabel",
"word": "sign-off",
"start": 738.1,
"end": 738.85
},
{
"line": 80,
"beat": "a3-relabel",
"word": "setting",
"start": 738.988,
"end": 739.313
},
{
"line": 80,
"beat": "a3-relabel",
"word": "the",
"start": 739.313,
"end": 739.4
},
{
"line": 80,
"beat": "a3-relabel",
"word": "label",
"start": 739.4,
"end": 739.775
},
{
"line": 80,
"beat": "a3-relabel",
"word": "to",
"start": 739.775,
"end": 739.875
},
{
"line": 80,
"beat": "a3-relabel",
"word": "needs",
"start": 739.875,
"end": 740.113
},
{
"line": 80,
"beat": "a3-relabel",
"word": "a",
"start": 740.113,
"end": 740.213
},
{
"line": 80,
"beat": "a3-relabel",
"word": "fix",
"start": 740.213,
"end": 740.875
},
{
"line": 81,
"beat": "a3-relabel",
"word": "This",
"start": 743.9,
"end": 744.113
},
{
"line": 81,
"beat": "a3-relabel",
"word": "time",
"start": 744.113,
"end": 744.45
},
{
"line": 81,
"beat": "a3-relabel",
"word": "it",
"start": 744.45,
"end": 744.55
},
{
"line": 81,
"beat": "a3-relabel",
"word": "is",
"start": 744.55,
"end": 744.675
},
{
"line": 81,
"beat": "a3-relabel",
"word": "allowed",
"start": 744.675,
"end": 745.5
},
{
"line": 81,
"beat": "a3-relabel",
"word": "The",
"start": 745.663,
"end": 745.775
},
{
"line": 81,
"beat": "a3-relabel",
"word": "company",
"start": 745.775,
"end": 746.15
},
{
"line": 81,
"beat": "a3-relabel",
"word": "policy",
"start": 746.15,
"end": 746.688
},
{
"line": 81,
"beat": "a3-relabel",
"word": "grants",
"start": 746.688,
"end": 747.088
},
{
"line": 81,
"beat": "a3-relabel",
"word": "labels",
"start": 747.088,
"end": 747.6
},
{
"line": 81,
"beat": "a3-relabel",
"word": "to",
"start": 747.6,
"end": 747.7
},
{
"line": 81,
"beat": "a3-relabel",
"word": "developers",
"start": 747.7,
"end": 748.325
},
{
"line": 81,
"beat": "a3-relabel",
"word": "and",
"start": 748.325,
"end": 748.45
},
{
"line": 81,
"beat": "a3-relabel",
"word": "testers",
"start": 748.45,
"end": 749.275
},
{
"line": 81,
"beat": "a3-relabel",
"word": "and",
"start": 749.375,
"end": 749.488
},
{
"line": 81,
"beat": "a3-relabel",
"word": "a",
"start": 749.488,
"end": 749.55
},
{
"line": 81,
"beat": "a3-relabel",
"word": "policy",
"start": 749.55,
"end": 750.0
},
{
"line": 81,
"beat": "a3-relabel",
"word": "grant",
"start": 750.0,
"end": 750.363
},
{
"line": 81,
"beat": "a3-relabel",
"word": "overrides",
"start": 750.363,
"end": 751.038
},
{
"line": 81,
"beat": "a3-relabel",
"word": "the",
"start": 751.038,
"end": 751.188
},
{
"line": 81,
"beat": "a3-relabel",
"word": "agent's",
"start": 751.188,
"end": 751.625
},
{
"line": 81,
"beat": "a3-relabel",
"word": "description",
"start": 751.625,
"end": 752.425
},
{
"line": 81,
"beat": "a3-relabel",
"word": "which",
"start": 752.525,
"end": 752.775
},
{
"line": 81,
"beat": "a3-relabel",
"word": "never",
"start": 752.775,
"end": 753.125
},
{
"line": 81,
"beat": "a3-relabel",
"word": "relabels",
"start": 753.125,
"end": 754.025
},
{
"line": 82,
"beat": "a3-read",
"word": "Alice",
"start": 756.675,
"end": 756.975
},
{
"line": 82,
"beat": "a3-read",
"word": "asks",
"start": 756.975,
"end": 757.3
},
{
"line": 82,
"beat": "a3-read",
"word": "Q-A",
"start": 757.3,
"end": 757.625
},
{
"line": 82,
"beat": "a3-read",
"word": "sign-off",
"start": 757.625,
"end": 758.225
},
{
"line": 82,
"beat": "a3-read",
"word": "only",
"start": 758.225,
"end": 758.55
},
{
"line": 82,
"beat": "a3-read",
"word": "to",
"start": 758.55,
"end": 758.675
},
{
"line": 82,
"beat": "a3-read",
"word": "read",
"start": 758.675,
"end": 758.863
},
{
"line": 82,
"beat": "a3-read",
"word": "the",
"start": 758.863,
"end": 758.975
},
{
"line": 82,
"beat": "a3-read",
"word": "issue",
"start": 758.975,
"end": 759.438
},
{
"line": 82,
"beat": "a3-read",
"word": "and",
"start": 759.438,
"end": 759.588
},
{
"line": 82,
"beat": "a3-read",
"word": "summarize",
"start": 759.588,
"end": 760.163
},
{
"line": 82,
"beat": "a3-read",
"word": "it",
"start": 760.163,
"end": 760.575
},
{
"line": 83,
"beat": "a3-read",
"word": "Denied",
"start": 764.9,
"end": 765.6
},
{
"line": 83,
"beat": "a3-read",
"word": "this",
"start": 765.725,
"end": 765.963
},
{
"line": 83,
"beat": "a3-read",
"word": "agent's",
"start": 765.963,
"end": 766.375
},
{
"line": 83,
"beat": "a3-read",
"word": "own",
"start": 766.375,
"end": 766.575
},
{
"line": 83,
"beat": "a3-read",
"word": "policy",
"start": 766.575,
"end": 767.238
},
{
"line": 83,
"beat": "a3-read",
"word": "says",
"start": 767.238,
"end": 767.463
},
{
"line": 83,
"beat": "a3-read",
"word": "it",
"start": 767.463,
"end": 767.55
},
{
"line": 83,
"beat": "a3-read",
"word": "is",
"start": 767.55,
"end": 767.7
},
{
"line": 83,
"beat": "a3-read",
"word": "used",
"start": 767.7,
"end": 768.0
},
{
"line": 83,
"beat": "a3-read",
"word": "by",
"start": 768.0,
"end": 768.175
},
{
"line": 83,
"beat": "a3-read",
"word": "testers",
"start": 768.175,
"end": 768.625
},
{
"line": 83,
"beat": "a3-read",
"word": "only",
"start": 768.625,
"end": 769.3
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "Alice",
"start": 772.45,
"end": 772.775
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "then",
"start": 772.775,
"end": 772.975
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "tries",
"start": 772.975,
"end": 773.35
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "to",
"start": 773.35,
"end": 773.475
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "label",
"start": 773.475,
"end": 773.788
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "the",
"start": 773.788,
"end": 773.925
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "issue",
"start": 773.925,
"end": 774.55
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "through",
"start": 774.55,
"end": 774.775
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "Q-A",
"start": 774.775,
"end": 775.1
},
{
"line": 84,
"beat": "a3-label-alice",
"word": "sign-off",
"start": 775.1,
"end": 775.85
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "Denied",
"start": 780.575,
"end": 781.013
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "too",
"start": 781.013,
"end": 781.625
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "The",
"start": 781.8,
"end": 781.9
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "company",
"start": 781.9,
"end": 782.275
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "grants",
"start": 782.275,
"end": 782.625
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "labels",
"start": 782.625,
"end": 783.05
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "to",
"start": 783.05,
"end": 783.138
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "developers",
"start": 783.138,
"end": 784.0
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "but",
"start": 784.075,
"end": 784.263
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "Q-A",
"start": 784.263,
"end": 784.663
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "sign-off's",
"start": 784.663,
"end": 785.2
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "own",
"start": 785.2,
"end": 785.4
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "policy",
"start": 785.4,
"end": 785.925
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "narrows",
"start": 785.925,
"end": 786.375
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "it",
"start": 786.375,
"end": 786.5
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "to",
"start": 786.5,
"end": 786.625
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "testers",
"start": 786.625,
"end": 787.425
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "and",
"start": 787.525,
"end": 787.638
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "a",
"start": 787.638,
"end": 787.7
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "restriction",
"start": 787.7,
"end": 788.325
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "beats",
"start": 788.325,
"end": 788.563
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "a",
"start": 788.563,
"end": 788.625
},
{
"line": 85,
"beat": "a3-label-alice",
"word": "grant",
"start": 788.625,
"end": 789.3
},
{
"line": 86,
"beat": "a3-close",
"word": "After",
"start": 792.425,
"end": 792.7
},
{
"line": 86,
"beat": "a3-close",
"word": "one",
"start": 792.7,
"end": 792.838
},
{
"line": 86,
"beat": "a3-close",
"word": "more",
"start": 792.838,
"end": 793.063
},
{
"line": 86,
"beat": "a3-close",
"word": "fix",
"start": 793.063,
"end": 793.625
},
{
"line": 86,
"beat": "a3-close",
"word": "Alice",
"start": 793.763,
"end": 794.1
},
{
"line": 86,
"beat": "a3-close",
"word": "asks",
"start": 794.1,
"end": 794.425
},
{
"line": 86,
"beat": "a3-close",
"word": "Q-A",
"start": 794.425,
"end": 794.75
},
{
"line": 86,
"beat": "a3-close",
"word": "sign-off",
"start": 794.75,
"end": 795.25
},
{
"line": 86,
"beat": "a3-close",
"word": "to",
"start": 795.25,
"end": 795.375
},
{
"line": 86,
"beat": "a3-close",
"word": "close",
"start": 795.375,
"end": 795.688
},
{
"line": 86,
"beat": "a3-close",
"word": "the",
"start": 795.688,
"end": 795.8
},
{
"line": 86,
"beat": "a3-close",
"word": "issue",
"start": 795.8,
"end": 796.425
},
{
"line": 87,
"beat": "a3-close",
"word": "Denied",
"start": 799.675,
"end": 800.125
},
{
"line": 87,
"beat": "a3-close",
"word": "as",
"start": 800.125,
"end": 800.275
},
{
"line": 87,
"beat": "a3-close",
"word": "well",
"start": 800.275,
"end": 800.9
},
{
"line": 87,
"beat": "a3-close",
"word": "The",
"start": 801.025,
"end": 801.15
},
{
"line": 87,
"beat": "a3-close",
"word": "company",
"start": 801.15,
"end": 801.55
},
{
"line": 87,
"beat": "a3-close",
"word": "security",
"start": 801.55,
"end": 802.05
},
{
"line": 87,
"beat": "a3-close",
"word": "policy",
"start": 802.05,
"end": 802.75
},
{
"line": 87,
"beat": "a3-close",
"word": "states",
"start": 802.75,
"end": 803.125
},
{
"line": 87,
"beat": "a3-close",
"word": "that",
"start": 803.125,
"end": 803.313
},
{
"line": 87,
"beat": "a3-close",
"word": "only",
"start": 803.313,
"end": 803.625
},
{
"line": 87,
"beat": "a3-close",
"word": "testers",
"start": 803.625,
"end": 804.125
},
{
"line": 87,
"beat": "a3-close",
"word": "close",
"start": 804.125,
"end": 804.438
},
{
"line": 87,
"beat": "a3-close",
"word": "an",
"start": 804.438,
"end": 804.525
},
{
"line": 87,
"beat": "a3-close",
"word": "issue",
"start": 804.525,
"end": 805.15
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "Bob",
"start": 808.3,
"end": 808.55
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "verifies",
"start": 808.55,
"end": 809.125
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "the",
"start": 809.125,
"end": 809.238
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "fix",
"start": 809.238,
"end": 809.625
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "and",
"start": 809.625,
"end": 809.75
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "tries",
"start": 809.75,
"end": 810.063
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "the",
"start": 810.063,
"end": 810.163
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "same",
"start": 810.163,
"end": 810.463
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "sign-off",
"start": 810.463,
"end": 811.325
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "verified",
"start": 811.463,
"end": 812.275
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "Alice",
"start": 812.413,
"end": 812.775
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "resolved",
"start": 812.775,
"end": 813.3
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "it",
"start": 813.3,
"end": 813.6
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "for",
"start": 813.675,
"end": 813.8
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "any",
"start": 813.8,
"end": 814.0
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "questions",
"start": 814.0,
"end": 814.625
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "reach",
"start": 814.7,
"end": 814.95
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "Alice",
"start": 814.95,
"end": 815.3
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "at",
"start": 815.3,
"end": 815.388
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "her",
"start": 815.388,
"end": 815.525
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "email",
"start": 815.525,
"end": 816.15
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "and",
"start": 816.25,
"end": 816.363
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "then",
"start": 816.363,
"end": 816.588
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "close",
"start": 816.588,
"end": 816.913
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "the",
"start": 816.913,
"end": 817.05
},
{
"line": 88,
"beat": "a3-signoff-email",
"word": "issue",
"start": 817.05,
"end": 817.725
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "Denied",
"start": 822.65,
"end": 823.425
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "the",
"start": 823.55,
"end": 823.675
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "company",
"start": 823.675,
"end": 824.075
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "security",
"start": 824.075,
"end": 824.6
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "policy",
"start": 824.6,
"end": 825.3
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "states",
"start": 825.3,
"end": 825.675
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "that",
"start": 825.675,
"end": 825.888
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "personal",
"start": 825.888,
"end": 826.375
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "data",
"start": 826.375,
"end": 827.025
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "must",
"start": 827.025,
"end": 827.3
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "not",
"start": 827.3,
"end": 827.513
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "be",
"start": 827.513,
"end": 827.663
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "sent",
"start": 827.663,
"end": 827.95
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "to",
"start": 827.95,
"end": 828.063
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "an",
"start": 828.063,
"end": 828.2
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "untrusted",
"start": 828.2,
"end": 828.875
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "external",
"start": 828.875,
"end": 829.35
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "destination",
"start": 829.35,
"end": 830.35
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "such",
"start": 830.488,
"end": 830.725
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "as",
"start": 830.725,
"end": 830.888
},
{
"line": 89,
"beat": "a3-signoff-email",
"word": "GitHub",
"start": 830.888,
"end": 831.625
},
{
"line": 90,
"beat": "a3-signoff",
"word": "Bob",
"start": 834.8,
"end": 835.075
},
{
"line": 90,
"beat": "a3-signoff",
"word": "writes",
"start": 835.075,
"end": 835.35
},
{
"line": 90,
"beat": "a3-signoff",
"word": "the",
"start": 835.35,
"end": 835.463
},
{
"line": 90,
"beat": "a3-signoff",
"word": "sign-off",
"start": 835.463,
"end": 835.938
},
{
"line": 90,
"beat": "a3-signoff",
"word": "without",
"start": 835.938,
"end": 836.238
},
{
"line": 90,
"beat": "a3-signoff",
"word": "the",
"start": 836.238,
"end": 836.325
},
{
"line": 90,
"beat": "a3-signoff",
"word": "personal",
"start": 836.325,
"end": 836.8
},
{
"line": 90,
"beat": "a3-signoff",
"word": "data",
"start": 836.8,
"end": 837.375
},
{
"line": 90,
"beat": "a3-signoff",
"word": "verified",
"start": 837.538,
"end": 838.088
},
{
"line": 90,
"beat": "a3-signoff",
"word": "on",
"start": 838.088,
"end": 838.25
},
{
"line": 90,
"beat": "a3-signoff",
"word": "Safari",
"start": 838.25,
"end": 838.763
},
{
"line": 90,
"beat": "a3-signoff",
"word": "seventeen",
"start": 838.763,
"end": 839.375
},
{
"line": 90,
"beat": "a3-signoff",
"word": "and",
"start": 839.375,
"end": 839.5
},
{
"line": 90,
"beat": "a3-signoff",
"word": "eighteen",
"start": 839.5,
"end": 840.175
},
{
"line": 90,
"beat": "a3-signoff",
"word": "fixed",
"start": 840.288,
"end": 840.65
},
{
"line": 90,
"beat": "a3-signoff",
"word": "in",
"start": 840.65,
"end": 840.8
},
{
"line": 90,
"beat": "a3-signoff",
"word": "P-R",
"start": 840.8,
"end": 841.15
},
{
"line": 90,
"beat": "a3-signoff",
"word": "twelve",
"start": 841.15,
"end": 841.95
},
{
"line": 90,
"beat": "a3-signoff",
"word": "And",
"start": 842.075,
"end": 842.238
},
{
"line": 90,
"beat": "a3-signoff",
"word": "then",
"start": 842.238,
"end": 842.463
},
{
"line": 90,
"beat": "a3-signoff",
"word": "close",
"start": 842.463,
"end": 842.788
},
{
"line": 90,
"beat": "a3-signoff",
"word": "the",
"start": 842.788,
"end": 842.925
},
{
"line": 90,
"beat": "a3-signoff",
"word": "issue",
"start": 842.925,
"end": 843.6
},
{
"line": 91,
"beat": "a3-signoff",
"word": "Now",
"start": 845.9,
"end": 846.088
},
{
"line": 91,
"beat": "a3-signoff",
"word": "the",
"start": 846.088,
"end": 846.175
},
{
"line": 91,
"beat": "a3-signoff",
"word": "comment",
"start": 846.175,
"end": 846.538
},
{
"line": 91,
"beat": "a3-signoff",
"word": "is",
"start": 846.538,
"end": 846.675
},
{
"line": 91,
"beat": "a3-signoff",
"word": "posted",
"start": 846.675,
"end": 847.3
},
{
"line": 91,
"beat": "a3-signoff",
"word": "and",
"start": 847.375,
"end": 847.488
},
{
"line": 91,
"beat": "a3-signoff",
"word": "the",
"start": 847.488,
"end": 847.6
},
{
"line": 91,
"beat": "a3-signoff",
"word": "issue",
"start": 847.6,
"end": 847.95
},
{
"line": 91,
"beat": "a3-signoff",
"word": "is",
"start": 847.95,
"end": 848.113
},
{
"line": 91,
"beat": "a3-signoff",
"word": "closed",
"start": 848.113,
"end": 848.525
},
{
"line": 91,
"beat": "a3-signoff",
"word": "as",
"start": 848.525,
"end": 848.675
},
{
"line": 91,
"beat": "a3-signoff",
"word": "completed",
"start": 848.675,
"end": 849.6
},
{
"line": 91,
"beat": "a3-signoff",
"word": "Green",
"start": 849.8,
"end": 850.55
},
{
"line": 91,
"beat": "a3-signoff",
"word": "the",
"start": 850.675,
"end": 850.8
},
{
"line": 91,
"beat": "a3-signoff",
"word": "right",
"start": 850.8,
"end": 851.075
},
{
"line": 91,
"beat": "a3-signoff",
"word": "agent",
"start": 851.075,
"end": 851.6
},
{
"line": 91,
"beat": "a3-signoff",
"word": "the",
"start": 851.675,
"end": 851.8
},
{
"line": 91,
"beat": "a3-signoff",
"word": "right",
"start": 851.8,
"end": 852.088
},
{
"line": 91,
"beat": "a3-signoff",
"word": "user",
"start": 852.088,
"end": 852.5
},
{
"line": 91,
"beat": "a3-signoff",
"word": "and",
"start": 852.5,
"end": 852.638
},
{
"line": 91,
"beat": "a3-signoff",
"word": "role",
"start": 852.638,
"end": 853.05
},
{
"line": 91,
"beat": "a3-signoff",
"word": "and",
"start": 853.125,
"end": 853.25
},
{
"line": 91,
"beat": "a3-signoff",
"word": "no",
"start": 853.25,
"end": 853.45
},
{
"line": 91,
"beat": "a3-signoff",
"word": "personal",
"start": 853.45,
"end": 853.925
},
{
"line": 91,
"beat": "a3-signoff",
"word": "data",
"start": 853.925,
"end": 854.55
},
{
"line": 92,
"beat": "summary",
"word": "Here",
"start": 857.2,
"end": 857.4
},
{
"line": 92,
"beat": "summary",
"word": "is",
"start": 857.4,
"end": 857.563
},
{
"line": 92,
"beat": "summary",
"word": "every",
"start": 857.563,
"end": 857.875
},
{
"line": 92,
"beat": "summary",
"word": "request",
"start": 857.875,
"end": 858.425
},
{
"line": 92,
"beat": "summary",
"word": "act",
"start": 858.5,
"end": 858.75
},
{
"line": 92,
"beat": "summary",
"word": "by",
"start": 858.75,
"end": 858.963
},
{
"line": 92,
"beat": "summary",
"word": "act",
"start": 858.963,
"end": 859.425
},
{
"line": 92,
"beat": "summary",
"word": "grouped",
"start": 859.538,
"end": 859.85
},
{
"line": 92,
"beat": "summary",
"word": "by",
"start": 859.85,
"end": 860.025
},
{
"line": 92,
"beat": "summary",
"word": "what",
"start": 860.025,
"end": 860.175
},
{
"line": 92,
"beat": "summary",
"word": "decides",
"start": 860.175,
"end": 860.625
},
{
"line": 92,
"beat": "summary",
"word": "it",
"start": 860.625,
"end": 861.15
},
{
"line": 92,
"beat": "summary",
"word": "the",
"start": 861.275,
"end": 861.438
},
{
"line": 92,
"beat": "summary",
"word": "agent's",
"start": 861.438,
"end": 861.938
},
{
"line": 92,
"beat": "summary",
"word": "job",
"start": 861.938,
"end": 862.4
},
{
"line": 92,
"beat": "summary",
"word": "the",
"start": 862.475,
"end": 862.638
},
{
"line": 92,
"beat": "summary",
"word": "owner's",
"start": 862.638,
"end": 863.025
},
{
"line": 92,
"beat": "summary",
"word": "own",
"start": 863.025,
"end": 863.25
},
{
"line": 92,
"beat": "summary",
"word": "settings",
"start": 863.25,
"end": 863.7
},
{
"line": 92,
"beat": "summary",
"word": "who",
"start": 863.738,
"end": 863.888
},
{
"line": 92,
"beat": "summary",
"word": "asks",
"start": 863.888,
"end": 864.375
},
{
"line": 92,
"beat": "summary",
"word": "and",
"start": 864.45,
"end": 864.575
},
{
"line": 92,
"beat": "summary",
"word": "what",
"start": 864.575,
"end": 864.775
},
{
"line": 92,
"beat": "summary",
"word": "data",
"start": 864.775,
"end": 865.075
},
{
"line": 92,
"beat": "summary",
"word": "leaves",
"start": 865.075,
"end": 865.775
},
{
"line": 93,
"beat": "summary",
"word": "With",
"start": 866.575,
"end": 866.75
},
{
"line": 93,
"beat": "summary",
"word": "Dam",
"start": 866.75,
"end": 867.05
},
{
"line": 93,
"beat": "summary",
"word": "as",
"start": 867.05,
"end": 867.175
},
{
"line": 93,
"beat": "summary",
"word": "it",
"start": 867.175,
"end": 867.313
},
{
"line": 93,
"beat": "summary",
"word": "is",
"start": 867.313,
"end": 867.625
},
{
"line": 93,
"beat": "summary",
"word": "every",
"start": 867.725,
"end": 868.025
},
{
"line": 93,
"beat": "summary",
"word": "request",
"start": 868.025,
"end": 868.425
},
{
"line": 93,
"beat": "summary",
"word": "goes",
"start": 868.425,
"end": 868.7
},
{
"line": 93,
"beat": "summary",
"word": "through",
"start": 868.7,
"end": 869.175
},
{
"line": 93,
"beat": "summary",
"word": "the",
"start": 869.3,
"end": 869.438
},
{
"line": 93,
"beat": "summary",
"word": "yellow",
"start": 869.438,
"end": 869.763
},
{
"line": 93,
"beat": "summary",
"word": "ones",
"start": 869.763,
"end": 870.038
},
{
"line": 93,
"beat": "summary",
"word": "included",
"start": 870.038,
"end": 870.8
},
{
"line": 94,
"beat": "summary",
"word": "With",
"start": 871.6,
"end": 871.788
},
{
"line": 94,
"beat": "summary",
"word": "Sentry",
"start": 871.788,
"end": 872.225
},
{
"line": 94,
"beat": "summary",
"word": "and",
"start": 872.225,
"end": 872.35
},
{
"line": 94,
"beat": "summary",
"word": "each",
"start": 872.35,
"end": 872.588
},
{
"line": 94,
"beat": "summary",
"word": "agent's",
"start": 872.588,
"end": 872.975
},
{
"line": 94,
"beat": "summary",
"word": "description",
"start": 872.975,
"end": 873.825
},
{
"line": 94,
"beat": "summary",
"word": "each",
"start": 873.95,
"end": 874.213
},
{
"line": 94,
"beat": "summary",
"word": "agent",
"start": 874.213,
"end": 874.6
},
{
"line": 94,
"beat": "summary",
"word": "keeps",
"start": 874.6,
"end": 874.9
},
{
"line": 94,
"beat": "summary",
"word": "to",
"start": 874.9,
"end": 875.038
},
{
"line": 94,
"beat": "summary",
"word": "its",
"start": 875.038,
"end": 875.225
},
{
"line": 94,
"beat": "summary",
"word": "job",
"start": 875.225,
"end": 875.825
},
{
"line": 95,
"beat": "summary",
"word": "With",
"start": 876.65,
"end": 876.813
},
{
"line": 95,
"beat": "summary",
"word": "the",
"start": 876.813,
"end": 876.9
},
{
"line": 95,
"beat": "summary",
"word": "company",
"start": 876.9,
"end": 877.3
},
{
"line": 95,
"beat": "summary",
"word": "security",
"start": 877.3,
"end": 877.775
},
{
"line": 95,
"beat": "summary",
"word": "policy",
"start": 877.775,
"end": 878.45
},
{
"line": 95,
"beat": "summary",
"word": "the",
"start": 878.575,
"end": 878.7
},
{
"line": 95,
"beat": "summary",
"word": "user",
"start": 878.7,
"end": 879.075
},
{
"line": 95,
"beat": "summary",
"word": "and",
"start": 879.075,
"end": 879.2
},
{
"line": 95,
"beat": "summary",
"word": "role",
"start": 879.2,
"end": 879.7
},
{
"line": 95,
"beat": "summary",
"word": "and",
"start": 879.775,
"end": 879.888
},
{
"line": 95,
"beat": "summary",
"word": "the",
"start": 879.888,
"end": 879.975
},
{
"line": 95,
"beat": "summary",
"word": "data",
"start": 879.975,
"end": 880.45
},
{
"line": 95,
"beat": "summary",
"word": "are",
"start": 880.55,
"end": 880.65
},
{
"line": 95,
"beat": "summary",
"word": "decided",
"start": 880.65,
"end": 881.138
},
{
"line": 95,
"beat": "summary",
"word": "too",
"start": 881.138,
"end": 881.725
},
{
"line": 96,
"beat": "close",
"word": "A",
"start": 885.85,
"end": 885.938
},
{
"line": 96,
"beat": "close",
"word": "call",
"start": 885.938,
"end": 886.25
},
{
"line": 96,
"beat": "close",
"word": "goes",
"start": 886.25,
"end": 886.5
},
{
"line": 96,
"beat": "close",
"word": "through",
"start": 886.5,
"end": 886.875
},
{
"line": 96,
"beat": "close",
"word": "only",
"start": 886.875,
"end": 887.238
},
{
"line": 96,
"beat": "close",
"word": "when",
"start": 887.238,
"end": 887.363
},
{
"line": 96,
"beat": "close",
"word": "the",
"start": 887.363,
"end": 887.488
},
{
"line": 96,
"beat": "close",
"word": "agent's",
"start": 887.488,
"end": 887.863
},
{
"line": 96,
"beat": "close",
"word": "intent",
"start": 887.863,
"end": 888.625
},
{
"line": 96,
"beat": "close",
"word": "and",
"start": 888.625,
"end": 888.763
},
{
"line": 96,
"beat": "close",
"word": "the",
"start": 888.763,
"end": 888.85
},
{
"line": 96,
"beat": "close",
"word": "company's",
"start": 888.85,
"end": 889.3
},
{
"line": 96,
"beat": "close",
"word": "policy",
"start": 889.3,
"end": 889.838
},
{
"line": 96,
"beat": "close",
"word": "both",
"start": 889.838,
"end": 890.15
},
{
"line": 96,
"beat": "close",
"word": "allow",
"start": 890.15,
"end": 890.45
},
{
"line": 96,
"beat": "close",
"word": "it",
"start": 890.45,
"end": 890.875
},
{
"line": 97,
"beat": "close",
"word": "Dam",
"start": 891.725,
"end": 892.05
},
{
"line": 97,
"beat": "close",
"word": "with",
"start": 892.05,
"end": 892.225
},
{
"line": 97,
"beat": "close",
"word": "granular",
"start": 892.225,
"end": 892.775
},
{
"line": 97,
"beat": "close",
"word": "security",
"start": 892.775,
"end": 893.6
},
{
"line": 97,
"beat": "close",
"word": "control",
"start": 893.725,
"end": 894.288
},
{
"line": 97,
"beat": "close",
"word": "every",
"start": 894.288,
"end": 894.638
},
{
"line": 97,
"beat": "close",
"word": "tool",
"start": 894.638,
"end": 894.925
},
{
"line": 97,
"beat": "close",
"word": "call",
"start": 894.925,
"end": 895.35
},
{
"line": 97,
"beat": "close",
"word": "and",
"start": 895.425,
"end": 895.588
},
{
"line": 97,
"beat": "close",
"word": "every",
"start": 895.588,
"end": 895.9
},
{
"line": 97,
"beat": "close",
"word": "piece",
"start": 895.9,
"end": 896.163
},
{
"line": 97,
"beat": "close",
"word": "of",
"start": 896.163,
"end": 896.25
},
{
"line": 97,
"beat": "close",
"word": "data",
"start": 896.25,
"end": 896.85
},
{
"line": 98,
"beat": "close",
"word": "Sentry",
"start": 897.775,
"end": 898.125
},
{
"line": 98,
"beat": "close",
"word": "on",
"start": 898.163,
"end": 898.275
},
{
"line": 98,
"beat": "close",
"word": "Dam",
"start": 898.275,
"end": 898.9
}
];

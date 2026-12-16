# Source and session navigation

Agreed design for browsing capture sources in Data Governance. The Cortex pilot
provides the examples below.

## Source

Each sender appears in **Sources** as soon as it first registers with DG, even
with zero sessions. Display its configured name and capture type. For a
Kubernetes sender, use the pod name as the display fallback. A replacement
presenting the same stable source ID keeps the row and its history, even when
the producer-instance ID changes.

For example, the three final Cortex senders and the two older preview senders
each get a row when they register with the same DG. For the existing Bookshop
capture, final C owns the session and its existing bookmark should still open
it. Each of the other four sources shows zero sessions until it reports one.

Open a source from **Sources** by double-clicking its row or choosing **Open source**
in its details panel. The source screen shows its configured name, a **Back to sources**
link, and three tabs in this order.

| Tab | What it shows |
| --- | --- |
| **Sessions** | The default tab. Each row represents one session from this source. Clicking anywhere on the row opens its details on the right. Double-clicking the row or choosing **Open session** opens the session screen. |
| **Entities** | One entry per entity across the source’s sessions. An entity shared by several sessions appears once. |
| **Captures** | One row per exchange from this source, including exchanges whose session or thread is still unknown. |

### Captures

Show a row as soon as either the request or the response arrives. A click opens
the exchange in the right-hand panel with **Request** and **Response** tabs.
Each tab shows the corresponding capture’s content and status as available.
When only the response has arrived, open **Response** first. The **Request** tab
explains that the request has yet to be observed. For a request awaiting its
response, the **Response** tab shows the current waiting or timeout state.

When the other side arrives, fill in the same row and preserve the selected tab.
Count and paginate exchanges so that both sides always belong to one row. A later
session assignment links that row to the session. For example, the Bookshop
session’s 18 exchanges contribute 18 rows to **Captures**.

## Session

The session screen has a **Back to sessions** link and five tabs in this order.
All five use only the selected session’s activity.

| Tab | What it shows |
| --- | --- |
| **Threads** | The default tab. One row per thread, including the root and subagents. A later turn on the same thread stays in its original row. Show the captured agent name when known, otherwise the reported thread ID, alongside exchange count and last activity. |
| **Entities** | One entry per entity evidenced in this session. Opening a shared tool or model here shows the evidence from this session. |
| **Interactions** | The chronological interaction tree. Siblings appear oldest observed first. A spawned thread’s interactions, including later turns, appear under its original spawn when the relationship is known. |
| **Graph** | The trace Execution Flow graph applied to this session. Entities are nodes. Request arrows point from caller to callee, and response arrows point back. |
| **Diagram** | The trace sequence diagram applied to this session. Each participant has a lifeline, with request and response arrows in causal order across threads. |

Clicking anywhere on a thread row opens its details on the right. Show the reported
thread ID, exchange count, first and last activity, a parent when known, and a
**View exchanges** action. For **Graph** and **Diagram**, use the whole session.
If a long session requires a limited view, identify the displayed range.

A tool offered to the model belongs in **Entities** even when it was never called.
Show the tool once and label it **Declared only** when that is the only evidence
in this scope. A tool that appears in a call also gets one entry. Interaction
arrows require call evidence. For example, if a session offers `search` and
`calculator` and only calls `calculator`, both appear in **Entities**, and
only `calculator` has a call arrow.

## Returning to a list

**Back to sources** and **Back to sessions** return to their respective parent
catalogues. When a reader opened a row from a paginated list, restore its page and
selection. A bookmarked session also has a **Back to sessions** destination in
its owning source. The selected tab and open panel can be bookmarked or reloaded.

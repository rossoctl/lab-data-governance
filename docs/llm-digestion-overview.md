# LLM capture in Data Governance

**`llm-digestion`** adds the HTTP API Cortex uses to send harness–LLM requests and streamed responses to Data Governance. DG retains the original bytes, derives entities and interactions, and exposes sessions, threads, and analysis results through `/api/sources`. [PR #417](https://github.com/rossoctl/lab-data-governance/pull/417)

**PR #425** lets each Cortex sender register as a separate Source before its first capture and keep its history across restarts. The UI pairs each request and response in one Captures row. Within a session, reviewers can inspect threads and entities, follow subagent calls under their original spawn, and explore the same activity in Graph and Diagram. [PR #425](https://github.com/rossoctl/lab-data-governance/pull/425)

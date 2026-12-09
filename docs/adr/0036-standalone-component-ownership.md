# Standalone DG owns its component; platform integration is explicit

DG installation defaults to a complete standalone topology, including its collector
and compiled policy, even in a cluster containing Rossoctl. `--for-rossoctl`
selects the shared collector/Gateway integration. Automatic discovery would make
the same command alter different shared resources depending on unrelated cluster
contents, so the installer records the selected mode, namespace, access settings
and resource inventory, and rejects mode mismatches.

Local access uses installer-owned port forwarding, which works on an existing
cluster without Gateway CRDs or immutable kind host mappings. The UI keeps its
internal port 8080; `--ui-port` selects the local access port. Rossoctl retains its
shared Gateway on 8080 and uses forwarding for alternate access ports. Teardown
deletes owned resources individually and preserves the namespace because it may
hold unrelated custom resources. `--keep-data` retains both the Postgres PVC and
credentials, allowing a subsequent install to reconnect to the same database.
Status and reinstall verify the retained PVC and credentials. Storage settings
must match the actual retained claim; expansion or migration remains an operator
operation. A shared collector/Gateway target change requires retained-data
teardown first, so the old integration is removed before its inventory is replaced.

Standalone telemetry admission is explicit through `--telemetry-namespace`;
it does not grant Rossoctl workload identity or expand the admitted AuthBridge
instrumentation contract in ADR-0031/0033. CPU dependency selection remains a
repository build input; the model, tokenizer and configuration still ship together
in the separate classifier image under ADR-0022/0023.

import { Alert, Button, Flex, Spinner, Stack, StackItem, Title } from '@patternfly/react-core';
import { Table, Tbody, Td, Th, Thead, Tr } from '@patternfly/react-table';
import { Link, useLocation, type To } from 'react-router-dom';

import { rowProps } from '../components/flow/rowChrome';
import { useSourcePage, useSourceRead } from '../lib/sourceRead';

type Participant = { id: string; display_name: string };
type SessionInteraction = {
  id: string;
  summary: string;
  first_observed_at: string | null;
  caller: Participant | null;
  callee: Participant | null;
  depth: number;
  display_parent_id: string | null;
  spawned_agent_name?: string;
  relationship: 'spawned_thread' | 'native_parent' | null;
  links: { detail: string };
};

export function SessionInteractions({ url, selection, detailAddress }: {
  url: string;
  selection?: string;
  detailAddress: (detail: string) => To;
}) {
  const { state } = useLocation();
  const [page, setPage] = useSourcePage(url, 'session_interactions_page');
  const query = useSourceRead<SessionInteraction>(page ?? url);
  const next = query.isSuccess ? query.data.links.next : undefined;

  return (
    <section aria-labelledby="session-interactions-heading">
      <Stack hasGutter>
        <StackItem><Title id="session-interactions-heading" headingLevel="h3">Session interactions</Title></StackItem>
        <StackItem>
          <Flex gap={{ default: 'gapSm' }} alignItems={{ default: 'alignItemsCenter' }}
            justifyContent={{ default: 'justifyContentSpaceBetween' }}>
            <p>Oldest observed first at each level.</p>
            <Button variant="secondary" isDisabled={query.isFetching} onClick={() => void query.refetch()}>
              Refresh interactions
            </Button>
          </Flex>
        </StackItem>
        {query.isError && (
          <StackItem><Alert isInline variant="warning" title={query.error.message}>
            {page && <p>Return to the first page to read the current session.</p>}
          </Alert></StackItem>
        )}
        <StackItem>
          {query.isPending && <Spinner aria-label="Loading session interactions" />}
          {query.data && (query.data.items?.length ? (
            <Table aria-label="Session interactions" variant="compact">
              <Thead><Tr><Th>Interaction</Th><Th>Caller</Th><Th>Callee</Th><Th>First observed</Th></Tr></Thead>
              <Tbody>
                {query.data.items.map(item => {
                  const detail = item.links.detail;
                  const selected = selection === detail;
                  const relationship = item.relationship === 'spawned_thread' ? 'Spawned thread' : 'Native child';
                  return (
                    <Tr key={item.id} {...rowProps(selected)}>
                      <Td dataLabel="Interaction">
                        {item.depth > 0 && (
                          <>
                            <span className="dg-session-guide dg-mono" aria-hidden="true"
                              style={{ marginInlineStart: `${Math.min(item.depth - 1, 6)}em` }}>└─ </span>
                            <span className="pf-v5-screen-reader">{relationship}, depth {item.depth}. </span>
                          </>
                        )}
                        <Link to={detailAddress(detail)} state={state} aria-current={selected ? 'true' : undefined}>
                          {item.spawned_agent_name ? `Spawned thread ${item.spawned_agent_name}` : item.summary || 'View interaction'}
                        </Link>
                      </Td>
                      <Td dataLabel="Caller">{item.caller?.display_name ?? '—'}</Td>
                      <Td dataLabel="Callee">{item.callee?.display_name ?? '—'}</Td>
                      <Td dataLabel="First observed" className="dg-mono">
                        {item.first_observed_at
                          ? <time dateTime={item.first_observed_at}>{new Date(item.first_observed_at).toLocaleString()}</time>
                          : '—'}
                      </Td>
                    </Tr>
                  );
                })}
              </Tbody>
            </Table>
          ) : <p>No interactions observed in this session.</p>)}
        </StackItem>
        {(page || next) && (
          <StackItem>
            <Flex gap={{ default: 'gapSm' }}>
              {page && <Button variant="secondary" onClick={() => setPage()}>First page</Button>}
              {next && <Button variant="secondary" isDisabled={query.isFetching} onClick={() => setPage(next)}>Next page</Button>}
            </Flex>
          </StackItem>
        )}
      </Stack>
    </section>
  );
}

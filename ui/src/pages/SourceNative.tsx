import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useLocation, useSearchParams } from 'react-router-dom';
import { Alert, Button, Label, Spinner, Stack, StackItem, Tab, Tabs, TabTitleText, Title, ToggleGroup, ToggleGroupItem } from '@patternfly/react-core';

import { DetailList } from '../components/DetailList';
import { NativeAnalysisPanels } from './SourceAnalysis';
import { SessionInteractions } from './SessionInteractions';
import { InteractionDiagram } from '../components/InteractionDiagram';
import { EntitiesTable } from '../components/flow/EntitiesTable';
import { InteractionsTable } from '../components/flow/InteractionsTable';
import { computeInteractionDepths, requestLegsOnly, type LegOrderKey } from '../lib/flow';
import { deriveGraph } from '../lib/graph';
import { revalidateSource, sourceUiPath, useSourcePage, useSourceRead, type Envelope, type Links, type ReadError } from '../lib/sourceRead';
import type { Entity, Interaction } from '../types';

const EntityGraph = lazy(() => import('../components/ExecutionFlowGraph').then(module => ({ default: module.EntityGraph })));
const PIN_COLORS = new Map<string, string>();

type Evidence = {
  id: string;
  evidence_kind: string;
  origin_leg: 'request' | 'response';
  reported_phase_id?: string;
  call_id?: string;
  provider_item_id?: string;
  route_stage?: number;
  reporter_display_name?: string;
  name?: string;
  links: Links;
};
type Facts = {
  id?: string;
  links: Links;
  legs?: Record<string, { links: Links }>;
  caller?: { display_name: string; links: Links };
  target?: { display_name: string; links: Links };
  resolution?: { status: 'resolved' | 'unresolved' | 'ambiguous' | 'unavailable'; candidate_count: number };
  evidence?: { count: number; items: Evidence[] };
  evidence_count?: number;
  agent_message?: { stage: number };
  delivery?: string;
  execution?: string;
};
type NativeEnvelope<T> = Envelope<T> & {
  change_token: string;
  interaction_window?: string;
  source_facts: Record<string, Facts>;
};
type MatchingWindow = {
  interactions: NativeEnvelope<Interaction>;
  entities: NativeEnvelope<Entity>;
};

async function readMatchingWindow(
  first: string, page: string, signal: AbortSignal, previous?: MatchingWindow | null,
): Promise<MatchingWindow | null> {
  let interactionUrl = page;
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      const cached = interactionUrl === page ? previous?.interactions : undefined;
      const interactions = await revalidateSource(interactionUrl, signal, cached);
      if (cached && interactions === cached) return previous!;
      const entities = await revalidateSource<NativeEnvelope<Entity>>(interactions.links.entities, signal);
      const required = new Set((interactions.items ?? []).flatMap(item =>
        [item.caller_entity_id, item.callee_entity_id].filter(id => id !== null),
      ));
      const returned = new Set(entities.items?.map(item => item.id));
      if (interactions.interaction_window && entities.change_token === interactions.change_token &&
          entities.interaction_window === interactions.interaction_window &&
          returned.size === required.size && [...required].every(id => returned.has(id))) {
        return { interactions, entities };
      }
    } catch (error) {
      const readError = error as ReadError;
      if (page !== first || readError.status !== 409 || readError.code !== 'read_changed') throw error;
      interactionUrl = readError.links?.current ?? first;
    }
  }
  return null;
}

function Paging({ active, next, setPage }: {
  active?: string;
  next?: string;
  setPage: (page?: string) => void;
}) {
  if (!active && !next) return null;
  return (
    <div className="pf-v5-u-display-flex pf-v5-u-gap-sm">
      {active && <Button variant="secondary" onClick={() => setPage(undefined)}>First page</Button>}
      {next && <Button variant="secondary" onClick={() => setPage(next)}>Next page</Button>}
    </div>
  );
}

function EntityCatalogue({ url, selectedId, select }: {
  url: string;
  selectedId: string | null;
  select: (link?: string) => void;
}) {
  const [page, setPage] = useSourcePage(url, 'entities_page');
  const query = useSourceRead<Entity>(page ?? url);
  const view = query.data as NativeEnvelope<Entity> | undefined;
  if (query.isPending) return <Spinner aria-label="Loading entities" />;
  if (query.isError && !view) return (
    <Alert isInline variant="warning" title={query.error.message}>
      <Button variant="secondary" onClick={() => page ? setPage(undefined) : void query.refetch()}>Restart catalogue</Button>
    </Alert>
  );
  if (!view) return null;
  return (
    <Stack hasGutter>
      <StackItem>
        {view.items?.length ? (
          <EntitiesTable
            entities={view.items} selectedId={selectedId} pinColor={PIN_COLORS}
            onSelect={entity => select(view.source_facts[entity.id]?.links.detail)}
          />
        ) : <p>No entities observed.</p>}
      </StackItem>
      <StackItem><Paging active={page} next={view.links.next} setPage={setPage} /></StackItem>
    </Stack>
  );
}

function useNativeSelection(...roots: string[]) {
  const [search, setSearch] = useSearchParams();
  const { state } = useLocation();
  const selected = search.get('record');
  const selection = selected && roots.some(
    path => selected.startsWith(path + '/') && /^[a-zA-Z0-9_-]+$/.test(selected.slice(path.length + 1)),
  ) ? selected : undefined;

  function selectionParams(link?: string) {
    const params = new URLSearchParams(search);
    if (link) params.set('record', link);
    else params.delete('record');
    params.delete('evidence_page');
    params.delete('risk_history_page');
    return params;
  }
  return {
    selection,
    select: (link?: string) => setSearch(selectionParams(link), { state }),
    detailAddress: (link: string) => ({ search: selectionParams(link).toString() }),
  };
}

type Session = { id: string; reported_id?: string };

function SourceSessionReading({ sessionsUrl }: { sessionsUrl: string }) {
  const [search, setSearch] = useSearchParams();
  const { state } = useLocation();
  const requested = search.get('session');
  const pinned = requested && /^[a-f0-9]{32}$/.test(requested) ? requested : undefined;
  const latest = useSourceRead<Session>(pinned ? undefined : sessionsUrl + '?limit=1');
  const discovered = latest.data?.items?.[0]?.id;
  useEffect(() => {
    if (pinned || !discovered || !/^[a-f0-9]{32}$/.test(discovered)) return;
    const next = new URLSearchParams(search);
    next.set('session', discovered);
    setSearch(next, { replace: true, preventScrollReset: true, state });
  }, [pinned, discovered, search, setSearch, state]);
  const session = useSourceRead<Session>(pinned ? `${sessionsUrl}/${pinned}` : undefined);
  const error = pinned ? session.error : latest.error;
  if (error && !(pinned && session.data)) return <Alert isInline variant="warning" title={error.message} />;
  if (!pinned && latest.isSuccess && !discovered) return <p>No sessions observed.</p>;
  const links = session.data?.links;
  if (!links) return <Spinner aria-label="Loading session" />;
  return (
    <Stack hasGutter>
      <StackItem><Link to={sourceUiPath(links.self)}>Session {session.data?.data?.reported_id ?? pinned}</Link></StackItem>
      <StackItem>
        {links.interactions
          ? <SourceSessionView url={links.interactions} source={links.source} />
          : <p>Session interactions are unavailable.</p>}
      </StackItem>
    </Stack>
  );
}

export function SourceSessionView({ url, source }: { url: string; source: string }) {
  const legacyRoot = `${source}/interactions`;
  const { selection, select, detailAddress } = useNativeSelection(url, legacyRoot);
  // Old bookmarks identify a Source record. Read it through the current
  // session's endpoint so the server can verify membership before returning evidence.
  const legacyRecord = selection?.startsWith(legacyRoot + '/') ? selection : undefined;
  const scopedSelection = legacyRecord ? url + legacyRecord.slice(legacyRoot.length) : selection;
  return (
    <Stack hasGutter>
      <StackItem><SessionInteractions url={url} selection={scopedSelection} detailAddress={detailAddress} /></StackItem>
      {scopedSelection && (
        <StackItem>
          <SourceNativeDetail key={scopedSelection} url={scopedSelection} legacyRecord={legacyRecord}
            onClose={() => select()} focusOnOpen />
        </StackItem>
      )}
    </Stack>
  );
}

type SessionFlow = {
  entities: Entity[];
  interactions: Interaction[];
  leg_order: LegOrderKey[];
  coverage: { total_legs: number; total_entities: number };
};

function SessionGraph({ flow, url, selectedId, selectInteraction, selectEntity }: {
  flow: SessionFlow;
  url: string;
  selectedId: string | null;
  selectInteraction: (id: string | null) => void;
  selectEntity: (id: string | null) => void;
}) {
  const [search, setSearch] = useSearchParams();
  const { state } = useLocation();
  const perInteraction = search.get('edges') === 'interaction';
  function setEdgeMode(enabled: boolean) {
    const next = new URLSearchParams(search);
    if (enabled) next.set('edges', 'interaction');
    else next.delete('edges');
    setSearch(next, { state, preventScrollReset: true });
  }
  const graph = useMemo(() => deriveGraph(
    flow.entities, perInteraction ? requestLegsOnly(flow.interactions) : flow.interactions, flow.leg_order,
  ), [flow, perInteraction]);
  if (!graph.nodes.length) return <p>No session entities or interactions observed.</p>;
  return (
    <>
      <ToggleGroup aria-label="Graph edges" isCompact className="pf-v5-u-mb-sm">
        <ToggleGroupItem text="Edges per leg" buttonId="session-edges-leg"
          isSelected={!perInteraction} onChange={() => setEdgeMode(false)} />
        <ToggleGroupItem text="Edges per interaction" buttonId="session-edges-interaction"
          isSelected={perInteraction} onChange={() => setEdgeMode(true)} />
      </ToggleGroup>
      <Suspense fallback={<Spinner aria-label="Loading graph" />}>
        <EntityGraph spec={graph} traceId={url} scope="session" selectedInteractionId={selectedId} selectedEntityId={selectedId}
          onSelectInteraction={selectInteraction} onSelectEntity={selectEntity} hideParallelGroupsNotice={perInteraction} />
      </Suspense>
    </>
  );
}

export function SourceSessionFlow({ url, session, view }: { url: string; session: string; view: 'graph' | 'diagram' }) {
  const interactions = session + '/interactions';
  const entities = session + '/entities';
  const { selection, select } = useNativeSelection(interactions, entities);
  const query = useSourceRead<SessionFlow>(url);
  const flow = query.data?.data;
  if (query.isPending) return <Spinner aria-label="Loading session activity" />;
  if (!flow) return (
    <Alert isInline variant="warning" title={query.error?.message ?? 'Session activity is unavailable.'}>
      <Button variant="secondary" onClick={() => void query.refetch()}>Retry session activity</Button>
    </Alert>
  );
  const shownLegs = flow.leg_order.length;
  const shownEntities = flow.entities.length;
  const selectedId = selection?.split('/').at(-1) ?? null;
  const selectInteraction = (id: string | null) => select(id ? interactions + '/' + id : undefined);
  return (
    <Stack hasGutter>
      {shownLegs < flow.coverage.total_legs && (
        <StackItem><p>Showing causal steps 1–{shownLegs} of {flow.coverage.total_legs} observed legs.</p></StackItem>
      )}
      {shownEntities < flow.coverage.total_entities && (
        <StackItem><p>Showing {shownEntities} of {flow.coverage.total_entities} session entities.
          All endpoints within the displayed range are included.</p></StackItem>
      )}
      <StackItem>
        {view === 'diagram' ? (
          <InteractionDiagram scope="session" entities={flow.entities} interactions={flow.interactions}
            legOrder={flow.leg_order} selectedId={selectedId} onSelect={item => selectInteraction(item.id)} />
        ) : (
          <SessionGraph flow={flow} url={url} selectedId={selectedId} selectInteraction={selectInteraction}
            selectEntity={id => select(id ? entities + '/' + id : undefined)} />
        )}
      </StackItem>
      {selection && <StackItem><SourceNativeDetail key={selection} url={selection} onClose={() => select()} focusOnOpen /></StackItem>}
    </Stack>
  );
}

export function SourceEntitiesView({ url, legacyInteractionsUrl }: { url: string; legacyInteractionsUrl?: string }) {
  const { selection, select } = useNativeSelection(url, ...(legacyInteractionsUrl ? [legacyInteractionsUrl] : []));
  return (
    <Stack hasGutter>
      <StackItem><EntityCatalogue url={url} selectedId={selection?.split('/').at(-1) ?? null} select={select} /></StackItem>
      {selection && (
        <StackItem><SourceNativeDetail key={selection} url={selection} onClose={() => select()} /></StackItem>
      )}
    </Stack>
  );
}

export function SourceNativeViews({ interactionsUrl, entitiesUrl, sessionsUrl }: {
  interactionsUrl: string;
  entitiesUrl: string;
  sessionsUrl?: string;
}) {
  const [search, setSearch] = useSearchParams();
  const { pathname, state } = useLocation();
  const { selection, select } = useNativeSelection(interactionsUrl, entitiesUrl);
  const selectedId = selection?.split('/').at(-1) ?? null;
  const currentPath = pathname.replace(/\/$/, '');
  const initialTab = currentPath === sourceUiPath(entitiesUrl) ? 'entities' : 'interactions';
  const selectedTab = search.get('native_view');
  const tab = selectedTab && ['interactions', 'graph', 'diagram', 'entities'].includes(selectedTab) ? selectedTab : initialTab;
  const [page, setPage] = useSourcePage(interactionsUrl, 'interactions_page');
  const order = search.get('interaction_order');
  const catalogue = !sessionsUrl || order === 'recent' ||
    (order !== 'session' && (currentPath === sourceUiPath(interactionsUrl) || (Boolean(page) && !search.has('session'))));
  const sessionView = tab === 'interactions' && !catalogue;
  const client = useQueryClient();
  const queryKey = ['source-native-window', interactionsUrl, page ?? interactionsUrl];
  const query = useQuery<MatchingWindow | null, ReadError>({
    queryKey,
    enabled: tab !== 'entities' && !sessionView,
    meta: { sourceLiveUrl: interactionsUrl },
    queryFn: ({ signal }) => readMatchingWindow(interactionsUrl, page ?? interactionsUrl, signal, client.getQueryData(queryKey)),
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
  const [lastMatching, setLastMatching] = useState<MatchingWindow>();
  const match = query.data ?? lastMatching;
  useEffect(() => {
    if (query.data) setLastMatching(query.data);
  }, [query.data]);

  const interactions = match?.interactions.items;
  const entities = match?.entities.items;
  const interactionFacts = match?.interactions.source_facts;
  const evidenceCountById = useMemo(() => new Map(
    Object.entries(interactionFacts ?? {}).map(([id, facts]) => [id, facts.evidence_count ?? 0]),
  ), [interactionFacts]);
  const graph = useMemo(() => deriveGraph(entities ?? [], interactions ?? []), [entities, interactions]);
  const entitiesById = useMemo(() => new Map(entities?.map(entity => [entity.id, entity])), [entities]);
  const depthsById = useMemo(() => computeInteractionDepths(interactions ?? []), [interactions]);
  const updating = query.data === null || (query.isFetching && Boolean(match));
  const switchOrder = (order: 'recent' | 'session') => {
    const params = new URLSearchParams(search);
    params.set('interaction_order', order);
    return { search: params.toString() };
  };
  const selectInteraction = (id: string | null) => select(id ? match?.interactions.source_facts[id]?.links.detail : undefined);
  const selectEntity = (id: string) => select(match?.entities.source_facts[id]?.links.detail);

  return (
    <Stack hasGutter>
      <StackItem>
        <Tabs activeKey={tab} onSelect={(_, key) => {
          const params = new URLSearchParams(search);
          params.set('native_view', String(key));
          setSearch(params, { state });
        }}>
          <Tab eventKey="interactions" title={<TabTitleText>Interactions</TabTitleText>} />
          <Tab eventKey="graph" title={<TabTitleText>Graph</TabTitleText>} />
          <Tab eventKey="diagram" title={<TabTitleText>Diagram</TabTitleText>} />
          <Tab eventKey="entities" title={<TabTitleText>Entities</TabTitleText>} />
        </Tabs>
      </StackItem>
      {tab === 'interactions' && sessionsUrl && (
        <StackItem>
          {sessionView
            ? <Link to={switchOrder('recent')} state={state}>All source interactions (newest first)</Link>
            : <Link to={switchOrder('session')} state={state}>Session interactions</Link>}
        </StackItem>
      )}
      {tab === 'entities' ? (
        <StackItem><EntityCatalogue url={entitiesUrl} selectedId={selectedId} select={select} /></StackItem>
      ) : sessionView && sessionsUrl ? (
        <StackItem>
          <SourceSessionReading sessionsUrl={sessionsUrl} />
        </StackItem>
      ) : (
        <>
          {tab === 'interactions' && (
            <StackItem><Title headingLevel="h3">All source interactions (newest first)</Title></StackItem>
          )}
          <StackItem>
            {updating && <Label color="blue">Updating</Label>}{' '}
            <Button variant="secondary" isDisabled={query.isFetching} onClick={() => void query.refetch()}>
              {query.data === null || query.isError ? 'Retry graph' : 'Refresh graph'}
            </Button>
          </StackItem>
          {query.isError && <StackItem>
            <Alert isInline variant="warning" title={query.error.message}>
              {page && <Button variant="secondary" onClick={() => setPage(undefined)}>First page</Button>}
            </Alert>
          </StackItem>}
          {match ? (
            <>
              <StackItem>
                <Suspense fallback={<Spinner aria-label="Loading graph" />}>
                  {tab === 'graph' && (
                    <EntityGraph spec={graph} traceId={interactionsUrl} selectedInteractionId={selectedId}
                      selectedEntityId={selectedId} onSelectInteraction={selectInteraction} onSelectEntity={selectEntity} />
                  )}
                  {tab === 'diagram' && (
                    <InteractionDiagram interactions={interactions ?? []} entities={entities ?? []}
                      selectedId={selectedId} onSelect={item => selectInteraction(item.id)} />
                  )}
                  {tab === 'interactions' && (interactions?.length ? (
                    <InteractionsTable interactions={interactions} entById={entitiesById} depthById={depthsById}
                      selectedId={selectedId} pinColor={PIN_COLORS} evidenceCountById={evidenceCountById}
                      onSelect={item => selectInteraction(item.id)} />
                  ) : <p>No interactions observed.</p>)}
                </Suspense>
              </StackItem>
              <StackItem><Paging active={query.isError ? undefined : page} next={query.isError ? undefined : match.interactions.links.next} setPage={setPage} /></StackItem>
            </>
          ) : !query.isError && <StackItem><Spinner aria-label="Loading matching graph" /></StackItem>}
        </>
      )}
      {!sessionView && selection && (
        <StackItem><SourceNativeDetail key={selection} url={selection} onClose={() => select()} /></StackItem>
      )}
    </Stack>
  );
}

function EvidenceLinks({ item }: { item: Evidence }) {
  const roles: [string, string][] = [
    ['leg', `Original ${item.origin_leg}`], ['item', 'Captured item'], ['value', 'Full value'],
    ['error_value', 'Reported error'],
  ];
  return (
    <li>
      {item.name ?? item.call_id ?? item.provider_item_id ?? item.reported_phase_id ?? item.evidence_kind}{' '}
      {item.reporter_display_name && item.links.entity && (
        <span className="pf-v5-u-mr-sm">Reported by <Link to={sourceUiPath(item.links.entity)}>{item.reporter_display_name}</Link></span>
      )}
      {roles.map(([name, label]) => item.links[name] &&
        <Link className="pf-v5-u-mr-sm" key={name} to={sourceUiPath(item.links[name])}>{label}</Link>)}
      {item.links.diagnostic && <Link className="pf-v5-u-mr-sm" to={sourceUiPath(item.links.diagnostic)}>Original capture</Link>}
      {item.links.lineage && <Link className="pf-v5-u-mr-sm" to={sourceUiPath(item.links.lineage)}>Entity data lineage</Link>}
      {['related_proposal', 'related_report', 'candidate_proposal'].includes(item.evidence_kind) && item.links.interaction && (
        <Link className="pf-v5-u-mr-sm" to={sourceUiPath(item.links.interaction)}>
          {item.evidence_kind === 'candidate_proposal' ? 'Candidate proposal' : 'Tool interaction'}
        </Link>
      )}
      {item.evidence_kind === 'related_agent_message' && item.links.interaction && (
        <Link to={sourceUiPath(item.links.interaction)}>{item.route_stage === 1 ? 'Author to tool' : 'Tool to recipient'}</Link>
      )}
      {item.evidence_kind === 'related_report' && item.links.reference && (
        <Link to={sourceUiPath(item.links.reference)}>Report reference</Link>
      )}
      {item.evidence_kind === 'declared' && item.links.entity && <Link to={sourceUiPath(item.links.entity)}>Declared tool</Link>}
    </li>
  );
}

function legacyEvidenceRead(record: string, scoped: string, page: string | null) {
  const prefix = record + '?';
  if (!page?.startsWith(prefix)) return;
  const legacy = new URLSearchParams(page.slice(prefix.length));
  const cursor = legacy.get('evidence_cursor');
  if (!cursor) return;
  const query = new URLSearchParams({ legacy_evidence_cursor: cursor });
  for (const key of ['evidence_limit', 'expected_change_token']) {
    const value = legacy.get(key);
    if (value !== null) query.set('legacy_' + key, value);
  }
  return scoped + '?' + query;
}

export function SourceNativeDetail({ url, legacyRecord, onClose, focusOnOpen = false }: {
  url: string;
  legacyRecord?: string;
  onClose?: () => void;
  focusOnOpen?: boolean;
}) {
  const focusDetail = useCallback((section: HTMLElement | null) => {
    if (focusOnOpen) section?.focus();
  }, [focusOnOpen]);
  const [parameters, setParameters] = useSearchParams();
  const { state } = useLocation();
  const [page, setPage] = useSourcePage(url, 'evidence_page');
  const first = useSourceRead<Interaction | Entity>(url);
  const continuation = useSourceRead<Interaction | Entity>(page);
  const legacyRead = legacyRecord ? legacyEvidenceRead(legacyRecord, url, parameters.get('evidence_page')) : undefined;
  const translation = useSourceRead<Interaction>(first.isSuccess ? legacyRead : undefined, { onDemand: true });
  const currentPage = translation.data?.links.current;
  const translatedPage = currentPage?.startsWith(url + '?') ? currentPage : undefined;
  const invalidLegacyPage = (translation.error?.status === 400 && translation.error.code === 'invalid_page') ||
    (translation.error?.status === 409 && translation.error.code === 'read_changed');
  const awaitingTranslation = legacyRead && (translation.isPending || translation.isFetching);
  const translationBlocked = legacyRead && !translatedPage && !invalidLegacyPage;
  useEffect(() => {
    if (!legacyRecord || !first.isSuccess || first.isFetching || awaitingTranslation || translationBlocked) return;
    const next = new URLSearchParams(parameters);
    next.set('record', url);
    if (!page) {
      if (translatedPage) next.set('evidence_page', translatedPage);
      else next.delete('evidence_page');
    }
    setParameters(next, { replace: true, preventScrollReset: true, state });
  }, [legacyRecord, first.isSuccess, first.isFetching, awaitingTranslation, translationBlocked, translatedPage,
    page, parameters, url, setParameters, state]);
  const base = first.data as NativeEnvelope<Interaction | Entity> | undefined;
  const current = (page ? continuation.data : legacyRead ? undefined : first.data) as NativeEnvelope<Interaction | Entity> | undefined;
  const facts = current && Object.values(current.source_facts)[0];
  const data = base?.data;
  const baseFacts = base && Object.values(base.source_facts)[0];
  if (first.isPending) return <Spinner aria-label="Loading native detail" />;
  if (first.isError && !base) return (
    <Alert isInline variant="warning" title={first.error.message}>
      {onClose && <Button variant="link" isInline onClick={onClose}>Close details</Button>}
    </Alert>
  );
  if (!baseFacts) return null;
  const title = data && 'kind' in data ? data.display_name : data?.summary;
  const session = base?.links.session;
  const fields: [string, string][] = data && 'kind' in data ? [
    ['Kind', data.kind], ['Detected from', data.detected_from ?? '—'],
  ] : [['Caller', baseFacts.caller?.display_name ?? '—'], ['Callee', baseFacts.target?.display_name ?? '—']];
  if (baseFacts.agent_message) {
    fields.push(
      ['Delivery', baseFacts.delivery ?? 'unknown'],
      ['Execution', baseFacts.execution ?? 'unknown'],
    );
  }
  if (baseFacts.resolution) {
    const { status, candidate_count } = baseFacts.resolution;
    const statusLabel = status.charAt(0).toUpperCase() + status.slice(1);
    fields.push(['Report reference', status === 'ambiguous' ? `${statusLabel} (${candidate_count} candidates)` : statusLabel]);
  }
  return (
    <section className="dg-detail-card" aria-label="Native record" ref={focusDetail} tabIndex={focusOnOpen ? -1 : undefined}>
      <Stack hasGutter>
        <StackItem>
          <Title headingLevel="h3">{title ?? 'Interaction evidence'}</Title>
          {onClose && <Button variant="plain" onClick={onClose} aria-label="Close details">×</Button>}
          {!onClose && session && <Link to={sourceUiPath(session + '/entities')}>Session entities</Link>}
          {!onClose && !session && base?.links.source && <Link to={sourceUiPath(base.links.source)}>Source</Link>}
          <DetailList pairs={fields} />
          {data && 'kind' in data && data.declared_only && <Label isCompact>Declared only</Label>}
          {baseFacts.agent_message && baseFacts.links.route_peer && (
            <Link className="pf-v5-u-mr-sm" to={sourceUiPath(baseFacts.links.route_peer)}>
              {baseFacts.agent_message.stage === 1 ? 'Tool to recipient' : 'Author to tool'}
            </Link>
          )}
          {baseFacts.links?.canonical_interaction && (
            <Link className="pf-v5-u-mr-sm" to={sourceUiPath(baseFacts.links.canonical_interaction)}>Current tool interaction</Link>
          )}
          {[baseFacts.caller, baseFacts.target].map((participant, index) => participant?.links.self && (
            <Link className="pf-v5-u-mr-sm" key={index} to={sourceUiPath(participant.links.self)}>{participant.display_name}</Link>
          ))}
          {Object.entries(baseFacts.legs ?? {}).map(([phase, leg]) => leg.links.native_payload && (
            <a className="pf-v5-u-mr-sm" key={phase} href={leg.links.native_payload}>Native {phase} payload</a>
          ))}
        </StackItem>
        <StackItem>
          <Title headingLevel="h4" size="md">
            {session ? 'Session evidence' : 'Source evidence'} ({facts?.evidence?.count ?? baseFacts.evidence?.count ?? 0})
          </Title>
          {(awaitingTranslation || (page && continuation.isPending)) && <Spinner aria-label="Loading evidence" />}
          {translationBlocked && !awaitingTranslation && (
            <Alert isInline variant="warning" title={translation.error?.message ?? 'The saved evidence page could not be loaded.'}>
              <Button variant="secondary" onClick={() => void translation.refetch()}>Retry evidence page</Button>
            </Alert>
          )}
          {page && continuation.isError && <Alert isInline variant="warning" title={continuation.error.message} />}
          <ul>{facts?.evidence?.items.map(item => <EvidenceLinks key={item.id} item={item} />)}</ul>
          <Paging active={page} next={current?.links.evidence_next} setPage={setPage} />
        </StackItem>
        {base && <NativeAnalysisPanels links={base.links} />}
      </Stack>
    </section>
  );
}

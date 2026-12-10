import { Link } from 'react-router-dom';
import { Alert, Label, Spinner, Stack, StackItem, Title } from '@patternfly/react-core';
import { useSourceRead, type Links } from '../lib/sourceRead';

type Participant = { display_name: string; links: Links };
type NativeDetail = {
  summary?: string;
  display_name?: string;
  caller?: Participant;
  target?: Participant;
  legs?: Record<string, { links: Links }>;
  evidence?: { interaction_id: string; role: string; links: Links }[];
  links?: Links;
};
type ClassificationLeg = {
  status: string;
  payload_hash?: string;
  classification?: { sensitivity_level: string; findings: { entity_type: string }[] };
  readiness?: { classified: boolean; ready: boolean };
  coverage?: object;
  links?: Links;
};
type Analysis = {
  status?: string;
  legs?: Record<string, ClassificationLeg>;
  result?: { enforcement_type?: string; risk_level?: string; triggered_rule_ids?: string[] };
  input?: { facts: object };
  items?: object[];
};

function state(value: string) {
  return value.charAt(0).toUpperCase() + value.slice(1);
}

function JsonEvidence({ label, value }: { label: string; value: object }) {
  return <details><summary>{label}</summary><pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{JSON.stringify(value, null, 2)}</pre></details>;
}

function RiskHistory({ url }: { url: string }) {
  const query = useSourceRead<Analysis>(url);
  if (query.isPending) return <Spinner aria-label="Loading risk history" />;
  if (query.isError) return <Alert isInline variant="danger" title={query.error.message} />;
  const items = query.data.data?.items;
  return items && <JsonEvidence label="Risk history" value={items} />;
}

function AnalysisPanel({ url, title }: { url: string; title: string }) {
  const query = useSourceRead<Analysis>(url);
  if (query.isPending) return <Spinner aria-label={`Loading ${title.toLowerCase()}`} />;
  if (query.isError) return <Alert isInline variant="danger" title={query.error.message} />;
  const { data, links } = query.data;
  if (!data) return null;
  return <section aria-label={title}>
    <Title headingLevel="h3" size="lg">{title}</Title>
    {data.status && <Label>{state(data.status)}</Label>}
    {data.result?.enforcement_type && <p>DG policy {state(data.result.enforcement_type)}</p>}
    {!!data.result?.triggered_rule_ids?.length && <p>{data.result.triggered_rule_ids.join(', ')}</p>}
    {data.legs && <ul>{Object.entries(data.legs).map(([phase, leg]) =>
      <li key={phase}>
        {state(phase)} <Label>{state(leg.status)}</Label>{' '}
        {leg.classification?.sensitivity_level && <Label>{leg.classification.sensitivity_level}</Label>}{' '}
        {leg.readiness && <Label>{leg.readiness.ready ? 'Leg ready' : 'Leg awaiting dependencies'}</Label>}{' '}
        {leg.links?.payload && <a href={leg.links.payload}>Native payload {leg.payload_hash}</a>}
        {leg.classification && <JsonEvidence label="Findings" value={leg.classification.findings} />}
        {leg.coverage && <JsonEvidence label="Selected content coverage" value={leg.coverage} />}
      </li>
    )}</ul>}
    {data.result && <JsonEvidence label={`${title} evidence`} value={data.result} />}
    {data.input && <JsonEvidence label="Reported capture facts" value={data.input.facts} />}
    {links.history && <RiskHistory url={links.history} />}
  </section>;
}

export function NativeSourceDetail({ url, kind }: { url: string; kind: 'interaction' | 'entity' }) {
  const query = useSourceRead<NativeDetail>(url);
  if (query.isPending) return <Spinner aria-label={`Loading native ${kind}`} />;
  if (query.isError) return <Alert isInline variant="danger" title={query.error.message} />;
  const { data, links } = query.data;
  if (!data) return null;
  const sourcePath = (link: string) => link.replace(/^\/api\//, '/');
  return <Stack hasGutter>
    <StackItem><Title headingLevel="h2">{data.summary ?? data.display_name}</Title></StackItem>
    <StackItem><Link to={sourcePath(links.source)}>Source</Link></StackItem>
    {data.caller && data.target && <StackItem>
      <Link to={sourcePath(data.caller.links.self)}>{data.caller.display_name}</Link>
      {' → '}
      <Link to={sourcePath(data.target.links.self)}>{data.target.display_name}</Link>
    </StackItem>}
    {data.legs && <StackItem><ul>{Object.entries(data.legs).map(([phase, leg]) =>
      <li key={phase}>{state(phase)}{' '}
        <Link to={sourcePath(leg.links.diagnostic)}>Capture evidence</Link>{' '}
        {leg.links.raw && <a href={leg.links.raw} download>Download Raw</a>}
      </li>
    )}</ul></StackItem>}
    {data.evidence && <StackItem><ul>{data.evidence.map(item =>
      <li key={`${item.interaction_id}-${item.role}`}>
        <Link to={sourcePath(item.links.interaction)}>Interaction {item.interaction_id}</Link> ({item.role})
        {item.links.lineage && <Link to={sourcePath(item.links.lineage)}> Entity data lineage</Link>}
      </li>
    )}</ul></StackItem>}
    <NativeAnalysisPanels links={links} />
  </Stack>;
}


export function NativeAnalysisPanels({ links }: { links: Links }) {
  const kinds = { classification: 'Classification and readiness', lineage: 'Data lineage', labels: 'Label lineage', risk: 'Risk and policy' };
  return <>{Object.entries(kinds).map(([key, title]) => links[key] && <StackItem key={key}>
    <AnalysisPanel url={links[key]} title={title} />
  </StackItem>)}</>;
}


export function NativeEntityLineage({ url }: { url: string }) {
  return <AnalysisPanel url={url} title="Entity data lineage" />;
}

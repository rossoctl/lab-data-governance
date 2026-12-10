import { Link } from 'react-router-dom';
import { Alert, Button, Label, Spinner, StackItem, Title } from '@patternfly/react-core';
import { sourceUiPath, useSourcePage, useSourcePageDisclosure, useSourceRead, type Links } from '../lib/sourceRead';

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
};

function state(value: string) {
  return value.charAt(0).toUpperCase() + value.slice(1);
}

function JsonEvidence({ label, value }: { label: string; value: object }) {
  return <details><summary>{label}</summary><pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{JSON.stringify(value, null, 2)}</pre></details>;
}

function RiskHistory({ url }: { url: string }) {
  const [page, setPage] = useSourcePage(url, 'risk_history_page');
  const disclosure = useSourcePageDisclosure(page);
  const query = useSourceRead<Analysis>(page ?? url);
  if (query.isPending) return <Spinner aria-label="Loading risk history" />;
  if (query.isError && !query.data) return <Alert isInline variant="danger" title={query.error.message}>
    {page && <Button variant="secondary" onClick={() => setPage(undefined)}>First risk history page</Button>}
  </Alert>;
  const { items, links } = query.data;
  return items && <details ref={disclosure}>
    <summary>Risk history</summary>
    <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{JSON.stringify(items, null, 2)}</pre>
    {page && <Button variant="secondary" onClick={() => setPage(undefined)}>First risk history page</Button>}
    {links.next && <Button variant="secondary" onClick={() => setPage(links.next)}>Next risk history page</Button>}
  </details>;
}

function AnalysisPanel({ url, title }: { url: string; title: string }) {
  const query = useSourceRead<Analysis>(url);
  if (query.isPending) return <Spinner aria-label={`Loading ${title.toLowerCase()}`} />;
  if (query.isError && !query.data) return <Alert isInline variant="danger" title={query.error.message} />;
  const { data, links } = query.data;
  if (!data) return null;
  return <section aria-label={title}>
    <Title headingLevel="h3" size="lg">{title}</Title>
    {links.entity && <Link to={sourceUiPath(links.entity)}>Entity</Link>}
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

export function NativeAnalysisPanels({ links }: { links: Links }) {
  const kinds = { classification: 'Classification and readiness', lineage: 'Data lineage', labels: 'Label lineage', risk: 'Risk and policy' };
  return <>{Object.entries(kinds).map(([key, title]) => links[key] && <StackItem key={key}>
    <AnalysisPanel url={links[key]} title={title} />
  </StackItem>)}</>;
}


export function NativeEntityLineage({ url }: { url: string }) {
  return <AnalysisPanel url={url} title="Entity data lineage" />;
}

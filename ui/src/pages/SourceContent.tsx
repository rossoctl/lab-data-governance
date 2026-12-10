import { useState } from 'react';
import { Alert, Button, Label, Spinner, Stack, StackItem, Title } from '@patternfly/react-core';
import { sourceResponse, useSourcePage, useSourceRead, type Links, type ReadError } from '../lib/sourceRead';

type Location = { json_pointer?: string; event_index?: number };
type Value = {
  id: string;
  kind: 'text' | 'json' | 'opaque' | 'reference';
  label: string;
  size: { characters?: number; encoded_bytes: number };
  source_locations: Location[];
  contributors_omitted?: number;
};
type Preview = Value & { preview: unknown; preview_json?: string; display_shortened: boolean; links: Links };
type FullValue = Value & { value: unknown; value_json?: string };
type Item = {
  id: string;
  kind: string;
  name?: string;
  type?: string;
  namespace?: string;
  disposition?: string;
  availability?: string;
  provenance?: string;
  call_id?: string;
  author?: string;
  recipient?: string;
  provider_item_id?: string;
  speaker?: { role?: string; name?: string; id?: string; channel?: string };
  tool?: { name?: string; namespace?: string };
  content?: { kind: string; native_type?: string; disposition?: string }[];
  values: Preview[];
  links: Links;
};
type Content = {
  items: Item[];
  tools: Item[];
  context: Item[];
  diagnostics: { code: string; message: string; source?: Location }[];
  coverage: {
    inventory: 'unknown' | 'known';
    counts: { tools: { encountered: number | null } };
    extraction_omitted: boolean;
    trace_limited?: boolean;
    contributors_omitted?: number;
  };
};
export type ContentSelection = { url: string; kind: 'item' | 'value' };
type Select = (selection: ContentSelection) => void;

const valueStyle = { whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' } as const;
const kindLabels = { text: 'Text', json: 'JSON', opaque: 'Opaque content', reference: 'Reference' };

function titleCase(label: string) {
  return label.replace(/_/g, ' ').replace(/^./, char => char.toUpperCase());
}

function locationLabel(location: Location) {
  const pointer = location.json_pointer || '/';
  return location.event_index === undefined ? pointer : `Event ${location.event_index} · ${pointer}`;
}

function formatValue(value: unknown, kind: Value['kind']): string {
  return kind === 'text' && typeof value === 'string' ? value : JSON.stringify(value, null, 2);
}

function formatSize(value: Value) {
  const bytes = `${value.size.encoded_bytes.toLocaleString()} encoded bytes`;
  return value.size.characters === undefined ? bytes : `${value.size.characters.toLocaleString()} characters · ${bytes}`;
}

function AgentMessageClaims({ item }: { item: Item }) {
  return (
    <p>
      Reported author {item.author ?? 'unknown'} · Reported recipient {item.recipient ?? 'unknown'}
      {item.provider_item_id && <> · Message ID {item.provider_item_id}</>}
    </p>
  );
}

function ItemValues({ item, select }: { item: Item; select: Select }) {
  return (
    <Stack hasGutter>
      {item.kind === 'agent_message' && <StackItem><AgentMessageClaims item={item} /></StackItem>}
      {item.values.map(value => (
        <StackItem key={value.id}>
          <p>
            <Label>{kindLabels[value.kind]}</Label>{' '}
            {formatSize(value)}{value.display_shortened && ' · Preview shortened'}
          </p>
          {!value.display_shortened && <div style={valueStyle}>{value.preview_json ?? formatValue(value.preview, value.kind)}</div>}
          {value.display_shortened && value.preview !== null && <details>
            <summary>Show shortened preview</summary>
            <div style={valueStyle}>{value.preview_json ?? formatValue(value.preview, value.kind)}</div>
          </details>}
          <Button variant="link" isInline onClick={() => select({
            url: value.links.full_value, kind: 'value',
          })}>
            Open full {value.label}
          </Button>
        </StackItem>
      ))}
      {item.content?.filter(part => part.disposition === 'unsupported').map((part, index) => (
        <StackItem key={index}><Label>{titleCase(part.native_type ?? part.kind)} · Unsupported</Label></StackItem>
      ))}
    </Stack>
  );
}

function itemTitle(item: Item) {
  if (item.kind === 'tool_definition') return item.name ?? 'Unnamed tool';
  return titleCase(item.kind);
}

function Items({ items, select, declarations = false }: { items: Item[]; select: Select; declarations?: boolean }) {
  return (
    <Stack hasGutter>
      {items.map(item => (
        <StackItem key={item.id}>
          <Title headingLevel="h5" size="md">{itemTitle(item)}</Title>
          <p>
            {[
              item.type, item.namespace, item.speaker?.role, item.speaker?.name, item.speaker?.id,
              item.speaker?.channel, item.provenance, item.tool?.name, item.call_id,
              item.availability, item.disposition === 'unsupported' ? 'Unsupported' : undefined,
            ].filter(Boolean).join(' · ')}
          </p>
          {!declarations && <ItemValues item={item} select={select} />}
          <Button variant="link" isInline onClick={() => select({
            url: item.links.self, kind: 'item',
          })}>
            {declarations ? 'Inspect definition' : 'Inspect item'}
          </Button>
        </StackItem>
      ))}
    </Stack>
  );
}

function SelectionProblem({ error, restart, move }: {
  error: ReadError;
  restart: () => void;
  move?: (url: string) => void;
}) {
  const title = error.code === 'content_removed' ? 'Selected content was removed' :
    error.code === 'read_changed' ? 'Selected content changed' : 'Content unavailable';
  return (
    <Alert isInline variant={error.status === 409 ? 'warning' : 'danger'} title={title}>
      <p>{error.message ?? 'The content could not be loaded.'}</p>
      {error.code === 'context_changed' && error.links?.current && move &&
        <Button variant="link" isInline onClick={() => move(error.links!.current)}>Open current address</Button>}
      {error.code === 'read_changed' &&
        <Button variant="link" isInline onClick={restart}>Refresh current content</Button>}
    </Alert>
  );
}

function DownloadValue({ value, url, restart }: { value: FullValue; url: string; restart: () => void }) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<ReadError>();
  async function download() {
    setError(undefined);
    setPending(true);
    try {
      const response = await sourceResponse(await fetch(url));
      const objectUrl = URL.createObjectURL(await response.blob());
      const attachment = document.createElement('a');
      attachment.href = objectUrl;
      attachment.download = response.headers.get('content-disposition')?.match(/filename="([^"]+)"/)?.[1] ?? 'extracted';
      attachment.click();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1_000);
    } catch (failure) {
      setError(failure as ReadError);
    } finally {
      setPending(false);
    }
  }
  return <>
    <Button variant="secondary" isDisabled={pending} onClick={download}>
      {value.kind === 'text' ? 'Download extracted text' : 'Download extracted JSON'}
    </Button>
    {error && <SelectionProblem error={error} restart={restart} />}
  </>;
}

function SelectedContent({ selection, select, clear, restart }: {
  selection: ContentSelection;
  select: Select;
  clear: () => void;
  restart: () => void;
}) {
  const item = useSourceRead<Item>(selection.kind === 'item' ? selection.url : undefined);
  const value = useSourceRead<FullValue>(selection.kind === 'value' ? selection.url : undefined, { onDemand: true });
  const query = selection.kind === 'item' ? item : value;
  const valueResult = selection.kind === 'value' ? value.data : undefined;
  const full = valueResult?.data;
  const title = selection.kind === 'item' ? 'Captured item' : full?.label ?? 'Full value';
  return (
    <section aria-label="Selected content" className="pf-v5-u-border-block-start pf-v5-u-pt-md">
      <Stack hasGutter>
        <StackItem>
          <Title headingLevel="h4" size="lg">{title}</Title>
          <Button variant="link" isInline onClick={clear}>Close selection</Button>
        </StackItem>
        {query.isPending && <StackItem><Spinner aria-label="Loading selection" /></StackItem>}
        {query.isError && <StackItem>
          <SelectionProblem error={query.error} restart={restart} move={url => select({ ...selection, url })} />
        </StackItem>}
        {item.isSuccess && item.data.data && <StackItem><ItemValues item={item.data.data} select={select} /></StackItem>}
        {full && valueResult && !query.isError && <>
          <StackItem><Label>{kindLabels[full.kind]}</Label> {formatSize(full)}</StackItem>
          <StackItem><pre style={valueStyle}>{full.value_json ?? formatValue(full.value, full.kind)}</pre></StackItem>
          {full.source_locations.length > 0 && <StackItem>
            <details>
              <summary>Source locations ({full.source_locations.length})</summary>
              <ul>{full.source_locations.map((location, index) =>
                <li key={index}><code>{locationLabel(location)}</code></li>,
              )}</ul>
              {!!full.contributors_omitted && <p>{full.contributors_omitted} contributing references omitted.</p>}
            </details>
          </StackItem>}
          <StackItem><DownloadValue key={selection.url} url={valueResult.links.download} value={full} restart={restart} /></StackItem>
        </>}
      </Stack>
    </section>
  );
}

export function SourceContent({ url, phase, selection, select }: {
  url: string;
  phase: 'request' | 'response';
  selection?: ContentSelection;
  select: (selection?: ContentSelection) => void;
}) {
  const [pageUrl, setPageUrl] = useSourcePage(url, `${phase}_content_page`);
  const query = useSourceRead<Content>(pageUrl ?? url, { stayVisible: true });
  const content = query.data?.data;

  function restart() {
    if (pageUrl) setPageUrl(undefined);
    else void query.refetch();
  }

  return (
    <Stack hasGutter>
      {selection && <StackItem>
        <SelectedContent selection={selection} select={select} clear={() => select(undefined)} restart={restart} />
      </StackItem>}
      {query.isPending && <StackItem><Spinner aria-label="Loading content" /></StackItem>}
      {query.isError && <StackItem>
        <SelectionProblem error={query.error} restart={restart} move={setPageUrl} />
      </StackItem>}
      {content && query.error?.code !== 'content_removed' && <>
        {content.coverage.inventory === 'unknown' && <StackItem><p>Selected content inventory is unknown.</p></StackItem>}
        {content.coverage.extraction_omitted && <StackItem><p>Some content was omitted during extraction.</p></StackItem>}
        {content.coverage.trace_limited && <StackItem>
          <p>{content.coverage.contributors_omitted ?? 'Some'} contributing references were omitted.</p>
        </StackItem>}
        {!!content.diagnostics.length && <StackItem>
          <details>
            <summary>Extraction diagnostics ({content.diagnostics.length})</summary>
            <ul>{content.diagnostics.map((diagnostic, index) => <li key={index}>{diagnostic.message}</li>)}</ul>
          </details>
        </StackItem>}
        {!!content.context.length && <StackItem>
          <Title headingLevel="h4" size="md">Supplied response context</Title>
          <Items items={content.context} select={select} />
        </StackItem>}
        {!!content.items.length && <StackItem><Items items={content.items} select={select} /></StackItem>}
        {!!content.tools.length && <StackItem>
          <Title headingLevel="h4" size="md">Tool declarations{content.coverage.counts.tools.encountered !== null &&
            ` (${content.coverage.counts.tools.encountered})`}</Title>
          <Items items={content.tools} select={select} declarations />
        </StackItem>}
        {!content.items.length && !content.context.length && !content.tools.length &&
          <StackItem><p>Readable items unavailable.</p></StackItem>}
        {(pageUrl || query.data?.links.next) && <StackItem>
          {pageUrl && <Button variant="secondary" onClick={() => setPageUrl(undefined)}>First page</Button>}{' '}
          {query.data?.links.next && <Button variant="secondary" onClick={() => setPageUrl(query.data!.links.next)}>
            Next page
          </Button>}
        </StackItem>}
      </>}
    </Stack>
  );
}

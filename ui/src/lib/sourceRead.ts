import { useCallback } from 'react';
import { useLocation, useSearchParams } from 'react-router-dom';
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query';

export type Links = Record<string, string>;
export type Page = { next_cursor: string | null; total?: number };
export type ReadError = { status: number; code?: string; message: string; links?: Links };
export type Envelope<T> = { data?: T; items?: T[]; links: Links; page?: Page; etag?: string };

export type CatalogueItem = {
  id: string;
  reported_id?: string;
  display_name?: string;
  agent_name?: string;
  parent_thread_id?: string;
  source_type?: string;
  first_observed_at?: string | null;
  last_observed_at?: string | null;
  counts?: Record<string, number>;
  harness?: {
    name?: string | null;
    version?: string | null;
    claims?: { items: { name: string; version?: string | null }[] };
  };
  links?: Links;
};

export function sourceName(item: CatalogueItem) {
  return item.display_name ?? item.reported_id ?? item.id;
}

export function sourceUiPath(link: string, search = ''): string {
  const path = link.replace(/^\/api\//, '/');
  const catalogue = /^(\/sources\/[^/?]+)(\/sessions\/[^/?]+)?\/?$/.exec(path);
  if (catalogue) return catalogue[1] + (catalogue[2] ? catalogue[2] + '/threads' : '/sessions') + search;
  const phase = /^(\/sources\/[^/]+\/sessions\/[^/]+\/threads\/[^/]+\/exchanges\/[^/?]+)\/(request|response)(\/content(?:\/items\/[^?]+)?|\/values\/[^?]+)?(?:\?.*)?$/.exec(path);
  if (!phase) return path + search;
  const [, exchange, leg, value] = phase;
  const query = new URLSearchParams(search);
  query.set('phase', leg);
  if (value?.startsWith('/content/items/') || value?.startsWith('/values/')) {
    query.set(`${leg}_source_value`, link);
  }
  return `${exchange}?${query.toString()}`;
}

export function useSourcePage(url: string, parameter: string) {
  const { state } = useLocation();
  const [search, setSearch] = useSearchParams();
  const candidate = search.get(parameter);
  const prefix = url.split('?', 1)[0] + '?';
  const page = candidate?.startsWith(prefix) ? candidate : undefined;
  function setPage(next?: string) {
    const parameters = new URLSearchParams(search);
    if (next?.startsWith(prefix)) parameters.set(parameter, next);
    else parameters.delete(parameter);
    setSearch(parameters, { state });
  }
  return [page, setPage] as const;
}

export function useSourcePageDisclosure(page?: string) {
  return useCallback((element: HTMLDetailsElement | null) => {
    if (element && page) element.open = true;
  }, [page]);
}

export async function sourceResponse(reply: Response): Promise<Response> {
  if (!reply.ok) {
    const payload = await reply.json().catch(() => ({}));
    throw {
      status: reply.status,
      code: payload.error?.code,
      message: payload.error?.message ?? 'This Source view could not be loaded.',
      links: payload.links,
    } satisfies ReadError;
  }
  return reply;
}

export async function revalidateSource<T extends { etag?: string }>(
  url: string, signal: AbortSignal, previous?: T,
): Promise<T> {
  const headers = previous?.etag ? { 'If-None-Match': previous.etag } : undefined;
  const reply = await fetch(url, { signal, headers, cache: 'no-store' });
  if (reply.status === 304 && previous) return previous;
  const data = await (await sourceResponse(reply)).json();
  return { ...data, etag: reply.headers.get('ETag') ?? undefined };
}

export function useSourceRead<T>(url?: string, { stayVisible = false, onDemand = false } = {}) {
  const queryKey = ['source-read', url];
  const client = useQueryClient();
  return useQuery<Envelope<T>, ReadError>({
    queryKey,
    enabled: Boolean(url),
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    staleTime: onDemand ? Infinity : 0,
    placeholderData: stayVisible ? keepPreviousData : undefined,
    meta: onDemand ? undefined : { sourceLiveUrl: url },
    queryFn: ({ signal }) => revalidateSource(url!, signal, client.getQueryData(queryKey)),
  });
}

import { useCallback, useEffect, useState, useSyncExternalStore } from 'react';
import { notifyManager, type Query, type QueryFilters, useQueryClient } from '@tanstack/react-query';

type Notice = { change_token: string; tokens?: Record<string, string>; links: Record<string, string> };
type Mode = 'Live' | 'Reconnecting' | 'Polling';
type Subscription = { url: string; ready: boolean; close?: () => void };

function livePath(query: Query): string | undefined {
  if (!query.isActive() || typeof query.meta?.sourceLiveUrl !== 'string') return undefined;
  return query.meta.sourceLiveUrl.split('?')[0];
}

function changesView(path: string, base: string, notice: Notice, previous?: Notice): boolean {
  const changed = (name: string) => !previous?.tokens || !notice.tokens || notice.tokens[name] !== previous.tokens[name];
  if (path !== base && !path.startsWith(base + '/')) return false;
  const exchangePath = /^\/api\/sources\/[^/]+\/sessions\/[^/]+\/threads\/[^/]+\/exchanges\//;
  if (exchangePath.test(base)) {
    if (notice.links.current || path === base) return Boolean(notice.links.current) || changed('metadata');
    const tail = path.slice(base.length + 1);
    const phase = tail.split('/')[0];
    if (tail.includes('/content')) return changed(phase + '_content');
    return changed(phase) || changed(phase + '_analysis');
  }
  if (exchangePath.test(path)) return false;
  if (/^\/api\/sources\/[^/]+\/(interactions|entities)\/[^/]+\/analysis\//.test(path)) {
    return changed('analysis') || changed('native');
  }
  if (/^\/api\/sources\/[^/]+\/sessions\/[^/]+\/(interactions|entities|flow)(\/|$)/.test(path)) {
    return changed('native') || changed('metadata');
  }
  if (/^\/api\/sources\/[^/]+\/(interactions|entities)(\/|$)/.test(path)) return changed('native');
  return changed('metadata') || (path === base && changed('native'));
}

export function useSourceLive(source: string, exchange?: string) {
  const client = useQueryClient();
  const [mode, setMode] = useState<Mode>('Reconnecting');
  const cache = client.getQueryCache();
  const subscribe = useCallback((listener: () => void) =>
    cache.subscribe(notifyManager.batchCalls(listener)), [cache]);

  const status = useSyncExternalStore(
    subscribe,
    () => {
      let last = 0;
      let fetching = false;
      let stale = false;
      let unavailable = false;
      for (const query of cache.getAll()) {
        if (!livePath(query)) continue;
        const { data, dataUpdatedAt, error, fetchStatus, status } = query.state;
        if (data !== null) last = Math.max(last, dataUpdatedAt);
        fetching ||= query.queryKey[0] !== 'source-native-window' && fetchStatus === 'fetching';
        stale ||= status === 'error' && dataUpdatedAt > 0;
        const code = (error as { status?: number } | null)?.status;
        unavailable ||= status === 'error' && (dataUpdatedAt === 0 || code === 404 || code === 410);
      }
      return [last, Number(fetching), Number(stale), Number(unavailable)].join('/');
    },
  );

  useEffect(() => {
    const subscriptions: Subscription[] = (exchange ? [source, exchange] : [source]).map(url => ({ url, ready: false }));
    let stopped = false;
    let polling = false;
    let poll: number | undefined;

    let refreshing = false;
    const pending: ((path: string) => boolean)[] = [];
    const refresh = async (matches: (path: string) => boolean) => {
      pending.push(matches);
      if (refreshing) return;
      refreshing = true;
      while (!stopped && pending.length) {
        const checks = pending.splice(0);
        const filters: QueryFilters = {
          type: 'active',
          predicate: query => {
            const path = livePath(query);
            return Boolean(path && checks.some(check => check(path)));
          },
        };
        // An in-flight read may have taken its snapshot before this notice.
        const snapshots = cache.findAll(filters)
          .filter(query => query.state.fetchStatus === 'fetching')
          .map(query => query.promise);
        await Promise.allSettled(snapshots);
        if (!stopped) await client.refetchQueries(filters, { cancelRefetch: false });
      }
      refreshing = false;
    };
    const refreshVisible = () => void refresh(() => true);
    const connected = () => subscriptions.every(stream => stream.ready);

    function schedulePoll() {
      window.clearTimeout(poll);
      poll = window.setTimeout(() => {
        if (stopped) return;
        if (!connected()) {
          polling = true;
          setMode('Polling');
        }
        if (!document.hidden) refreshVisible();
        schedulePoll();
      }, connected() ? 30_000 : 5_000);
    }

    function onReturn() {
      if (!document.hidden) refreshVisible();
    }

    setMode(typeof EventSource === 'function' ? 'Reconnecting' : 'Polling');
    schedulePoll();
    document.addEventListener('visibilitychange', onReturn);

    for (const stream of subscriptions) {
      if (typeof EventSource !== 'function') break;
      let events: EventSource | undefined;
      let retry: number | undefined;
      let backoff = 1_000;
      let last: Notice | undefined;
      let reconnecting = false;

      const open = () => {
        events = new EventSource(stream.url + '/events');
        events.addEventListener('change', event => {
          if (stopped) return;
          let notice: Notice;
          try {
            notice = JSON.parse(event.data);
          } catch {
            return;
          }
          if (!notice || typeof notice.change_token !== 'string' || !notice.links) return;
          if (!stream.ready) {
            stream.ready = true;
            backoff = 1_000;
            if (connected()) {
              polling = false;
              setMode('Live');
              schedulePoll();
            }
          }
          if (notice.change_token !== last?.change_token) {
            const previous = last;
            last = notice;
            void refresh(path => changesView(path, stream.url, notice, previous));
          } else if (reconnecting) {
            refreshVisible();
          }
          reconnecting = false;
        });

        events.onerror = () => {
          if (stopped) return;
          const wasConnected = connected();
          events?.close();
          stream.ready = false;
          reconnecting = true;
          setMode(polling ? 'Polling' : 'Reconnecting');
          if (wasConnected) schedulePoll();
          retry = window.setTimeout(open, backoff);
          backoff = Math.min(backoff * 2, 30_000);
        };
      };

      stream.close = () => {
        window.clearTimeout(retry);
        events?.close();
      };
      open();
    }

    return () => {
      stopped = true;
      window.clearTimeout(poll);
      document.removeEventListener('visibilitychange', onReturn);
      subscriptions.forEach(stream => stream.close?.());
    };
  }, [cache, client, source, exchange]);

  const [last, fetching, stale, unavailable] = status.split('/').map(Number);
  return { mode, last, fetching, stale, unavailable };
}

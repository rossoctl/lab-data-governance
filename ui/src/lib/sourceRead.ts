import { useQuery } from '@tanstack/react-query';

export type Links = Record<string, string>;
export type Page = { next_cursor: string | null };
export type ReadError = { status: number; code?: string; message: string; links?: Links };
export type Envelope<T> = { data?: T; items?: T[]; links: Links; page?: Page };

export function sourceUiPath(link: string, search = ''): string {
  const path = link.replace(/^\/api\//, '/');
  const phase = /\/(request|response)(\/content(?:\/items\/[^?]+)?|\/values\/[^?]+)?(?:\?.*)?$/.exec(path);
  if (!phase) return path + search;
  const query = new URLSearchParams(search);
  query.set('phase', phase[1]);
  if (phase[2]?.startsWith('/content/items/') || phase[2]?.startsWith('/values/')) {
    query.set('source_value', link);
  }
  return `${path.slice(0, phase.index)}?${query.toString()}`;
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

export function useSourceRead<T>(url?: string) {
  return useQuery<Envelope<T>, ReadError>({
    queryKey: ['source-read', url],
    enabled: Boolean(url),
    retry: false,
    queryFn: async ({ signal }) => {
      const reply = await sourceResponse(await fetch(url!, { signal }));
      return reply.json();
    },
  });
}

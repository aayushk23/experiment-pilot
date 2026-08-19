import { useEffect, useState } from 'react';

export type AppHashRoute =
  | { area: 'chat'; path: '/' }
  | { area: 'experiments'; view: 'dashboard'; path: '/experiments'; searchParams: URLSearchParams }
  | { area: 'experiments'; view: 'detail'; path: string; experimentId: string; searchParams: URLSearchParams }
  | { area: 'experiments'; view: 'compare'; path: '/experiments/compare'; searchParams: URLSearchParams };

function safeDecode(value: string): string {
  try {
    return decodeURIComponent(value);
  } catch {
    return value;
  }
}

export function parseHashRoute(hash: string): AppHashRoute {
  const raw = hash.replace(/^#/, '') || '/';
  const [rawPath, rawQuery = ''] = raw.split('?', 2);
  const path = rawPath.startsWith('/') ? rawPath : `/${rawPath}`;
  const normalizedPath = path.length > 1 ? path.replace(/\/+$/, '') : path;
  const searchParams = new URLSearchParams(rawQuery);

  if (normalizedPath === '/experiments/compare') {
    return { area: 'experiments', view: 'compare', path: '/experiments/compare', searchParams };
  }
  if (normalizedPath.startsWith('/experiments/')) {
    const encodedId = normalizedPath.slice('/experiments/'.length);
    if (encodedId) {
      return {
        area: 'experiments',
        view: 'detail',
        path: normalizedPath,
        experimentId: safeDecode(encodedId),
        searchParams,
      };
    }
  }
  if (normalizedPath === '/experiments') {
    return { area: 'experiments', view: 'dashboard', path: '/experiments', searchParams };
  }
  return { area: 'chat', path: '/' };
}

export function useHashRoute(): AppHashRoute {
  const [route, setRoute] = useState<AppHashRoute>(() => parseHashRoute(window.location.hash));

  useEffect(() => {
    const onHashChange = () => setRoute(parseHashRoute(window.location.hash));
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  return route;
}

export function experimentDetailHref(experimentId: string): string {
  return `#/experiments/${encodeURIComponent(experimentId)}`;
}

export function experimentCompareHref(leftId?: string, rightId?: string): string {
  const params = new URLSearchParams();
  if (leftId) params.set('left', leftId);
  if (rightId) params.set('right', rightId);
  const query = params.toString();
  return `#/experiments/compare${query ? `?${query}` : ''}`;
}

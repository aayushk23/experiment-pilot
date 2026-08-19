import { describe, expect, it } from 'vitest';
import {
  experimentCompareHref,
  experimentDetailHref,
  parseHashRoute,
} from '@/hooks/useHashRoute';

describe('ExperimentPilot hash routing', () => {
  it('routes unknown hashes safely back to chat', () => {
    expect(parseHashRoute('#/not-a-route')).toEqual({ area: 'chat', path: '/' });
  });

  it('parses the dashboard, detail, and compare routes in the correct order', () => {
    expect(parseHashRoute('#/experiments').area).toBe('experiments');

    const detail = parseHashRoute('#/experiments/run%2E42');
    expect(detail.area).toBe('experiments');
    expect(detail.area === 'experiments' && detail.view === 'detail' && detail.experimentId).toBe('run.42');

    const compare = parseHashRoute('#/experiments/compare?left=a&right=b');
    expect(compare.area).toBe('experiments');
    expect(compare.area === 'experiments' && compare.view).toBe('compare');
    expect(compare.area === 'experiments' && compare.searchParams.get('left')).toBe('a');
  });

  it('builds encoded detail and shareable comparison links', () => {
    expect(experimentDetailHref('run 1')).toBe('#/experiments/run%201');
    expect(experimentCompareHref('left/a', 'right b')).toBe(
      '#/experiments/compare?left=left%2Fa&right=right+b',
    );
  });
});

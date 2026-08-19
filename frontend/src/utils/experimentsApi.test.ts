import { describe, expect, it } from 'vitest';
import { EMPTY_EXPERIMENT_FILTERS } from '@/types/experiment';
import {
  buildExperimentQuery,
  normalizeExperimentComparison,
  normalizeExperimentList,
  normalizeExperimentRun,
} from '@/utils/experimentsApi';

describe('experiment API normalization', () => {
  it('normalizes the backend provenance schema without inventing missing values', () => {
    const run = normalizeExperimentRun({
      schema_version: 1,
      id: 'demo-run-1',
      owner_id: 'demo',
      session_id: 'session-1',
      task: 'Fine-tune a classifier',
      status: 'waiting_approval',
      is_demo: true,
      started_at: '2026-01-01T12:00:00Z',
      source: { commit_sha: 'abc123', dirty: false },
      models: [{ provider: 'huggingface', model_id: 'org/model', requested_revision: 'main', resolved_revision: 'deadbeef' }],
      datasets: [{ dataset_id: 'org/data', requested_revision: 'main', resolved_revision: 'cafebabe', fingerprint: 'fp-1' }],
      seeds: { training: 42 },
      metrics: [{ name: 'accuracy', value: 0.91, direction: 'maximize' }],
      usage: { prompt_tokens: 100, completion_tokens: 50, llm_latency_ms: 2500 },
      missing_provenance: [{ field: 'source.repository_url', reason: 'No Git remote configured.' }],
      reproducibility: { status: 'partial', label: 'Partial provenance' },
    });

    expect(run.id).toBe('demo-run-1');
    expect(run.status).toBe('pending');
    expect(run.isDemo).toBe(true);
    expect(run.models[0]?.revision).toBe('deadbeef');
    expect(run.datasets[0]?.revision).toBe('cafebabe');
    expect(run.seeds).toEqual({ training: 42 });
    expect(run.usage.totalTokens).toBe(150);
    expect(run.usage.latencySeconds).toBe(2.5);
    expect(run.missingProvenance).toEqual([
      'source.repository_url — No Git remote configured.',
    ]);
    expect(run.reproducibility.level).toBe('partial');
    expect(run.endedAt).toBeNull();
    expect(run.usage.estimatedCostUsd).toBeNull();
  });

  it('accepts the list envelope and preserves totals', () => {
    const list = normalizeExperimentList({
      items: [{ id: 'one', owner_id: 'a', session_id: 's', task: 'One', status: 'completed' }],
      total: 8,
      limit: 1,
      offset: 2,
    });

    expect(list.items).toHaveLength(1);
    expect(list.total).toBe(8);
    expect(list.limit).toBe(1);
    expect(list.offset).toBe(2);
  });

  it('preserves server-provided metric outcomes', () => {
    const comparison = normalizeExperimentComparison({
      left_id: 'a',
      right_id: 'b',
      changes: [{ path: 'source.commit_sha', label: 'Source commit', left: '111', right: '222', changed: true }],
      metric_comparisons: [{ name: 'loss', key: 'loss:validation:300', split: 'validation', step: 300, left: 0.4, right: 0.3, direction: 'minimize', outcome: 'improved' }],
      summary: { changed_fields: 1, improved_metrics: 1 },
    });

    expect(comparison.changes[0]?.label).toBe('Source commit');
    expect(comparison.metricComparisons[0]?.key).toBe('loss:validation:300');
    expect(comparison.metricComparisons[0]?.split).toBe('validation');
    expect(comparison.metricComparisons[0]?.step).toBe(300);
    expect(comparison.metricComparisons[0]?.direction).toBe('minimize');
    expect(comparison.metricComparisons[0]?.outcome).toBe('improved');
    expect(comparison.summary.changed_fields).toBe(1);
  });
});

describe('experiment filters', () => {
  it('serializes bounded filters using API parameter names and UTC date boundaries', () => {
    const query = buildExperimentQuery({
      ...EMPTY_EXPERIMENT_FILTERS,
      search: '  classifier  ',
      status: 'completed',
      session: 'session-1',
      dateFrom: '2026-01-02',
      dateTo: '2026-01-03',
      demo: 'true',
    }, { limit: 500, offset: -4 });
    const params = new URLSearchParams(query);

    expect(params.get('search')).toBe('classifier');
    expect(params.get('session')).toBe('session-1');
    expect(params.get('date_from')).toBe('2026-01-02T00:00:00.000Z');
    expect(params.get('date_to')).toBe('2026-01-03T23:59:59.999Z');
    expect(params.get('demo')).toBe('true');
    expect(params.get('limit')).toBe('100');
    expect(params.get('offset')).toBe('0');
  });
});

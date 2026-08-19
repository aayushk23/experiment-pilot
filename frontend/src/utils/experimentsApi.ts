import type {
  ComparisonChange,
  ExperimentArtifact,
  ExperimentComparison,
  ExperimentDataset,
  ExperimentFilters,
  ExperimentListResponse,
  ExperimentMetric,
  ExperimentModel,
  ExperimentRun,
  ExperimentStatus,
  ExperimentUsage,
  MetricComparison,
  MetricDirection,
  MetricOutcome,
  ReproducibilityLevel,
  ReproducibilityStatus,
} from '@/types/experiment';
import { apiFetch } from '@/utils/api';

type UnknownRecord = Record<string, unknown>;

export class ExperimentApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'ExperimentApiError';
    this.status = status;
  }
}

function asRecord(value: unknown): UnknownRecord {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as UnknownRecord
    : {};
}

function firstValue(record: UnknownRecord, keys: string[]): unknown {
  for (const key of keys) {
    if (record[key] !== undefined && record[key] !== null) return record[key];
  }
  return null;
}

function stringValue(value: unknown): string | null {
  if (typeof value === 'string') {
    const trimmed = value.trim();
    return trimmed || null;
  }
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  return null;
}

function numberValue(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value)) return value;
  if (typeof value === 'string' && value.trim()) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

function booleanValue(value: unknown): boolean {
  if (typeof value === 'boolean') return value;
  if (typeof value === 'string') return value.toLowerCase() === 'true';
  return value === 1;
}

function recordArray(value: unknown): UnknownRecord[] {
  if (!Array.isArray(value)) return [];
  return value.map(asRecord).filter((item) => Object.keys(item).length > 0);
}

function unknownArray(value: unknown): unknown[] {
  if (Array.isArray(value)) return value;
  return value === undefined || value === null ? [] : [value];
}

function stringArray(value: unknown): string[] {
  return unknownArray(value)
    .map((item) => {
      const direct = stringValue(item);
      if (direct) return direct;
      const record = asRecord(item);
      return stringValue(firstValue(record, ['message', 'error', 'warning', 'detail']));
    })
    .filter((item): item is string => Boolean(item));
}

function missingProvenanceArray(value: unknown): string[] {
  return unknownArray(value)
    .map((item) => {
      const direct = stringValue(item);
      if (direct) return direct;
      const record = asRecord(item);
      const field = stringValue(record.field);
      const reason = stringValue(record.reason);
      if (field && reason) return `${field} — ${reason}`;
      return field ?? reason;
    })
    .filter((item): item is string => Boolean(item));
}

function normalizeStatus(value: unknown): ExperimentStatus {
  const status = stringValue(value)?.toLowerCase();
  if (status === 'pending' || status === 'queued' || status === 'created' || status === 'waiting_approval') return 'pending';
  if (status === 'running' || status === 'active' || status === 'processing') return 'running';
  if (status === 'completed' || status === 'complete' || status === 'succeeded' || status === 'success') {
    return 'completed';
  }
  if (status === 'failed' || status === 'error') return 'failed';
  if (status === 'cancelled' || status === 'canceled' || status === 'interrupted') return 'cancelled';
  return 'unknown';
}

function normalizeDirection(value: unknown): MetricDirection {
  const direction = stringValue(value)?.toLowerCase();
  if (direction === 'maximize' || direction === 'higher_is_better') return 'maximize';
  if (direction === 'minimize' || direction === 'lower_is_better') return 'minimize';
  if (direction === 'neutral') return 'neutral';
  return 'unknown';
}

function normalizeOutcome(value: unknown): MetricOutcome {
  const outcome = stringValue(value)?.toLowerCase();
  if (outcome === 'improved' || outcome === 'regressed' || outcome === 'unchanged') return outcome;
  return 'not_comparable';
}

function reproducibilityLevel(value: unknown): ReproducibilityLevel {
  const normalized = stringValue(value)?.toLowerCase().replace(/[_-]+/g, ' ') ?? '';
  if (normalized.includes('insufficient')) return 'insufficient';
  if (normalized.includes('partial')) return 'partial';
  if (normalized === 'complete' || normalized.includes('complete provenance')) return 'complete';
  return 'unknown';
}

function titleCase(value: string): string {
  return value
    .replace(/[_-]+/g, ' ')
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

function normalizeReproducibility(value: unknown): ReproducibilityStatus {
  const record = asRecord(value);
  const rawStatus = Object.keys(record).length > 0
    ? firstValue(record, ['status', 'level', 'classification', 'label'])
    : value;
  const level = reproducibilityLevel(rawStatus);
  const providedLabel = stringValue(firstValue(record, ['label', 'status', 'classification']));
  const defaultLabel = level === 'complete'
    ? 'Complete provenance'
    : level === 'partial'
      ? 'Partial provenance'
      : level === 'insufficient'
        ? 'Insufficient provenance'
        : 'Not assessed';
  return {
    level,
    label: providedLabel ? titleCase(providedLabel) : defaultLabel,
    score: numberValue(firstValue(record, ['score', 'completeness_score'])),
    raw: value,
  };
}

function normalizeModel(value: unknown): ExperimentModel {
  const record = asRecord(value);
  return {
    provider: stringValue(firstValue(record, ['provider', 'model_provider'])),
    modelId: stringValue(firstValue(record, ['model_id', 'id', 'model', 'path'])),
    name: stringValue(firstValue(record, ['name', 'model_name'])),
    revision: stringValue(firstValue(record, [
      'resolved_revision',
      'revision',
      'model_revision',
      'requested_revision',
      'commit_sha',
    ])),
    configuration: asRecord(firstValue(record, ['configuration', 'config', 'parameters'])),
    raw: record,
  };
}

function normalizeDataset(value: unknown): ExperimentDataset {
  const record = asRecord(value);
  return {
    datasetId: stringValue(firstValue(record, ['dataset_id', 'id', 'path', 'repo_id'])),
    name: stringValue(firstValue(record, ['name', 'dataset_name'])),
    revision: stringValue(firstValue(record, [
      'resolved_revision',
      'revision',
      'dataset_revision',
      'requested_revision',
      'commit_sha',
    ])),
    fingerprint: stringValue(firstValue(record, ['fingerprint', '_fingerprint'])),
    split: stringValue(firstValue(record, ['split', 'subset'])),
    raw: record,
  };
}

function normalizeMetric(value: unknown): ExperimentMetric {
  const record = asRecord(value);
  return {
    name: stringValue(firstValue(record, ['name', 'metric', 'key'])) ?? 'Unnamed metric',
    value: firstValue(record, ['value', 'score', 'result']),
    unit: stringValue(record.unit),
    direction: normalizeDirection(firstValue(record, ['direction', 'goal'])),
    split: stringValue(record.split),
    step: numberValue(record.step),
    source: stringValue(record.source),
  };
}

function normalizeArtifact(value: unknown, index: number): ExperimentArtifact {
  const record = asRecord(value);
  return {
    name: stringValue(firstValue(record, ['name', 'filename', 'label'])) ?? `Artifact ${index + 1}`,
    kind: stringValue(firstValue(record, ['kind', 'type', 'artifact_type'])),
    uri: stringValue(firstValue(record, ['uri', 'url', 'href'])),
    path: stringValue(record.path),
    checksum: stringValue(firstValue(record, ['checksum', 'sha256', 'digest'])),
    sizeBytes: numberValue(firstValue(record, ['size_bytes', 'size'])),
    raw: record,
  };
}

function normalizeUsage(value: unknown): ExperimentUsage {
  const record = asRecord(value);
  const promptTokens = numberValue(firstValue(record, ['prompt_tokens', 'input_tokens']));
  const completionTokens = numberValue(firstValue(record, ['completion_tokens', 'output_tokens']));
  return {
    promptTokens,
    completionTokens,
    totalTokens: numberValue(record.total_tokens) ?? (
      promptTokens !== null || completionTokens !== null
        ? (promptTokens ?? 0) + (completionTokens ?? 0)
        : null
    ),
    estimatedCostUsd: numberValue(firstValue(record, [
      'estimated_cost_usd',
      'cost_usd',
      'estimated_api_cost_usd',
      'total_usd',
    ])),
    latencySeconds: numberValue(firstValue(record, ['latency_seconds', 'latency_s']))
      ?? (() => {
        const milliseconds = numberValue(firstValue(record, ['llm_latency_ms', 'latency_ms']));
        return milliseconds === null ? null : milliseconds / 1000;
      })(),
    raw: record,
  };
}

export function normalizeExperimentRun(value: unknown): ExperimentRun {
  const record = asRecord(value);
  const id = stringValue(firstValue(record, ['id', 'experiment_id', 'run_id'])) ?? 'unknown-experiment';
  const modelsValue = record.models ?? record.model;
  const datasetsValue = record.datasets ?? record.dataset;
  const environmentsValue = record.environments ?? record.environment;
  return {
    id,
    schemaVersion: stringValue(record.schema_version),
    ownerId: stringValue(record.owner_id),
    sessionId: stringValue(record.session_id),
    task: stringValue(firstValue(record, ['task', 'title', 'description'])) ?? `Experiment ${id}`,
    status: normalizeStatus(record.status),
    isDemo: booleanValue(firstValue(record, ['is_demo', 'demo'])),
    startedAt: stringValue(firstValue(record, ['started_at', 'created_at'])),
    endedAt: stringValue(firstValue(record, ['ended_at', 'completed_at'])),
    durationSeconds: numberValue(firstValue(record, ['duration_seconds', 'runtime_seconds', 'runtime'])),
    source: asRecord(firstValue(record, ['source', 'git'])),
    environments: Array.isArray(environmentsValue)
      ? recordArray(environmentsValue)
      : Object.keys(asRecord(environmentsValue)).length > 0
        ? [asRecord(environmentsValue)]
        : [],
    models: (Array.isArray(modelsValue) ? modelsValue : unknownArray(modelsValue))
      .map(normalizeModel)
      .filter((model) => Object.keys(model.raw).length > 0),
    datasets: (Array.isArray(datasetsValue) ? datasetsValue : unknownArray(datasetsValue))
      .map(normalizeDataset)
      .filter((dataset) => Object.keys(dataset.raw).length > 0),
    configuration: asRecord(firstValue(record, ['configuration', 'config'])),
    hyperparameters: asRecord(firstValue(record, ['hyperparameters', 'params'])),
    seeds: firstValue(record, ['seeds', 'random_seeds', 'seed']),
    metrics: unknownArray(record.metrics).map(normalizeMetric),
    artifacts: unknownArray(record.artifacts).map(normalizeArtifact),
    jobs: recordArray(firstValue(record, ['jobs', 'hf_jobs'])),
    toolCalls: recordArray(firstValue(record, ['tool_calls', 'tools'])),
    usage: normalizeUsage(record.usage),
    outputs: unknownArray(record.outputs),
    errors: stringArray(record.errors),
    warnings: stringArray(record.warnings),
    missingProvenance: missingProvenanceArray(firstValue(record, ['missing_provenance', 'missing_fields'])),
    reproducibility: normalizeReproducibility(firstValue(record, [
      'reproducibility',
      'reproducibility_status',
    ])),
    raw: record,
  };
}

export function normalizeExperimentList(value: unknown): ExperimentListResponse {
  if (Array.isArray(value)) {
    const items = value.map(normalizeExperimentRun);
    return { items, total: items.length, limit: null, offset: null };
  }
  const record = asRecord(value);
  const rawItems = Array.isArray(record.items)
    ? record.items
    : Array.isArray(record.experiments)
      ? record.experiments
      : [];
  const items = rawItems.map(normalizeExperimentRun);
  return {
    items,
    total: numberValue(record.total) ?? items.length,
    limit: numberValue(record.limit),
    offset: numberValue(record.offset),
  };
}

function normalizeChange(value: unknown): ComparisonChange {
  const record = asRecord(value);
  const left = firstValue(record, ['left', 'left_value', 'a']);
  const right = firstValue(record, ['right', 'right_value', 'b']);
  return {
    path: stringValue(firstValue(record, ['path', 'field', 'key'])) ?? 'unknown',
    label: stringValue(record.label) ?? stringValue(firstValue(record, ['path', 'field', 'key'])) ?? 'Unknown field',
    left,
    right,
    changed: typeof record.changed === 'boolean'
      ? record.changed
      : JSON.stringify(left) !== JSON.stringify(right),
  };
}

function normalizeMetricComparison(value: unknown): MetricComparison {
  const record = asRecord(value);
  return {
    name: stringValue(firstValue(record, ['name', 'metric', 'metric_name'])) ?? 'Unnamed metric',
    key: stringValue(record.key) ?? stringValue(firstValue(record, ['name', 'metric', 'metric_name'])) ?? 'unknown',
    split: stringValue(record.split),
    step: numberValue(record.step),
    left: firstValue(record, ['left', 'left_value', 'a']),
    right: firstValue(record, ['right', 'right_value', 'b']),
    direction: normalizeDirection(record.direction),
    outcome: normalizeOutcome(firstValue(record, ['outcome', 'change', 'result'])),
    unit: stringValue(record.unit),
    raw: record,
  };
}

export function normalizeExperimentComparison(value: unknown): ExperimentComparison {
  const record = asRecord(value);
  const summaryRecord = asRecord(record.summary);
  const summary = Object.fromEntries(
    Object.entries(summaryRecord)
      .map(([key, rawValue]) => [key, numberValue(rawValue)])
      .filter((entry): entry is [string, number] => entry[1] !== null),
  );
  return {
    leftId: stringValue(firstValue(record, ['left_id', 'leftId'])) ?? '',
    rightId: stringValue(firstValue(record, ['right_id', 'rightId'])) ?? '',
    changes: unknownArray(record.changes).map(normalizeChange),
    metricComparisons: unknownArray(firstValue(record, ['metric_comparisons', 'metrics']))
      .map(normalizeMetricComparison),
    summary,
  };
}

async function responseError(response: Response): Promise<ExperimentApiError> {
  let message = response.statusText || 'Experiment request failed';
  try {
    const data = await response.json() as UnknownRecord;
    const detail = data.detail;
    message = stringValue(detail)
      ?? stringValue(asRecord(detail).message)
      ?? stringValue(data.message)
      ?? message;
  } catch {
    // Keep the status text for non-JSON errors.
  }
  return new ExperimentApiError(message, response.status);
}

export function buildExperimentQuery(
  filters: ExperimentFilters,
  options: { limit?: number; offset?: number } = {},
): string {
  const params = new URLSearchParams();
  const entries: Array<[string, string]> = [
    ['search', filters.search],
    ['status', filters.status],
    ['model', filters.model],
    ['dataset', filters.dataset],
    ['session', filters.session],
    [
      'date_from',
      filters.dateFrom ? `${filters.dateFrom}T00:00:00.000Z` : '',
    ],
    ['date_to', filters.dateTo ? `${filters.dateTo}T23:59:59.999Z` : ''],
  ];
  for (const [key, value] of entries) {
    if (value.trim()) params.set(key, value.trim());
  }
  if (filters.demo !== 'all') params.set('demo', filters.demo);
  params.set('limit', String(Math.min(100, Math.max(1, options.limit ?? 100))));
  params.set('offset', String(Math.max(0, options.offset ?? 0)));
  return params.toString();
}

export async function listExperiments(
  filters: ExperimentFilters,
  options: { limit?: number; offset?: number; signal?: AbortSignal } = {},
): Promise<ExperimentListResponse> {
  const query = buildExperimentQuery(filters, options);
  const response = await apiFetch(`/api/experiments?${query}`, { signal: options.signal });
  if (!response.ok) throw await responseError(response);
  return normalizeExperimentList(await response.json());
}

export async function getExperiment(id: string, signal?: AbortSignal): Promise<ExperimentRun> {
  const response = await apiFetch(`/api/experiments/${encodeURIComponent(id)}`, { signal });
  if (!response.ok) throw await responseError(response);
  return normalizeExperimentRun(await response.json());
}

export async function compareExperiments(
  leftId: string,
  rightId: string,
  signal?: AbortSignal,
): Promise<ExperimentComparison> {
  const params = new URLSearchParams({ left_id: leftId, right_id: rightId });
  const response = await apiFetch(`/api/experiments/compare?${params.toString()}`, { signal });
  if (!response.ok) throw await responseError(response);
  return normalizeExperimentComparison(await response.json());
}

export async function seedDemoExperiments(replace = false): Promise<ExperimentRun[]> {
  const response = await apiFetch('/api/experiments/seed-demo', {
    method: 'POST',
    body: JSON.stringify({ replace }),
  });
  if (!response.ok) throw await responseError(response);
  const data = await response.json();
  return normalizeExperimentList(data).items;
}

function downloadFilename(response: Response, fallback: string): string {
  const disposition = response.headers.get('Content-Disposition') ?? '';
  const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
  const plainMatch = disposition.match(/filename="?([^";]+)"?/i);
  const raw = utf8Match?.[1] ? decodeURIComponent(utf8Match[1]) : plainMatch?.[1] ?? fallback;
  const withoutReserved = raw.replace(/[\\/:*?"<>|]/g, '-');
  return Array.from(withoutReserved)
    .filter((character) => character.charCodeAt(0) >= 32)
    .join('');
}

export async function downloadExperimentExport(
  experimentId: string,
  kind: 'manifest' | 'report',
): Promise<void> {
  const response = await apiFetch(
    `/api/experiments/${encodeURIComponent(experimentId)}/${kind}`,
    { headers: { Accept: kind === 'manifest' ? 'application/json' : 'text/markdown' } },
  );
  if (!response.ok) throw await responseError(response);

  const safeId = experimentId.replace(/[^a-zA-Z0-9._-]/g, '-');
  const fallback = kind === 'manifest'
    ? `experiment-${safeId}-manifest.json`
    : `experiment-${safeId}-report.md`;
  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = objectUrl;
  anchor.download = downloadFilename(response, fallback);
  anchor.style.display = 'none';
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(objectUrl);
}

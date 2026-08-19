import type {
  ExperimentDataset,
  ExperimentMetric,
  ExperimentModel,
  ExperimentRun,
} from '@/types/experiment';

export const MISSING_VALUE = 'Not captured';

export function formatDateTime(value: string | null): string {
  if (!value) return MISSING_VALUE;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date);
}

export function formatDuration(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds)) return MISSING_VALUE;
  if (seconds < 1) return `${Math.round(seconds * 1000)} ms`;
  if (seconds < 60) return `${seconds < 10 ? seconds.toFixed(1) : Math.round(seconds)}s`;
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const remainingSeconds = Math.round(seconds % 60);
  if (hours > 0) return `${hours}h ${minutes}m`;
  return `${minutes}m ${remainingSeconds}s`;
}

export function formatCount(value: number | null): string {
  return value === null ? MISSING_VALUE : new Intl.NumberFormat().format(value);
}

export function formatUsd(value: number | null): string {
  if (value === null) return MISSING_VALUE;
  if (value > 0 && value < 0.01) return '<$0.01';
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: 2,
    maximumFractionDigits: 4,
  }).format(value);
}

export function formatUnknown(value: unknown): string {
  if (value === null || value === undefined || value === '') return MISSING_VALUE;
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (typeof value === 'number') {
    return new Intl.NumberFormat('en-US', { maximumFractionDigits: 6 }).format(value);
  }
  if (typeof value === 'string') return value;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

export function formatMetric(metric: ExperimentMetric): string {
  const formatted = formatUnknown(metric.value);
  return metric.unit && formatted !== MISSING_VALUE ? `${formatted} ${metric.unit}` : formatted;
}

export function displayModel(model: ExperimentModel | undefined): string {
  if (!model) return MISSING_VALUE;
  const id = model.modelId ?? model.name;
  if (!id) return model.provider ?? MISSING_VALUE;
  return model.provider ? `${model.provider} · ${id}` : id;
}

export function displayDataset(dataset: ExperimentDataset | undefined): string {
  if (!dataset) return MISSING_VALUE;
  return dataset.datasetId ?? dataset.name ?? MISSING_VALUE;
}

export function experimentTimestamp(experiment: ExperimentRun): string | null {
  return experiment.startedAt ?? experiment.endedAt;
}

export function shortId(value: string, length = 10): string {
  return value.length > length ? `${value.slice(0, length)}…` : value;
}

export function isExternalUrl(value: string | null): value is string {
  if (!value) return false;
  try {
    const url = new URL(value);
    return url.protocol === 'http:' || url.protocol === 'https:';
  } catch {
    return false;
  }
}

export function hasActiveFilters(filters: {
  search: string;
  status: string;
  model: string;
  dataset: string;
  session: string;
  dateFrom: string;
  dateTo: string;
  demo: string;
}): boolean {
  return Boolean(
    filters.search ||
    filters.status ||
    filters.model ||
    filters.dataset ||
    filters.session ||
    filters.dateFrom ||
    filters.dateTo ||
    filters.demo !== 'all'
  );
}

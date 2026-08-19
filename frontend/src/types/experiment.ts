export type ExperimentStatus =
  | 'pending'
  | 'running'
  | 'completed'
  | 'failed'
  | 'cancelled'
  | 'unknown';

export type MetricDirection = 'maximize' | 'minimize' | 'neutral' | 'unknown';

export type MetricOutcome =
  | 'improved'
  | 'regressed'
  | 'unchanged'
  | 'not_comparable';

export type ReproducibilityLevel =
  | 'complete'
  | 'partial'
  | 'insufficient'
  | 'unknown';

export interface ExperimentMetric {
  name: string;
  value: unknown;
  unit: string | null;
  direction: MetricDirection;
  split: string | null;
  step: number | null;
  source: string | null;
}

export interface ExperimentModel {
  provider: string | null;
  modelId: string | null;
  name: string | null;
  revision: string | null;
  configuration: Record<string, unknown>;
  raw: Record<string, unknown>;
}

export interface ExperimentDataset {
  datasetId: string | null;
  name: string | null;
  revision: string | null;
  fingerprint: string | null;
  split: string | null;
  raw: Record<string, unknown>;
}

export interface ExperimentArtifact {
  name: string;
  kind: string | null;
  uri: string | null;
  path: string | null;
  checksum: string | null;
  sizeBytes: number | null;
  raw: Record<string, unknown>;
}

export interface ExperimentUsage {
  promptTokens: number | null;
  completionTokens: number | null;
  totalTokens: number | null;
  estimatedCostUsd: number | null;
  latencySeconds: number | null;
  raw: Record<string, unknown>;
}

export interface ReproducibilityStatus {
  level: ReproducibilityLevel;
  label: string;
  score: number | null;
  raw: unknown;
}

export interface ExperimentRun {
  id: string;
  schemaVersion: string | null;
  ownerId: string | null;
  sessionId: string | null;
  task: string;
  status: ExperimentStatus;
  isDemo: boolean;
  startedAt: string | null;
  endedAt: string | null;
  durationSeconds: number | null;
  source: Record<string, unknown>;
  environments: Array<Record<string, unknown>>;
  models: ExperimentModel[];
  datasets: ExperimentDataset[];
  configuration: Record<string, unknown>;
  hyperparameters: Record<string, unknown>;
  seeds: unknown;
  metrics: ExperimentMetric[];
  artifacts: ExperimentArtifact[];
  jobs: Array<Record<string, unknown>>;
  toolCalls: Array<Record<string, unknown>>;
  usage: ExperimentUsage;
  outputs: unknown[];
  errors: string[];
  warnings: string[];
  missingProvenance: string[];
  reproducibility: ReproducibilityStatus;
  raw: Record<string, unknown>;
}

export interface ExperimentListResponse {
  items: ExperimentRun[];
  total: number;
  limit: number | null;
  offset: number | null;
}

export interface ExperimentFilters {
  search: string;
  status: string;
  model: string;
  dataset: string;
  session: string;
  dateFrom: string;
  dateTo: string;
  demo: 'all' | 'true' | 'false';
}

export interface ComparisonChange {
  path: string;
  label: string;
  left: unknown;
  right: unknown;
  changed: boolean;
}

export interface MetricComparison {
  name: string;
  key: string;
  split: string | null;
  step: number | null;
  left: unknown;
  right: unknown;
  direction: MetricDirection;
  outcome: MetricOutcome;
  unit: string | null;
  raw: Record<string, unknown>;
}

export interface ExperimentComparison {
  leftId: string;
  rightId: string;
  changes: ComparisonChange[];
  metricComparisons: MetricComparison[];
  summary: Record<string, number>;
}

export const EMPTY_EXPERIMENT_FILTERS: ExperimentFilters = {
  search: '',
  status: '',
  model: '',
  dataset: '',
  session: '',
  dateFrom: '',
  dateTo: '',
  demo: 'all',
};

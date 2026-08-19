import { useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  Divider,
  Link,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from '@mui/material';
import CompareArrowsRoundedIcon from '@mui/icons-material/CompareArrowsRounded';
import DataObjectRoundedIcon from '@mui/icons-material/DataObjectRounded';
import DescriptionOutlinedIcon from '@mui/icons-material/DescriptionOutlined';
import DownloadRoundedIcon from '@mui/icons-material/DownloadRounded';
import OpenInNewRoundedIcon from '@mui/icons-material/OpenInNewRounded';
import RefreshRoundedIcon from '@mui/icons-material/RefreshRounded';
import { experimentCompareHref } from '@/hooks/useHashRoute';
import { useExperimentStore } from '@/store/experimentStore';
import type { ExperimentRun } from '@/types/experiment';
import { downloadExperimentExport } from '@/utils/experimentsApi';
import {
  displayDataset,
  displayModel,
  formatCount,
  formatDateTime,
  formatDuration,
  formatMetric,
  formatUnknown,
  formatUsd,
  isExternalUrl,
  MISSING_VALUE,
  shortId,
} from '@/utils/experimentFormatters';
import {
  BackButton,
  DemoBadge,
  ErrorState,
  JsonBlock,
  KeyValueGrid,
  LoadingState,
  ReproducibilityBadge,
  SectionCard,
  StatusChip,
} from './ExperimentUi';

type UnknownRecord = Record<string, unknown>;

function first(record: UnknownRecord, keys: string[]): unknown {
  for (const key of keys) {
    if (record[key] !== undefined && record[key] !== null) return record[key];
  }
  return null;
}

function DetailStat({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return (
    <Paper
      variant="outlined"
      sx={{ p: 1.75, bgcolor: 'var(--panel)', borderColor: 'var(--border)', minWidth: 0 }}
    >
      <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 700 }}>{label}</Typography>
      <Typography
        variant="body1"
        sx={{
          mt: 0.5,
          fontWeight: 750,
          overflowWrap: 'anywhere',
          fontVariantNumeric: 'tabular-nums',
          fontFamily: mono ? 'ui-monospace, SFMono-Regular, Menlo, monospace' : 'inherit',
        }}
      >
        {value}
      </Typography>
    </Paper>
  );
}

function ModelsSection({ experiment }: { experiment: ExperimentRun }) {
  return (
    <SectionCard title="Models" eyebrow="Inputs">
      {experiment.models.length === 0 ? (
        <Typography variant="body2" color="text.secondary">No model provenance was captured.</Typography>
      ) : (
        <Box sx={{ display: 'grid', gap: 1.25 }}>
          {experiment.models.map((model, index) => (
            <Paper key={`${model.modelId ?? model.name ?? 'model'}-${index}`} variant="outlined" sx={{ p: 1.75, bgcolor: 'transparent', borderColor: 'var(--border)' }}>
              <Typography variant="subtitle2" sx={{ fontWeight: 800, mb: 1.25 }}>
                {displayModel(model)}
              </Typography>
              <KeyValueGrid entries={[
                { label: 'Provider', value: model.provider },
                { label: 'Model ID', value: model.modelId, mono: true },
                { label: 'Revision', value: model.revision, mono: true },
              ]} />
              {Object.keys(model.configuration).length > 0 && (
                <Box sx={{ mt: 1.5 }}><JsonBlock value={model.configuration} /></Box>
              )}
            </Paper>
          ))}
        </Box>
      )}
    </SectionCard>
  );
}

function DatasetsSection({ experiment }: { experiment: ExperimentRun }) {
  return (
    <SectionCard title="Datasets" eyebrow="Inputs">
      {experiment.datasets.length === 0 ? (
        <Typography variant="body2" color="text.secondary">No dataset provenance was captured.</Typography>
      ) : (
        <Box sx={{ display: 'grid', gap: 1.25 }}>
          {experiment.datasets.map((dataset, index) => (
            <Paper key={`${dataset.datasetId ?? dataset.name ?? 'dataset'}-${index}`} variant="outlined" sx={{ p: 1.75, bgcolor: 'transparent', borderColor: 'var(--border)' }}>
              <Typography variant="subtitle2" sx={{ fontWeight: 800, mb: 1.25 }}>
                {displayDataset(dataset)}
              </Typography>
              <KeyValueGrid entries={[
                { label: 'Dataset ID', value: dataset.datasetId, mono: true },
                { label: 'Revision', value: dataset.revision, mono: true },
                { label: 'Fingerprint', value: dataset.fingerprint, mono: true },
                { label: 'Split', value: dataset.split },
              ]} />
            </Paper>
          ))}
        </Box>
      )}
    </SectionCard>
  );
}

function MetricsSection({ experiment }: { experiment: ExperimentRun }) {
  return (
    <SectionCard title="Evaluation metrics" eyebrow="Results">
      {experiment.metrics.length === 0 ? (
        <Typography variant="body2" color="text.secondary">No evaluation metrics were captured.</Typography>
      ) : (
        <TableContainer sx={{ overflowX: 'auto' }}>
          <Table size="small" aria-label="Experiment metrics">
            <TableHead>
              <TableRow>
                {['Metric', 'Value', 'Split', 'Direction', 'Step', 'Source'].map((heading) => (
                  <TableCell key={heading} sx={{ color: 'text.secondary', fontWeight: 800 }}>{heading}</TableCell>
                ))}
              </TableRow>
            </TableHead>
            <TableBody>
              {experiment.metrics.map((metric, index) => (
                <TableRow key={`${metric.name}-${metric.split ?? ''}-${index}`}>
                  <TableCell sx={{ fontWeight: 700 }}>{metric.name}</TableCell>
                  <TableCell sx={{ fontFamily: 'monospace', fontVariantNumeric: 'tabular-nums' }}>{formatMetric(metric)}</TableCell>
                  <TableCell>{metric.split ?? MISSING_VALUE}</TableCell>
                  <TableCell><Chip size="small" variant="outlined" label={metric.direction} /></TableCell>
                  <TableCell>{metric.step ?? MISSING_VALUE}</TableCell>
                  <TableCell>{metric.source ?? MISSING_VALUE}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </SectionCard>
  );
}

function ActivityTable({
  title,
  eyebrow,
  items,
  emptyLabel,
}: {
  title: string;
  eyebrow: string;
  items: UnknownRecord[];
  emptyLabel: string;
}) {
  return (
    <SectionCard title={title} eyebrow={eyebrow}>
      {items.length === 0 ? (
        <Typography variant="body2" color="text.secondary">{emptyLabel}</Typography>
      ) : (
        <TableContainer sx={{ overflowX: 'auto' }}>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell sx={{ color: 'text.secondary', fontWeight: 800 }}>Name</TableCell>
                <TableCell sx={{ color: 'text.secondary', fontWeight: 800 }}>Status</TableCell>
                <TableCell sx={{ color: 'text.secondary', fontWeight: 800 }}>Started</TableCell>
                <TableCell sx={{ color: 'text.secondary', fontWeight: 800 }}>Duration</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {items.map((item, index) => {
                const durationSeconds = typeof first(item, ['duration_seconds', 'runtime_seconds', 'wall_time_seconds']) === 'number'
                  ? first(item, ['duration_seconds', 'runtime_seconds', 'wall_time_seconds']) as number
                  : typeof item.duration_ms === 'number'
                    ? item.duration_ms / 1000
                    : null;
                const startedAt = first(item, ['started_at', 'submitted_at', 'created_at']);
                return (
                  <TableRow key={`${String(first(item, ['id', 'tool_call_id', 'job_id', 'name']))}-${index}`}>
                    <TableCell sx={{ minWidth: 160, fontWeight: 700 }}>
                      {formatUnknown(first(item, ['tool', 'name', 'job_name', 'id', 'job_id']))}
                    </TableCell>
                    <TableCell>{formatUnknown(first(item, ['status', 'state', 'success']))}</TableCell>
                    <TableCell sx={{ minWidth: 145 }}>
                      {formatDateTime(String(startedAt ?? '') || null)}
                    </TableCell>
                    <TableCell sx={{ fontVariantNumeric: 'tabular-nums' }}>
                      {formatDuration(durationSeconds)}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </SectionCard>
  );
}

export default function ExperimentDetail({ experimentId }: { experimentId: string }) {
  const {
    details,
    detailLoadingId,
    detailError,
    fetchExperiment,
  } = useExperimentStore();
  const [exporting, setExporting] = useState<'manifest' | 'report' | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const experiment = details[experimentId];

  useEffect(() => {
    void fetchExperiment(experimentId);
  }, [experimentId, fetchExperiment]);

  const isLive = experiment?.status === 'running' || experiment?.status === 'pending';
  useEffect(() => {
    if (!isLive) return;
    const timer = setInterval(() => void fetchExperiment(experimentId, true), 8000);
    return () => clearInterval(timer);
  }, [experimentId, fetchExperiment, isLive]);

  const sourceEntries = useMemo(() => {
    if (!experiment) return [];
    const source = experiment.source;
    return [
      { label: 'Repository', value: first(source, ['repository_url', 'repo_url', 'remote_url', 'repository']) },
      { label: 'Commit SHA', value: first(source, ['commit_sha', 'sha', 'commit']), mono: true },
      { label: 'Branch', value: first(source, ['branch', 'ref']), mono: true },
      { label: 'Dirty working tree', value: first(source, ['dirty', 'is_dirty']) },
    ];
  }, [experiment]);

  const handleExport = async (kind: 'manifest' | 'report') => {
    setExporting(kind);
    setExportError(null);
    try {
      await downloadExperimentExport(experimentId, kind);
    } catch (error) {
      setExportError(error instanceof Error ? error.message : `Unable to download the ${kind}.`);
    } finally {
      setExporting(null);
    }
  };

  if (!experiment && detailLoadingId === experimentId) return <LoadingState label="Loading experiment details…" />;
  if (!experiment && detailError) {
    return (
      <Box sx={{ width: '100%', maxWidth: 960, mx: 'auto', p: { xs: 2, md: 4 } }}>
        <BackButton href="#/experiments" />
        <ErrorState message={detailError} onRetry={() => void fetchExperiment(experimentId, true)} />
      </Box>
    );
  }
  if (!experiment) return <LoadingState label="Loading experiment details…" />;

  const repositoryUrl = first(experiment.source, ['repository_url', 'repo_url', 'remote_url']);

  return (
    <Box sx={{ width: '100%', maxWidth: 1240, mx: 'auto', p: { xs: 2, md: 3.5 } }}>
      <BackButton href="#/experiments" />

      <Box
        sx={{
          display: 'flex',
          alignItems: { xs: 'flex-start', md: 'center' },
          justifyContent: 'space-between',
          flexDirection: { xs: 'column', md: 'row' },
          gap: 2,
          mt: 1.25,
          mb: 2.5,
        }}
      >
        <Box sx={{ minWidth: 0 }}>
          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75, mb: 1 }}>
            <StatusChip status={experiment.status} />
            {experiment.isDemo && <DemoBadge />}
            <ReproducibilityBadge status={experiment.reproducibility} />
          </Box>
          <Typography component="h1" variant="h4" sx={{ fontWeight: 850, letterSpacing: '-0.025em', overflowWrap: 'anywhere' }}>
            {experiment.task}
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.75, fontFamily: 'monospace', overflowWrap: 'anywhere' }}>
            {experiment.id}
          </Typography>
        </Box>
        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
          <Button
            color="inherit"
            variant="outlined"
            startIcon={<RefreshRoundedIcon />}
            onClick={() => void fetchExperiment(experimentId, true)}
            disabled={detailLoadingId === experimentId}
          >
            Refresh
          </Button>
          <Button
            component="a"
            href={experimentCompareHref(experiment.id)}
            color="inherit"
            variant="outlined"
            startIcon={<CompareArrowsRoundedIcon />}
          >
            Compare
          </Button>
          <Button
            variant="outlined"
            startIcon={<DataObjectRoundedIcon />}
            onClick={() => void handleExport('manifest')}
            disabled={exporting !== null}
          >
            {exporting === 'manifest' ? 'Preparing…' : 'JSON manifest'}
          </Button>
          <Button
            variant="contained"
            startIcon={<DescriptionOutlinedIcon />}
            onClick={() => void handleExport('report')}
            disabled={exporting !== null}
            sx={{ color: '#111' }}
          >
            {exporting === 'report' ? 'Preparing…' : 'Markdown report'}
          </Button>
        </Box>
      </Box>

      {detailError && <ErrorState message={detailError} onRetry={() => void fetchExperiment(experimentId, true)} />}
      {exportError && <Alert severity="error" onClose={() => setExportError(null)} sx={{ mb: 2 }}>{exportError}</Alert>}

      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(5, minmax(0, 1fr))' }, gap: 1.25, mb: 2.5 }}>
        <DetailStat label="Started" value={formatDateTime(experiment.startedAt)} />
        <DetailStat label="Runtime" value={formatDuration(experiment.durationSeconds)} />
        <DetailStat label="Model" value={displayModel(experiment.models[0])} />
        <DetailStat label="Dataset" value={displayDataset(experiment.datasets[0])} />
        <DetailStat label="Tokens / cost" value={`${formatCount(experiment.usage.totalTokens)} · ${formatUsd(experiment.usage.estimatedCostUsd)}`} mono />
      </Box>

      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: 'minmax(0, 1.15fr) minmax(320px, 0.85fr)' }, gap: 2 }}>
        <Box sx={{ display: 'grid', alignContent: 'start', gap: 2 }}>
          <MetricsSection experiment={experiment} />
          <ModelsSection experiment={experiment} />
          <DatasetsSection experiment={experiment} />
          <SectionCard title="Configuration" eyebrow="Reproduction">
            <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 700 }}>Configuration</Typography>
            <Box sx={{ mt: 0.75 }}><JsonBlock value={experiment.configuration} /></Box>
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 2, fontWeight: 700 }}>Hyperparameters</Typography>
            <Box sx={{ mt: 0.75 }}><JsonBlock value={experiment.hyperparameters} /></Box>
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 2, fontWeight: 700 }}>Random seeds</Typography>
            <Box sx={{ mt: 0.75 }}><JsonBlock value={experiment.seeds} /></Box>
          </SectionCard>
          <ActivityTable
            title="Tool activity"
            eyebrow="Agent execution"
            items={experiment.toolCalls}
            emptyLabel="No important tool calls were captured."
          />
          <ActivityTable
            title="Hugging Face Jobs"
            eyebrow="Compute"
            items={experiment.jobs}
            emptyLabel="No Hugging Face Jobs were associated with this run."
          />
        </Box>

        <Box sx={{ display: 'grid', alignContent: 'start', gap: 2 }}>
          <SectionCard
            title="Source revision"
            eyebrow="Git"
            action={isExternalUrl(typeof repositoryUrl === 'string' ? repositoryUrl : null) ? (
              <Link href={repositoryUrl as string} target="_blank" rel="noopener noreferrer" underline="hover" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.5, fontSize: '0.78rem' }}>
                Open repository <OpenInNewRoundedIcon sx={{ fontSize: 14 }} />
              </Link>
            ) : undefined}
          >
            <KeyValueGrid entries={sourceEntries} />
          </SectionCard>

          <SectionCard title="Environment & hardware" eyebrow="Runtime">
            {experiment.environments.length === 0 ? (
              <Typography variant="body2" color="text.secondary">No environment or hardware provenance was captured.</Typography>
            ) : (
              <Box sx={{ display: 'grid', gap: 1.25 }}>
                {experiment.environments.map((environment, index) => (
                  <Box key={index}>
                    {experiment.environments.length > 1 && (
                      <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 0.5 }}>
                        Environment {index + 1}
                      </Typography>
                    )}
                    <JsonBlock value={environment} />
                  </Box>
                ))}
              </Box>
            )}
          </SectionCard>

          <SectionCard title="Usage" eyebrow="Observability">
            <KeyValueGrid entries={[
              { label: 'Prompt tokens', value: experiment.usage.promptTokens, mono: true },
              { label: 'Completion tokens', value: experiment.usage.completionTokens, mono: true },
              { label: 'Total tokens', value: experiment.usage.totalTokens, mono: true },
              { label: 'Estimated cost', value: formatUsd(experiment.usage.estimatedCostUsd), mono: true },
              { label: 'Latency', value: formatDuration(experiment.usage.latencySeconds), mono: true },
            ]} />
          </SectionCard>

          <SectionCard title="Artifacts" eyebrow="Outputs">
            {experiment.artifacts.length === 0 ? (
              <Typography variant="body2" color="text.secondary">No artifacts or checkpoints were captured.</Typography>
            ) : (
              <Box sx={{ display: 'grid', gap: 1 }}>
                {experiment.artifacts.map((artifact, index) => {
                  const url = isExternalUrl(artifact.uri) ? artifact.uri : null;
                  return (
                    <Paper key={`${artifact.name}-${index}`} variant="outlined" sx={{ p: 1.5, bgcolor: 'transparent', borderColor: 'var(--border)' }}>
                      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 1 }}>
                        <Box sx={{ minWidth: 0 }}>
                          <Typography variant="body2" sx={{ fontWeight: 750, overflowWrap: 'anywhere' }}>{artifact.name}</Typography>
                          <Typography variant="caption" color="text.secondary" sx={{ display: 'block', overflowWrap: 'anywhere' }}>
                            {artifact.kind ?? 'Artifact'} · {artifact.path ?? artifact.uri ?? MISSING_VALUE}
                          </Typography>
                        </Box>
                        {url && (
                          <Button component="a" href={url} target="_blank" rel="noopener noreferrer" size="small" endIcon={<OpenInNewRoundedIcon />}>
                            Open
                          </Button>
                        )}
                      </Box>
                    </Paper>
                  );
                })}
              </Box>
            )}
          </SectionCard>

          <SectionCard title="Reproducibility" eyebrow="Provenance">
            <ReproducibilityBadge status={experiment.reproducibility} />
            <Divider sx={{ my: 1.75 }} />
            <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 700 }}>Missing provenance</Typography>
            {experiment.missingProvenance.length === 0 ? (
              <Typography variant="body2" sx={{ mt: 0.5 }}>No required provenance fields are reported missing.</Typography>
            ) : (
              <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75, mt: 1 }}>
                {experiment.missingProvenance.map((item) => <Chip key={item} size="small" color="warning" variant="outlined" label={item} />)}
              </Box>
            )}
          </SectionCard>

          {(experiment.errors.length > 0 || experiment.warnings.length > 0) && (
            <SectionCard title="Warnings & errors" eyebrow="Diagnostics">
              <Box sx={{ display: 'grid', gap: 1 }}>
                {experiment.errors.map((error, index) => <Alert key={`error-${index}`} severity="error">{error}</Alert>)}
                {experiment.warnings.map((warning, index) => <Alert key={`warning-${index}`} severity="warning">{warning}</Alert>)}
              </Box>
            </SectionCard>
          )}

          {experiment.outputs.length > 0 && (
            <SectionCard title="Recorded outputs" eyebrow="Results">
              <JsonBlock value={experiment.outputs} />
            </SectionCard>
          )}
        </Box>
      </Box>

      <Box sx={{ display: 'flex', justifyContent: 'center', mt: 3 }}>
        <Button
          variant="text"
          startIcon={<DownloadRoundedIcon />}
          onClick={() => void handleExport('report')}
          disabled={exporting !== null}
        >
          Export reproducibility report for {shortId(experiment.id, 12)}
        </Button>
      </Box>
    </Box>
  );
}

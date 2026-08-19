import { useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  FormControl,
  InputLabel,
  MenuItem,
  Paper,
  Select,
  Switch,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from '@mui/material';
import CompareArrowsRoundedIcon from '@mui/icons-material/CompareArrowsRounded';
import SwapHorizRoundedIcon from '@mui/icons-material/SwapHorizRounded';
import { experimentCompareHref, experimentDetailHref } from '@/hooks/useHashRoute';
import { useExperimentStore } from '@/store/experimentStore';
import { EMPTY_EXPERIMENT_FILTERS } from '@/types/experiment';
import type { ExperimentRun } from '@/types/experiment';
import {
  displayDataset,
  displayModel,
  formatDateTime,
  formatUnknown,
  MISSING_VALUE,
  shortId,
} from '@/utils/experimentFormatters';
import {
  BackButton,
  DemoBadge,
  EmptyState,
  ErrorState,
  LoadingState,
  OutcomeChip,
  SectionCard,
  StatusChip,
} from './ExperimentUi';

function RunSummary({ label, experiment, fallbackId }: { label: string; experiment?: ExperimentRun; fallbackId: string }) {
  return (
    <Paper
      variant="outlined"
      sx={{
        p: 2,
        bgcolor: 'var(--panel)',
        borderColor: 'var(--border)',
        minWidth: 0,
        borderTop: '3px solid var(--accent-yellow)',
      }}
    >
      <Typography variant="overline" sx={{ color: 'var(--accent-yellow)', fontWeight: 800, letterSpacing: '0.08em' }}>
        {label}
      </Typography>
      <Typography
        component="a"
        href={experimentDetailHref(experiment?.id ?? fallbackId)}
        variant="h6"
        color="inherit"
        sx={{ display: 'block', mt: 0.25, fontSize: '1rem', fontWeight: 800, textDecoration: 'none', overflowWrap: 'anywhere', '&:hover': { textDecoration: 'underline' } }}
      >
        {experiment?.task ?? fallbackId}
      </Typography>
      <Typography variant="caption" color="text.secondary" sx={{ fontFamily: 'monospace' }}>
        {shortId(experiment?.id ?? fallbackId, 18)}
      </Typography>
      {experiment ? (
        <>
          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75, my: 1.25 }}>
            <StatusChip status={experiment.status} />
            {experiment.isDemo && <DemoBadge />}
          </Box>
          <Typography variant="body2">{displayModel(experiment.models[0])}</Typography>
          <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>
            {displayDataset(experiment.datasets[0])}
          </Typography>
          <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>
            {formatDateTime(experiment.startedAt)}
          </Typography>
        </>
      ) : (
        <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>Summary not present in the current list.</Typography>
      )}
    </Paper>
  );
}

function ComparisonValue({ value }: { value: unknown }) {
  const formatted = formatUnknown(value);
  const structured = value !== null && typeof value === 'object';
  return (
    <Typography
      component={structured ? 'pre' : 'span'}
      variant="body2"
      sx={{
        m: 0,
        minWidth: 0,
        maxWidth: 420,
        whiteSpace: structured ? 'pre-wrap' : 'normal',
        overflowWrap: 'anywhere',
        color: formatted === MISSING_VALUE ? 'text.secondary' : 'text.primary',
        fontFamily: structured || typeof value === 'number'
          ? 'ui-monospace, SFMono-Regular, Menlo, monospace'
          : 'inherit',
        fontVariantNumeric: 'tabular-nums',
      }}
    >
      {formatted}
    </Typography>
  );
}

export default function ExperimentCompare({ searchParams }: { searchParams: URLSearchParams }) {
  const {
    experiments,
    listLoading,
    listError,
    comparison,
    comparisonLoading,
    comparisonError,
    fetchExperiments,
    fetchComparison,
    clearComparison,
  } = useExperimentStore();
  const routeLeft = searchParams.get('left') ?? '';
  const routeRight = searchParams.get('right') ?? '';
  const [leftId, setLeftId] = useState(routeLeft);
  const [rightId, setRightId] = useState(routeRight);
  const [changedOnly, setChangedOnly] = useState(true);

  useEffect(() => {
    setLeftId(routeLeft);
    setRightId(routeRight);
  }, [routeLeft, routeRight]);

  useEffect(() => {
    if (experiments.length === 0) {
      void fetchExperiments({ ...EMPTY_EXPERIMENT_FILTERS });
    }
  }, [experiments.length, fetchExperiments]);

  useEffect(() => {
    if (routeLeft && routeRight && routeLeft !== routeRight) {
      void fetchComparison(routeLeft, routeRight);
    } else {
      clearComparison();
    }
  }, [clearComparison, fetchComparison, routeLeft, routeRight]);

  const leftExperiment = experiments.find((experiment) => experiment.id === (comparison?.leftId || routeLeft));
  const rightExperiment = experiments.find((experiment) => experiment.id === (comparison?.rightId || routeRight));
  const visibleChanges = useMemo(
    () => comparison?.changes.filter((change) => !changedOnly || change.changed) ?? [],
    [changedOnly, comparison],
  );

  const runComparison = () => {
    if (!leftId || !rightId || leftId === rightId) return;
    window.location.hash = experimentCompareHref(leftId, rightId).slice(1);
  };

  const swap = () => {
    const nextLeft = rightId;
    const nextRight = leftId;
    setLeftId(nextLeft);
    setRightId(nextRight);
    if (nextLeft && nextRight && nextLeft !== nextRight) {
      window.location.hash = experimentCompareHref(nextLeft, nextRight).slice(1);
    }
  };

  return (
    <Box sx={{ width: '100%', maxWidth: 1320, mx: 'auto', p: { xs: 2, md: 3.5 } }}>
      <BackButton href="#/experiments" />
      <Box sx={{ mt: 1.25, mb: 2.5 }}>
        <Typography variant="overline" sx={{ color: 'var(--accent-yellow)', fontWeight: 800, letterSpacing: '0.1em' }}>
          Reproducibility diff
        </Typography>
        <Typography component="h1" variant="h4" sx={{ fontWeight: 850, letterSpacing: '-0.025em' }}>
          Compare experiments
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 0.75, maxWidth: 720 }}>
          See exactly what changed between two runs. Metric outcomes are shown only when their direction is defined by the experiment record.
        </Typography>
      </Box>

      <Paper variant="outlined" sx={{ p: { xs: 2, md: 2.5 }, bgcolor: 'var(--panel)', borderColor: 'var(--border)', mb: 2.5 }}>
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr auto 1fr auto' }, gap: 1.25, alignItems: 'center' }}>
          <FormControl size="small" fullWidth>
            <InputLabel id="compare-left-label">Run A</InputLabel>
            <Select
              labelId="compare-left-label"
              label="Run A"
              value={leftId}
              onChange={(event) => setLeftId(event.target.value)}
            >
              <MenuItem value="" disabled>Select an experiment</MenuItem>
              {experiments.map((experiment) => (
                <MenuItem key={experiment.id} value={experiment.id} disabled={experiment.id === rightId}>
                  {experiment.isDemo ? '[Demo] ' : ''}{experiment.task} · {shortId(experiment.id)}
                </MenuItem>
              ))}
            </Select>
          </FormControl>
          <Button color="inherit" onClick={swap} startIcon={<SwapHorizRoundedIcon />} disabled={!leftId && !rightId}>
            Swap
          </Button>
          <FormControl size="small" fullWidth>
            <InputLabel id="compare-right-label">Run B</InputLabel>
            <Select
              labelId="compare-right-label"
              label="Run B"
              value={rightId}
              onChange={(event) => setRightId(event.target.value)}
            >
              <MenuItem value="" disabled>Select an experiment</MenuItem>
              {experiments.map((experiment) => (
                <MenuItem key={experiment.id} value={experiment.id} disabled={experiment.id === leftId}>
                  {experiment.isDemo ? '[Demo] ' : ''}{experiment.task} · {shortId(experiment.id)}
                </MenuItem>
              ))}
            </Select>
          </FormControl>
          <Button
            variant="contained"
            startIcon={<CompareArrowsRoundedIcon />}
            onClick={runComparison}
            disabled={!leftId || !rightId || leftId === rightId || comparisonLoading}
            sx={{ color: '#111', whiteSpace: 'nowrap' }}
          >
            {comparisonLoading ? 'Comparing…' : 'Compare'}
          </Button>
        </Box>
        {leftId && rightId && leftId === rightId && (
          <Alert severity="warning" sx={{ mt: 1.5 }}>Choose two different experiments.</Alert>
        )}
      </Paper>

      {listError && <ErrorState message={listError} onRetry={() => void fetchExperiments({ ...EMPTY_EXPERIMENT_FILTERS })} />}
      {comparisonError && <ErrorState message={comparisonError} onRetry={routeLeft && routeRight ? () => void fetchComparison(routeLeft, routeRight) : undefined} />}
      {listLoading && experiments.length === 0 ? (
        <LoadingState label="Loading experiments to compare…" />
      ) : comparisonLoading ? (
        <LoadingState label="Building a provenance comparison…" />
      ) : !comparison ? (
        <EmptyState
          title="Choose two experiment runs"
          description="Select Run A and Run B above to compare source, models, data, configuration, environment, metrics, usage, and artifacts."
        />
      ) : (
        <Box sx={{ display: 'grid', gap: 2 }}>
          <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, gap: 1.5 }}>
            <RunSummary label="Run A" experiment={leftExperiment} fallbackId={comparison.leftId} />
            <RunSummary label="Run B" experiment={rightExperiment} fallbackId={comparison.rightId} />
          </Box>

          {Object.keys(comparison.summary).length > 0 && (
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
              {Object.entries(comparison.summary).map(([key, value]) => (
                <Chip
                  key={key}
                  variant="outlined"
                  label={`${key.replace(/_/g, ' ')}: ${value}`}
                  sx={{ textTransform: 'capitalize', fontVariantNumeric: 'tabular-nums' }}
                />
              ))}
            </Box>
          )}

          <SectionCard title="Metric outcomes" eyebrow="Semantics-aware">
            {comparison.metricComparisons.length === 0 ? (
              <Typography variant="body2" color="text.secondary">No comparable metrics were found.</Typography>
            ) : (
              <TableContainer sx={{ overflowX: 'auto' }}>
                <Table size="small" aria-label="Metric comparison">
                  <TableHead>
                    <TableRow>
                      {['Metric', 'Key', 'Split', 'Step', 'Run A', 'Run B', 'Direction', 'Outcome'].map((heading) => (
                        <TableCell key={heading} sx={{ color: 'text.secondary', fontWeight: 800 }}>{heading}</TableCell>
                      ))}
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {comparison.metricComparisons.map((metric, index) => (
                      <TableRow
                        key={`${metric.name}-${metric.split ?? ''}-${index}`}
                        sx={{ bgcolor: metric.outcome === 'unchanged' ? 'transparent' : 'var(--accent-yellow-weak)' }}
                      >
                        <TableCell sx={{ fontWeight: 750 }}>
                          {metric.name}
                        </TableCell>
                        <TableCell sx={{ fontFamily: 'monospace', fontSize: '0.75rem' }}>{metric.key}</TableCell>
                        <TableCell>{metric.split ?? MISSING_VALUE}</TableCell>
                        <TableCell>{metric.step ?? MISSING_VALUE}</TableCell>
                        <TableCell><ComparisonValue value={metric.left} /></TableCell>
                        <TableCell><ComparisonValue value={metric.right} /></TableCell>
                        <TableCell><Chip size="small" variant="outlined" label={metric.direction} /></TableCell>
                        <TableCell><OutcomeChip outcome={metric.outcome} /></TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>
            )}
          </SectionCard>

          <SectionCard
            title="Provenance differences"
            eyebrow="Field by field"
            action={(
              <Box component="label" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.25, cursor: 'pointer' }}>
                <Switch size="small" checked={changedOnly} onChange={(event) => setChangedOnly(event.target.checked)} />
                <Typography variant="caption" color="text.secondary">Changed only</Typography>
              </Box>
            )}
          >
            {visibleChanges.length === 0 ? (
              <Typography variant="body2" color="text.secondary">
                {comparison.changes.length === 0 ? 'No provenance fields were available to compare.' : 'No changed fields in this comparison.'}
              </Typography>
            ) : (
              <TableContainer sx={{ overflowX: 'auto' }}>
                <Table size="small" aria-label="Provenance comparison">
                  <TableHead>
                    <TableRow>
                      <TableCell sx={{ color: 'text.secondary', fontWeight: 800 }}>Field</TableCell>
                      <TableCell sx={{ color: 'text.secondary', fontWeight: 800 }}>Run A</TableCell>
                      <TableCell sx={{ color: 'text.secondary', fontWeight: 800 }}>Run B</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {visibleChanges.map((change, index) => (
                      <TableRow
                        key={`${change.path}-${index}`}
                        sx={{ bgcolor: change.changed ? 'var(--accent-yellow-weak)' : 'transparent' }}
                      >
                        <TableCell sx={{ minWidth: 180 }}>
                          <Typography variant="body2" sx={{ fontWeight: 700 }}>{change.label}</Typography>
                          <Typography variant="caption" color="text.secondary" sx={{ fontFamily: 'monospace', fontSize: '0.7rem' }}>
                            {change.path}
                          </Typography>
                        </TableCell>
                        <TableCell sx={{ width: '40%' }}><ComparisonValue value={change.left} /></TableCell>
                        <TableCell sx={{ width: '40%' }}><ComparisonValue value={change.right} /></TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>
            )}
          </SectionCard>
        </Box>
      )}
    </Box>
  );
}

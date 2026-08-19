import { useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  FormControl,
  InputAdornment,
  InputLabel,
  Link,
  MenuItem,
  Paper,
  Select,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material';
import CompareArrowsRoundedIcon from '@mui/icons-material/CompareArrowsRounded';
import FilterAltOffRoundedIcon from '@mui/icons-material/FilterAltOffRounded';
import RefreshRoundedIcon from '@mui/icons-material/RefreshRounded';
import SearchRoundedIcon from '@mui/icons-material/SearchRounded';
import ScienceOutlinedIcon from '@mui/icons-material/ScienceOutlined';
import { experimentCompareHref, experimentDetailHref } from '@/hooks/useHashRoute';
import { useExperimentStore } from '@/store/experimentStore';
import { EMPTY_EXPERIMENT_FILTERS } from '@/types/experiment';
import type { ExperimentRun } from '@/types/experiment';
import { seedDemoExperiments } from '@/utils/experimentsApi';
import {
  displayDataset,
  displayModel,
  experimentTimestamp,
  formatCount,
  formatDateTime,
  formatDuration,
  formatMetric,
  formatUsd,
  hasActiveFilters,
  shortId,
} from '@/utils/experimentFormatters';
import {
  DemoBadge,
  EmptyState,
  ErrorState,
  LoadingState,
  ReproducibilityBadge,
  StatusChip,
} from './ExperimentUi';

function MetricPills({ experiment }: { experiment: ExperimentRun }) {
  if (experiment.metrics.length === 0) {
    return <Typography variant="body2" color="text.secondary">Not captured</Typography>;
  }
  return (
    <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5 }}>
      {experiment.metrics.slice(0, 2).map((metric, index) => (
        <Chip
          key={`${metric.name}-${metric.split ?? ''}-${index}`}
          size="small"
          variant="outlined"
          label={`${metric.name}: ${formatMetric(metric)}`}
          sx={{
            height: 24,
            maxWidth: 210,
            fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
            fontSize: '0.68rem',
            '& .MuiChip-label': { overflow: 'hidden', textOverflow: 'ellipsis' },
          }}
        />
      ))}
      {experiment.metrics.length > 2 && (
        <Chip size="small" label={`+${experiment.metrics.length - 2}`} sx={{ height: 24 }} />
      )}
    </Box>
  );
}

function UsageLine({ experiment }: { experiment: ExperimentRun }) {
  const tokens = formatCount(experiment.usage.totalTokens);
  const cost = formatUsd(experiment.usage.estimatedCostUsd);
  return (
    <Box>
      <Typography variant="body2" sx={{ fontVariantNumeric: 'tabular-nums' }}>{tokens}</Typography>
      <Typography variant="caption" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums' }}>
        {cost}
      </Typography>
    </Box>
  );
}

function MobileExperimentCard({ experiment }: { experiment: ExperimentRun }) {
  return (
    <Paper
      variant="outlined"
      component="article"
      sx={{ p: 2, bgcolor: 'var(--panel)', borderColor: 'var(--border)', borderRadius: 'var(--radius-md)' }}
    >
      <Box sx={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 1.5 }}>
        <Box sx={{ minWidth: 0 }}>
          <Link
            href={experimentDetailHref(experiment.id)}
            underline="hover"
            color="inherit"
            sx={{ display: 'block', fontWeight: 800, lineHeight: 1.35 }}
          >
            {experiment.task}
          </Link>
          <Typography variant="caption" color="text.secondary" sx={{ fontFamily: 'monospace' }}>
            {shortId(experiment.id, 14)}
          </Typography>
        </Box>
        <StatusChip status={experiment.status} />
      </Box>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75, mt: 1.25 }}>
        {experiment.isDemo && <DemoBadge />}
        <ReproducibilityBadge status={experiment.reproducibility} />
      </Box>
      <Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 1.5, mt: 2 }}>
        <Box>
          <Typography variant="caption" color="text.secondary">Model</Typography>
          <Typography variant="body2" sx={{ mt: 0.25, overflowWrap: 'anywhere' }}>
            {displayModel(experiment.models[0])}
          </Typography>
        </Box>
        <Box>
          <Typography variant="caption" color="text.secondary">Dataset</Typography>
          <Typography variant="body2" sx={{ mt: 0.25, overflowWrap: 'anywhere' }}>
            {displayDataset(experiment.datasets[0])}
          </Typography>
        </Box>
        <Box>
          <Typography variant="caption" color="text.secondary">Runtime</Typography>
          <Typography variant="body2" sx={{ mt: 0.25, fontVariantNumeric: 'tabular-nums' }}>
            {formatDuration(experiment.durationSeconds)}
          </Typography>
        </Box>
        <Box>
          <Typography variant="caption" color="text.secondary">Tokens / cost</Typography>
          <UsageLine experiment={experiment} />
        </Box>
      </Box>
      <Box sx={{ mt: 1.75 }}><MetricPills experiment={experiment} /></Box>
      <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1.5 }}>
        {formatDateTime(experimentTimestamp(experiment))}
      </Typography>
    </Paper>
  );
}

function StatCard({ label, value, accent = false }: { label: string; value: number; accent?: boolean }) {
  return (
    <Paper
      variant="outlined"
      sx={{
        p: 1.75,
        bgcolor: accent ? 'var(--accent-yellow-weak)' : 'var(--panel)',
        borderColor: accent ? 'rgba(255,157,0,0.3)' : 'var(--border)',
      }}
    >
      <Typography variant="h5" sx={{ fontWeight: 800, fontVariantNumeric: 'tabular-nums' }}>{value}</Typography>
      <Typography variant="caption" color="text.secondary">{label}</Typography>
    </Paper>
  );
}

export default function ExperimentsDashboard() {
  const {
    experiments,
    total,
    filters,
    listLoading,
    listError,
    setFilters,
    resetFilters,
    fetchExperiments,
  } = useExperimentStore();
  const [searchDraft, setSearchDraft] = useState(filters.search);
  const [isSeeding, setIsSeeding] = useState(false);
  const [seedError, setSeedError] = useState<string | null>(null);

  useEffect(() => {
    if (searchDraft.trim() === filters.search) return;
    const timer = setTimeout(() => setFilters({ search: searchDraft.trim() }), 300);
    return () => clearTimeout(timer);
  }, [filters.search, searchDraft, setFilters]);

  useEffect(() => {
    void fetchExperiments(filters);
  }, [fetchExperiments, filters]);

  const hasRunning = experiments.some((experiment) =>
    experiment.status === 'running' || experiment.status === 'pending');
  useEffect(() => {
    if (!hasRunning) return;
    const timer = setInterval(() => void fetchExperiments(filters), 8000);
    return () => clearInterval(timer);
  }, [fetchExperiments, filters, hasRunning]);

  const modelOptions = useMemo(() => Array.from(new Set(
    experiments.map((experiment) => experiment.models[0]?.modelId ?? experiment.models[0]?.name).filter(Boolean),
  )).sort() as string[], [experiments]);
  const datasetOptions = useMemo(() => Array.from(new Set(
    experiments.map((experiment) => experiment.datasets[0]?.datasetId ?? experiment.datasets[0]?.name).filter(Boolean),
  )).sort() as string[], [experiments]);
  const completed = experiments.filter((experiment) => experiment.status === 'completed').length;
  const active = experiments.filter((experiment) =>
    experiment.status === 'running' || experiment.status === 'pending').length;
  const demoCount = experiments.filter((experiment) => experiment.isDemo).length;
  const filtersActive = hasActiveFilters(filters);

  const clearFilters = () => {
    setSearchDraft('');
    resetFilters();
  };

  const loadDemoData = async () => {
    setIsSeeding(true);
    setSeedError(null);
    try {
      await seedDemoExperiments();
      setSearchDraft('');
      resetFilters();
      await fetchExperiments({ ...EMPTY_EXPERIMENT_FILTERS });
    } catch (error) {
      setSeedError(error instanceof Error ? error.message : 'Unable to load demo experiments.');
    } finally {
      setIsSeeding(false);
    }
  };

  return (
    <Box sx={{ width: '100%', maxWidth: 1440, mx: 'auto', p: { xs: 2, md: 3.5 } }}>
      <Box
        sx={{
          display: 'flex',
          alignItems: { xs: 'flex-start', md: 'center' },
          justifyContent: 'space-between',
          flexDirection: { xs: 'column', md: 'row' },
          gap: 2,
          mb: 3,
        }}
      >
        <Box>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <ScienceOutlinedIcon sx={{ color: 'var(--accent-yellow)' }} />
            <Typography variant="overline" sx={{ color: 'var(--accent-yellow)', letterSpacing: '0.12em', fontWeight: 800 }}>
              Experiment registry
            </Typography>
          </Box>
          <Typography component="h1" variant="h4" sx={{ fontWeight: 850, letterSpacing: '-0.025em', mt: 0.25 }}>
            Experiments
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.75, maxWidth: 680 }}>
            Inspect every autonomous run, verify its provenance, compare outcomes, and export what you need to reproduce it.
          </Typography>
        </Box>
        <Box sx={{ display: 'flex', gap: 1, width: { xs: '100%', md: 'auto' } }}>
          <Tooltip title="Refresh experiment data">
            <Button
              variant="outlined"
              color="inherit"
              onClick={() => void fetchExperiments(filters)}
              startIcon={<RefreshRoundedIcon />}
              disabled={listLoading}
            >
              Refresh
            </Button>
          </Tooltip>
          <Button
            component="a"
            href={experimentCompareHref()}
            variant="contained"
            startIcon={<CompareArrowsRoundedIcon />}
            sx={{ flex: { xs: 1, md: 'initial' }, color: '#111' }}
          >
            Compare runs
          </Button>
        </Box>
      </Box>

      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: 'repeat(2, 1fr)', md: 'repeat(4, minmax(0, 1fr))' }, gap: 1.25, mb: 2.5 }}>
        <StatCard label="Matching runs" value={total} accent />
        <StatCard label="Completed" value={completed} />
        <StatCard label="Active" value={active} />
        <StatCard label="Demo runs" value={demoCount} />
      </Box>

      <Paper
        variant="outlined"
        component="section"
        aria-label="Experiment filters"
        sx={{ p: 2, mb: 2.5, bgcolor: 'var(--panel)', borderColor: 'var(--border)' }}
      >
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)', lg: '2fr repeat(4, 1fr)' }, gap: 1.25 }}>
          <TextField
            size="small"
            label="Search experiments"
            value={searchDraft}
            onChange={(event) => setSearchDraft(event.target.value)}
            placeholder="Task, ID, model, or dataset"
            slotProps={{
              input: { startAdornment: <InputAdornment position="start"><SearchRoundedIcon fontSize="small" /></InputAdornment> },
            }}
          />
          <FormControl size="small">
            <InputLabel id="experiment-status-label">Status</InputLabel>
            <Select
              labelId="experiment-status-label"
              label="Status"
              value={filters.status}
              onChange={(event) => setFilters({ status: event.target.value })}
            >
              <MenuItem value="">All statuses</MenuItem>
              {[
                ['queued', 'Queued'],
                ['running', 'Running'],
                ['waiting_approval', 'Waiting for approval'],
                ['completed', 'Completed'],
                ['failed', 'Failed'],
                ['interrupted', 'Interrupted'],
                ['cancelled', 'Cancelled'],
              ].map(([value, label]) => (
                <MenuItem key={value} value={value}>{label}</MenuItem>
              ))}
            </Select>
          </FormControl>
          <FormControl size="small">
            <InputLabel id="experiment-model-label">Model</InputLabel>
            <Select
              labelId="experiment-model-label"
              label="Model"
              value={filters.model}
              onChange={(event) => setFilters({ model: event.target.value })}
            >
              <MenuItem value="">All models</MenuItem>
              {modelOptions.map((model) => <MenuItem key={model} value={model}>{model}</MenuItem>)}
            </Select>
          </FormControl>
          <FormControl size="small">
            <InputLabel id="experiment-dataset-label">Dataset</InputLabel>
            <Select
              labelId="experiment-dataset-label"
              label="Dataset"
              value={filters.dataset}
              onChange={(event) => setFilters({ dataset: event.target.value })}
            >
              <MenuItem value="">All datasets</MenuItem>
              {datasetOptions.map((dataset) => <MenuItem key={dataset} value={dataset}>{dataset}</MenuItem>)}
            </Select>
          </FormControl>
          <FormControl size="small">
            <InputLabel id="experiment-demo-label">Data source</InputLabel>
            <Select
              labelId="experiment-demo-label"
              label="Data source"
              value={filters.demo}
              onChange={(event) => setFilters({ demo: event.target.value as 'all' | 'true' | 'false' })}
            >
              <MenuItem value="all">All data</MenuItem>
              <MenuItem value="false">Recorded runs</MenuItem>
              <MenuItem value="true">Demo data</MenuItem>
            </Select>
          </FormControl>
          <TextField
            size="small"
            label="Session ID"
            value={filters.session}
            onChange={(event) => setFilters({ session: event.target.value })}
            placeholder="Optional"
          />
        </Box>
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr auto' }, gap: 1.25, mt: 1.25 }}>
          <TextField
            size="small"
            type="date"
            label="Started after"
            value={filters.dateFrom}
            onChange={(event) => setFilters({ dateFrom: event.target.value })}
            slotProps={{ inputLabel: { shrink: true } }}
          />
          <TextField
            size="small"
            type="date"
            label="Started before"
            value={filters.dateTo}
            onChange={(event) => setFilters({ dateTo: event.target.value })}
            slotProps={{ inputLabel: { shrink: true } }}
          />
          <Button
            color="inherit"
            startIcon={<FilterAltOffRoundedIcon />}
            onClick={clearFilters}
            disabled={!filtersActive}
            sx={{ justifySelf: { sm: 'end' } }}
          >
            Clear filters
          </Button>
        </Box>
      </Paper>

      {listError && <ErrorState message={listError} onRetry={() => void fetchExperiments(filters)} />}
      {seedError && <Alert severity="error" onClose={() => setSeedError(null)} sx={{ mb: 2 }}>{seedError}</Alert>}
      {listLoading && experiments.length === 0 ? (
        <LoadingState />
      ) : experiments.length === 0 ? (
        <EmptyState
          title={filtersActive ? 'No experiments match these filters' : 'No experiments recorded yet'}
          description={filtersActive
            ? 'Clear or broaden the filters to see more runs.'
            : 'Start an ML task or load the deterministic demo dataset to populate this registry.'}
          action={filtersActive ? (
            <Button variant="outlined" onClick={clearFilters}>Clear filters</Button>
          ) : (
            <Button variant="contained" onClick={() => void loadDemoData()} disabled={isSeeding}>{isSeeding ? 'Loading demo…' : 'Load demo experiments'}</Button>
          )}
        />
      ) : (
        <>
          <TableContainer
            component={Paper}
            variant="outlined"
            sx={{ display: { xs: 'none', md: 'block' }, bgcolor: 'var(--panel)', borderColor: 'var(--border)' }}
          >
            <Table size="small" aria-label="Experiments">
              <TableHead>
                <TableRow>
                  {['Experiment', 'Status', 'Model / dataset', 'Metrics', 'Runtime', 'Tokens / cost', 'Timestamp'].map((heading) => (
                    <TableCell key={heading} sx={{ color: 'text.secondary', fontWeight: 800, whiteSpace: 'nowrap' }}>{heading}</TableCell>
                  ))}
                </TableRow>
              </TableHead>
              <TableBody>
                {experiments.map((experiment) => (
                  <TableRow key={experiment.id} hover sx={{ '&:last-child td': { borderBottom: 0 } }}>
                    <TableCell sx={{ minWidth: 220 }}>
                      <Link href={experimentDetailHref(experiment.id)} underline="hover" color="inherit" sx={{ fontWeight: 750 }}>
                        {experiment.task}
                      </Link>
                      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, mt: 0.5 }}>
                        <Typography variant="caption" color="text.secondary" sx={{ fontFamily: 'monospace' }}>
                          {shortId(experiment.id, 14)}
                        </Typography>
                        {experiment.isDemo && <DemoBadge />}
                      </Box>
                    </TableCell>
                    <TableCell>
                      <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 0.75 }}>
                        <StatusChip status={experiment.status} />
                        <ReproducibilityBadge status={experiment.reproducibility} />
                      </Box>
                    </TableCell>
                    <TableCell sx={{ minWidth: 170 }}>
                      <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{displayModel(experiment.models[0])}</Typography>
                      <Typography variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>
                        {displayDataset(experiment.datasets[0])}
                      </Typography>
                    </TableCell>
                    <TableCell sx={{ minWidth: 180 }}><MetricPills experiment={experiment} /></TableCell>
                    <TableCell sx={{ whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>
                      {formatDuration(experiment.durationSeconds)}
                    </TableCell>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}><UsageLine experiment={experiment} /></TableCell>
                    <TableCell sx={{ minWidth: 150 }}>
                      <Typography variant="body2">{formatDateTime(experimentTimestamp(experiment))}</Typography>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>

          <Box sx={{ display: { xs: 'grid', md: 'none' }, gap: 1.25 }}>
            {experiments.map((experiment) => <MobileExperimentCard key={experiment.id} experiment={experiment} />)}
          </Box>
          {total > experiments.length && (
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1.5, textAlign: 'right' }}>
              Showing {experiments.length} of {total} matching experiments.
            </Typography>
          )}
        </>
      )}
    </Box>
  );
}

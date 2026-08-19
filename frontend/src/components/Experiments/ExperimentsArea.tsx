import { Box } from '@mui/material';
import type { AppHashRoute } from '@/hooks/useHashRoute';
import ExperimentCompare from './ExperimentCompare';
import ExperimentDetail from './ExperimentDetail';
import ExperimentsDashboard from './ExperimentsDashboard';

export default function ExperimentsArea({ route }: { route: Extract<AppHashRoute, { area: 'experiments' }> }) {
  return (
    <Box
      component="main"
      aria-label="Experiments"
      sx={{
        flex: 1,
        minWidth: 0,
        overflowY: 'auto',
        overflowX: 'hidden',
        background: 'var(--body-gradient)',
      }}
    >
      {route.view === 'detail' ? (
        <ExperimentDetail experimentId={route.experimentId} />
      ) : route.view === 'compare' ? (
        <ExperimentCompare searchParams={route.searchParams} />
      ) : (
        <ExperimentsDashboard />
      )}
    </Box>
  );
}

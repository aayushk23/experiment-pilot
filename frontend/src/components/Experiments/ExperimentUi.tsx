import type { ReactNode } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Paper,
  Typography,
} from '@mui/material';
import ArrowBackRoundedIcon from '@mui/icons-material/ArrowBackRounded';
import ScienceOutlinedIcon from '@mui/icons-material/ScienceOutlined';
import type {
  ExperimentStatus,
  MetricOutcome,
  ReproducibilityStatus,
} from '@/types/experiment';
import { formatUnknown, MISSING_VALUE } from '@/utils/experimentFormatters';

export function StatusChip({ status }: { status: ExperimentStatus }) {
  const color = status === 'completed'
    ? 'success'
    : status === 'running'
      ? 'info'
      : status === 'failed'
        ? 'error'
        : status === 'pending'
          ? 'warning'
          : 'default';
  return (
    <Chip
      size="small"
      color={color}
      variant={status === 'running' ? 'filled' : 'outlined'}
      label={status === 'unknown' ? 'Unknown status' : status}
      sx={{
        height: 24,
        fontWeight: 700,
        textTransform: 'capitalize',
        '& .MuiChip-label': { px: 1 },
      }}
    />
  );
}

export function DemoBadge() {
  return (
    <Chip
      size="small"
      label="Demo data"
      sx={{
        height: 24,
        bgcolor: 'var(--accent-yellow-weak)',
        color: 'var(--accent-yellow)',
        border: '1px solid rgba(255,157,0,0.35)',
        fontWeight: 700,
      }}
    />
  );
}

export function ReproducibilityBadge({ status }: { status: ReproducibilityStatus }) {
  const color = status.level === 'complete'
    ? 'success'
    : status.level === 'partial'
      ? 'warning'
      : status.level === 'insufficient'
        ? 'error'
        : 'default';
  return <Chip size="small" color={color} variant="outlined" label={status.label} sx={{ fontWeight: 700 }} />;
}

export function OutcomeChip({ outcome }: { outcome: MetricOutcome }) {
  const color = outcome === 'improved'
    ? 'success'
    : outcome === 'regressed'
      ? 'error'
      : outcome === 'unchanged'
        ? 'default'
        : 'warning';
  return (
    <Chip
      size="small"
      color={color}
      variant={outcome === 'unchanged' ? 'outlined' : 'filled'}
      label={outcome === 'not_comparable' ? 'Not comparable' : outcome}
      sx={{ textTransform: 'capitalize', fontWeight: 700 }}
    />
  );
}

export function SectionCard({
  title,
  eyebrow,
  action,
  children,
}: {
  title: string;
  eyebrow?: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <Paper
      variant="outlined"
      component="section"
      sx={{
        p: { xs: 2, md: 2.5 },
        bgcolor: 'var(--panel)',
        borderColor: 'var(--border)',
        borderRadius: 'var(--radius-md)',
      }}
    >
      <Box sx={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 2, mb: 2 }}>
        <Box>
          {eyebrow && (
            <Typography
              variant="caption"
              sx={{ color: 'var(--accent-yellow)', textTransform: 'uppercase', letterSpacing: '0.08em', fontWeight: 800 }}
            >
              {eyebrow}
            </Typography>
          )}
          <Typography variant="h6" sx={{ fontSize: '1rem', fontWeight: 800 }}>
            {title}
          </Typography>
        </Box>
        {action}
      </Box>
      {children}
    </Paper>
  );
}

export function KeyValueGrid({
  entries,
}: {
  entries: Array<{ label: string; value: unknown; mono?: boolean }>;
}) {
  return (
    <Box
      component="dl"
      sx={{
        m: 0,
        display: 'grid',
        gridTemplateColumns: { xs: '1fr', sm: 'minmax(130px, 0.45fr) 1fr' },
        columnGap: 2,
        rowGap: 1.25,
      }}
    >
      {entries.map((entry) => {
        const display = formatUnknown(entry.value);
        return (
          <Box key={entry.label} sx={{ display: 'contents' }}>
            <Typography component="dt" variant="body2" sx={{ color: 'text.secondary', fontWeight: 600 }}>
              {entry.label}
            </Typography>
            <Typography
              component="dd"
              variant="body2"
              sx={{
                m: 0,
                minWidth: 0,
                overflowWrap: 'anywhere',
                color: display === MISSING_VALUE ? 'text.secondary' : 'text.primary',
                fontFamily: entry.mono ? 'ui-monospace, SFMono-Regular, Menlo, monospace' : 'inherit',
                fontVariantNumeric: 'tabular-nums',
              }}
            >
              {display}
            </Typography>
          </Box>
        );
      })}
    </Box>
  );
}

export function JsonBlock({ value, emptyLabel = MISSING_VALUE }: { value: unknown; emptyLabel?: string }) {
  const isEmptyObject = value !== null && typeof value === 'object' && !Array.isArray(value)
    && Object.keys(value as Record<string, unknown>).length === 0;
  const isEmptyArray = Array.isArray(value) && value.length === 0;
  if (value === null || value === undefined || isEmptyObject || isEmptyArray) {
    return <Typography variant="body2" color="text.secondary">{emptyLabel}</Typography>;
  }
  return (
    <Box
      component="pre"
      sx={{
        m: 0,
        p: 1.5,
        overflow: 'auto',
        maxHeight: 360,
        bgcolor: 'var(--code-bg)',
        border: '1px solid var(--tool-border)',
        borderRadius: 1.5,
        color: 'var(--text)',
        fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
        fontSize: '0.75rem',
        lineHeight: 1.6,
        whiteSpace: 'pre-wrap',
        overflowWrap: 'anywhere',
      }}
    >
      {formatUnknown(value)}
    </Box>
  );
}

export function LoadingState({ label = 'Loading experiments…' }: { label?: string }) {
  return (
    <Box role="status" sx={{ minHeight: 240, display: 'grid', placeItems: 'center', textAlign: 'center' }}>
      <Box>
        <CircularProgress size={28} />
        <Typography variant="body2" color="text.secondary" sx={{ mt: 1.5 }}>{label}</Typography>
      </Box>
    </Box>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <Alert
      severity="error"
      action={onRetry ? <Button color="inherit" size="small" onClick={onRetry}>Retry</Button> : undefined}
      sx={{ my: 2 }}
    >
      {message}
    </Alert>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <Paper
      variant="outlined"
      sx={{
        minHeight: 260,
        p: 4,
        display: 'grid',
        placeItems: 'center',
        textAlign: 'center',
        bgcolor: 'var(--panel)',
        borderColor: 'var(--border)',
      }}
    >
      <Box sx={{ maxWidth: 440 }}>
        <ScienceOutlinedIcon sx={{ fontSize: 42, color: 'var(--accent-yellow)', opacity: 0.9 }} />
        <Typography variant="h6" sx={{ mt: 1, fontWeight: 800 }}>{title}</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 0.75, mb: action ? 2 : 0 }}>
          {description}
        </Typography>
        {action}
      </Box>
    </Paper>
  );
}

export function BackButton({ href, label = 'Back to experiments' }: { href: string; label?: string }) {
  return (
    <Button
      component="a"
      href={href}
      color="inherit"
      size="small"
      startIcon={<ArrowBackRoundedIcon />}
      sx={{ color: 'text.secondary' }}
    >
      {label}
    </Button>
  );
}

import { create } from 'zustand';
import type {
  ExperimentComparison,
  ExperimentFilters,
  ExperimentRun,
} from '@/types/experiment';
import { EMPTY_EXPERIMENT_FILTERS } from '@/types/experiment';
import {
  compareExperiments,
  getExperiment,
  listExperiments,
} from '@/utils/experimentsApi';

interface ExperimentStore {
  experiments: ExperimentRun[];
  total: number;
  filters: ExperimentFilters;
  listLoading: boolean;
  listError: string | null;
  details: Record<string, ExperimentRun>;
  detailLoadingId: string | null;
  detailError: string | null;
  comparison: ExperimentComparison | null;
  comparisonLoading: boolean;
  comparisonError: string | null;
  setFilters: (filters: Partial<ExperimentFilters>) => void;
  resetFilters: () => void;
  fetchExperiments: (filters?: ExperimentFilters) => Promise<void>;
  fetchExperiment: (id: string, force?: boolean) => Promise<ExperimentRun | null>;
  fetchComparison: (leftId: string, rightId: string) => Promise<void>;
  clearComparison: () => void;
}

let listRequestId = 0;
let detailRequestId = 0;
let comparisonRequestId = 0;

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
}

export const useExperimentStore = create<ExperimentStore>()((set, get) => ({
  experiments: [],
  total: 0,
  filters: { ...EMPTY_EXPERIMENT_FILTERS },
  listLoading: false,
  listError: null,
  details: {},
  detailLoadingId: null,
  detailError: null,
  comparison: null,
  comparisonLoading: false,
  comparisonError: null,

  setFilters: (filters) => {
    set((state) => ({ filters: { ...state.filters, ...filters } }));
  },

  resetFilters: () => set({ filters: { ...EMPTY_EXPERIMENT_FILTERS } }),

  fetchExperiments: async (filters) => {
    const requestId = ++listRequestId;
    const activeFilters = filters ?? get().filters;
    set({ listLoading: true, listError: null });
    try {
      const result = await listExperiments(activeFilters);
      if (requestId !== listRequestId) return;
      set({
        experiments: result.items,
        total: result.total,
        listLoading: false,
        listError: null,
      });
    } catch (error) {
      if (requestId !== listRequestId) return;
      set({
        listLoading: false,
        listError: errorMessage(error, 'Unable to load experiments.'),
      });
    }
  },

  fetchExperiment: async (id, force = false) => {
    const cached = get().details[id];
    if (cached && !force) return cached;
    const requestId = ++detailRequestId;
    set({ detailLoadingId: id, detailError: null });
    try {
      const experiment = await getExperiment(id);
      if (requestId !== detailRequestId) return experiment;
      set((state) => ({
        details: { ...state.details, [id]: experiment },
        detailLoadingId: null,
        detailError: null,
      }));
      return experiment;
    } catch (error) {
      if (requestId !== detailRequestId) return null;
      set({
        detailLoadingId: null,
        detailError: errorMessage(error, 'Unable to load this experiment.'),
      });
      return null;
    }
  },

  fetchComparison: async (leftId, rightId) => {
    const requestId = ++comparisonRequestId;
    set({ comparisonLoading: true, comparisonError: null, comparison: null });
    try {
      const comparison = await compareExperiments(leftId, rightId);
      if (requestId !== comparisonRequestId) return;
      set({ comparison, comparisonLoading: false, comparisonError: null });
    } catch (error) {
      if (requestId !== comparisonRequestId) return;
      set({
        comparisonLoading: false,
        comparisonError: errorMessage(error, 'Unable to compare these experiments.'),
      });
    }
  },

  clearComparison: () => {
    comparisonRequestId += 1;
    set({ comparison: null, comparisonLoading: false, comparisonError: null });
  },
}));

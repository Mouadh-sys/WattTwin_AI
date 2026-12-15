import { api } from './apiClient';
import { Experiment, ExperimentConfiguration, OptimizationCandidate } from '../types/industrial';
import type { Dashboard } from './telemetryService';

export type NewExperiment = Omit<ExperimentConfiguration, 'id' | 'createdAt'>;

export interface ExperimentReport {
  title: string;
  experiment: Experiment;
  candidates: OptimizationCandidate[];
  trust: Record<string, unknown>;
  manifest: {
    manifest: Record<string, unknown> | null;
    verification: Record<string, boolean>;
  };
  recommendation: Record<string, unknown> | null;
  limitations: string[];
}

class ExperimentService {
  public getExperiments = () => api.get<Experiment[]>('/experiments');
  public getExperimentById = (id: string) => api.get<Experiment>(`/experiments/${id}`);
  public getCandidates = async (experimentId?: string): Promise<OptimizationCandidate[]> =>
    experimentId ? api.get(`/experiments/${experimentId}/candidates`) : [];
  public createExperiment = (config: NewExperiment) => api.post<Experiment>('/experiments', config);
  /** Queues the simulated experiment on the backend worker. */
  public start = (id: string) => api.post<Experiment>(`/experiments/${id}/start`);
  public cancel = (id: string) => api.post<Experiment>(`/experiments/${id}/cancel`);
  public optimize = (id: string) => api.post<Experiment>(`/experiments/${id}/optimize`);
  public revise = (id: string, changes: Partial<NewExperiment>) =>
    api.post<Experiment>(`/experiments/${id}/revise`, changes);
  public getManifest = (id: string) =>
    api.get<{ manifest: Record<string, unknown> | null; verification: Record<string, boolean> }>(
      `/experiments/${id}/manifest`
    );
  public getDashboard = (id: string) => api.get<Dashboard>(`/experiments/${id}/dashboard`);
  public getReport = (id: string) => api.get<ExperimentReport>(`/experiments/${id}/report`);
  public exportResults = (id: string, format: 'json' | 'csv') =>
    api.text(`/experiments/${id}/export?format=${format}`);
}

export const experimentService = new ExperimentService();

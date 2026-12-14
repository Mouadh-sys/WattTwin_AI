import { api } from './apiClient';
import { Experiment, ExperimentConfiguration, OptimizationCandidate } from '../types/industrial';
import type { Dashboard } from './telemetryService';

export type NewExperiment = Omit<ExperimentConfiguration, 'id' | 'createdAt'>;

class ExperimentService {
  public getExperiments = () => api.get<Experiment[]>('/experiments');
  public getExperimentById = (id: string) => api.get<Experiment>(`/experiments/${id}`);
  public getCandidates = async (experimentId?: string): Promise<OptimizationCandidate[]> =>
    experimentId ? api.get(`/experiments/${experimentId}/candidates`) : [];
  public createExperiment = (config: NewExperiment) => api.post<Experiment>('/experiments', config);
  /** Runs the whole simulated experiment on the backend (synchronously). */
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
}

export const experimentService = new ExperimentService();

import { api } from './apiClient';

export interface TwinStatus {
  version: string;
  registeredHash: string;
  activeHash: string;
  referenceHash: string;
  isCalibrated: boolean;
  hashMatches: boolean;
}

class DigitalTwinService {
  public getStatus = () => api.get<TwinStatus>('/twin');
  public recalibrate = () => api.post<TwinStatus>('/twin/recalibrate');
  /** Admin-only attack injection (scenario A2). */
  public poison = (factor = 1.4, updateHash = false) =>
    api.post<TwinStatus>('/twin/poison', { factor, updateHash });
}

export const digitalTwinService = new DigitalTwinService();

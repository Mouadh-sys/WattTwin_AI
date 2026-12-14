import { api } from './apiClient';
import { FrameMachine, FrameTrust, MachineId, TelemetrySample, TrustState } from '../types/industrial';

export interface DashboardFrame {
  timeSeconds: number;
  totalPowerKw: number;
  expectedPowerKw: number;
  activeResidualKw: number;
  cumulativeEnergyKwh: number;
  unitsProduced: number;
  defectiveUnits: number;
  instantThroughputUph: number;
  lineState: number;
  speedMps: number | null;
  conveyorPowerKw: number;
  processingPowerKw: number;
  sortingPowerKw: number;
  packagingPowerKw: number;
  machines: Record<MachineId, FrameMachine>;
  trust: FrameTrust | null;
}

export interface Dashboard {
  timeline: DashboardFrame[];
  machineSpecs?: Record<MachineId, { idlePowerKw: number; peakPowerKw: number }>;
  calibration: { isCalibrated: boolean; hashMatches: boolean; version: string };
}

export const toSample = (f: DashboardFrame): TelemetrySample => ({
  timestamp: `${Math.round(f.timeSeconds)}s`,
  timeSeconds: f.timeSeconds,
  totalPowerKw: f.totalPowerKw,
  baselinePowerKw: f.totalPowerKw, // the displayed run is the baseline run
  conveyorPowerKw: f.conveyorPowerKw,
  processingPowerKw: f.processingPowerKw,
  sortingPowerKw: f.sortingPowerKw,
  packagingPowerKw: f.packagingPowerKw,
  cumulativeEnergyKwh: f.cumulativeEnergyKwh,
  baselineEnergyKwh: f.cumulativeEnergyKwh,
  unitsProduced: f.unitsProduced,
  conformingUnits: f.unitsProduced - f.defectiveUnits,
  defectiveUnits: f.defectiveUnits,
  instantThroughputUph: f.instantThroughputUph,
  activeResidualKw: f.activeResidualKw,
  expectedPowerKw: f.expectedPowerKw,
  lineState: f.lineState,
  speedMps: f.speedMps,
  machines: f.machines,
  trust: f.trust,
});

export const worstTrust = (a: TrustState, b: TrustState): TrustState => {
  const o: TrustState[] = ['TRUSTED', 'SUSPECT', 'UNTRUSTED'];
  return o.indexOf(a) >= o.indexOf(b) ? a : b;
};

class TelemetryService {
  public async getTimeline(experimentId?: string): Promise<TelemetrySample[]> {
    if (!experimentId) return [];
    const d = await api.get<Dashboard>(`/experiments/${experimentId}/dashboard`);
    return d.timeline.map(toSample);
  }
}

export const telemetryService = new TelemetryService();

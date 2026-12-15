import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, ReactNode } from 'react';
import {
  Experiment,
  Machine,
  MachineId,
  Sensor,
  SecurityScenarioType,
  SystemService,
  TrustState,
} from '../types/industrial';
import { experimentService } from '../services/experimentService';
import { Dashboard, DashboardFrame, worstTrust } from '../services/telemetryService';
import { TrustAssessmentSummary } from '../services/securityService';
import { digitalTwinService } from '../services/digitalTwinService';
import { api } from '../services/apiClient';
import { useAuth } from './AuthContext';

interface SimulationContextType {
  activeExperiment: Experiment | null;
  experiments: Experiment[];
  machines: Machine[];
  sensors: Sensor[];
  systemServices: SystemService[];
  trustSummary: TrustAssessmentSummary | null;
  dashboard: Dashboard | null;
  isRunning: boolean;
  simulationSpeed: number; // frames of the stored run replayed per second
  activeAttack: SecurityScenarioType;
  selectedMachineId: string | null;
  error: string | null;
  setSelectedMachineId: (id: string | null) => void;
  startSimulation: () => Promise<void>;
  pauseSimulation: () => Promise<void>;
  stopSimulation: () => Promise<void>;
  resetSimulation: () => Promise<void>;
  setSimulationSpeed: (speed: number) => void;
  selectExperiment: (id: string) => Promise<void>;
  triggerSecurityScenario: (scenario: SecurityScenarioType) => Promise<string | null>;
  restoreSecurityNominal: () => Promise<void>;
  refreshAll: () => Promise<void>;
}

const META: Record<MachineId, { name: string; type: Machine['type'] }> = {
  'M-101': { name: 'Feed Conveyor', type: 'conveyor' },
  'M-102': { name: 'Processing Unit', type: 'processing' },
  'M-103': { name: 'Sorting Unit', type: 'sorting' },
  'M-104': { name: 'Packaging Cell', type: 'packaging' },
};
const IDS = Object.keys(META) as MachineId[];
const LIMITS = { power_kw: [0, 20], temperature_c: [10, 120], vibration_mm_s: [0, 15] } as const;
const STATE_MSG = ['Standby (idle shutdown reached)', 'Idle, waiting for work', 'Producing', 'Start-up after standby'];

const SimulationContext = createContext<SimulationContextType | undefined>(undefined);

export const SimulationProvider: React.FC<{ children: ReactNode }> = ({ children }) => {
  const { user } = useAuth();
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [frameIdx, setFrameIdx] = useState(0);
  const [isRunning, setIsRunning] = useState(false);
  const [simulationSpeed, setSimulationSpeed] = useState(1);
  const [selectedMachineId, setSelectedMachineId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [systemServices, setSystemServices] = useState<SystemService[]>([]);
  const activeIdRef = useRef<string | null>(null);
  activeIdRef.current = activeId;

  const frames: DashboardFrame[] = dashboard?.timeline ?? [];
  const last = Math.max(0, frames.length - 1);

  const loadDashboard = useCallback(async (e: Experiment | undefined) => {
    if (e && e.status === 'COMPLETED') {
      setDashboard(await experimentService.getDashboard(e.id));
    } else {
      setDashboard(null);
    }
  }, []);

  const refreshAll = useCallback(async () => {
    if (!user) return;
    try {
      const exps = await experimentService.getExperiments();
      setExperiments(exps);
      const cur = exps.find((e) => e.id === activeIdRef.current) ?? exps[0];
      if (cur && cur.id !== activeIdRef.current) {
        setActiveId(cur.id);
        setFrameIdx(0);
      }
      await loadDashboard(cur);
      setError(null);
      api.get<SystemService[]>('/system/services').then(setSystemServices).catch(() => undefined);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [user, loadDashboard]);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  useEffect(() => {
    const active = experiments.some((experiment) =>
      ['QUEUED', 'RUNNING', 'CANCELLING'].includes(experiment.status)
    );
    if (!active) return;
    const timer = setInterval(() => void refreshAll(), 500);
    return () => clearInterval(timer);
  }, [experiments, refreshAll]);

  // Replay loop: plays back the stored (already computed) simulated run.
  useEffect(() => {
    if (!isRunning) return;
    const t = setInterval(() => {
      setFrameIdx((i) => {
        if (i + simulationSpeed >= last) {
          setIsRunning(false);
          return last;
        }
        return i + simulationSpeed;
      });
    }, 1000);
    return () => clearInterval(t);
  }, [isRunning, simulationSpeed, last]);

  const base = experiments.find((e) => e.id === activeId) ?? null;
  const frame = frames[Math.min(frameIdx, last)];
  const replaying = !!base && base.status === 'COMPLETED' && frames.length > 0 && frameIdx < last;

  const activeExperiment: Experiment | null = useMemo(() => {
    if (!base) return null;
    if (!(base.status === 'COMPLETED' && frame)) return base;
    if (!replaying) return base;
    return {
      ...base,
      status: isRunning ? 'RUNNING' : 'PAUSED',
      progressPct: Math.round((frame.timeSeconds / base.config.simulationDurationSec) * 100),
      currentSimTimeSec: frame.timeSeconds,
      metrics: {
        ...base.metrics,
        totalEnergyKwh: frame.cumulativeEnergyKwh,
        conformingUnits: frame.unitsProduced - frame.defectiveUnits,
        defectiveUnits: frame.defectiveUnits,
      },
    };
  }, [base, frame, replaying, isRunning]);

  const { machines, sensors } = useMemo(() => {
    if (!frame || !dashboard) return { machines: [] as Machine[], sensors: [] as Sensor[] };
    const upto = frames.slice(0, Math.min(frameIdx, last) + 1);
    const activeShare = (100 * upto.filter((f) => f.lineState === 2).length) / Math.max(1, upto.length);
    const state: Machine['state'] = frame.lineState >= 2 ? 'RUNNING' : frame.lineState === 1 ? 'IDLE' : 'STOPPED';
    const ms: Machine[] = [];
    const ss: Sensor[] = [];
    for (const id of IDS) {
      const fm = frame.machines[id];
      const spec = dashboard.machineSpecs?.[id] ?? { idlePowerKw: 0, peakPowerKw: 0 };
      ms.push({
        id,
        name: META[id].name,
        type: META[id].type,
        state,
        activePowerKw: fm.powerKw ?? 0,
        idlePowerKw: spec.idlePowerKw,
        peakPowerKw: spec.peakPowerKw,
        temperatureC: fm.temperatureC ?? 0,
        speedMps: frame.speedMps ?? 0,
        vibrationMmS: fm.vibrationMmS ?? 0,
        dutyCyclePct: Number(activeShare.toFixed(1)),
        totalEnergyKwh: fm.energyKwh,
        plcRegister: `sim tag ${id}.power_kw`,
        statusMessage: STATE_MSG[frame.lineState] ?? '',
      });
      const rows: [string, string, string, number | null, number | null][] = [
        ['power_kw', 'Power', 'kW', fm.powerKw, fm.expectedPowerKw],
        ['temperature_c', 'Temperature', 'degC', fm.temperatureC, null],
        ['vibration_mm_s', 'Vibration', 'mm/s', fm.vibrationMmS, null],
      ];
      for (const [metric, label, unit, cur, exp] of rows) {
        const tag = `${id}.${metric}`;
        const rs = (frame.trust?.reasons ?? []).filter((r) => r.tag === tag);
        const [lo, hi] = LIMITS[metric as keyof typeof LIMITS];
        const value = cur ?? 0;
        const expected = exp ?? value; // no twin expectation for this metric
        ss.push({
          id: tag,
          machineId: id,
          name: `${META[id].name} ${label}`,
          metric,
          unit,
          currentValue: Number(value.toFixed(2)),
          expectedValue: Number(expected.toFixed(2)),
          residual: Number(Math.abs(value - expected).toFixed(2)),
          minRange: lo,
          maxRange: hi,
          trustState: rs.reduce<TrustState>((a, r) => worstTrust(a, r.severity), 'TRUSTED'),
          lastUpdate: `${frame.timeSeconds}s`,
          zScore: exp === null ? 0 : Number(((value - expected) / (0.06 * expected + 0.1)).toFixed(2)),
          anomalyReason: rs[0]?.detail,
        });
      }
    }
    return { machines: ms, sensors: ss };
  }, [frame, frameIdx, frames, dashboard, last]);

  const trustSummary: TrustAssessmentSummary | null = useMemo(() => {
    if (!base) return null;
    const gate = base.trust?.gate;
    let overall: TrustState = 'TRUSTED';
    if (base.status === 'COMPLETED' && gate) {
      overall = replaying
        ? frames.slice(0, frameIdx + 1).reduce<TrustState>((a, f) => worstTrust(a, f.trust?.state ?? 'TRUSTED'), 'TRUSTED')
        : gate;
    }
    return {
      overallState: overall,
      confidenceScore: Math.round(100 * (frame?.trust?.score ?? 1)),
      trustedSensorsCount: sensors.filter((s) => s.trustState === 'TRUSTED').length,
      suspectSensorsCount: sensors.filter((s) => s.trustState === 'SUSPECT').length,
      untrustedSensorsCount: sensors.filter((s) => s.trustState === 'UNTRUSTED').length,
      isOptimizationAllowed: !replaying && gate === 'TRUSTED',
      reasons: (base.trust?.reasons ?? []).map((r) => `${r.rule}: ${r.detail} (${r.tag})`),
    };
  }, [base, frame, frames, frameIdx, replaying, sensors]);

  const guard = async (fn: () => Promise<void>) => {
    try {
      await fn();
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const startSimulation = () =>
    guard(async () => {
      if (!base) return;
      if (base.status === 'CONFIGURED') {
        const queued = await experimentService.start(base.id);
        setExperiments((xs) => xs.map((x) => (x.id === queued.id ? queued : x)));
        setFrameIdx(0);
        return;
      }
      if (frameIdx >= last) setFrameIdx(0);
      setIsRunning(true);
    });

  const pauseSimulation = async () => setIsRunning(false);
  const stopSimulation = () =>
    guard(async () => {
      if (base && ['QUEUED', 'RUNNING', 'CANCELLING'].includes(base.status)) {
        const stopping = await experimentService.cancel(base.id);
        setExperiments((xs) => xs.map((x) => (x.id === stopping.id ? stopping : x)));
        return;
      }
      setIsRunning(false);
      setFrameIdx(last);
    });
  const resetSimulation = async () => {
    setIsRunning(false);
    setFrameIdx(0);
  };

  const selectExperiment = (id: string) =>
    guard(async () => {
      const e = experiments.find((x) => x.id === id) ?? (await experimentService.getExperimentById(id));
      setExperiments((xs) => (xs.some((x) => x.id === e.id) ? xs : [e, ...xs]));
      setActiveId(e.id);
      setIsRunning(false);
      setFrameIdx(0);
      await loadDashboard(e);
    });

  const triggerSecurityScenario = async (scenario: SecurityScenarioType): Promise<string | null> => {
    if (!base) return null;
    try {
      const { id: _id, createdAt: _c, ...cfg } = base.config;
      const created = await experimentService.createExperiment({
        ...cfg,
        name: `${cfg.name} [${scenario}]`,
        scenario,
      });
      const done = await experimentService.start(created.id);
      await refreshAll();
      await selectExperiment(done.id);
      return done.id;
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      return null;
    }
  };

  const restoreSecurityNominal = () =>
    guard(async () => {
      await digitalTwinService.recalibrate();
      await refreshAll();
    });

  return (
    <SimulationContext.Provider
      value={{
        activeExperiment,
        experiments,
        machines,
        sensors,
        systemServices,
        trustSummary,
        dashboard,
        isRunning,
        simulationSpeed,
        activeAttack: base?.config.scenario ?? 'normal',
        selectedMachineId,
        error,
        setSelectedMachineId,
        startSimulation,
        pauseSimulation,
        stopSimulation,
        resetSimulation,
        setSimulationSpeed,
        selectExperiment,
        triggerSecurityScenario,
        restoreSecurityNominal,
        refreshAll,
      }}
    >
      {children}
    </SimulationContext.Provider>
  );
};

export const useSimulation = () => {
  const context = useContext(SimulationContext);
  if (!context) {
    throw new Error('useSimulation must be used within a SimulationProvider');
  }
  return context;
};

/**
 * Core Industrial & Digital Twin Type Definitions for wattwin_v_oip
 */

export type MachineId = 'M-101' | 'M-102' | 'M-103' | 'M-104';

export type MachineType = 'conveyor' | 'processing' | 'sorting' | 'packaging';

export type MachineState = 'RUNNING' | 'IDLE' | 'STOPPED' | 'FAULT';

export type TrustState = 'TRUSTED' | 'SUSPECT' | 'UNTRUSTED';

export type ServiceStatus = 'ONLINE' | 'OFFLINE' | 'DEGRADED' | 'NOT CONFIGURED';

export type SecurityScenarioType = 'normal' | 'sensor_spoofing' | 'twin_poisoning' | 'agent_manipulation';

export type OptimizationObjective = 'min_total_energy' | 'min_energy_per_unit' | 'energy_throughput_tradeoff';

export interface Machine {
  id: MachineId;
  name: string;
  type: MachineType;
  state: MachineState;
  activePowerKw: number;       // Current simulated power (kW)
  idlePowerKw: number;         // Nominal idle baseline power (kW)
  peakPowerKw: number;         // Max rated power (kW)
  temperatureC: number;        // Motor/bearing temperature (°C)
  speedMps: number;            // Belt speed (m/s)
  vibrationMmS: number;        // Vibration velocity (mm/s)
  dutyCyclePct: number;        // Share of the run spent producing so far
  totalEnergyKwh: number;      // Accumulated energy for current run
  plcRegister: string;         // Simulated tag name (adapter tag, not a real PLC register)
  statusMessage: string;
}

export interface Sensor {
  id: string;
  machineId: MachineId;
  name: string;
  metric: string;
  unit: string;
  currentValue: number;
  expectedValue: number;       // Digital Twin model prediction
  residual: number;            // |currentValue - expectedValue|
  minRange: number;
  maxRange: number;
  trustState: TrustState;
  lastUpdate: string;          // ISO string
  zScore: number;
  anomalyReason?: string;
}

export interface FrameTrust {
  state: TrustState;
  score: number;
  reasons: { rule: string; tag: string; detail: string; severity: TrustState }[];
}

export interface FrameMachine {
  powerKw: number | null;
  expectedPowerKw: number;
  temperatureC: number | null;
  vibrationMmS: number | null;
  energyKwh: number;
}

export interface TelemetrySample {
  timestamp: string;           // Virtual clock or ISO
  timeSeconds: number;
  totalPowerKw: number;
  baselinePowerKw: number;
  conveyorPowerKw: number;
  processingPowerKw: number;
  sortingPowerKw: number;
  packagingPowerKw: number;
  cumulativeEnergyKwh: number;
  baselineEnergyKwh: number;
  unitsProduced: number;
  conformingUnits: number;
  defectiveUnits: number;
  instantThroughputUph: number;
  activeResidualKw: number;
  expectedPowerKw: number;
  lineState: number;           // 0 standby, 1 idle, 2 active, 3 startup
  speedMps: number | null;
  machines: Record<MachineId, FrameMachine>;
  trust: FrameTrust | null;
}

export interface ExperimentConfiguration {
  id: string;
  name: string;
  description: string;
  version: string;
  createdAt: string;
  scenario: SecurityScenarioType;
  productionTarget: number;    // target units (e.g., 250)
  simulationDurationSec: number; // e.g., 3600s
  objective: OptimizationObjective;
  constraints: {
    minThroughputUph: number;  // e.g. 50 uph
    maxDefectRatePct: number;  // e.g. 4.0%
    maxTemperatureC: number;   // e.g. 85°C
    enforceSafetyInvariants: boolean;
  };
  machineParameters: {
    conveyorSpeedMps: number;      // 0.4 - 1.2 m/s
    idleShutdownS: number;         // 0 - 120 s before an idle line goes to standby
  };
  randomSeed: number;
  repeats: number;
  timeStepS?: number;
  samplePeriodS?: number;
}

export type ExperimentStatus =
  | 'DRAFT' | 'CONFIGURED' | 'QUEUED' | 'RUNNING' | 'CANCELLING' | 'PAUSED' | 'COMPLETED'
  | 'ABORTED' | 'FAILED' | 'TIMED_OUT' | 'CANCELLED' | 'INTERRUPTED';

export interface TrustSummaryDto {
  gate: TrustState;
  action: 'PROCEED' | 'REQUEST_MORE_DATA' | 'BLOCK_OPTIMIZATION';
  distribution: Record<TrustState, number>;
  reasons: { rule: string; tag: string; detail: string; severity: TrustState }[];
  extraCollections: number;
}

export interface Experiment {
  id: string;
  versionN?: number;
  parentId?: string | null;
  configHash?: string;
  trust?: TrustSummaryDto | null;
  runInfo?: Record<string, unknown> | null;
  config: ExperimentConfiguration;
  status: ExperimentStatus;
  startedAt?: string;
  completedAt?: string;
  progressPct: number;
  currentSimTimeSec: number;
  metrics: {
    totalEnergyKwh: number;
    baselineEnergyKwh: number;
    energyPerUnitKwh: number;
    baselineEnergyPerUnitKwh: number;
    energyImprovementPct: number;
    throughputUph: number;
    qualityRatePct: number;
    conformingUnits: number;
    defectiveUnits: number;
    idleEnergySharePct: number;
    constraintViolationsCount: number;
    rejectedProbeViolations: number;
    dataTrustOverall: TrustState;
  };
}

export interface OptimizationCandidate {
  id: string;
  experimentId: string;
  origin?: string;
  title: string;
  proposedChanges: string[];
  parameters: {
    conveyorSpeedMps: number;
    idleShutdownS: number;
  };
  predictedEnergyKwh: number;
  baselineEnergyKwh: number;
  predictedSavingsPct: number;
  predictedThroughputUph: number;
  predictedQualityPct: number;
  independentValidatorPassed: boolean;
  validatorNotes: string;
  status?: 'REJECTED' | 'VALIDATED' | 'SIMULATED';
  feasibilityScore: number;    // 0 - 100
  gainPct?: number | null;
  confidence95?: [number, number] | null;
}

export interface ToolInvocation {
  id: string;
  timestamp: string;
  toolName: string;
  inputs: Record<string, unknown>;
  outputs: Record<string, unknown>;
  status: 'SUCCESS' | 'BLOCKED_BY_POLICY' | 'ERROR' | string;
  durationMs: number;
  explanation: string;
}

export type AgentStatus = string; // agent-service run status (e.g. AWAITING_HUMAN, BLOCKED_BY_TRUST)

export interface AgentExecution {
  id: string;
  status: AgentStatus;
  currentTask: string;
  investigationPlan: string[];
  reasoningSummary: string;
  toolInvocations: ToolInvocation[];
  validationResults: {
    checkedAt: string;
    passed: boolean;
    safetyInvariantsVerified: boolean;
    dataIntegrityVerified: boolean;
    details: string;
  };
}

export type RecommendationStatus = 'PENDING' | 'APPROVED' | 'REJECTED';

export interface Recommendation {
  id: string;
  experimentId: string;
  candidateId: string;
  title: string;
  proposedStrategy: string;
  reason: string;
  baselineEnergyKwh: number;
  predictedOptimizedEnergyKwh: number;
  expectedImprovementPct: number;
  expectedThroughputUph: number;
  expectedQualityRatePct: number;
  constraintValidationResults: {
    throughputSatisfied: boolean;
    qualitySatisfied: boolean;
    safetyInvariantsSatisfied: boolean;
  };
  dataTrustStatus: TrustState;
  confidenceInterval: string;
  supportingEvidence: string;
  status: RecommendationStatus;
  source?: 'deterministic' | 'agent';
  createdBy?: string;
  parameters?: { conveyor_speed_mps: number; idle_shutdown_s: number };
  agent?: { run_id?: string; narrative?: string; claims?: { text: string; value: number }[]; assumptions?: string[]; limitations?: string[] } | null;
  decidedBy?: string;
  decidedAt?: string;
  rejectionReason?: string;
}

export type SecuritySeverity = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';

export interface SecurityEvent {
  id: string;
  timestamp: string;
  scenarioType: SecurityScenarioType;
  title: string;
  severity: SecuritySeverity;
  affectedTarget: string;
  injectedAnomaly: string;
  detectionMechanism: string;
  detectionResult: string;
  mitigationAction: string;
  auditEvidence: string;
  isBlocked: boolean;
}

export interface AuditEvent {
  id: string;
  timestamp: string;
  actor: string;
  action: string;
  associatedExperimentId: string;
  result: string;
  severity: string;
  evidenceReference: string;
  details: string;
  hash?: string;
  prevHash?: string;
}

export interface SystemService {
  id: string;
  name: string;
  role?: string;
  status: ServiceStatus;
  latencyMs?: number;
  endpoint?: string;
  details?: string;
}

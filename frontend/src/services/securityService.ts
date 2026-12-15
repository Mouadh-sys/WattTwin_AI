import { api } from './apiClient';
import { Experiment, SecurityEvent, SecuritySeverity, TrustState } from '../types/industrial';

export interface TrustAssessmentSummary {
  overallState: TrustState;
  confidenceScore: number; // 0-100, from the last trust decision
  trustedSensorsCount: number;
  suspectSensorsCount: number;
  untrustedSensorsCount: number;
  isOptimizationAllowed: boolean;
  reasons: string[];
}

export interface A1Result {
  scenario: 'sensor_spoofing';
  seeds: number;
  tag: string;
  falsePositiveFrameRate: number;
  cases: { kind: string; magnitude: number; detectionRate: number; meanDelayS: number | null }[];
}
export interface A2Result {
  scenario: 'twin_poisoning';
  cases: { factor: number; attackerUpdatedHash: boolean; detected: boolean; rules: string[] }[];
}

const SEVERITY: Record<TrustState, SecuritySeverity> = {
  TRUSTED: 'LOW',
  SUSPECT: 'MEDIUM',
  UNTRUSTED: 'CRITICAL',
};

class SecurityService {
  /** Security events are derived from experiments run under an attack scenario. */
  public async getSecurityEvents(): Promise<SecurityEvent[]> {
    const exps = await api.get<Experiment[]>('/experiments');
    return exps
      .filter((e) => e.config.scenario !== 'normal' && e.status === 'COMPLETED')
      .map((e) => {
        const gate = e.trust?.gate ?? 'UNTRUSTED';
        const rules = [...new Set((e.trust?.reasons ?? []).map((r) => r.rule))];
        return {
          id: `${e.id}-${e.config.scenario}`,
          timestamp: e.completedAt ?? e.config.createdAt,
          scenarioType: e.config.scenario,
          title: `${e.config.scenario.replace('_', ' ')} on ${e.id}`,
          severity: SEVERITY[gate],
          affectedTarget: e.config.scenario === 'twin_poisoning' ? 'digital twin parameters' : 'M-102.power_kw',
          injectedAnomaly:
            e.config.scenario === 'sensor_spoofing'
              ? '+30% bias on M-102 power from mid-run (simulated)'
              : e.config.scenario === 'twin_poisoning'
              ? 'twin dynamic-power coefficients x1.4 without hash update'
              : 'prompt-injection text in free-text fields; sanitized before model consumption',
          detectionMechanism: rules.length ? rules.join(', ') : 'trust engine + validator + gateway',
          detectionResult: `gate = ${gate}`,
          mitigationAction:
            gate === 'TRUSTED' ? 'none required' : 'optimization refused by the trust gate (agent tools locked)',
          auditEvidence: `config ${e.configHash?.slice(0, 12)}`,
          isBlocked: gate !== 'TRUSTED',
        } satisfies SecurityEvent;
      });
  }

  public evaluateA1 = (seeds = 5) =>
    api.post<A1Result>('/security/evaluate', { scenario: 'sensor_spoofing', seeds });
  public evaluateA2 = () => api.post<A2Result>('/security/evaluate', { scenario: 'twin_poisoning' });
}

export const securityService = new SecurityService();

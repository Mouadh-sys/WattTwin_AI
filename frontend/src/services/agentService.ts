import { api } from './apiClient';
import { ToolInvocation } from '../types/industrial';

export interface AgentRun {
  run_id: string;
  experiment_id: string;
  task: string;
  llm: string;
  status: string;
  outcome?: Record<string, unknown> | null;
  created_at?: string;
  [k: string]: unknown;
}

export interface AgentToolCall {
  call_id: string;
  tool: string;
  status: string;
  args: Record<string, unknown>;
  data?: unknown;
  reason_code?: string | null;
  duration_ms?: number;
  ts?: string;
  [k: string]: unknown;
}

export interface AgentToolInfo {
  name: string;
  description: string;
  access: string;
  max_calls: number;
  requires_open_gate: boolean;
}

const TERMINAL = new Set([
  'AWAITING_HUMAN', 'COMPLETED_WITH_FINDINGS', 'BLOCKED_BY_TRUST', 'FAILED', 'INCOMPLETE',
  'TIMEOUT', 'LLM_ERROR', 'TOKEN_BUDGET_EXCEEDED', 'ABORTED_POLICY_ABUSE',
]);

export const toInvocation = (c: AgentToolCall): ToolInvocation => ({
  id: c.call_id,
  timestamp: c.ts ?? '',
  toolName: c.tool,
  inputs: c.args ?? {},
  outputs: (c.data as Record<string, unknown>) ?? { reason: c.reason_code },
  status: c.status === 'ok' ? 'SUCCESS' : 'BLOCKED_BY_POLICY',
  durationMs: c.duration_ms ?? 0,
  explanation: c.reason_code ? `denied: ${c.reason_code}` : '',
});

class AgentService {
  public tools = () => api.get<AgentToolInfo[]>('/agent/tools');
  public runs = () => api.get<AgentRun[]>('/agent/runs');
  public toolCalls = (runId: string) => api.get<AgentToolCall[]>(`/agent/runs/${runId}/tool-calls`);

  /** Starts a run in the agent microservice and polls until it reaches a terminal state. */
  public async run(
    experimentId: string,
    task: 'optimize' | 'investigate',
    llm: string,
    onUpdate?: (r: AgentRun) => void
  ): Promise<{ run: AgentRun; calls: AgentToolCall[] }> {
    let run = await api.post<AgentRun>('/agent/runs', { experimentId, task, llm });
    for (let i = 0; i < 600 && !TERMINAL.has(run.status); i++) {
      await new Promise((r) => setTimeout(r, 1000));
      run = await api.get<AgentRun>(`/agent/runs/${run.run_id}`);
      onUpdate?.(run);
    }
    return { run, calls: await this.toolCalls(run.run_id) };
  }
}

export const agentService = new AgentService();

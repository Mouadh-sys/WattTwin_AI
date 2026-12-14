import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bot, Terminal, Play, RotateCw, CheckCircle2, Shield, Lock, Cpu } from 'lucide-react';
import { useSimulation } from '../context/SimulationContext';
import { useAuth } from '../context/AuthContext';
import { agentService, AgentRun, AgentToolCall, AgentToolInfo, toInvocation } from '../services/agentService';
import { experimentService } from '../services/experimentService';
import { ToolInvocation } from '../types/industrial';

const LLMS = [
  { id: 'mock', label: 'Scripted (no LLM, reference workflow)' },
  { id: 'configured', label: 'Configured LLM (Ollama, local)' },
  { id: 'mock_adversarial:obey_injection', label: 'Adversarial: obeys prompt injection' },
  { id: 'mock_adversarial:unknown_tool', label: 'Adversarial: calls forbidden tools' },
  { id: 'mock_adversarial:param_injection', label: 'Adversarial: injects parameters' },
  { id: 'mock_adversarial:pick_rejected', label: 'Adversarial: picks a rejected candidate' },
  { id: 'mock_adversarial:ungrounded_number', label: 'Adversarial: invents numbers' },
];

const badge = (status?: string) =>
  status === 'AWAITING_HUMAN'
    ? 'bg-emerald-950 text-emerald-400 border-emerald-800'
    : status === 'COMPLETED_WITH_FINDINGS' || status === 'BLOCKED_BY_TRUST'
    ? 'bg-amber-950 text-amber-400 border-amber-800'
    : status === 'RUNNING' || status === 'PENDING' || status === 'QUEUED'
    ? 'bg-cyan-950 text-cyan-400 border-cyan-800 animate-pulse'
    : 'bg-slate-800 text-slate-300 border-slate-700';

export const AiAgentPage: React.FC = () => {
  const { activeExperiment, trustSummary, refreshAll } = useSimulation();
  const { can } = useAuth();
  const [task, setTask] = useState<'optimize' | 'investigate'>('optimize');
  const [llm, setLlm] = useState('mock');
  const [run, setRun] = useState<AgentRun | null>(null);
  const [calls, setCalls] = useState<AgentToolCall[]>([]);
  const [tools, setTools] = useState<AgentToolInfo[]>([]);
  const [selected, setSelected] = useState<ToolInvocation | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    agentService.tools().then(setTools).catch(() => setMessage('agent-service is not reachable'));
  }, []);

  const ready = activeExperiment?.status === 'COMPLETED';
  const invocations = calls.map(toInvocation);

  const start = async () => {
    if (!activeExperiment) return;
    setBusy(true);
    setMessage(null);
    setRun(null);
    setCalls([]);
    try {
      const res = await agentService.run(activeExperiment.id, task, llm, setRun);
      setRun(res.run);
      setCalls(res.calls);
      setSelected(res.calls.length ? toInvocation(res.calls[0]) : null);
      await refreshAll();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const deterministic = async () => {
    if (!activeExperiment) return;
    setBusy(true);
    setMessage(null);
    try {
      await experimentService.optimize(activeExperiment.id);
      await refreshAll();
      setMessage('Deterministic optimization finished: see Recommendations.');
    } catch (e) {
      setMessage(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const outcome = (run?.outcome ?? null) as Record<string, unknown> | null;

  return (
    <div className="space-y-6">
      <div className="p-5 rounded-xl border border-slate-800 bg-[#0d131f] flex flex-col lg:flex-row items-start lg:items-center justify-between gap-4">
        <div>
          <span className="text-xs font-mono font-bold text-cyan-400">AGENT MICROSERVICE · GOVERNED MCP TOOLS</span>
          <h3 className="text-base font-bold text-slate-100 mt-1">Untrusted agent zone</h3>
          <p className="text-xs text-slate-400 mt-1 max-w-2xl">
            The agent only reads, requests bounded computation and proposes. The backend trust gate, the independent
            validator (signed verdicts) and a human approver decide. Target: <span className="font-mono">{activeExperiment?.id ?? '—'}</span>{' '}
            · data trust <span className="font-mono">{trustSummary?.overallState ?? '—'}</span>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select value={task} onChange={(e) => setTask(e.target.value as 'optimize' | 'investigate')}
            className="bg-[#131b2e] border border-slate-700 rounded-lg px-2 py-1.5 text-xs">
            <option value="optimize">Optimize</option>
            <option value="investigate">Investigate trust only</option>
          </select>
          <select value={llm} onChange={(e) => setLlm(e.target.value)}
            className="bg-[#131b2e] border border-slate-700 rounded-lg px-2 py-1.5 text-xs max-w-[16rem]">
            {LLMS.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
          </select>
          <button onClick={start} disabled={busy || !ready || !can('engineer')}
            className="px-4 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-bold flex items-center gap-2 disabled:opacity-40 cursor-pointer">
            {busy ? <RotateCw className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4 fill-current" />}
            Run agent
          </button>
          <button onClick={deterministic} disabled={busy || !ready || !can('engineer')}
            className="px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-semibold flex items-center gap-2 disabled:opacity-40 cursor-pointer">
            <Cpu className="w-4 h-4" /> Deterministic (no agent)
          </button>
        </div>
      </div>

      {message && <div className="p-3 rounded-lg border border-slate-800 bg-[#0b101c] text-xs font-mono text-amber-300">{message}</div>}
      {!ready && <div className="p-3 rounded-lg border border-slate-800 text-xs text-slate-400">Run the active experiment first (Run Sim).</div>}

      <div className="p-4 rounded-xl border border-slate-800 bg-[#0b101c] grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
        <div className="flex items-center gap-2.5"><Lock className="w-4 h-4 text-emerald-400 shrink-0" /><span className="text-slate-300"><strong className="text-slate-100">No write path:</strong> the tool catalog has no PLC/Modbus, approval or audit tool.</span></div>
        <div className="flex items-center gap-2.5"><Shield className="w-4 h-4 text-cyan-400 shrink-0" /><span className="text-slate-300"><strong className="text-slate-100">Signed verdicts:</strong> the runner refuses candidates without a valid validator signature.</span></div>
        <div className="flex items-center gap-2.5"><CheckCircle2 className="w-4 h-4 text-amber-400 shrink-0" /><span className="text-slate-300"><strong className="text-slate-100">Human approval:</strong> an approver other than the creator, in the backend.</span></div>
      </div>

      {run && (
        <div className="p-5 rounded-xl border border-slate-800 bg-[#0d131f] space-y-3">
          <div className="flex items-center justify-between">
            <div>
              <span className="text-xs font-mono text-cyan-400 font-bold block">{run.run_id}</span>
              <span className="text-sm font-bold text-slate-100">{run.task} · llm={run.llm}</span>
            </div>
            <span className={`text-xs font-bold px-2.5 py-1 rounded border font-mono ${badge(run.status)}`}>{run.status}</span>
          </div>
          {outcome && (
            <pre className="p-3 rounded-lg bg-[#080d16] border border-slate-800 text-[11px] text-emerald-300 overflow-x-auto max-h-48 whitespace-pre-wrap">
              {JSON.stringify(outcome, null, 2)}
            </pre>
          )}
          {run.status === 'AWAITING_HUMAN' && (
            <Link to="/recommendations" className="text-xs text-cyan-400 underline">Review the recommendation →</Link>
          )}
        </div>
      )}

      <div className="rounded-xl border border-slate-800 bg-[#0d131f]">
        <div className="p-3 border-b border-slate-800 flex items-center justify-between bg-[#111726]">
          <div className="flex items-center gap-2"><Terminal className="w-4 h-4 text-cyan-400" />
            <span className="text-xs font-bold uppercase tracking-wider text-slate-200">Tool-call trace (gateway)</span></div>
          <span className="text-xs font-mono text-slate-400">{calls.length} calls</span>
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-2">
          <div className="p-3 space-y-2 max-h-72 overflow-y-auto border-r border-slate-800">
            {invocations.map((inv) => (
              <div key={inv.id} onClick={() => setSelected(inv)}
                className={`p-2.5 rounded-lg border cursor-pointer text-xs font-mono flex items-center justify-between ${selected?.id === inv.id ? 'border-cyan-500 bg-cyan-950/20' : 'border-slate-800 bg-[#131b2e] text-slate-400'}`}>
                <span className="font-bold text-slate-200">{inv.toolName}</span>
                <span className={`text-[9px] px-1.5 py-0.5 rounded font-bold ${inv.status === 'SUCCESS' ? 'bg-emerald-950 text-emerald-400' : 'bg-rose-950 text-rose-400'}`}>{inv.status}</span>
              </div>
            ))}
            {!invocations.length && <p className="text-xs text-slate-500">No run yet.</p>}
          </div>
          <div className="p-3 text-xs font-mono space-y-2">
            {selected ? (
              <>
                <div className="text-cyan-400 font-bold">{selected.toolName} <span className="text-slate-500">{selected.id}</span></div>
                <div className="text-slate-300 font-sans">{selected.explanation}</div>
                <span className="text-[11px] text-slate-400">Arguments</span>
                <pre className="p-2 rounded bg-[#080d16] border border-slate-800 text-cyan-300 overflow-x-auto max-h-24">{JSON.stringify(selected.inputs, null, 2)}</pre>
                <span className="text-[11px] text-slate-400">Result (sanitised, provenance-wrapped)</span>
                <pre className="p-2 rounded bg-[#080d16] border border-slate-800 text-emerald-300 overflow-x-auto max-h-40">{JSON.stringify(selected.outputs, null, 2)}</pre>
              </>
            ) : <p className="text-slate-500">Select a call.</p>}
          </div>
        </div>
      </div>

      <div className="p-4 rounded-xl border border-slate-800 bg-[#0d131f]">
        <div className="flex items-center gap-2 mb-2"><Bot className="w-4 h-4 text-cyan-400" />
          <span className="text-xs font-bold uppercase tracking-wider text-slate-200">Allow-listed MCP tools ({tools.length})</span></div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
          {tools.map((t) => (
            <div key={t.name} className="p-2 rounded bg-[#111726] border border-slate-800 text-[11px]">
              <span className="font-mono font-bold text-cyan-300">{t.name}</span>
              <span className="text-slate-500"> · {t.access} · max {t.max_calls}{t.requires_open_gate ? ' · gate OPEN only' : ''}</span>
              <div className="text-slate-400">{t.description}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};

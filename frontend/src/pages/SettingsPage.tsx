import React, { useEffect, useState } from 'react';
import { Settings, Shield, Server, Lock } from 'lucide-react';
import { api } from '../services/apiClient';
import { useAuth } from '../context/AuthContext';

interface Svc { id: string; name: string; status: string; details?: string; endpoint?: string }

const POLICY: [string, string][] = [
  ['Residual alarm', 'persistent twin residual: |z| > 3 for 3 consecutive frames (per-phase expected power)'],
  ['Temperature consistency', 'lagged model: SUSPECT > 12 °C, UNTRUSTED > 20 °C'],
  ['Gate', 'worst of the last 3 decisions, combined with twin integrity (hash + drift vs reference)'],
  ['Extra collection', 'max 2, only for non-UNTRUSTED data'],
  ['Optimizer variables', 'conveyor_speed_mps 0.4–1.2, idle_shutdown_s 0–120'],
  ['Validator', 'independent conservative constants; Ed25519-signed verdicts bound to candidate, setpoints and config hash'],
  ['Approval', 'approver role only; the creator of a recommendation can never approve it'],
];

export const SettingsPage: React.FC = () => {
  const [svcs, setSvcs] = useState<Svc[]>([]);
  const { user } = useAuth();
  useEffect(() => { api.get<Svc[]>('/system/services').then(setSvcs).catch(() => setSvcs([])); }, []);
  return (
    <div className="space-y-6">
      <div className="p-5 rounded-xl border border-slate-800 bg-[#0d131f]">
        <span className="text-xs font-mono font-bold text-cyan-400 flex items-center gap-2"><Settings className="w-4 h-4" />SYSTEM · READ-ONLY</span>
        <h3 className="text-base font-bold text-slate-100 mt-1">Platform status and enforced policy</h3>
        <p className="text-xs text-slate-400 mt-1">Thresholds are fixed in the backend (not editable from the UI by design). Signed in as {user?.name} ({user?.role}).</p>
      </div>
      <div className="p-5 rounded-xl border border-slate-800 bg-[#0d131f]">
        <div className="flex items-center gap-2 mb-3"><Server className="w-4 h-4 text-cyan-400" /><span className="text-xs font-bold uppercase tracking-wider text-slate-200">Services</span></div>
        <div className="space-y-2">
          {svcs.map((s) => (
            <div key={s.id} className="p-3 rounded-lg bg-[#111726] border border-slate-800 text-xs">
              <div className="flex justify-between"><span className="font-bold text-slate-100">{s.name}</span>
                <span className={`font-mono font-bold ${s.status === 'ONLINE' ? 'text-emerald-400' : 'text-amber-400'}`}>{s.status}</span></div>
              {(s.details || s.endpoint) && <div className="text-slate-400 mt-1">{s.endpoint} {s.details}</div>}
            </div>
          ))}
          {!svcs.length && <p className="text-xs text-slate-500">No data.</p>}
        </div>
      </div>
      <div className="p-5 rounded-xl border border-slate-800 bg-[#0d131f]">
        <div className="flex items-center gap-2 mb-3"><Shield className="w-4 h-4 text-cyan-400" /><span className="text-xs font-bold uppercase tracking-wider text-slate-200">Trust and validation policy</span></div>
        <dl className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
          {POLICY.map(([k, v]) => (<div key={k} className="p-3 rounded-lg bg-[#111726] border border-slate-800"><dt className="font-bold text-slate-100">{k}</dt><dd className="text-slate-400 mt-0.5">{v}</dd></div>))}
        </dl>
      </div>
      <div className="p-4 rounded-xl border border-slate-800 bg-[#0b101c] flex items-center gap-2.5 text-xs text-slate-300">
        <Lock className="w-4 h-4 text-emerald-400 shrink-0" />The agent has no PLC/Modbus, approval, audit or threshold tool. All outputs are SIMULATED estimates.
      </div>
    </div>
  );
};

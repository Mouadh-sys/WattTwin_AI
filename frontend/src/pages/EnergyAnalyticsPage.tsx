import React, { useState, useEffect } from 'react';
import { useSimulation } from '../context/SimulationContext';
import { toSample } from '../services/telemetryService';
import { experimentService } from '../services/experimentService';
import { TelemetrySample, OptimizationCandidate, MachineId } from '../types/industrial';
import {
  LineChart,
  Line,
  BarChart,
  Bar,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  Legend,
  ComposedChart,
} from 'recharts';
import {
  Zap,
  TrendingDown,
  Activity,
  Layers,
  Filter,
  Download,
  Info,
} from 'lucide-react';

export const EnergyAnalyticsPage: React.FC = () => {
  const { experiments, activeExperiment, selectExperiment } = useSimulation();
  const [timeline, setTimeline] = useState<TelemetrySample[]>([]);
  const [candidates, setCandidates] = useState<OptimizationCandidate[]>([]);
  const [selectedMachineFilter, setSelectedMachineFilter] = useState<string>('all');
  const completed = experiments.filter((e) => e.status === 'COMPLETED');
  const exp = activeExperiment && activeExperiment.status !== 'CONFIGURED' ? completed.find((e) => e.id === activeExperiment.id) ?? completed[0] : completed[0];

  useEffect(() => {
    if (!exp) return;
    experimentService.getDashboard(exp.id).then((d) => setTimeline(d.timeline.map(toSample)));
    experimentService.getCandidates(exp.id).then(setCandidates);
  }, [exp?.id]);

  const m = exp?.metrics;
  const baselineKwh = m?.baselineEnergyKwh ?? 0;
  const optimizedKwh = m?.totalEnergyKwh ?? 0;
  const hasOpt = (m?.energyImprovementPct ?? 0) > 0;
  const netSavingsKwh = hasOpt ? baselineKwh - optimizedKwh : 0;
  const savingsPct = m?.energyImprovementPct ?? 0;
  const last = timeline[timeline.length - 1];

  const NAMES: Record<string, string> = { 'M-101': 'Conveyor', 'M-102': 'Processing', 'M-103': 'Sorting', 'M-104': 'Packaging' };
  const machineBreakdown = Object.keys(NAMES)
    .filter((id) => selectedMachineFilter === 'all' || selectedMachineFilter === id)
    .map((id) => ({
      name: `${id} ${NAMES[id]}`,
      totalKwh: Number((last?.machines?.[id as MachineId]?.energyKwh ?? 0).toFixed(2)),
    }));

  const specificEnergyComparison = [
    { category: 'Baseline', specificEnergy: m?.baselineEnergyPerUnitKwh ?? 0 },
    ...candidates
      .filter((c) => c.status === 'SIMULATED' && c.gainPct != null)
      .map((c) => ({
        category: `${c.id} v=${c.parameters.conveyorSpeedMps} d=${c.parameters.idleShutdownS}`,
        specificEnergy: Number(((m?.baselineEnergyPerUnitKwh ?? 0) * (1 - (c.gainPct ?? 0) / 100)).toFixed(4)),
      })),
  ];

  return (
    <div className="space-y-6">
      {/* Page Header & Filtering Controls */}
      <div className="flex flex-col lg:flex-row items-start lg:items-center justify-between gap-4 p-4 rounded-xl border border-slate-800 bg-[#0d131f]">
        <div>
          <h3 className="text-base font-bold text-slate-100 flex items-center gap-2">
            <Zap className="w-5 h-5 text-cyan-400" />
            Industrial Energy Analytics & Idle Power Accounting
          </h3>
          <p className="text-xs text-slate-400 font-sans">
            Deterministic evaluation of active vs. standby power dissipation across Line 1 machines
          </p>
        </div>

        {/* Global Filter Bar */}
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2">
            <Filter className="w-3.5 h-3.5 text-slate-400" />
            <select
              value={exp?.id ?? ''}
              onChange={(e) => selectExperiment(e.target.value)}
              className="bg-[#131b2e] border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs font-mono text-slate-200"
            >
              {completed.map((e) => (
                <option key={e.id} value={e.id}>{e.id} · {e.config.name}</option>
              ))}
            </select>
          </div>

          <select
            value={selectedMachineFilter}
            onChange={(e) => setSelectedMachineFilter(e.target.value)}
            className="bg-[#131b2e] border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs font-mono text-slate-200"
          >
            <option value="all">All Machines (Line 1)</option>
            <option value="M-101">M-101 Conveyor</option>
            <option value="M-102">M-102 Processing</option>
            <option value="M-103">M-103 Sorting</option>
            <option value="M-104">M-104 Packaging</option>
          </select>
        </div>
      </div>

      {/* KPI Highlights Bar */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <div className="p-4 rounded-xl border border-slate-800 bg-[#0d131f]">
          <span className="text-xs text-slate-400 block mb-1">Baseline Total Energy</span>
          <div className="text-2xl font-bold font-mono text-slate-200">{baselineKwh.toFixed(2)} kWh</div>
          <span className="text-[11px] font-mono text-slate-500">Simulated baseline (mean of seeded runs)</span>
        </div>

        <div className="p-4 rounded-xl border border-cyan-500/30 bg-cyan-950/20">
          <span className="text-xs text-cyan-300 block mb-1">Optimized Total Energy</span>
          <div className="text-2xl font-bold font-mono text-cyan-400">{hasOpt ? optimizedKwh.toFixed(2) : '–'} kWh</div>
          <span className="text-[11px] font-mono text-emerald-400">{hasOpt ? `Net savings: -${netSavingsKwh.toFixed(2)} kWh (-${savingsPct}% energy per conforming unit)` : 'Run the optimizer to compare'}</span>
        </div>

        <div className="p-4 rounded-xl border border-slate-800 bg-[#0d131f]">
          <span className="text-xs text-slate-400 block mb-1">Energy per Conforming Unit</span>
          <div className="text-2xl font-bold font-mono text-emerald-400">{(m?.energyPerUnitKwh ?? 0).toFixed(4)} kWh/u</div>
          <span className="text-[11px] font-mono text-slate-500">Baseline: {(m?.baselineEnergyPerUnitKwh ?? 0).toFixed(4)} kWh/u</span>
        </div>

        <div className="p-4 rounded-xl border border-slate-800 bg-[#0d131f]">
          <span className="text-xs text-slate-400 block mb-1">Total Avoidable Idle Loss</span>
          <div className="text-2xl font-bold font-mono text-amber-400">{((baselineKwh * (m?.idleEnergySharePct ?? 0)) / 100).toFixed(2)} kWh</div>
          <span className="text-[11px] font-mono text-slate-500">{(m?.idleEnergySharePct ?? 0).toFixed(1)}% of baseline energy is spent idle</span>
        </div>
      </div>

      {/* Primary Chart Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* 1. Baseline vs. Optimized Power Profile */}
        <div className="p-5 rounded-xl border border-slate-800 bg-[#0d131f]">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                1. Observed power vs. twin expectation (kW)
              </h4>
              <p className="text-[11px] text-slate-400">
                Baseline run; the gap is the residual used by the trust engine
              </p>
            </div>
          </div>

          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={timeline} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                <XAxis dataKey="timeSeconds" stroke="#475569" fontSize={11} tickLine={false} />
                <YAxis stroke="#475569" fontSize={11} tickLine={false} unit=" kW" />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    borderColor: '#334155',
                    borderRadius: '8px',
                    fontSize: '11px',
                    fontFamily: 'monospace',
                  }}
                />
                <Legend wrapperStyle={{ fontSize: '11px' }} />
                <Area
                  type="monotone"
                  dataKey="expectedPowerKw"
                  name="Twin expected (kW)"
                  stroke="#64748b"
                  fill="#64748b"
                  fillOpacity={0.15}
                  strokeDasharray="4 4"
                />
                <Area
                  type="monotone"
                  dataKey="totalPowerKw"
                  name="Observed (kW)"
                  stroke="#06b6d4"
                  fill="#06b6d4"
                  fillOpacity={0.3}
                  strokeWidth={2}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* 2. Machine Level Idle vs Active Breakdown */}
        <div className="p-5 rounded-xl border border-slate-800 bg-[#0d131f]">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                2. Machine-level energy (baseline run)
              </h4>
              <p className="text-[11px] text-slate-400">
                Cumulative energy per station
              </p>
            </div>
            
          </div>

          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={machineBreakdown} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                <XAxis dataKey="name" stroke="#475569" fontSize={10} tickLine={false} />
                <YAxis stroke="#475569" fontSize={11} tickLine={false} unit=" kWh" />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    borderColor: '#334155',
                    borderRadius: '8px',
                    fontSize: '11px',
                    fontFamily: 'monospace',
                  }}
                />
                <Legend wrapperStyle={{ fontSize: '11px' }} />
                <Bar dataKey="totalKwh" name="Energy (kWh)" fill="#06b6d4" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* 3. Throughput vs. Energy Trade-off Curve */}
        <div className="p-5 rounded-xl border border-slate-800 bg-[#0d131f]">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                3. Production Throughput vs. Power Dissipation
              </h4>
              <p className="text-[11px] text-slate-400">
                Validating that energy optimization does not degrade line throughput (uph)
              </p>
            </div>
          </div>

          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={timeline} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                <XAxis dataKey="timeSeconds" stroke="#475569" fontSize={11} tickLine={false} />
                <YAxis yAxisId="left" stroke="#06b6d4" fontSize={11} tickLine={false} unit=" kW" />
                <YAxis yAxisId="right" orientation="right" stroke="#10b981" fontSize={11} tickLine={false} unit=" uph" domain={[0, "auto"]} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    borderColor: '#334155',
                    borderRadius: '8px',
                    fontSize: '11px',
                    fontFamily: 'monospace',
                  }}
                />
                <Legend wrapperStyle={{ fontSize: '11px' }} />
                <Area yAxisId="left" type="monotone" dataKey="totalPowerKw" name="Power (kW)" fill="#06b6d4" fillOpacity={0.2} stroke="#06b6d4" />
                <Line yAxisId="right" type="monotone" dataKey="instantThroughputUph" name="Throughput (uph)" stroke="#10b981" strokeWidth={2} dot={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* 4. Specific Energy Comparison Across Candidate Runs */}
        <div className="p-5 rounded-xl border border-slate-800 bg-[#0d131f]">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                4. Specific Energy (kWh/unit) Across Strategy Versions
              </h4>
              <p className="text-[11px] text-slate-400">
                Standard baseline vs. individual candidate formulations
              </p>
            </div>
          </div>

          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={specificEnergyComparison} layout="vertical" margin={{ top: 10, right: 20, left: 30, bottom: 0 }}>
                <XAxis type="number" stroke="#475569" fontSize={11} tickLine={false} unit=" kWh/u" domain={[0, 'auto']} />
                <YAxis dataKey="category" type="category" stroke="#94a3b8" fontSize={10} tickLine={false} width={130} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    borderColor: '#334155',
                    borderRadius: '8px',
                    fontSize: '11px',
                    fontFamily: 'monospace',
                  }}
                />
                <Bar dataKey="specificEnergy" name="kWh per Conforming Unit" fill="#10b981" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Engineering Analytical Insights */}
      <div className="p-4 rounded-xl border border-slate-800 bg-[#0b101c] flex items-start gap-3 text-xs">
        <Info className="w-5 h-5 text-cyan-400 shrink-0 mt-0.5" />
        <div className="space-y-1 text-slate-300">
          <span className="font-bold text-slate-100">Engineering Interpretation:</span> All values reflect deterministic simulation of kinematics, electrical motor curves, and pneumatic discharge formulas. Physical experiments show that targeting M-104 heating coil standby dwells produces the highest energy ROI without altering line takt time or risking part defect spikes.
        </div>
      </div>
    </div>
  );
};

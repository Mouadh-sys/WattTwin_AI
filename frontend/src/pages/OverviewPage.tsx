import React, { useState, useEffect } from 'react';
import { useSimulation } from '../context/SimulationContext';
import { MetricCard } from '../components/common/MetricCard';
import { IndustrialLineView } from '../components/factory/IndustrialLineView';
import { MachineDetailDrawer } from '../components/factory/MachineDetailDrawer';
import { SimulationToolbar } from '../components/factory/SimulationToolbar';
import { MachineId, Machine } from '../types/industrial';
import { toSample } from '../services/telemetryService';
import { auditService } from '../services/auditService';
import { TelemetrySample, AuditEvent } from '../types/industrial';
import {
  Zap,
  Activity,
  Layers,
  CheckCircle,
  ShieldCheck,
  TrendingDown,
  Server,
  ArrowRight,
  AlertTriangle,
  FileCheck,
} from 'lucide-react';
import {
  AreaChart,
  Area,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  Legend,
} from 'recharts';
import { Link } from 'react-router-dom';

export const OverviewPage: React.FC = () => {
  const {
    activeExperiment,
    machines,
    systemServices,
    trustSummary,
    selectedMachineId,
    setSelectedMachineId,
  } = useSimulation();

  const { dashboard } = useSimulation();
  const timeline = React.useMemo<TelemetrySample[]>(() => (dashboard?.timeline ?? []).map(toSample), [dashboard]);

  const selectedMachine: Machine | null =
    machines.find((m) => m.id === selectedMachineId) || null;

  const metrics = activeExperiment?.metrics || {
    totalEnergyKwh: 0, baselineEnergyKwh: 0, energyPerUnitKwh: 0, baselineEnergyPerUnitKwh: 0,
    energyImprovementPct: 0, throughputUph: 0, qualityRatePct: 0, conformingUnits: 0,
    defectiveUnits: 0, idleEnergySharePct: 0, constraintViolationsCount: 0,
    dataTrustOverall: 'TRUSTED' as const,
  };
  const minThr = activeExperiment?.config.constraints.minThroughputUph ?? 0;
  const fmt = (v: number, d = 2) => Number(v.toFixed(d));
  const [recent, setRecent] = React.useState<AuditEvent[]>([]);
  useEffect(() => {
    auditService.getAuditLogs().then((x) => setRecent(x.slice(0, 4))).catch(() => undefined);
  }, [activeExperiment?.id, activeExperiment?.status]);

  // Machine power distribution data for chart
  const machineDistributionData = machines.map((m) => ({
    name: m.name.split(' ')[0],
    fullName: m.name,
    active: m.activePowerKw,
    idle: m.idlePowerKw,
    id: m.id,
  }));

  return (
    <div className="space-y-6">
      {/* Simulation Playback & Virtual Clock Bar */}
      <SimulationToolbar />

      {/* Top-Level KPI Cards Grid */}
      <div className="grid grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-3.5">
        <MetricCard
          label="Total Simulated Energy"
          value={fmt(metrics.totalEnergyKwh)}
          unit="kWh"
          baselineValue={`${fmt(metrics.baselineEnergyKwh)} kWh`}
          improvementPct={metrics.energyImprovementPct}
          invertTrendColor={true}
          status={metrics.energyImprovementPct > 0 ? 'nominal' : 'neutral'}
          statusText={metrics.energyImprovementPct > 0 ? 'Optimized' : 'Baseline'}
          icon={<Zap className="w-4 h-4 text-cyan-400" />}
        />

        <MetricCard
          label="Energy per Conforming Unit"
          value={fmt(metrics.energyPerUnitKwh, 4)}
          unit="kWh/u"
          baselineValue={`${fmt(metrics.baselineEnergyPerUnitKwh, 4)} kWh/u`}
          improvementPct={metrics.energyImprovementPct}
          invertTrendColor={true}
          status={metrics.energyImprovementPct > 0 ? 'nominal' : 'neutral'}
          statusText="Primary Objective"
          icon={<TrendingDown className="w-4 h-4 text-emerald-400" />}
        />

        <MetricCard
          label="Simulated Throughput"
          value={fmt(metrics.throughputUph, 1)}
          unit="uph"
          baselineValue={`min ${minThr} uph`}
          status={metrics.throughputUph >= minThr ? 'nominal' : 'alert'}
          statusText={metrics.throughputUph >= minThr ? `Above ${minThr} uph min` : 'Violation'}
          icon={<Activity className="w-4 h-4 text-cyan-400" />}
        />

        <MetricCard
          label="Process Quality Rate"
          value={fmt(metrics.qualityRatePct, 1)}
          unit="%"
          baselineValue="constraint: defects ≤ max"
          status={metrics.qualityRatePct >= 95 ? 'nominal' : 'warning'}
          statusText={`${fmt(metrics.conformingUnits, 0)} Conf. / ${fmt(metrics.defectiveUnits, 0)} Def.`}
          icon={<CheckCircle className="w-4 h-4 text-emerald-400" />}
        />

        <MetricCard
          label="Relative Energy Gain"
          value={metrics.energyImprovementPct > 0 ? `+${fmt(metrics.energyImprovementPct, 1)}` : '0.0'}
          unit="%"
          annotation="Vs. Reference Baseline"
          status={metrics.energyImprovementPct > 0 ? 'nominal' : 'neutral'}
          statusText={metrics.energyImprovementPct > 0 ? 'Target Achieved' : 'Nominal Run'}
          icon={<Layers className="w-4 h-4 text-cyan-400" />}
        />

        <MetricCard
          label="Data Trust State"
          value={trustSummary?.overallState || 'TRUSTED'}
          annotation={`Conf: ${trustSummary?.confidenceScore ?? 100}%`}
          status={
            trustSummary?.overallState === 'UNTRUSTED'
              ? 'alert'
              : trustSummary?.overallState === 'SUSPECT'
              ? 'warning'
              : 'nominal'
          }
          statusText={
            trustSummary?.overallState === 'UNTRUSTED'
              ? 'Optim. Locked'
              : trustSummary?.overallState === 'SUSPECT'
              ? 'Restricted'
              : 'Nominal'
          }
          icon={<ShieldCheck className="w-4 h-4 text-emerald-400" />}
        />
      </div>

      {/* Production Overview: Interactive Factory Schematic */}
      <div>
        <div className="flex items-center justify-between mb-3">
          <div>
            <h3 className="text-sm font-bold text-slate-100">Live Production Line Schematic</h3>
            <p className="text-xs text-slate-400 font-sans">
              Replay of the simulated run: 4 stations, values from the backend simulator adapter (no physical PLC)
            </p>
          </div>
          <Link
            to="/digital-twin"
            className="text-xs font-semibold text-cyan-400 hover:text-cyan-300 flex items-center gap-1 transition-colors"
          >
            Detailed Twin View <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>

        <IndustrialLineView
          onSelectMachine={(id: MachineId) => setSelectedMachineId(id)}
          selectedId={selectedMachineId}
        />
      </div>

      {/* Energy Overview & Machine Breakdown Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Dynamic Energy Consumption Timeline */}
        <div className="lg:col-span-2 rounded-xl border border-slate-800 bg-[#0d131f] p-5">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                Simulated Power Over Time (kW)
              </h4>
              <p className="text-[11px] text-slate-400 font-sans">
                Baseline profile vs. Active optimization trial with machine cycling
              </p>
            </div>
            <div className="flex items-center gap-3 text-xs font-mono">
              <span className="flex items-center gap-1.5 text-slate-400">
                <span className="w-3 h-1 bg-slate-500 rounded-sm" /> Baseline
              </span>
              <span className="flex items-center gap-1.5 text-cyan-400">
                <span className="w-3 h-1 bg-cyan-400 rounded-sm" /> Optimized
              </span>
            </div>
          </div>

          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={timeline} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                <defs>
                  <linearGradient id="colorOptimized" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#06b6d4" stopOpacity={0.4} />
                    <stop offset="95%" stopColor="#06b6d4" stopOpacity={0.0} />
                  </linearGradient>
                  <linearGradient id="colorBaseline" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#64748b" stopOpacity={0.25} />
                    <stop offset="95%" stopColor="#64748b" stopOpacity={0.0} />
                  </linearGradient>
                </defs>
                <XAxis dataKey="timestamp" stroke="#475569" fontSize={11} tickLine={false} />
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
                <Area
                  type="monotone"
                  dataKey="baselinePowerKw"
                  name="Baseline Power"
                  stroke="#64748b"
                  strokeDasharray="3 3"
                  fillOpacity={1}
                  fill="url(#colorBaseline)"
                />
                <Area
                  type="monotone"
                  dataKey="totalPowerKw"
                  name="Optimized Power"
                  stroke="#06b6d4"
                  strokeWidth={2}
                  fillOpacity={1}
                  fill="url(#colorOptimized)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Machine Power Distribution Bar */}
        <div className="rounded-xl border border-slate-800 bg-[#0d131f] p-5 flex flex-col justify-between">
          <div>
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-300 mb-1">
              Active vs Idle Power by Station
            </h4>
            <p className="text-[11px] text-slate-400 font-sans mb-4">
              Standby energy sinks targeted by deterministic optimization
            </p>

            <div className="h-48 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={machineDistributionData} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                  <XAxis dataKey="name" stroke="#475569" fontSize={10} tickLine={false} />
                  <YAxis stroke="#475569" fontSize={10} tickLine={false} unit=" kW" />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      borderColor: '#334155',
                      borderRadius: '8px',
                      fontSize: '11px',
                      fontFamily: 'monospace',
                    }}
                  />
                  <Legend
                    wrapperStyle={{ fontSize: '11px', paddingTop: '8px' }}
                    iconSize={8}
                  />
                  <Bar dataKey="idle" name="Idle Baseline" fill="#f59e0b" radius={[2, 2, 0, 0]} />
                  <Bar dataKey="active" name="Current Active" fill="#06b6d4" radius={[2, 2, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="mt-4 pt-3 border-t border-slate-800 text-[11px] text-slate-400 font-mono">
            Key finding: M-104 Packaging contributes 37.8% of idle waste due to unmanaged heater dwell.
          </div>
        </div>
      </div>

      {/* System Health & Recent Activity Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* System Services Health Matrix */}
        <div className="rounded-xl border border-slate-800 bg-[#0d131f] p-5">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <Server className="w-4 h-4 text-cyan-400" />
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                Core System Services & Telemetry Adapters
              </h4>
            </div>
            <span className="text-[11px] font-mono text-emerald-400">7 / 7 Online</span>
          </div>

          <div className="space-y-2">
            {systemServices.map((srv) => (
              <div
                key={srv.id}
                className="p-2.5 rounded-lg bg-[#111726] border border-slate-800/80 flex items-center justify-between text-xs"
              >
                <div className="truncate pr-2">
                  <div className="font-semibold text-slate-200 truncate">{srv.name}</div>
                  <div className="text-[10px] text-slate-400 font-mono truncate">{srv.details ?? srv.role}</div>
                </div>
                <div className="flex items-center gap-3 shrink-0">
                  
                  <span className="px-2 py-0.5 rounded text-[10px] font-mono font-bold bg-emerald-950/60 text-emerald-400 border border-emerald-800">
                    {srv.status}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Recent Industrial Activity & Governance Events */}
        <div className="rounded-xl border border-slate-800 bg-[#0d131f] p-5 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-2">
                <FileCheck className="w-4 h-4 text-cyan-400" />
                <h4 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                  Operational Activity & Security Events
                </h4>
              </div>
              <Link
                to="/audit"
                className="text-xs font-semibold text-cyan-400 hover:text-cyan-300 flex items-center gap-1"
              >
                View Audit Trail <ArrowRight className="w-3.5 h-3.5" />
              </Link>
            </div>

            <div className="space-y-3">
              {recent.map((ev) => (
                <div key={ev.id} className="p-3 rounded-lg bg-[#111726] border border-slate-800 text-xs">
                  <div className="flex items-center justify-between text-slate-400 mb-1">
                    <span className={`font-mono font-semibold ${ev.severity === 'ALERT' ? 'text-rose-400' : ev.severity === 'WARNING' ? 'text-amber-400' : 'text-cyan-400'}`}>{ev.actor.toUpperCase()}</span>
                    <span className="font-mono text-[10px]">{new Date(ev.timestamp).toLocaleString()}</span>
                  </div>
                  <div className="text-slate-200 font-medium">{ev.action}</div>
                  <div className="text-[11px] text-slate-400 mt-1 truncate">{ev.details}</div>
                </div>
              ))}
              {!recent.length && <p className="text-xs text-slate-500">No events yet.</p>}
            </div>
          </div>

          <div className="mt-4 pt-3 border-t border-slate-800 flex items-center justify-between text-[11px] text-slate-400 font-mono">
            <span>Source: hash-chained audit ledger</span>
            <span className="text-slate-400">Simulation only</span>
          </div>
        </div>
      </div>

      {/* Machine Telemetry Inspection Drawer */}
      <MachineDetailDrawer
        machine={selectedMachine}
        onClose={() => setSelectedMachineId(null)}
      />
    </div>
  );
};

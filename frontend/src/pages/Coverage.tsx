import { useEffect, useState, type ReactNode } from 'react';
import { CircleGauge, Database, Link2, Monitor, Ticket, Users } from 'lucide-react';

import { api, CollectionHealthResponse, DashboardResponse, DataQualityResponse, FingerprintCoverageResponse } from '../api/client';
import OperationalHealthBanner from '../components/OperationalHealthBanner';

export default function Coverage() {
  const [dashboard, setDashboard] = useState<DashboardResponse | null>(null);
  const [quality, setQuality] = useState<DataQualityResponse | null>(null);
  const [coverage, setCoverage] = useState<any>(null);
  const [telemetryStatus, setTelemetryStatus] = useState<any>(null);
  const [fingerprintCoverage, setFingerprintCoverage] = useState<FingerprintCoverageResponse | null>(null);
  const [collectionHealth, setCollectionHealth] = useState<CollectionHealthResponse | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;

    const load = async () => {
      setLoading(true);
      try {
        const [dashboardPayload, qualityPayload, coveragePayload, telemetryPayload, fingerprintPayload, collectionPayload] = await Promise.all([
          api.dashboard(),
          api.dataQuality(),
          api.telemetryCoverage('prod'),
          api.telemetryStatus('prod', 'audit'),
          api.fingerprintCoverage(),
          api.collectionHealth(),
        ]);
        if (cancelled) return;
        setDashboard(dashboardPayload);
        setQuality(qualityPayload);
        setCoverage(coveragePayload);
        setTelemetryStatus(telemetryPayload);
        setFingerprintCoverage(fingerprintPayload);
        setCollectionHealth(collectionPayload);
      } catch (error) {
        console.error(error);
      } finally {
        if (!cancelled) setLoading(false);
      }
    };

    load();
    return () => {
      cancelled = true;
    };
  }, []);

  if (loading) {
    return (
      <div className="animate-pulse">
        <div className="h-8 w-72 rounded bg-slate-700/40 mb-6" />
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {[...Array(8)].map((_, index) => (
            <div key={index} className="h-28 rounded-2xl bg-slate-800/60" />
          ))}
        </div>
      </div>
    );
  }

  if (!dashboard || !quality || !coverage || !fingerprintCoverage || !collectionHealth) {
    return <p className="text-slate-500">Falha ao carregar cobertura.</p>;
  }

  return (
    <div>
      <div className="mb-6">
        <h1 className="text-2xl font-bold flex items-center gap-2">
          <CircleGauge className="text-blue-400" />
          Cobertura e frescor
        </h1>
        <p className="text-sm text-slate-500 mt-1">
          Qualidade do inventario de produto, frescor operacional e lacunas que ainda impedem leitura confiavel.
        </p>
      </div>

      <OperationalHealthBanner
        operationalHealth={dashboard.operational_health}
        onlineWindowMinutes={dashboard.online_window_minutes}
        className="mb-6"
      />

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <StatCard label="Ativos de produto" value={dashboard.total_assets} icon={<Monitor size={18} />} />
        <StatCard label="Sinal prod 24h" value={dashboard.assets_with_signal_24h} icon={<Database size={18} />} />
        <StatCard label="Cobertura AD" value={`${quality.identity_ad_coverage_pct}%`} icon={<Users size={18} />} />
        <StatCard label="Sync AD" value={quality.ad_sync_status.toUpperCase()} icon={<Users size={18} />} />
        <StatCard label="Tickets ligados" value={`${quality.linked_tickets_pct}%`} icon={<Ticket size={18} />} />
        <StatCard label="Sinteticos excluidos" value={quality.synthetic_assets_excluded} icon={<Link2 size={18} />} />
        <StatCard label="Ativos sem IP" value={quality.assets_without_ip} icon={<Monitor size={18} />} />
        <StatCard label="Healthy sources" value={telemetryStatus?.healthy_sources ?? 0} icon={<Database size={18} />} />
        <StatCard label="Offline sources" value={telemetryStatus?.offline_sources ?? 0} icon={<Database size={18} />} />
        <StatCard label="Fingerprint coverage" value={`${fingerprintCoverage.coverage_pct}%`} icon={<CircleGauge size={18} />} />
        <StatCard label="SNMP assets" value={fingerprintCoverage.snmp_assets} icon={<Database size={18} />} />
        <StatCard label="WMI assets" value={fingerprintCoverage.wmi_assets} icon={<Database size={18} />} />
        <StatCard label="GLPI Agent assets" value={fingerprintCoverage.glpi_agent_assets} icon={<Database size={18} />} />
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <section className="rounded-2xl border border-slate-700/50 bg-slate-800/60 p-5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-4">Qualidade do dado</h2>
          <div className="space-y-3 text-sm text-slate-300">
            <MetricRow label="Identidades com DN" value={`${quality.identities_with_dn}/${quality.total_identities}`} />
            <MetricRow
              label="Identidades com ultimo logon"
              value={`${quality.identities_with_last_logon}/${quality.total_identities}`}
            />
            <MetricRow label="Identidades com bad pwd" value={quality.identities_with_bad_pwd} />
            <MetricRow label="Service accounts" value={quality.identities_service_accounts} />
            <MetricRow label="Desabilitadas" value={quality.identities_disabled} />
            <MetricRow label="Bloqueadas" value={quality.identities_locked} />
            <MetricRow label="Ultimo sync AD" value={quality.ad_last_sync_at ? new Date(quality.ad_last_sync_at).toLocaleString('pt-BR') : 'n/a'} />
            <MetricRow label="Tickets com asset_id" value={`${quality.linked_asset_tickets}/${quality.total_tickets}`} />
            <MetricRow
              label="Tickets com requester_identity_id"
              value={`${quality.linked_requester_tickets}/${quality.total_tickets}`}
            />
          </div>
        </section>

        <section className="rounded-2xl border border-slate-700/50 bg-slate-800/60 p-5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-4">Cobertura operacional</h2>
          <p className="text-sm text-slate-300">
            {coverage.assets_with_signal_24h} de {coverage.total_assets} ativos com sinal nas ultimas 24h.
          </p>
          <div className="mt-3 h-2 overflow-hidden rounded-full bg-slate-700">
            <div className="h-full bg-emerald-500" style={{ width: `${Math.min(coverage.coverage_pct || 0, 100)}%` }} />
          </div>
          <p className="mt-2 text-[11px] text-slate-500">
            coverage={coverage.coverage_pct}% | matching_conflicts={coverage.matching_conflicts ?? 0} |
            unclassified_assets={coverage.unclassified_assets ?? 0}
          </p>

          {(coverage.by_segment || []).length > 0 && (
            <div className="mt-4 space-y-2">
              {(coverage.by_segment || []).slice(0, 6).map((segment: any) => (
                <div key={segment.segment} className="rounded-lg bg-slate-700/30 px-3 py-2">
                  <div className="flex justify-between text-xs text-slate-200">
                    <span>{segment.segment}</span>
                    <span>{segment.coverage_pct}%</span>
                  </div>
                  <p className="text-[11px] text-slate-500">
                    {segment.assets_with_signal_24h}/{segment.total_assets} com sinal
                  </p>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6 mt-6">
        <section className="rounded-2xl border border-slate-700/50 bg-slate-800/60 p-5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-4">Fingerprint e enrichment</h2>
          <div className="space-y-3 text-sm text-slate-300">
            <MetricRow label="Ativos fingerprintados" value={`${fingerprintCoverage.fingerprinted_assets}/${fingerprintCoverage.total_assets}`} />
            <MetricRow label="Classificados" value={fingerprintCoverage.classified_assets} />
            <MetricRow label="Parciais" value={fingerprintCoverage.partial_assets} />
            <MetricRow label="Conflitados" value={fingerprintCoverage.conflicted_assets} />
            <MetricRow label="Interfaces enriquecidas" value={fingerprintCoverage.network_interfaces} />
          </div>
        </section>

        <section className="rounded-2xl border border-slate-700/50 bg-slate-800/60 p-5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-4">Saude da coleta</h2>
          <div className="space-y-3 text-sm text-slate-300">
            <MetricRow label="Estados monitorados" value={collectionHealth.total_states} />
            <MetricRow label="Retry due" value={collectionHealth.retry_due} />
            {Object.entries(collectionHealth.by_protocol || {}).map(([protocol, statusMap]) => (
              <MetricRow key={protocol} label={protocol.toUpperCase()} value={Object.entries(statusMap).map(([k, v]) => `${k}=${v}`).join(' | ') || 'n/a'} />
            ))}
          </div>
        </section>
      </div>

      {(coverage.gaps || []).length > 0 && (
        <section className="mt-6 rounded-2xl border border-slate-700/50 bg-slate-800/60 p-5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-4">Gaps prioritarios</h2>
          <div className="space-y-3">
            {(coverage.gaps || []).slice(0, 5).map((gap: any) => (
              <div key={gap.segment} className="rounded-lg bg-slate-700/30 px-4 py-3">
                <div className="flex justify-between text-sm text-slate-200">
                  <span>{gap.segment}</span>
                  <span>sem sinal: {gap.assets_without_signal}</span>
                </div>
                <p className="mt-1 text-[11px] text-slate-500">
                  {((gap.top_reasons || []) as any[])
                    .map((reason) => `${reason.reason}=${reason.count}`)
                    .join(' | ') || 'sem reason codes'}
                </p>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

function StatCard({ label, value, icon }: { label: string; value: string | number; icon: ReactNode }) {
  return (
    <div className="rounded-xl border border-slate-700/50 bg-slate-800/60 p-4">
      <div className="flex items-center gap-3 text-blue-400">
        {icon}
        <div>
          <p className="text-lg font-bold text-slate-100">{value}</p>
          <p className="text-[10px] uppercase tracking-wider text-slate-500">{label}</p>
        </div>
      </div>
    </div>
  );
}

function MetricRow({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="flex items-center justify-between rounded-lg bg-slate-700/30 px-3 py-2">
      <span className="text-slate-400">{label}</span>
      <span className="font-medium text-slate-100">{value}</span>
    </div>
  );
}

import { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  CircleGauge,
  Network,
  Radar,
  Router,
  ScanSearch,
  ShieldAlert,
  Wifi,
} from 'lucide-react';

import {
  api,
  type AssetListItem,
  type CollectionHealthResponse,
  type DashboardResponse,
  type FingerprintCoverageResponse,
  type ScanJobResponse,
} from '../api/client';
import OperationalHealthBanner from '../components/OperationalHealthBanner';

type DiscoveryGap = {
  segment: string;
  assets_without_signal: number;
  top_reasons?: Array<{ reason: string; count: number }>;
};

type TelemetryCoveragePayload = {
  total_assets: number;
  assets_with_signal_24h: number;
  coverage_pct: number;
  observed_assets_total: number;
  observed_assets_with_signal_24h: number;
  observed_only_assets: number;
  matching_conflicts: number;
  unclassified_assets: number;
  by_segment?: Array<{
    segment: string;
    total_assets: number;
    assets_with_signal_24h: number;
    coverage_pct: number;
  }>;
  gaps?: DiscoveryGap[];
};

type TelemetryStatusPayload = {
  healthy_sources: number;
  stale_sources: number;
  offline_sources: number;
};

function hasRichCoverage(asset: AssetListItem) {
  const sourceCoverage = asset.source_coverage || {};
  return Boolean(
    sourceCoverage.snmp ||
      sourceCoverage.wmi ||
      sourceCoverage.glpi_agent ||
      sourceCoverage.glpi_admin,
  );
}

function isNetworkClassifiedAsset(asset: AssetListItem) {
  const type = (asset.device_type || '').toLowerCase();
  const category = (asset.category || '').toLowerCase();
  const subcategory = (asset.subcategory || '').toLowerCase();
  const profile = (asset.asset_profile || '').toLowerCase();
  return (
    category === 'network' ||
    ['switch', 'router', 'printer', 'access_point', 'controller', 'firewall'].includes(subcategory) ||
    ['switch', 'router', 'printer'].includes(type) ||
    profile.includes('network')
  );
}

export default function NetworkDiscovery() {
  const [dashboard, setDashboard] = useState<DashboardResponse | null>(null);
  const [coverage, setCoverage] = useState<TelemetryCoveragePayload | null>(null);
  const [status, setStatus] = useState<TelemetryStatusPayload | null>(null);
  const [fingerprintCoverage, setFingerprintCoverage] = useState<FingerprintCoverageResponse | null>(null);
  const [collectionHealth, setCollectionHealth] = useState<CollectionHealthResponse | null>(null);
  const [assets, setAssets] = useState<AssetListItem[]>([]);
  const [scans, setScans] = useState<ScanJobResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [lastUpdatedAt, setLastUpdatedAt] = useState<string | null>(null);

  const load = async (silent = false) => {
    if (silent) setRefreshing(true);
    else setLoading(true);
    try {
      const [
        dashboardPayload,
        coveragePayload,
        statusPayload,
        fingerprintPayload,
        collectionPayload,
        assetsPayload,
        scansPayload,
      ] = await Promise.all([
        api.dashboard(),
        api.telemetryCoverage('prod'),
        api.telemetryStatus('prod', 'operational'),
        api.fingerprintCoverage(),
        api.collectionHealth(),
        api.assets('limit=1000'),
        api.scans('limit=10'),
      ]);

      setDashboard(dashboardPayload);
      setCoverage(coveragePayload);
      setStatus(statusPayload);
      setFingerprintCoverage(fingerprintPayload);
      setCollectionHealth(collectionPayload);
      setAssets(assetsPayload.items || []);
      setScans(scansPayload || []);
      setLastUpdatedAt(new Date().toISOString());
    } catch (error) {
      console.error(error);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    load(false);
    const timer = setInterval(() => load(true), 60000);
    return () => clearInterval(timer);
  }, []);

  const networkAssets = useMemo(
    () =>
      assets
        .filter(isNetworkClassifiedAsset)
        .sort((a, b) => (b.classification_confidence || 0) - (a.classification_confidence || 0)),
    [assets],
  );

  const onlineBlindSpots = useMemo(
    () =>
      assets
        .filter(
          (asset) =>
            asset.online_status === 'online' &&
            (!hasRichCoverage(asset) ||
              asset.fingerprint_status === 'partial' ||
              asset.fingerprint_status === 'conflicted' ||
              asset.device_type === 'unknown'),
        )
        .sort((a, b) => (b.last_telemetry_at || '').localeCompare(a.last_telemetry_at || ''))
        .slice(0, 12),
    [assets],
  );

  const subnetCoverage = useMemo(() => {
    const counters = new Map<string, { total: number; online: number; rich: number }>();
    for (const asset of assets) {
      const subnet = asset.subnet || 'sem-subnet';
      const current = counters.get(subnet) || { total: 0, online: 0, rich: 0 };
      current.total += 1;
      if (asset.online_status === 'online') current.online += 1;
      if (hasRichCoverage(asset)) current.rich += 1;
      counters.set(subnet, current);
    }
    return Array.from(counters.entries())
      .map(([subnet, stats]) => ({
        subnet,
        ...stats,
        onlinePct: stats.total > 0 ? Math.round((stats.online / stats.total) * 100) : 0,
        richPct: stats.total > 0 ? Math.round((stats.rich / stats.total) * 100) : 0,
      }))
      .sort((a, b) => b.total - a.total)
      .slice(0, 8);
  }, [assets]);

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

  if (!dashboard || !coverage || !status || !fingerprintCoverage || !collectionHealth) {
    return <p className="text-slate-500">Falha ao carregar descoberta de rede.</p>;
  }

  return (
    <div>
      <div className="mb-6">
        <h1 className="text-2xl font-bold flex items-center gap-2">
          <Radar className="text-blue-400" />
          Network Discovery
        </h1>
        <p className="text-sm text-slate-500 mt-1">
          Comparacao entre inventario conhecido, descoberta ativa, classificacao e cobertura real da rede.
        </p>
        <p className="text-[11px] text-slate-500 mt-2">
          Escopo do produto: inventario global | operacao: PROD | ultima atualizacao:{' '}
          {lastUpdatedAt ? new Date(lastUpdatedAt).toLocaleString('pt-BR') : 'n/a'}
          {refreshing && ' | atualizando...'}
        </p>
      </div>

      <OperationalHealthBanner
        operationalHealth={dashboard.operational_health}
        onlineWindowMinutes={dashboard.online_window_minutes}
        className="mb-6"
      />

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <DiscoveryStatCard label="Ativos observados 24h" value={dashboard.observed_assets_24h} icon={<Activity size={18} />} />
        <DiscoveryStatCard label="Nao GLPI" value={dashboard.non_glpi_assets} icon={<ScanSearch size={18} />} />
        <DiscoveryStatCard label="Scans 24h" value={dashboard.scan_jobs_24h} icon={<Radar size={18} />} />
        <DiscoveryStatCard label="Hosts vivos via scan" value={dashboard.scan_alive_hosts_24h} icon={<Wifi size={18} />} />
        <DiscoveryStatCard label="Cobertura prod 24h" value={`${coverage.coverage_pct}%`} icon={<CircleGauge size={18} />} />
        <DiscoveryStatCard label="Nao classificados" value={coverage.unclassified_assets} icon={<ShieldAlert size={18} />} />
        <DiscoveryStatCard label="Network assets" value={networkAssets.length} icon={<Router size={18} />} />
        <DiscoveryStatCard label="Offline sources" value={status.offline_sources} icon={<Network size={18} />} />
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <section className="rounded-2xl border border-slate-700/50 bg-slate-800/60 p-5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-4">
            Gaps prioritarios de descoberta
          </h2>
          {(coverage.gaps || []).length === 0 ? (
            <p className="text-sm text-slate-500">Sem gaps priorizados pela cobertura atual.</p>
          ) : (
            <div className="space-y-3">
              {(coverage.gaps || []).slice(0, 6).map((gap) => (
                <div key={gap.segment} className="rounded-lg bg-slate-700/30 px-4 py-3">
                  <div className="flex items-center justify-between gap-3 text-sm text-slate-200">
                    <span>{gap.segment}</span>
                    <span className="text-amber-300 font-semibold">{gap.assets_without_signal} sem sinal</span>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-500">
                    {(gap.top_reasons || []).map((reason) => `${reason.reason}=${reason.count}`).join(' | ') || 'sem reason codes'}
                  </p>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="rounded-2xl border border-slate-700/50 bg-slate-800/60 p-5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-4">
            Scans recentes
          </h2>
          {scans.length === 0 ? (
            <p className="text-sm text-slate-500">Nenhuma varredura registrada.</p>
          ) : (
            <div className="space-y-3">
              {scans.map((scan) => (
                <div key={scan.id} className="rounded-lg bg-slate-700/30 px-4 py-3">
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <p className="text-sm font-medium text-slate-100">{scan.target}</p>
                      <p className="text-[11px] text-slate-500">
                        job #{scan.id} | {scan.profile} | {scan.target_type}
                      </p>
                    </div>
                    <span className="px-2 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wider bg-blue-500/20 text-blue-300">
                      {scan.status}
                    </span>
                  </div>
                  <div className="mt-3 grid grid-cols-2 gap-2 text-[11px] text-slate-400">
                    <span>hosts: {scan.alive_hosts}/{scan.total_hosts}</span>
                    <span>persistidos: {scan.hosts_success}</span>
                    <span>threads: {scan.threads}</span>
                    <span>criado: {formatDateTime(scan.created_at)}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6 mt-6">
        <section className="rounded-2xl border border-slate-700/50 bg-slate-800/60 p-5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-4">
            Dispositivos de rede classificados
          </h2>
          {networkAssets.length === 0 ? (
            <p className="text-sm text-slate-500">Nenhum dispositivo de rede classificado na base atual.</p>
          ) : (
            <div className="space-y-2">
              {networkAssets.slice(0, 12).map((asset) => (
                <div key={asset.id} className="rounded-lg bg-slate-700/30 px-4 py-3">
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <p className="text-sm font-medium text-slate-100">{asset.name || asset.hostname || asset.ip || `asset-${asset.id}`}</p>
                      <p className="text-[11px] text-slate-500">
                        {asset.ip || 'sem IP'} | {asset.subcategory || asset.device_type || asset.asset_profile || 'unknown'}
                      </p>
                    </div>
                    <span className="text-[11px] font-semibold text-emerald-300">
                      {asset.classification_confidence != null ? `${asset.classification_confidence.toFixed(0)}%` : 'n/a'}
                    </span>
                  </div>
                  <p className="mt-2 text-[11px] text-slate-500">
                    cobertura: {describeCoverage(asset)} | criticidade: {asset.criticality || 'n/a'}
                  </p>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="rounded-2xl border border-slate-700/50 bg-slate-800/60 p-5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-4">
            Ativos online ainda cegos
          </h2>
          {onlineBlindSpots.length === 0 ? (
            <p className="text-sm text-slate-500">Nenhum ativo online com lacuna forte de enrichment neste momento.</p>
          ) : (
            <div className="space-y-2">
              {onlineBlindSpots.map((asset) => (
                <div key={asset.id} className="rounded-lg bg-slate-700/30 px-4 py-3">
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <p className="text-sm font-medium text-slate-100">{asset.name || asset.hostname || asset.ip || `asset-${asset.id}`}</p>
                      <p className="text-[11px] text-slate-500">
                        {asset.ip || 'sem IP'} | status={asset.fingerprint_status || 'n/a'} | subnet={asset.subnet || 'n/a'}
                      </p>
                    </div>
                    <span className="px-2 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wider bg-amber-500/20 text-amber-300">
                      {asset.online_status}
                    </span>
                  </div>
                  <p className="mt-2 text-[11px] text-slate-500">
                    {describeCoverage(asset)} | ultima telemetria: {formatDateTime(asset.last_telemetry_at)}
                  </p>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6 mt-6">
        <section className="rounded-2xl border border-slate-700/50 bg-slate-800/60 p-5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-4">
            Subnets com maior impacto
          </h2>
          <div className="space-y-2">
            {subnetCoverage.map((item) => (
              <div key={item.subnet} className="rounded-lg bg-slate-700/30 px-4 py-3">
                <div className="flex items-center justify-between gap-3 text-sm text-slate-200">
                  <span className="font-mono">{item.subnet}</span>
                  <span>{item.total} ativos</span>
                </div>
                <p className="mt-1 text-[11px] text-slate-500">
                  online={item.onlinePct}% | enrichment rico={item.richPct}%
                </p>
              </div>
            ))}
          </div>
        </section>

        <section className="rounded-2xl border border-slate-700/50 bg-slate-800/60 p-5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-4">
            Saude da coleta de descoberta
          </h2>
          <div className="space-y-3 text-sm text-slate-300">
            <MetricRow label="Fingerprint coverage" value={`${fingerprintCoverage.coverage_pct}%`} />
            <MetricRow label="Classificados" value={fingerprintCoverage.classified_assets} />
            <MetricRow label="Parciais" value={fingerprintCoverage.partial_assets} />
            <MetricRow label="Conflitados" value={fingerprintCoverage.conflicted_assets} />
            <MetricRow label="Retry due" value={collectionHealth.retry_due} />
            {Object.entries(collectionHealth.by_protocol || {}).map(([protocol, stateMap]) => (
              <MetricRow
                key={protocol}
                label={protocol.toUpperCase()}
                value={
                  Object.entries(stateMap)
                    .map(([statusKey, count]) => `${statusKey}=${count}`)
                    .join(' | ') || 'n/a'
                }
              />
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}

function DiscoveryStatCard({
  label,
  value,
  icon,
}: {
  label: string;
  value: string | number;
  icon: React.ReactNode;
}) {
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

function formatDateTime(value: string | null | undefined) {
  if (!value) return 'n/a';
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return 'n/a';
  return parsed.toLocaleString('pt-BR');
}

function describeCoverage(asset: AssetListItem) {
  const sourceCoverage = asset.source_coverage || {};
  const coverage = [];
  if (sourceCoverage.snmp) coverage.push('SNMP');
  if (sourceCoverage.wmi) coverage.push('WMI');
  if (sourceCoverage.glpi_agent) coverage.push('GLPI Agent');
  if (sourceCoverage.glpi_admin) coverage.push('GLPI');
  return coverage.length > 0 ? coverage.join(' | ') : 'sem fonte rica';
}

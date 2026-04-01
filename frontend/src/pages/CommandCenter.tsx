import { useEffect, useState } from 'react';
import { Activity, Clock3, Factory, Link2, Monitor, Network, ShieldAlert, Ticket, Users, Wifi } from 'lucide-react';

import { api, DashboardResponse } from '../api/client';
import KPICard from '../components/KPICard';
import OperationalHealthBanner from '../components/OperationalHealthBanner';

export default function CommandCenter() {
  const [data, setData] = useState<DashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const load = async (silent = false) => {
    if (silent) setRefreshing(true);
    else setLoading(true);
    try {
      const payload = await api.dashboard();
      setData(payload);
    } catch (err) {
      console.error(err);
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

  if (loading) return <LoadingSkeleton />;
  if (!data) return <p className="text-slate-500">Erro ao carregar dashboard.</p>;

  const online30m = data.online_assets_30m ?? data.online_assets ?? 0;
  const signal24h = data.assets_with_signal_24h ?? 0;
  const observed24h = data.observed_assets_24h ?? 0;
  const observations24h = data.asset_observations_24h ?? 0;
  const discoveryStalled = observations24h === 0;
  const signal24hPct = data.total_assets > 0 ? Math.round((signal24h / data.total_assets) * 100) : 0;

  return (
    <div>
      <div className="mb-8">
        <h1 className="text-2xl font-bold text-slate-100">Command Center</h1>
        <p className="mt-1 text-sm text-slate-500">
          Resumo executivo com separacao entre inventario canonico e descoberta operacional
        </p>
        <p className="mt-2 text-[11px] text-slate-500">
          Inventario: {data.inventory_scope.toUpperCase()} | Descoberta operacional: {data.operational_scope.toUpperCase()} |
          janela online: {data.online_window_minutes || 30}m | ultima atualizacao:{' '}
          {data.last_data_refresh_at ? new Date(data.last_data_refresh_at).toLocaleString('pt-BR') : 'n/a'}
          {refreshing && ' | atualizando...'}
        </p>
        <p className="mt-1 text-[11px] text-slate-500">
          Os cards de inventario abaixo mostram cadastro consolidado. Descoberta viva da rede aparece apenas no bloco
          operacional.
        </p>
        <p className="mt-1 text-[11px] text-slate-500">
          Sync AD: {data.ad_sync_status.toUpperCase()} | modo {data.ad_sync_mode} | ultimo sync:{' '}
          {data.ad_last_sync_at ? new Date(data.ad_last_sync_at).toLocaleString('pt-BR') : 'n/a'}
          {data.ad_sync_age_minutes != null ? ` | idade ${data.ad_sync_age_minutes}m` : ''}
        </p>
      </div>

      <OperationalHealthBanner
        operationalHealth={data.operational_health}
        onlineWindowMinutes={data.online_window_minutes}
        className="mb-6"
      />

      {discoveryStalled && (
        <div className="mb-6 rounded-2xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm text-red-100">
          <p className="font-medium">Descoberta operacional sem observacoes recentes.</p>
          <p className="mt-1 text-xs text-red-100/80">
            Nenhuma observacao nova entrou nas ultimas 24h. O inventario canonico continua visivel, mas a plataforma nao
            esta ampliando cobertura por telemetria ou descoberta de rede neste momento.
          </p>
        </div>
      )}

      <section className="mb-8">
        <div className="mb-4">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-300">Inventario Canonico</h2>
          <p className="mt-1 text-xs text-slate-500">
            Cadastro consolidado do produto. Hoje a base e majoritariamente herdada do GLPI.
          </p>
        </div>
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-3 xl:grid-cols-4">
          <KPICard
            label="Ativos canonicos"
            value={data.total_assets}
            icon={<Monitor size={28} />}
            color="blue"
            subtitle={`${data.glpi_assets}/${data.total_assets} vindos do GLPI`}
          />
          <KPICard
            label="Monitores cadastrados"
            value={data.total_monitors}
            icon={<Network size={28} />}
            color="indigo"
            subtitle={`${data.monitored_assets} ativos com monitores | ${data.glpi_monitors} via GLPI`}
          />
          <KPICard label="Identidades canonicas" value={data.total_identities} icon={<Users size={28} />} color="purple" />
          <KPICard
            label="Alertas ativos"
            value={data.total_alerts}
            icon={<ShieldAlert size={28} />}
            color={data.total_alerts > 0 ? 'red' : 'green'}
          />
          <KPICard
            label="AD coverage"
            value={`${data.identity_ad_coverage_pct}%`}
            icon={<Users size={28} />}
            color={data.identity_ad_coverage_pct > 70 ? 'green' : 'amber'}
            subtitle="identidades com DN"
          />
          <KPICard
            label="Ticket linkage"
            value={`${data.linked_tickets_pct}%`}
            icon={<Ticket size={28} />}
            color={data.linked_tickets_pct > 50 ? 'green' : 'amber'}
            subtitle="tickets ligados a ativos"
          />
          <KPICard
            label="Cobertura identity-asset"
            value={`${data.identity_coverage_pct}%`}
            icon={<Link2 size={28} />}
            color="amber"
            subtitle="identidades ativas com correlacao"
          />
          <KPICard
            label="Ativos sem IP"
            value={data.assets_without_ip}
            icon={<Monitor size={28} />}
            color="amber"
            subtitle={`${data.excluded_synthetic_assets} sinteticos excluidos`}
          />
        </div>
      </section>

      <section className="mb-8">
        <div className="mb-4">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-300">Descoberta Operacional</h2>
          <p className="mt-1 text-xs text-slate-500">
            Telemetria e observacao em prod. Este bloco e o que deveria variar quando a rede esta sendo coletada.
          </p>
        </div>
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-3 xl:grid-cols-4">
          <KPICard
            label={`Online prod (${data.online_window_minutes || 30}m)`}
            value={online30m}
            icon={<Wifi size={28} />}
            color={online30m > 0 ? 'green' : 'red'}
            subtitle={data.total_assets > 0 ? `${Math.round((online30m / data.total_assets) * 100)}% do inventario` : '-'}
          />
          <KPICard
            label="Ativos com sinal 24h"
            value={signal24h}
            icon={<Wifi size={28} />}
            color={signal24h > 0 ? 'green' : 'red'}
            subtitle={`${signal24hPct}% do inventario canonico`}
          />
          <KPICard
            label="Dispositivos observados 24h"
            value={observed24h}
            icon={<Activity size={28} />}
            color={observed24h > 0 ? 'green' : 'red'}
            subtitle={`${data.observed_assets_total} fingerprints observados`}
          />
          <KPICard
            label="Observacoes de rede 24h"
            value={observations24h}
            icon={<Activity size={28} />}
            color={observations24h > 0 ? 'green' : 'red'}
            subtitle={`${data.asset_observations_total} historicas`}
          />
          <KPICard
            label="Coletores com sinal 24h"
            value={data.collectors_with_signal_24h}
            icon={<Network size={28} />}
            color={data.collectors_with_signal_24h > 0 ? 'green' : 'red'}
            subtitle={`${data.known_collectors} conhecidos | ${data.collectors_without_signal_24h} sem sinal`}
          />
          <KPICard
            label="Scans executados 24h"
            value={data.scan_jobs_24h}
            icon={<Activity size={28} />}
            color={data.scan_jobs_24h > 0 ? 'green' : 'amber'}
            subtitle={`${data.scan_alive_hosts_24h} hosts vivos vistos por scan`}
          />
          <KPICard
            label="Novos ativos via scan 24h"
            value={data.scan_new_assets_24h}
            icon={<Monitor size={28} />}
            color={data.scan_new_assets_24h > 0 ? 'green' : 'amber'}
            subtitle="ativos canonicos criados por descoberta ativa"
          />
          <KPICard
            label="Ultima observacao real"
            value={formatCompactTimestamp(data.last_observation_at)}
            icon={<Clock3 size={28} />}
            color={data.last_observation_at ? 'amber' : 'red'}
            subtitle={data.last_observation_at ? new Date(data.last_observation_at).toLocaleString('pt-BR') : 'sem observacao registrada'}
          />
          <KPICard
            label="Fontes legadas ocultas"
            value={data.legacy_collectors_hidden}
            icon={<Network size={28} />}
            color={data.legacy_collectors_hidden > 0 ? 'amber' : 'green'}
            subtitle="offline historicas visiveis no diagnostico audit"
          />
          <KPICard label="Identidades ativas" value={data.active_identities} icon={<Users size={28} />} color="blue" />
        </div>
      </section>

      {data.recent_scans?.length > 0 && (
        <section className="mb-8 rounded-2xl border border-slate-700/50 bg-slate-800/60 p-6">
          <h2 className="mb-2 text-sm font-semibold uppercase tracking-wider text-slate-300">Varreduras Recentes</h2>
          <p className="mb-4 text-xs text-slate-500">
            Host discovery controlado via nmap. Esse bloco mostra o quanto a descoberta ativa realmente percorreu.
          </p>
          <div className="space-y-3">
            {data.recent_scans.map((scan) => (
              <div
                key={scan.id}
                className="flex flex-col gap-1 rounded-xl border border-slate-700/50 bg-slate-900/40 px-4 py-3 text-sm text-slate-300 lg:flex-row lg:items-center lg:justify-between"
              >
                <div>
                  <p className="font-medium text-slate-100">{scan.target}</p>
                  <p className="text-xs text-slate-500">
                    job #{scan.id} | {scan.status} | {scan.created_at ? new Date(scan.created_at).toLocaleString('pt-BR') : 'n/a'}
                  </p>
                </div>
                <div className="flex gap-4 text-xs text-slate-400">
                  <span>total {scan.total_hosts}</span>
                  <span>vivos {scan.alive_hosts}</span>
                  <span>persistidos {scan.hosts_success}</span>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {Object.keys(data.manufacturers || {}).length > 0 && (
        <div className="mb-6 rounded-2xl border border-slate-700/50 bg-slate-800/60 p-6">
          <h2 className="mb-4 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-300">
            <Factory size={16} /> Fabricantes
          </h2>
          <div className="flex flex-wrap gap-2">
            {Object.entries(data.manufacturers).map(([name, count]: any) => (
              <span key={name} className="rounded-lg bg-slate-700/60 px-3 py-1.5 text-xs font-medium text-slate-300">
                {name} <span className="ml-1 text-blue-400">{count}</span>
              </span>
            ))}
          </div>
        </div>
      )}

      {Object.keys(data.subnets || {}).length > 0 && (
        <div className="rounded-2xl border border-slate-700/50 bg-slate-800/60 p-6">
          <h2 className="mb-4 flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-300">
            <Wifi size={16} /> Subnets
          </h2>
          <div className="flex flex-wrap gap-2">
            {Object.entries(data.subnets).map(([cidr, count]: any) => (
              <span key={cidr} className="rounded-lg bg-slate-700/60 px-3 py-1.5 text-xs font-mono text-slate-300">
                {cidr} <span className="ml-1 text-emerald-400">{count}</span>
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function formatCompactTimestamp(value: string | null | undefined) {
  if (!value) return 'n/a';
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return 'n/a';
  return parsed.toLocaleString('pt-BR', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function LoadingSkeleton() {
  return (
    <div className="animate-pulse">
      <div className="mb-8 h-8 w-64 rounded bg-slate-700/40" />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {[...Array(8)].map((_, i) => (
          <div key={i} className="h-28 rounded-2xl bg-slate-800/60" />
        ))}
      </div>
    </div>
  );
}

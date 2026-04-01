import { useEffect, useMemo, useState } from 'react';
import { Activity, CircleGauge, Database, Signal, Workflow } from 'lucide-react';
import { api } from '../api/client';

type EnvScope = 'prod' | 'lab' | 'all';
type SourceView = 'operational' | 'audit';

export default function Telemetry() {
  const [status, setStatus] = useState<any>(null);
  const [sources, setSources] = useState<any>(null);
  const [pipelines, setPipelines] = useState<any>(null);
  const [coverage, setCoverage] = useState<any>(null);
  const [collectionHealth, setCollectionHealth] = useState<any>(null);
  const [environment, setEnvironment] = useState<EnvScope>('prod');
  const [view, setView] = useState<SourceView>('audit');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [lastUpdatedAt, setLastUpdatedAt] = useState<string | null>(null);

  const load = async (silent = false) => {
    if (silent) setRefreshing(true);
    else setLoading(true);
    try {
      const [s, src, pipe, cov, coll] = await Promise.all([
        api.telemetryStatus(environment, view),
        api.telemetrySources(environment, view),
        api.telemetryPipelineMetrics(),
        api.telemetryCoverage(environment),
        api.collectionHealth(),
      ]);
      setStatus(s);
      setSources(src);
      setPipelines(pipe);
      setCoverage(cov);
      setCollectionHealth(coll);
      setLastUpdatedAt(new Date().toISOString());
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
  }, [environment, view]);

  const lastIngestAt = useMemo(() => {
    const items = pipelines?.items || [];
    const timestamps = items.map((p: any) => (p.last_ingest_at ? new Date(p.last_ingest_at).getTime() : 0));
    const maxTs = Math.max(0, ...timestamps);
    return maxTs > 0 ? new Date(maxTs).toISOString() : null;
  }, [pipelines]);

  if (loading) {
    return (
      <div className="animate-pulse">
        <div className="h-8 bg-slate-700/40 rounded w-72 mb-6" />
        <div className="h-40 bg-slate-800/60 rounded-2xl" />
      </div>
    );
  }

  const envLabel = (status?.environment_scope || environment).toUpperCase();
  const coverageEnv = (coverage?.environment_scope || environment).toUpperCase();

  return (
    <div>
      <h1 className="text-2xl font-bold mb-1 flex items-center gap-2">
        <Activity className="text-blue-400" />
        Diagnostico da Plataforma
      </h1>
      <div className="flex items-center justify-between mb-2">
        <p className="text-sm text-slate-500">Comparacao diagnostica de coleta entre LAB e PROD</p>
        <div className="flex items-center gap-2">
          <span className="text-[11px] text-slate-500">Escopo</span>
          <select
            value={environment}
            onChange={(e) => setEnvironment(e.target.value as EnvScope)}
            className="bg-slate-800 border border-slate-700 rounded px-2 py-1 text-[11px] text-slate-300"
          >
            <option value="prod">Prod</option>
            <option value="lab">Lab</option>
            <option value="all">All</option>
          </select>
          <span className="text-[11px] text-slate-500 ml-2">Visao</span>
          <select
            value={view}
            onChange={(e) => setView(e.target.value as SourceView)}
            className="bg-slate-800 border border-slate-700 rounded px-2 py-1 text-[11px] text-slate-300"
          >
            <option value="operational">Operational</option>
            <option value="audit">Audit</option>
          </select>
        </div>
      </div>
      <div className="mb-4 rounded-2xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-amber-100">
        <p className="font-medium">LAB e PROD aqui sao diagnostico de coleta, nao escopo de produto.</p>
        <p className="mt-1 text-xs text-amber-100/80">
          As telas executivas usam inventario global com operacao prod. Use esta pagina apenas para comparar ingestao,
          heartbeats e cobertura telemetrica entre ambientes.
        </p>
      </div>
      <p className="text-[11px] text-slate-500 mb-6">
        Ambiente: {envLabel} - Ultima atualizacao: {lastUpdatedAt ? new Date(lastUpdatedAt).toLocaleString('pt-BR') : 'n/a'} -
        Ultimo ingest: {lastIngestAt ? new Date(lastIngestAt).toLocaleString('pt-BR') : 'n/a'}
        {refreshing && ' - atualizando...'}
      </p>
      {status?.kpi_basis && <p className="text-[11px] text-slate-500 mb-4 -mt-4">kpi_basis={status.kpi_basis}</p>}
      <p className="text-[11px] text-slate-500 mb-6 -mt-4">
        hidden_legacy={status?.legacy_hidden_count ?? 0} | clock_skew_sources={status?.clock_skew_sources ?? 0}
      </p>

      {view === 'operational' && (status?.legacy_hidden_count ?? 0) > 0 && (
        <div className="mb-6 rounded-2xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-amber-100">
          <p className="font-medium">A visao operacional esta escondendo fontes historicas offline.</p>
          <p className="mt-1 text-xs text-amber-100/80">
            Existem {status.legacy_hidden_count} fontes offline antigas fora do resumo atual. Troque para Audit para ver o quadro completo.
          </p>
        </div>
      )}

      {status && (
        <div className="grid grid-cols-2 lg:grid-cols-6 gap-4 mb-6">
          <StatCard
            label="OpenSearch"
            value={status.opensearch_reachable ? 'OK' : 'OFF'}
            icon={<Database size={16} />}
            color={status.opensearch_reachable ? 'emerald' : 'red'}
          />
          <StatCard
            label="Data Prepper"
            value={status.dataprepper_reachable ? 'OK' : 'OFF'}
            icon={<Workflow size={16} />}
            color={status.dataprepper_reachable ? 'emerald' : 'red'}
          />
          <StatCard label="Sources" value={status.total_sources} icon={<Signal size={16} />} color="blue" />
          <StatCard label="Healthy" value={status.healthy_sources} icon={<Signal size={16} />} color="emerald" />
          <StatCard label="Stale" value={status.stale_sources} icon={<Signal size={16} />} color="amber" />
          <StatCard label="Offline" value={status.offline_sources} icon={<Signal size={16} />} color="slate" />
        </div>
      )}

      {coverage && (
        <div className="bg-slate-800/60 border border-slate-700/50 rounded-2xl p-5 mb-6">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold text-slate-400 uppercase tracking-wider flex items-center gap-2">
              <CircleGauge size={14} /> Cobertura Telemetrica (24h, {coverageEnv})
            </h2>
            <span className="text-sm font-bold text-emerald-400">{coverage.coverage_pct}%</span>
          </div>
          <p className="text-xs text-slate-500 mt-2">
            {coverage.assets_with_signal_24h} de {coverage.total_assets} ativos com sinal nas ultimas 24h.
          </p>
          <p className="text-[11px] text-slate-500 mt-1">
            matching_conflicts={coverage.matching_conflicts ?? 0} | unclassified_assets={coverage.unclassified_assets ?? 0}
          </p>
          <div className="mt-3 h-2 bg-slate-700 rounded-full overflow-hidden">
            <div className="h-full bg-emerald-500" style={{ width: `${Math.min(coverage.coverage_pct || 0, 100)}%` }} />
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-2 mt-4">
            {(coverage.by_segment || []).slice(0, 6).map((seg: any) => (
              <div key={seg.segment} className="bg-slate-700/30 rounded-lg p-3">
                <p className="text-xs font-semibold text-slate-200">{seg.segment}</p>
                <p className="text-[11px] text-slate-500">
                  {seg.assets_with_signal_24h}/{seg.total_assets} - {seg.coverage_pct}%
                </p>
              </div>
            ))}
          </div>
          {(coverage.gaps || []).length > 0 && (
            <div className="mt-4">
              <p className="text-[11px] text-slate-500 mb-2">Top gaps operacionais</p>
              <div className="space-y-2">
                {(coverage.gaps || []).slice(0, 5).map((gap: any) => (
                  <div key={gap.segment} className="bg-slate-700/30 rounded-lg p-3">
                    <p className="text-xs font-semibold text-slate-200">
                      {gap.segment} - sem_sinal: {gap.assets_without_signal}
                    </p>
                    <p className="text-[11px] text-slate-500">
                      {((gap.top_reasons || []) as any[])
                        .map((r) => `${r.reason}=${r.count}`)
                        .join(' | ') || 'sem_reason_codes'}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-slate-800/60 border border-slate-700/50 rounded-2xl p-5">
          <h2 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-4">Pipeline Metrics</h2>
          <p className="text-[11px] text-slate-500 mb-3">
            ciclo = ultimo tick | total = historico acumulado | created = eventos novos | duplicates = ja vistos.
          </p>
          <div className="space-y-2 max-h-[460px] overflow-y-auto pr-1">
            {(pipelines?.items || []).map((p: any) => (
              <div key={p.pipeline_name} className="bg-slate-700/30 rounded-lg p-3">
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-slate-200 font-semibold">{p.pipeline_name}</span>
                  <span className="text-slate-500">{Math.round(p.lag_seconds || 0)}s lag</span>
                </div>
                <p className="text-[10px] text-slate-500 mb-1">{p.index_pattern}</p>
                <p className="text-[10px] text-slate-400">
                  ciclo: read={p.last_batch_read} parsed={p.last_batch_parsed} created={p.last_batch_created} duplicates=
                  {p.last_batch_duplicates} dropped={p.last_batch_dropped} error={p.last_batch_error}
                </p>
                <p className="text-[10px] text-slate-500">
                  total: read={p.read} parsed={p.parsed} created={p.total_created} duplicates={p.total_duplicates} dropped=
                  {p.dropped} error={p.error}
                </p>
                <p className="text-[10px] text-slate-500">
                  last_success={p.last_success_at ? new Date(p.last_success_at).toLocaleString('pt-BR') : 'n/a'}
                </p>
                <p className="text-[10px] text-slate-500">
                  last_ingest={p.last_ingest_at ? new Date(p.last_ingest_at).toLocaleString('pt-BR') : 'n/a'}
                </p>
                {p.last_error && <p className="text-[10px] text-red-400 mt-1">{p.last_error}</p>}
              </div>
            ))}
            {(pipelines?.items || []).length === 0 && <p className="text-sm text-slate-600">Sem metricas de pipeline.</p>}
          </div>
        </div>

        <div className="bg-slate-800/60 border border-slate-700/50 rounded-2xl p-5">
          <h2 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-4">Source Heartbeats</h2>
          <p className="text-[11px] text-slate-500 mb-3">
            {status?.status_basis || 'healthy/stale/offline por janela de heartbeat.'}
          </p>
          <div className="space-y-2 max-h-[460px] overflow-y-auto pr-1">
            {(sources?.items || []).map((s: any) => (
              <div key={`${s.source_type}:${s.sensor_id}`} className="bg-slate-700/30 rounded-lg p-3">
                <div className="flex justify-between text-xs mb-1">
                  <span className="text-slate-200 font-semibold">{s.sensor_id}</span>
                  <span className={statusColor(s.quality_status || s.status)}>{s.quality_status || s.status}</span>
                </div>
            <p className="text-[10px] text-slate-500">
                  {s.source_type} | tenant={s.tenant || 'n/a'} | segment={s.segment || 'n/a'}
                </p>
                <p className="text-[10px] text-slate-500">
                  last_seen={s.last_seen ? new Date(s.last_seen).toLocaleString('pt-BR') : 'n/a'}
                </p>
                <p className="text-[10px] text-slate-500">quality={s.quality_status || s.status}</p>
                {s.clock_skew_seconds ? (
                  <p className="text-[10px] text-amber-400">clock_skew={Math.round(s.clock_skew_seconds)}s</p>
                ) : null}
                <p className="text-[10px] text-slate-500">lag={Math.round(s.lag_seconds || 0)}s</p>
                <p className="text-[10px] text-slate-500">
                  sem_doc_novo={typeof s.minutes_since_last_new_doc === 'number' ? `${s.minutes_since_last_new_doc}m` : 'n/a'}
                </p>
                <p className="text-[10px] text-slate-500">
                  sem_sucesso={typeof s.minutes_since_last_success === 'number' ? `${s.minutes_since_last_success}m` : 'n/a'}
                </p>
              </div>
            ))}
            {(sources?.items || []).length === 0 && <p className="text-sm text-slate-600">Sem fontes telemetricas ativas.</p>}
          </div>
        </div>
      </div>

      {collectionHealth && (
        <div className="mt-6 bg-slate-800/60 border border-slate-700/50 rounded-2xl p-5">
          <h2 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-4">Collection Health</h2>
          <p className="text-[11px] text-slate-500 mb-3">
            total_states={collectionHealth.total_states} | retry_due={collectionHealth.retry_due}
          </p>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {Object.entries(collectionHealth.by_protocol || {}).map(([protocol, stateMap]) => (
              <div key={protocol} className="bg-slate-700/30 rounded-lg p-3">
                <p className="text-xs font-semibold text-slate-200 uppercase">{protocol}</p>
                <p className="text-[11px] text-slate-500 mt-1">
                  {Object.entries(stateMap as Record<string, number>).map(([statusKey, count]) => `${statusKey}=${count}`).join(' | ') || 'sem estado'}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function statusColor(status: string) {
  if (status === 'clock_skew') return 'text-amber-300';
  if (status === 'healthy') return 'text-emerald-400';
  if (status === 'stale') return 'text-amber-400';
  return 'text-slate-500';
}

function StatCard({ label, value, icon, color }: { label: string; value: any; icon: any; color: string }) {
  const colors: Record<string, string> = {
    blue: 'bg-blue-500/10 border-blue-500/20 text-blue-400',
    emerald: 'bg-emerald-500/10 border-emerald-500/20 text-emerald-400',
    amber: 'bg-amber-500/10 border-amber-500/20 text-amber-400',
    slate: 'bg-slate-500/10 border-slate-500/20 text-slate-300',
    red: 'bg-red-500/10 border-red-500/20 text-red-400',
  };
  return (
    <div className={`border rounded-xl p-4 flex items-center gap-3 ${colors[color] || colors.blue}`}>
      {icon}
      <div>
        <p className="text-lg font-bold">{value}</p>
        <p className="text-[10px] opacity-60 uppercase tracking-wider">{label}</p>
      </div>
    </div>
  );
}

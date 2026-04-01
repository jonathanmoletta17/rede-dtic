import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import KPICard from '../components/KPICard';
import { Users, Monitor, AlertTriangle, ArrowRight } from 'lucide-react';

export default function Correlation() {
  const [summary, setSummary] = useState<any>(null);
  const [orphans, setOrphans] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [lastUpdatedAt, setLastUpdatedAt] = useState<string | null>(null);
  const navigate = useNavigate();

  const navigateIdentity = (username: string) => {
    navigate(`/identities/${encodeURIComponent(username)}`);
  };

  const load = async (silent = false) => {
    if (silent) setRefreshing(true);
    else setLoading(true);
    try {
      const [s, o] = await Promise.all([api.metricsSummary(), api.mismatches()]);
      setSummary(s);
      setOrphans(o);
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
  }, []);

  if (loading) {
    return (
      <div className="animate-pulse">
        <div className="h-8 bg-slate-700/40 rounded w-64 mb-4" />
        <div className="h-64 bg-slate-800/60 rounded-2xl" />
      </div>
    );
  }

  return (
    <div>
      <h1 className="text-2xl font-bold mb-1">Correlacao identity-asset</h1>
      <p className="text-sm text-slate-500 mb-2">
        Visao legada de relacionamento por glpi_user/contact. Use como apoio tecnico, nao como contrato principal.
      </p>
      <p className="text-[11px] text-slate-500 mb-6">
        Ultima atualizacao: {lastUpdatedAt ? new Date(lastUpdatedAt).toLocaleString('pt-BR') : 'n/a'}
        {refreshing && ' • atualizando...'}
      </p>

      {summary && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-8">
          <KPICard label="Total Identidades" value={summary.identities.total} icon={<Users size={24} />} color="blue" />
          <KPICard label="Total Assets" value={summary.assets.total} icon={<Monitor size={24} />} color="blue" />
          <KPICard label="Identidades Ativas" value={summary.identities.active} icon={<Users size={24} />} color="green" />
          <KPICard
            label="Assets sem Dono"
            value={orphans?.assets_without_identities?.length || 0}
            icon={<AlertTriangle size={24} />}
            color="amber"
          />
        </div>
      )}

      {summary && (
        <div className="grid grid-cols-2 gap-4 mb-8">
          <CoverageBar label="Identidades com Asset" pct={summary.coverage_pct.identities} />
          <CoverageBar label="Assets com Dono" pct={summary.coverage_pct.assets} />
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-slate-800/60 border border-slate-700/50 rounded-2xl p-5">
          <h2 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-4 flex items-center gap-2">
            <Users size={14} /> Identidades sem Asset ({orphans?.active_users_without_assets?.length || 0})
          </h2>
          <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
            {(orphans?.active_users_without_assets || []).slice(0, 50).map((u: any) => (
              <div
                key={`${u.username}:${u.primary_context || 'none'}`}
                onClick={() => navigateIdentity(u.username)}
                className="bg-slate-700/30 hover:bg-slate-700/50 cursor-pointer transition-colors rounded-lg p-3 flex justify-between items-center group"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <p className="text-sm font-mono text-blue-400">{u.username}</p>
                    <ContextBadge contexts={u.contexts || []} />
                  </div>
                  <p className="text-[10px] text-slate-500 truncate max-w-[240px]">{u.display_name || u.dn || '-'}</p>
                </div>
                <ArrowRight size={14} className="text-slate-600 opacity-0 group-hover:opacity-100 transition-opacity" />
              </div>
            ))}
            {(orphans?.active_users_without_assets?.length || 0) === 0 && (
              <p className="text-sm text-slate-600">Nenhuma</p>
            )}
          </div>
        </div>

        <div className="bg-slate-800/60 border border-slate-700/50 rounded-2xl p-5">
          <h2 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-4 flex items-center gap-2">
            <Monitor size={14} /> Assets sem Dono ({orphans?.assets_without_identities?.length || 0})
          </h2>
          <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
            {(orphans?.assets_without_identities || []).slice(0, 50).map((a: any) => (
              <div
                key={a.id}
                onClick={() => navigate(`/assets/${a.id}`)}
                className="bg-slate-700/30 hover:bg-slate-700/50 cursor-pointer transition-colors rounded-lg p-3 flex justify-between items-center group"
              >
                <div>
                  <p className="text-sm font-medium text-slate-200">{a.name}</p>
                  <p className="text-[10px] text-slate-500">
                    {a.ip || '-'} | {a.os_name || '-'} | {a.serial || '-'}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <span
                    className={`text-[10px] ${
                      a.online_status === 'online'
                        ? 'text-emerald-400'
                        : a.online_status === 'offline'
                          ? 'text-slate-400'
                          : 'text-amber-300'
                    }`}
                  >
                    {formatOnlineStatus(a.online_status)}
                  </span>
                  <ArrowRight
                    size={14}
                    className="text-slate-600 opacity-0 group-hover:opacity-100 transition-opacity"
                  />
                </div>
              </div>
            ))}
            {(orphans?.assets_without_identities?.length || 0) === 0 && <p className="text-sm text-slate-600">Nenhum</p>}
          </div>
        </div>
      </div>
    </div>
  );
}

function ContextBadge({ contexts }: { contexts: string[] }) {
  const normalized = (contexts || []).map((ctx) => String(ctx).toLowerCase());
  const hasDtic = normalized.includes('dtic');
  const hasSis = normalized.includes('sis');
  let label = 'Sem contexto';
  if (hasDtic && hasSis) label = 'DTIC+SIS';
  else if (hasDtic) label = 'DTIC';
  else if (hasSis) label = 'SIS';
  return <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-slate-700/60 text-slate-300">{label}</span>;
}

function formatOnlineStatus(status?: string) {
  if (status === 'online') return 'Online';
  if (status === 'offline') return 'Offline';
  return 'Sem telemetria';
}

function CoverageBar({ label, pct }: { label: string; pct: number }) {
  const color = pct >= 80 ? 'bg-emerald-500' : pct >= 50 ? 'bg-amber-500' : 'bg-red-500';
  return (
    <div className="bg-slate-800/60 border border-slate-700/50 rounded-2xl p-5">
      <div className="flex justify-between mb-2">
        <span className="text-xs font-medium text-slate-400">{label}</span>
        <span className="text-xs font-bold text-slate-200">{pct}%</span>
      </div>
      <div className="h-2 bg-slate-700 rounded-full overflow-hidden">
        <div className={`h-full ${color} rounded-full transition-all duration-700`} style={{ width: `${Math.min(pct, 100)}%` }} />
      </div>
    </div>
  );
}

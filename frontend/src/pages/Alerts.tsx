import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import { ShieldAlert, CheckCircle, Monitor, Users, Activity } from 'lucide-react';

export default function Alerts() {
  const [alerts, setAlerts] = useState<any[]>([]);
  const [stats, setStats] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [filter, setFilter] = useState('all');
  const [includeResolved, setIncludeResolved] = useState(false);
  const [lastUpdatedAt, setLastUpdatedAt] = useState<string | null>(null);
  const navigate = useNavigate();

  const navigateIdentity = (username: string, tenant?: string) => {
    const params = new URLSearchParams();
    if (tenant) params.set('tenant', tenant);
    navigate(`/identities/${encodeURIComponent(username)}${params.toString() ? `?${params.toString()}` : ''}`);
  };

  const load = async (silent = false) => {
    if (silent) setRefreshing(true);
    else setLoading(true);
    try {
      const params = new URLSearchParams();
      if (filter !== 'all') params.set('severity', filter);
      if (includeResolved) params.set('include_resolved', 'true');

      const [a, d] = await Promise.all([api.alerts(params.toString()), api.dashboard()]);
      setAlerts(a);
      setStats(d);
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
  }, [filter, includeResolved]);

  useEffect(() => {
    const timer = setInterval(() => load(true), 60000);
    return () => clearInterval(timer);
  }, [filter, includeResolved]);

  const resolve = async (id: number) => {
    await api.resolveAlert(id);
    await load(true);
  };

  return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2">
            <ShieldAlert className="text-red-400" /> Deteccoes e alertas
          </h1>
          <p className="text-sm text-slate-500 mt-1">Fila operacional de alertas gerados a partir das fontes hoje ativas</p>
          <p className="text-[11px] text-slate-500 mt-2">
            Ultima atualizacao: {lastUpdatedAt ? new Date(lastUpdatedAt).toLocaleString('pt-BR') : 'n/a'}
            {refreshing && ' • atualizando...'}
          </p>
        </div>
        <div className="flex gap-2">
          {['all', 'high', 'medium', 'low'].map((f) => (
            <button
              key={f}
              onClick={() => setFilter(f)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                filter === f ? 'bg-blue-600 text-white' : 'bg-slate-800 text-slate-400 hover:bg-slate-700'
              }`}
            >
              {f === 'all' ? 'Todos' : f.toUpperCase()}
            </button>
          ))}
          <button
            onClick={() => setIncludeResolved((v) => !v)}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
              includeResolved ? 'bg-amber-600/70 text-white' : 'bg-slate-800 text-slate-400 hover:bg-slate-700'
            }`}
          >
            {includeResolved ? 'Pendentes+Resolvidos' : 'Somente Pendentes'}
          </button>
        </div>
      </div>

      {stats && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
          <QuickStat label="Assets Monitorados" value={stats.total_assets} icon={<Monitor size={18} />} color="blue" />
          <QuickStat
            label="Identidades Ativas"
            value={stats.active_identities}
            icon={<Users size={18} />}
            color="purple"
          />
          <QuickStat
            label={`Online (${stats.online_window_minutes || 30}m)`}
            value={stats.online_assets}
            icon={<Activity size={18} />}
            color="emerald"
          />
          <QuickStat
            label="Alertas Pendentes"
            value={stats.total_alerts}
            icon={<ShieldAlert size={18} />}
            color={stats.total_alerts > 0 ? 'red' : 'emerald'}
          />
        </div>
      )}

      <div className="space-y-3">
        {loading ? (
          [...Array(3)].map((_, i) => <div key={i} className="h-20 bg-slate-800/60 rounded-2xl animate-pulse" />)
        ) : alerts.length === 0 ? (
          <div className="bg-slate-800/60 border border-slate-700/50 rounded-2xl p-12 text-center">
            <CheckCircle size={48} className="mx-auto text-emerald-500/40 mb-3" />
            <p className="text-slate-500">Nenhum alerta ativo</p>
            <p className="text-xs text-slate-600 mt-2">
              Alertas sao gerados automaticamente quando anomalias de seguranca sao detectadas.
            </p>
          </div>
        ) : (
          alerts.map((a: any) => (
            <div
              key={a.id}
              className={`bg-slate-800/60 border rounded-2xl p-5 flex items-start justify-between ${
                a.severity?.toLowerCase() === 'high'
                  ? 'border-red-500/30'
                  : a.severity?.toLowerCase() === 'medium'
                    ? 'border-amber-500/30'
                    : 'border-slate-700/50'
              }`}
            >
              <div className="flex-1">
                <div className="flex items-center gap-2 mb-1">
                  <SeverityBadge severity={a.severity} />
                  <span className="text-sm font-semibold text-slate-200">{a.title}</span>
                  <span className="px-2 py-0.5 rounded text-[10px] bg-slate-700/60 text-slate-300 uppercase">
                    {a.environment || 'prod'}
                  </span>
                </div>
                <p className="text-xs text-slate-500">{a.description}</p>
                <div className="flex gap-4 mt-2 text-[10px] text-slate-600">
                  {a.username && (
                    <span
                      onClick={() => navigateIdentity(a.username, a.identity_tenant)}
                      className="cursor-pointer hover:text-blue-400 transition-colors"
                    >
                      User: <span className="text-slate-400">{a.username}</span>
                    </span>
                  )}
                  {a.asset_name && (
                    <span
                      onClick={() => navigate(`/assets/${a.asset_id}`)}
                      className="cursor-pointer hover:text-blue-400 transition-colors"
                    >
                      Asset: <span className="text-slate-400">{a.asset_name}</span>
                    </span>
                  )}
                  {a.asset_name && (
                    <span
                      className={
                        a.online_status === 'online'
                          ? 'text-emerald-400'
                          : a.online_status === 'offline'
                            ? 'text-slate-400'
                            : 'text-amber-300'
                      }
                    >
                      Status: {formatOnlineStatus(a.online_status)}
                    </span>
                  )}
                  {a.source_type && (
                    <span>
                      Fonte: <span className="text-slate-400">{a.source_type}</span>
                    </span>
                  )}
                  {a.sensor_id && (
                    <span>
                      Sensor: <span className="text-slate-400">{a.sensor_id}</span>
                    </span>
                  )}
                  {a.evidence_refs?.length > 0 && (
                    <span>
                      Evidencias: <span className="text-slate-400">{a.evidence_refs.join(', ')}</span>
                    </span>
                  )}
                  {a.created_at && <span>{new Date(a.created_at).toLocaleString('pt-BR')}</span>}
                </div>
              </div>
              {!a.is_resolved && (
                <button
                  onClick={() => resolve(a.id)}
                  className="ml-4 px-3 py-1.5 bg-emerald-600/20 text-emerald-400 hover:bg-emerald-600/40 rounded-lg text-xs font-medium transition-colors shrink-0"
                >
                  Resolver
                </button>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  );
}

function QuickStat({ label, value, icon, color }: { label: string; value: any; icon: any; color: string }) {
  const colors: Record<string, string> = {
    blue: 'bg-blue-500/10 border-blue-500/20 text-blue-400',
    purple: 'bg-purple-500/10 border-purple-500/20 text-purple-400',
    emerald: 'bg-emerald-500/10 border-emerald-500/20 text-emerald-400',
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

function SeverityBadge({ severity }: { severity: string }) {
  const s = (severity || '').toLowerCase();
  const colors: Record<string, string> = {
    high: 'bg-red-500/20 text-red-400',
    medium: 'bg-amber-500/20 text-amber-400',
    low: 'bg-blue-500/20 text-blue-400',
  };
  return (
    <span className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase ${colors[s] || 'bg-slate-700 text-slate-400'}`}>
      {severity}
    </span>
  );
}

function formatOnlineStatus(status?: string) {
  if (status === 'online') return 'Online';
  if (status === 'offline') return 'Offline';
  return 'Sem telemetria';
}

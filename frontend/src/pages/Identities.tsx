import { type ReactNode, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  Clock3,
  Lock,
  Search,
  ShieldCheck,
  UserCog,
  UsersRound,
} from 'lucide-react';

import { api, DataQualityResponse } from '../api/client';

export default function Identities() {
  const [data, setData] = useState<any>({ items: [], total: 0 });
  const [quality, setQuality] = useState<DataQualityResponse | null>(null);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();

  const navigateIdentity = (username: string) => {
    navigate(`/identities/${encodeURIComponent(username)}`);
  };

  const load = (q?: string) => {
    setLoading(true);
    const params = new URLSearchParams();
    if (q) params.set('search', q);
    params.set('limit', '500');
    Promise.all([api.identityMetrics(params.toString()), api.dataQuality()])
      .then(([identityPayload, qualityPayload]) => {
        setData(identityPayload);
        setQuality(qualityPayload);
      })
      .catch(console.error)
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, []);

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    load(search);
  };

  const adNeedsAttention =
    !!quality &&
    (quality.identity_ad_coverage_pct < 80 ||
      quality.ad_sync_status !== 'healthy' ||
      quality.identities_with_bad_pwd > 0);

  return (
    <div>
      <div className="flex items-center justify-between mb-6 gap-4">
        <div>
          <h1 className="text-2xl font-bold">Identidade e acesso</h1>
          <p className="text-sm text-slate-500 mt-1">
            Visao canonica de identidades com AD real, leitura de risco e contexto operacional de autenticacao.
          </p>
          <p className="text-[11px] text-slate-500 mt-2">{data.total} identidades na visao atual</p>
        </div>
        <form onSubmit={handleSearch} className="flex gap-2">
          <div className="relative">
            <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Buscar username, nome, DN..."
              className="pl-9 pr-4 py-2 bg-slate-800 border border-slate-700 rounded-xl text-sm text-slate-200 placeholder-slate-500 focus:outline-none focus:border-blue-500 w-72 transition-colors"
            />
          </div>
        </form>
      </div>

      {quality && adNeedsAttention && (
        <div className="mb-6 rounded-2xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-amber-100">
          <p className="font-medium">A leitura de identidade ainda exige contexto operacional.</p>
          <p className="mt-1 text-xs text-amber-100/80">
            Cobertura DN em {quality.identity_ad_coverage_pct}%, último logon em{' '}
            {quality.identity_last_logon_coverage_pct}% e sync AD em estado{' '}
            <span className="font-semibold uppercase">{quality.ad_sync_status}</span>. Use os painéis abaixo para
            entender frescor, contas críticas e distribuição por OU.
          </p>
        </div>
      )}

      {quality && (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-6 gap-4 mb-6">
            <MiniStat label="Cobertura DN" value={`${quality.identity_ad_coverage_pct}%`} icon={<UsersRound size={16} />} />
            <MiniStat label="Ultimo logon" value={`${quality.identity_last_logon_coverage_pct}%`} icon={<Clock3 size={16} />} />
            <MiniStat label="Com bad pwd" value={quality.identities_with_bad_pwd} icon={<AlertTriangle size={16} />} />
            <MiniStat label="Desabilitadas" value={quality.identities_disabled} icon={<Lock size={16} />} />
            <MiniStat label="Service accounts" value={quality.identities_service_accounts} icon={<UserCog size={16} />} />
            <MiniStat label="Bloqueadas" value={quality.identities_locked} icon={<ShieldCheck size={16} />} />
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-3 gap-6 mb-6">
            <section className="rounded-2xl border border-slate-700/50 bg-slate-800/60 p-5 xl:col-span-1">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-4">Sync AD</h2>
              <div className="space-y-3">
                <div className="flex items-center justify-between rounded-lg bg-slate-700/30 px-3 py-2">
                  <span className="text-slate-400 text-sm">Status</span>
                  <SyncBadge status={quality.ad_sync_status} />
                </div>
                <MetricRow label="Modo" value={quality.ad_sync_mode === 'scheduled' ? 'Agendado' : 'Execucao manual'} />
                <MetricRow label="Tenant AD" value={quality.ad_sync_scope_tenant.toUpperCase()} />
                <MetricRow label="Ultimo sync" value={formatDateTime(quality.ad_last_sync_at)} />
                <MetricRow
                  label="Idade do sync"
                  value={quality.ad_sync_age_minutes != null ? `${quality.ad_sync_age_minutes} min` : 'n/a'}
                />
                <MetricRow label="Janela esperada" value={`${quality.ad_sync_expected_interval_minutes} min`} />
              </div>
            </section>

            <section className="rounded-2xl border border-slate-700/50 bg-slate-800/60 p-5 xl:col-span-1">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-4">
                Top usuarios com erro de senha
              </h2>
              {quality.top_bad_password_users.length === 0 ? (
                <p className="text-sm text-slate-500">Nenhum usuário com `badPwdCount` acima de zero.</p>
              ) : (
                <div className="space-y-2">
                  {quality.top_bad_password_users.map((item) => (
                    <button
                      key={item.username}
                      type="button"
                      onClick={() => navigateIdentity(item.username)}
                      className="w-full rounded-lg bg-slate-700/30 px-3 py-3 text-left hover:bg-slate-700/50 transition-colors"
                    >
                      <div className="flex items-center justify-between gap-3">
                        <div className="min-w-0">
                          <p className="text-sm font-medium text-slate-100 truncate">
                            {item.display_name || item.username}
                          </p>
                          <p className="text-[11px] text-slate-500 truncate">{item.username}</p>
                        </div>
                        <span className="rounded px-2 py-0.5 text-[10px] font-bold bg-amber-500/20 text-amber-300">
                          {item.bad_pwd_count}
                        </span>
                      </div>
                      <p className="mt-2 text-[11px] text-slate-500">
                        {item.is_service_account ? 'service account' : item.is_active ? 'ativo' : 'inativo'} | ultimo
                        logon: {formatUnix(item.last_logon_timestamp)}
                      </p>
                    </button>
                  ))}
                </div>
              )}
            </section>

            <section className="rounded-2xl border border-slate-700/50 bg-slate-800/60 p-5 xl:col-span-1">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-4">Principais OUs</h2>
              {quality.top_organizational_units.length === 0 ? (
                <p className="text-sm text-slate-500">Nenhuma OU relevante identificada nas identidades com DN.</p>
              ) : (
                <div className="space-y-2">
                  {quality.top_organizational_units.map((item) => (
                    <div key={item.ou} className="rounded-lg bg-slate-700/30 px-3 py-3">
                      <div className="flex items-center justify-between gap-3">
                        <p className="text-sm font-medium text-slate-100">{item.ou}</p>
                        <span className="text-xs font-bold text-blue-400">{item.count}</span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>
        </>
      )}

      <div className="bg-slate-800/60 border border-slate-700/50 rounded-2xl overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-slate-700/50 text-left text-xs text-slate-500 uppercase tracking-wider">
              <th className="px-5 py-3">Username</th>
              <th className="px-5 py-3">Nome</th>
              <th className="px-5 py-3">Contexto</th>
              <th className="px-5 py-3">Status</th>
              <th className="px-5 py-3">Risk</th>
              <th className="px-5 py-3">Bad Pwd</th>
              <th className="px-5 py-3">Failed 24h</th>
              <th className="px-5 py-3">Tipo</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              [...Array(5)].map((_, i) => (
                <tr key={i} className="border-b border-slate-700/30">
                  <td colSpan={8} className="px-5 py-4">
                    <div className="h-4 bg-slate-700/40 rounded animate-pulse" />
                  </td>
                </tr>
              ))
            ) : data.items.length === 0 ? (
              <tr>
                <td colSpan={8} className="px-5 py-12 text-center text-slate-600">
                  Nenhuma identidade encontrada
                </td>
              </tr>
            ) : (
              data.items.map((i: any) => (
                <tr
                  key={i.username}
                  onClick={() => navigateIdentity(i.username)}
                  className="border-b border-slate-700/30 hover:bg-slate-700/30 cursor-pointer transition-colors"
                >
                  <td className="px-5 py-3 font-mono text-xs text-blue-400">{i.username}</td>
                  <td className="px-5 py-3 text-slate-300 text-xs">{i.display_name || '—'}</td>
                  <td className="px-5 py-3">
                    <ContextBadge contexts={i.contexts || []} />
                  </td>
                  <td className="px-5 py-3">
                    {i.is_active ? (
                      <span className="text-emerald-400 text-xs">Ativo</span>
                    ) : (
                      <span className="text-slate-600 text-xs">Inativo</span>
                    )}
                  </td>
                  <td className="px-5 py-3">
                    <RiskBadge score={i.risk_score} />
                  </td>
                  <td className="px-5 py-3">
                    {i.bad_pwd_count > 0 ? (
                      <span className="text-amber-400 text-xs font-medium flex items-center gap-1">
                        <AlertTriangle size={12} />
                        {i.bad_pwd_count}
                      </span>
                    ) : (
                      <span className="text-slate-600 text-xs">0</span>
                    )}
                  </td>
                  <td className="px-5 py-3">
                    {i.siem_failed_logon_24h > 0 ? (
                      <span className="text-red-400 text-xs font-bold">{i.siem_failed_logon_24h}</span>
                    ) : (
                      <span className="text-slate-600 text-xs">0</span>
                    )}
                  </td>
                  <td className="px-5 py-3">
                    {i.is_service_account ? (
                      <span className="px-2 py-0.5 rounded text-[10px] bg-purple-500/20 text-purple-400 font-semibold">
                        SERVICE
                      </span>
                    ) : (
                      <span className="text-slate-600 text-xs">User</span>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function MiniStat({
  label,
  value,
  icon,
}: {
  label: string;
  value: string | number;
  icon: ReactNode;
}) {
  return (
    <div className="rounded-xl border border-slate-700/50 bg-slate-800/60 px-4 py-3">
      <div className="flex items-center gap-2 text-slate-400 mb-2">{icon}</div>
      <p className="text-lg font-bold text-slate-100">{value}</p>
      <p className="text-[10px] uppercase tracking-wider text-slate-500">{label}</p>
    </div>
  );
}

function MetricRow({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="flex items-center justify-between rounded-lg bg-slate-700/30 px-3 py-2">
      <span className="text-slate-400 text-sm">{label}</span>
      <span className="font-medium text-slate-100 text-sm">{value}</span>
    </div>
  );
}

function SyncBadge({ status }: { status: string }) {
  const normalized = String(status || '').toLowerCase();
  if (normalized === 'healthy') {
    return <span className="rounded px-2 py-0.5 text-[10px] font-bold bg-emerald-500/20 text-emerald-400">HEALTHY</span>;
  }
  if (normalized === 'stale') {
    return <span className="rounded px-2 py-0.5 text-[10px] font-bold bg-amber-500/20 text-amber-300">STALE</span>;
  }
  return <span className="rounded px-2 py-0.5 text-[10px] font-bold bg-slate-700/60 text-slate-300">MISSING</span>;
}

function RiskBadge({ score }: { score: number }) {
  const color =
    score >= 70
      ? 'bg-red-500/20 text-red-400'
      : score >= 40
        ? 'bg-amber-500/20 text-amber-400'
        : 'bg-slate-700/60 text-slate-400';
  return <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${color}`}>{score}</span>;
}

function ContextBadge({ contexts }: { contexts: string[] }) {
  const normalized = (contexts || []).map((ctx) => String(ctx).toLowerCase());
  const hasDtic = normalized.includes('dtic');
  const hasSis = normalized.includes('sis');
  let label = 'Sem contexto';
  if (hasDtic && hasSis) label = 'DTIC+SIS';
  else if (hasDtic) label = 'DTIC';
  else if (hasSis) label = 'SIS';
  return (
    <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-slate-700/60 text-slate-300">{label}</span>
  );
}

function formatDateTime(value?: string | null) {
  if (!value) return 'n/a';
  return new Date(value).toLocaleString('pt-BR');
}

function formatUnix(value?: number | null) {
  if (!value) return 'n/a';
  return new Date(value * 1000).toLocaleString('pt-BR');
}

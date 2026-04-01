import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { AlertTriangle, Lock, LogIn, LogOut, RefreshCw, ShieldAlert, UserRoundX, UsersRound } from 'lucide-react';

import { api, AuthSignalsResponse, ServiceDeskResponse } from '../api/client';

const EVENT_LABELS: Record<string, string> = {
  failed_logon: 'Falha de logon',
  logon_success: 'Logon',
  logoff: 'Logoff',
  screen_lock: 'Tela bloqueada',
  screen_unlock: 'Tela desbloqueada',
  account_lockout: 'Conta bloqueada',
};

const ACTIVE_REFRESH_MS = 15000;
const HIDDEN_REFRESH_MS = 60000;
const MAX_BACKOFF_MS = 120000;
const REQUEST_TIMEOUT_MS = 30000;

type RefreshState = 'idle' | 'refreshing' | 'healthy' | 'degraded';

export default function AuthFailuresLockouts() {
  const [signals, setSignals] = useState<AuthSignalsResponse | null>(null);
  const [serviceDesk, setServiceDesk] = useState<ServiceDeskResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshState, setRefreshState] = useState<RefreshState>('idle');
  const [lastUpdatedAt, setLastUpdatedAt] = useState<string | null>(null);
  const [nextRefreshAt, setNextRefreshAt] = useState<number | null>(null);
  const refreshNowRef = useRef<(() => Promise<void>) | null>(null);
  const navigate = useNavigate();

  useEffect(() => {
    let cancelled = false;
    let inFlight = false;
    let retryCount = 0;
    let timerId: ReturnType<typeof setTimeout> | null = null;
    let activeController: AbortController | null = null;

    const clearScheduled = () => {
      if (timerId) {
        clearTimeout(timerId);
        timerId = null;
      }
      if (!cancelled) setNextRefreshAt(null);
    };

    const baseInterval = () => (document.visibilityState === 'visible' ? ACTIVE_REFRESH_MS : HIDDEN_REFRESH_MS);

    const schedule = (delayMs: number, execute: () => Promise<void>) => {
      clearScheduled();
      if (cancelled) return;
      const boundedDelay = Math.max(1000, delayMs);
      setNextRefreshAt(Date.now() + boundedDelay);
      timerId = setTimeout(() => {
        void execute();
      }, boundedDelay);
    };

    const refresh = async () => {
      if (cancelled || inFlight) return;
      inFlight = true;
      setRefreshState('refreshing');
      const controller = new AbortController();
      activeController = controller;

      try {
        const [signalsPayload, serviceDeskPayload] = await Promise.all([
          api.authSignals(24, 20, 120, { timeoutMs: REQUEST_TIMEOUT_MS, signal: controller.signal }),
          api.serviceDeskSummary({ timeoutMs: REQUEST_TIMEOUT_MS, signal: controller.signal }),
        ]);
        if (cancelled || activeController !== controller) return;

        setSignals(signalsPayload);
        setServiceDesk(serviceDeskPayload);
        setLoading(false);
        setRefreshState('healthy');
        setLastUpdatedAt(new Date().toISOString());

        retryCount = 0;
        schedule(baseInterval(), refresh);
      } catch (error) {
        if (cancelled) return;
        console.error(error);
        setLoading(false);
        setRefreshState('degraded');
        retryCount += 1;

        const retryDelay = Math.min(
          Math.max(baseInterval(), ACTIVE_REFRESH_MS * 2 ** (retryCount - 1)),
          MAX_BACKOFF_MS,
        );
        schedule(retryDelay, refresh);
      } finally {
        if (activeController === controller) {
          activeController = null;
        }
        inFlight = false;
      }
    };

    refreshNowRef.current = refresh;

    const onVisibilityChange = () => {
      if (cancelled) return;
      if (document.visibilityState === 'visible') {
        void refresh();
        return;
      }
      schedule(HIDDEN_REFRESH_MS, refresh);
    };

    const onOnline = () => {
      if (cancelled) return;
      void refresh();
    };

    document.addEventListener('visibilitychange', onVisibilityChange);
    window.addEventListener('online', onOnline);
    void refresh();

    return () => {
      cancelled = true;
      activeController?.abort();
      activeController = null;
      refreshNowRef.current = null;
      clearScheduled();
      document.removeEventListener('visibilitychange', onVisibilityChange);
      window.removeEventListener('online', onOnline);
    };
  }, []);

  const authBucket = useMemo(() => {
    return serviceDesk?.buckets?.find((bucket) => bucket.bucket === 'auth') || null;
  }, [serviceDesk]);

  const statusTone =
    refreshState === 'healthy'
      ? 'bg-emerald-500/20 text-emerald-300'
      : refreshState === 'degraded'
        ? 'bg-amber-500/20 text-amber-300'
        : 'bg-slate-600/30 text-slate-300';

  if (loading) {
    return (
      <div className="animate-pulse">
        <div className="h-8 w-72 rounded bg-slate-700/40 mb-6" />
        <div className="grid grid-cols-2 lg:grid-cols-6 gap-4 mb-6">
          {[...Array(6)].map((_, index) => (
            <div key={index} className="h-24 rounded-2xl bg-slate-800/60" />
          ))}
        </div>
        <div className="h-80 rounded-2xl bg-slate-800/60" />
      </div>
    );
  }

  if (!signals) {
    return <p className="text-slate-500">Falha ao carregar sinais de autenticacao.</p>;
  }

  const handleManualRefresh = async () => {
    await refreshNowRef.current?.();
  };

  return (
    <div>
      <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Falhas e Lockouts</h1>
          <p className="text-sm text-slate-500 mt-1">
            Leitura operacional de falhas de senha, bloqueios e eventos de autenticacao nas ultimas{' '}
            {signals.window_hours}h.
          </p>
          <p className="text-[11px] text-slate-500 mt-2">
            Gerado em {formatDateTime(signals.generated_at)}.
          </p>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px]">
            <span className={`rounded px-2 py-0.5 font-semibold ${statusTone}`}>
              {refreshState === 'healthy' ? 'AUTO: OK' : refreshState === 'degraded' ? 'AUTO: RECONEXAO' : 'AUTO: SINCRONIZANDO'}
            </span>
            <span className="text-slate-500">ultima atualizacao: {formatDateTime(lastUpdatedAt)}</span>
            <span className="text-slate-500">proxima tentativa: {formatDateTime(nextRefreshAt ? new Date(nextRefreshAt).toISOString() : null)}</span>
          </div>
        </div>
        <button
          type="button"
          onClick={handleManualRefresh}
          disabled={refreshState === 'refreshing'}
          className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-800/70 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-700/60 disabled:opacity-50 disabled:cursor-not-allowed"
        >
          <RefreshCw size={14} className={refreshState === 'refreshing' ? 'animate-spin' : ''} />
          Atualizar agora
        </button>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-6 gap-4 mb-6">
        <StatCard label="Falhas 24h" value={signals.summary.failed_logon_24h} icon={<ShieldAlert size={16} />} />
        <StatCard label="Usuarios afetados" value={signals.summary.distinct_failed_users_24h} icon={<UsersRound size={16} />} />
        <StatCard label="Lockouts 24h" value={signals.summary.lockout_events_24h} icon={<Lock size={16} />} />
        <StatCard label="Bloqueadas agora" value={signals.summary.locked_identities_now} icon={<UserRoundX size={16} />} />
        <StatCard label="Com bad pwd" value={signals.summary.identities_with_bad_pwd_now} icon={<AlertTriangle size={16} />} />
        <StatCard label="Tickets auth abertos" value={authBucket?.open ?? 0} icon={<ShieldAlert size={16} />} />
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6 mb-6">
        <section className="rounded-2xl border border-slate-700/50 bg-slate-800/60 p-5 xl:col-span-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-4">
            Top usuarios com falha de logon (24h)
          </h2>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-slate-700/50 text-left text-xs text-slate-500 uppercase tracking-wider">
                  <th className="px-3 py-2">Usuario</th>
                  <th className="px-3 py-2">Falhas 24h</th>
                  <th className="px-3 py-2">Bad Pwd</th>
                  <th className="px-3 py-2">Lockout</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">Risco</th>
                </tr>
              </thead>
              <tbody>
                {signals.top_failed_users_24h.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-3 py-8 text-center text-slate-500">
                      Sem eventos de `failed_logon` na janela atual.
                    </td>
                  </tr>
                ) : (
                  signals.top_failed_users_24h.map((item) => (
                    <tr
                      key={item.username}
                      className="border-b border-slate-700/30 hover:bg-slate-700/30 cursor-pointer transition-colors"
                      onClick={() => navigate(`/identities/${encodeURIComponent(item.username)}`)}
                    >
                      <td className="px-3 py-2">
                        <p className="text-sm text-slate-100">{item.display_name || item.username}</p>
                        <p className="text-[11px] text-slate-500 font-mono">{item.username}</p>
                      </td>
                      <td className="px-3 py-2 text-red-300 font-semibold">{item.failed_logon_24h}</td>
                      <td className="px-3 py-2 text-amber-300">{item.bad_pwd_count}</td>
                      <td className="px-3 py-2">
                        {item.lockout_time > 0 ? (
                          <span className="text-[11px] font-semibold text-rose-300">SIM</span>
                        ) : (
                          <span className="text-[11px] text-slate-500">NAO</span>
                        )}
                      </td>
                      <td className="px-3 py-2">
                        {item.is_active ? (
                          <span className="text-[11px] text-emerald-300">Ativo</span>
                        ) : (
                          <span className="text-[11px] text-slate-500">Inativo</span>
                        )}
                      </td>
                      <td className="px-3 py-2">
                        <RiskBadge score={item.risk_score} />
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>

        <section className="rounded-2xl border border-slate-700/50 bg-slate-800/60 p-5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-4">
            Contas bloqueadas agora
          </h2>
          {signals.locked_identities.length === 0 ? (
            <p className="text-sm text-slate-500">Nenhuma conta bloqueada no estado atual.</p>
          ) : (
            <div className="space-y-2">
              {signals.locked_identities.slice(0, 12).map((item) => (
                <button
                  key={item.username}
                  type="button"
                  onClick={() => navigate(`/identities/${encodeURIComponent(item.username)}`)}
                  className="w-full rounded-lg bg-slate-700/30 px-3 py-3 text-left hover:bg-slate-700/50 transition-colors"
                >
                  <p className="text-sm font-medium text-slate-100 truncate">
                    {item.display_name || item.username}
                  </p>
                  <p className="text-[11px] text-slate-500 font-mono truncate">{item.username}</p>
                  <p className="mt-2 text-[11px] text-slate-400">
                    badPwd={item.bad_pwd_count} | ultimo logon: {formatUnix(item.last_logon_timestamp)}
                  </p>
                </button>
              ))}
            </div>
          )}
        </section>
      </div>

      <section className="rounded-2xl border border-slate-700/50 bg-slate-800/60 p-5">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-4">
          Timeline recente de autenticacao
        </h2>
        {signals.recent_auth_events.length === 0 ? (
          <p className="text-sm text-slate-500">Sem eventos recentes na janela atual.</p>
        ) : (
          <div className="space-y-2">
            {signals.recent_auth_events.map((event, index) => (
              <div key={`${event.timestamp || 'no-ts'}-${index}`} className="rounded-lg bg-slate-700/30 px-4 py-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2">
                    <EventIcon type={event.event_type} />
                    <span className="text-sm font-medium text-slate-100">
                      {EVENT_LABELS[event.event_type] || event.event_type}
                    </span>
                    <SeverityBadge severity={event.severity} />
                  </div>
                  <span className="text-[11px] text-slate-500">{formatDateTime(event.timestamp)}</span>
                </div>
                <p className="mt-1 text-[12px] text-slate-300">
                  usuario: <span className="font-mono text-slate-200">{event.username || 'n/a'}</span>
                  {' | '}
                  origem: <span className="text-slate-200">{event.source || 'n/a'}</span>
                  {event.object_id ? (
                    <>
                      {' | '}
                      objeto: <span className="text-slate-200">{event.object_id}</span>
                    </>
                  ) : null}
                </p>
                {event.details ? <p className="mt-1 text-[11px] text-slate-500">{event.details}</p> : null}
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function StatCard({ label, value, icon }: { label: string; value: string | number; icon: ReactNode }) {
  return (
    <div className="rounded-xl border border-slate-700/50 bg-slate-800/60 px-4 py-3">
      <div className="flex items-center gap-2 text-slate-400 mb-2">{icon}</div>
      <p className="text-lg font-bold text-slate-100">{value}</p>
      <p className="text-[10px] uppercase tracking-wider text-slate-500">{label}</p>
    </div>
  );
}

function EventIcon({ type }: { type: string }) {
  if (type === 'logon_success') return <LogIn size={15} className="text-emerald-400" />;
  if (type === 'logoff') return <LogOut size={15} className="text-slate-400" />;
  if (type === 'account_lockout') return <Lock size={15} className="text-rose-400" />;
  if (type === 'failed_logon') return <ShieldAlert size={15} className="text-red-400" />;
  return <AlertTriangle size={15} className="text-amber-400" />;
}

function SeverityBadge({ severity }: { severity?: string | null }) {
  const value = String(severity || 'info').toLowerCase();
  const tone =
    value === 'critical' || value === 'high'
      ? 'bg-rose-500/20 text-rose-300'
      : value === 'warning' || value === 'medium'
        ? 'bg-amber-500/20 text-amber-300'
        : 'bg-slate-600/30 text-slate-300';
  return <span className={`rounded px-2 py-0.5 text-[10px] font-semibold ${tone}`}>{value.toUpperCase()}</span>;
}

function RiskBadge({ score }: { score: number }) {
  if (score >= 70) return <span className="text-[11px] font-semibold text-rose-300">{score}</span>;
  if (score >= 40) return <span className="text-[11px] font-semibold text-amber-300">{score}</span>;
  return <span className="text-[11px] text-emerald-300">{score}</span>;
}

function formatDateTime(value?: string | null) {
  if (!value) return 'n/a';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString('pt-BR');
}

function formatUnix(value?: number | null) {
  if (!value || value <= 0) return 'n/a';
  const date = new Date(value * 1000);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString('pt-BR');
}

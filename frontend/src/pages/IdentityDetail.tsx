import { type ReactNode, useEffect, useState } from 'react';
import { useParams, useNavigate, useSearchParams } from 'react-router-dom';
import { Activity, ArrowLeft, Clock3, Monitor, ShieldAlert, User, UsersRound } from 'lucide-react';

import { api, IdentityProfileResponse } from '../api/client';

export default function IdentityDetail() {
  const { username } = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const [data, setData] = useState<IdentityProfileResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const tenant = searchParams.get('tenant') || undefined;

  useEffect(() => {
    if (!username) return;
    api.identityProfile(username, tenant)
      .then(setData)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [username, tenant]);

  if (loading) {
    return (
      <div className="animate-pulse">
        <div className="h-8 bg-slate-700/40 rounded w-64 mb-4" />
        <div className="h-64 bg-slate-800/60 rounded-2xl" />
      </div>
    );
  }
  if (error) return <p className="text-red-400">{error}</p>;
  if (!data) return null;

  const { identity: i, recent_events, associated_assets, ad_incidents, recent_tickets, siem_data, context_details } =
    data;

  return (
    <div>
      <button
        onClick={() => navigate('/identities')}
        className="flex items-center gap-2 text-sm text-slate-500 hover:text-slate-300 mb-4 transition-colors"
      >
        <ArrowLeft size={16} /> Voltar
      </button>

      <div className="flex items-center gap-3 mb-6 flex-wrap">
        <h1 className="text-2xl font-bold">{i.display_name || i.username}</h1>
        {i.is_active ? (
          <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-500/20 text-emerald-400 uppercase">
            Ativo
          </span>
        ) : (
          <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-slate-700 text-slate-500 uppercase">
            Inativo
          </span>
        )}
        {i.is_service_account ? (
          <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-purple-500/20 text-purple-400 uppercase">
            Service account
          </span>
        ) : null}
        {Number(i.lockout_time || 0) > 0 ? (
          <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-red-500/20 text-red-400 uppercase">
            Bloqueada
          </span>
        ) : null}
      </div>

      {ad_incidents?.length > 0 && (
        <div className="mb-6 space-y-2">
          {ad_incidents.map((inc, idx) => (
            <div
              key={idx}
              className="flex items-start gap-3 p-3 rounded-xl border bg-amber-500/10 border-amber-500/30 text-amber-400"
            >
              <ShieldAlert size={16} className="mt-0.5 shrink-0" />
              <div>
                <p className="text-sm font-semibold">{inc.title || inc.label}</p>
                <p className="text-xs opacity-80">{inc.description || inc.detail}</p>
              </div>
            </div>
          ))}
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <Section title="Perfil canônico" icon={<User size={16} />}>
          <InfoRow label="Username" value={i.username} />
          <InfoRow label="Display name" value={i.display_name} />
          <InfoRow label="Email" value={i.email} />
          <InfoRow label="DN (AD)" value={i.dn} multiline />
          <InfoRow label="Contextos" value={formatContexts(i.contexts)} />
          <InfoRow label="Contexto primário" value={i.primary_context?.toUpperCase()} />
          <InfoRow label="Service account" value={i.is_service_account ? 'Sim' : 'Não'} />
          <InfoRow label="Admin count" value={i.admin_count > 0 ? i.admin_count : null} />
          <InfoRow label="Bad password count" value={i.bad_pwd_count} />
          <InfoRow label="Logon count" value={i.logon_count} />
          <InfoRow label="Último logon (AD)" value={formatUnix(i.last_logon_timestamp)} />
          <InfoRow label="Pwd last set" value={formatUnix(i.pwd_last_set)} />
          <InfoRow label="Última senha incorreta" value={formatUnix(i.bad_password_time)} />
          <InfoRow label="Account expires" value={formatUnix(i.account_expires)} />
          <InfoRow label="Password expiry" value={formatUnix(i.password_expiry)} />
          <InfoRow label="Lockout time" value={formatUnix(i.lockout_time)} />
          <InfoRow label="Última observação no produto" value={formatDateTime(i.last_seen)} />
          <div className="mt-4 pt-4 border-t border-slate-700/50 flex justify-between items-center">
            <span className="text-xs text-slate-400 uppercase">Risk Score</span>
            <span
              className={`text-lg font-bold ${
                i.risk_score >= 70 ? 'text-red-400' : i.risk_score >= 40 ? 'text-amber-400' : 'text-emerald-400'
              }`}
            >
              {i.risk_score} <span className="text-xs font-normal opacity-50">/ 100</span>
            </span>
          </div>
        </Section>

        <Section title="Autenticação e eventos" icon={<Clock3 size={16} />}>
          <InfoRow label="Falhas 24h (SIEM)" value={siem_data?.failed_logon_24h ?? 0} />
          <InfoRow label="Último logon (SIEM)" value={formatDateTime(siem_data?.last_logon_event)} />
          <InfoRow label="Última falha (SIEM)" value={formatDateTime(siem_data?.last_failed_event)} />
          <div className="mt-4 space-y-2">
            {(recent_events || []).length === 0 ? (
              <p className="text-slate-600 text-sm">Sem eventos recentes</p>
            ) : (
              recent_events.map((ev, idx) => (
                <div key={idx} className="bg-slate-700/30 rounded-lg p-3">
                  <div className="flex justify-between gap-3">
                    <p className="text-xs font-semibold text-blue-400">{ev.event_type}</p>
                    <span className="text-[10px] text-slate-500">{formatDateTime(ev.timestamp)}</span>
                  </div>
                  <p className="text-xs text-slate-300 mt-1">{ev.details || 'Sem detalhe estruturado'}</p>
                  <p className="text-[10px] text-slate-500 mt-1">
                    Host: {ev.object_id || 'n/a'} | Source: {ev.source || 'n/a'}
                  </p>
                </div>
              ))
            )}
          </div>
        </Section>

        <Section title="Contextos" icon={<UsersRound size={16} />}>
          {(context_details || []).length === 0 ? (
            <p className="text-slate-600 text-sm">Sem detalhe por contexto</p>
          ) : (
            <div className="space-y-3">
              {context_details.map((ctx) => (
                <div key={`${ctx.tenant || 'n/a'}:${ctx.id}`} className="rounded-lg bg-slate-700/30 p-3">
                  <div className="flex items-center justify-between gap-3">
                    <p className="text-sm font-semibold text-slate-200">{String(ctx.tenant || 'n/a').toUpperCase()}</p>
                    <span className="text-[10px] text-slate-500">glpi_id={ctx.glpi_id ?? 'n/a'}</span>
                  </div>
                  <div className="mt-2 grid grid-cols-1 md:grid-cols-2 gap-2 text-[11px] text-slate-400">
                    <span>display={ctx.display_name || 'n/a'}</span>
                    <span>email={ctx.email || 'n/a'}</span>
                    <span>bad_pwd={ctx.bad_pwd_count ?? 0}</span>
                    <span>logon_count={ctx.logon_count ?? 0}</span>
                    <span>last_logon={formatUnix(ctx.last_logon_timestamp)}</span>
                    <span>last_seen={formatDateTime(ctx.last_seen)}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Section>

        <Section title="Assets vinculados" icon={<Monitor size={16} />}>
          {associated_assets?.length === 0 ? (
            <p className="text-slate-600 text-sm">Sem ativos vinculados</p>
          ) : (
            <div className="space-y-2">
              {associated_assets.map((a) => (
                <div
                  key={a.id}
                  onClick={() => navigate(`/assets/${a.id}`)}
                  className="flex items-center justify-between bg-slate-700/30 hover:bg-slate-700/50 cursor-pointer transition-colors rounded-lg p-3"
                >
                  <div>
                    <p className="text-sm font-medium text-slate-200">{a.hostname || a.name || '—'}</p>
                    <p className="text-[10px] text-slate-500">
                      {a.ip || '—'} | {a.os_name || 'Desconhecido'} | ultimo sinal {formatDateTime(a.last_telemetry_at)}
                    </p>
                  </div>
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
                </div>
              ))}
            </div>
          )}
        </Section>

        <Section title={`Chamados GLPI (${(recent_tickets || []).length})`} icon={<Activity size={16} />}>
          {(recent_tickets || []).length === 0 ? (
            <p className="text-slate-600 text-sm">Sem chamados vinculados</p>
          ) : (
            <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
              {(recent_tickets || []).map((t) => (
                <div key={t.id} className="bg-slate-700/30 rounded-lg p-3">
                  <div className="flex items-center gap-2 mb-1">
                    <TicketBadge status={t.status} />
                    <span className="text-xs text-slate-500">#{t.glpi_id}</span>
                  </div>
                  <p className="text-sm text-slate-200 truncate">{t.title}</p>
                  <p className="text-[10px] text-slate-600 mt-1">
                    Aberto: {formatDateTime(t.date_creation)}
                    {t.date_solved && ` | Resolvido: ${formatDateTime(t.date_solved)}`}
                  </p>
                </div>
              ))}
            </div>
          )}
        </Section>
      </div>
    </div>
  );
}

function Section({ title, icon, children }: { title: string; icon?: ReactNode; children: ReactNode }) {
  return (
    <div className="bg-slate-800/60 border border-slate-700/50 rounded-2xl p-5 flex flex-col">
      <h2 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-4 flex items-center gap-2">
        {icon}
        {title}
      </h2>
      <div className="flex-1">{children}</div>
    </div>
  );
}

function InfoRow({
  label,
  value,
  multiline = false,
}: {
  label: string;
  value: string | number | null | undefined;
  multiline?: boolean;
}) {
  if (value === null || value === undefined || value === '') return null;
  return (
    <div className="flex justify-between gap-4 py-1.5 border-b border-slate-700/30 last:border-0">
      <span className="text-xs text-slate-500">{label}</span>
      <span
        className={`text-xs text-slate-200 font-medium text-right ${multiline ? 'max-w-[70%] break-words' : 'max-w-[60%] truncate'}`}
      >
        {String(value)}
      </span>
    </div>
  );
}

function TicketBadge({ status }: { status: number }) {
  const map: Record<number, { label: string; color: string }> = {
    1: { label: 'Novo', color: 'bg-blue-500/20 text-blue-400' },
    2: { label: 'Em Andamento', color: 'bg-amber-500/20 text-amber-400' },
    3: { label: 'Planejado', color: 'bg-purple-500/20 text-purple-400' },
    4: { label: 'Pendente', color: 'bg-orange-500/20 text-orange-400' },
    5: { label: 'Resolvido', color: 'bg-emerald-500/20 text-emerald-400' },
    6: { label: 'Fechado', color: 'bg-slate-600/40 text-slate-400' },
  };
  const s = map[status] || { label: `Status ${status}`, color: 'bg-slate-700 text-slate-400' };
  return <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${s.color}`}>{s.label}</span>;
}

function formatOnlineStatus(status?: string) {
  if (status === 'online') return 'Online';
  if (status === 'offline') return 'Offline';
  return 'Sem telemetria';
}

function formatContexts(contexts?: string[]) {
  const list = (contexts || []).map((ctx) => String(ctx).toUpperCase());
  if (list.length === 0) return '—';
  return list.join(' + ');
}

function formatDateTime(value?: string | null) {
  if (!value) return 'n/a';
  return new Date(value).toLocaleString('pt-BR');
}

function formatUnix(value?: number | null) {
  if (!value) return 'n/a';
  return new Date(value * 1000).toLocaleString('pt-BR');
}

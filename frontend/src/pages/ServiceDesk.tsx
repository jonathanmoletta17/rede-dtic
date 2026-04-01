import { useEffect, useState } from 'react';
import { Ticket } from 'lucide-react';

import { api, ServiceDeskResponse } from '../api/client';

const BUCKET_LABELS: Record<string, string> = {
  auth: 'Autenticacao',
  network: 'Rede',
  device: 'Dispositivo',
  other: 'Outros',
};

export default function ServiceDesk() {
  const [data, setData] = useState<ServiceDeskResponse | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;

    const load = async () => {
      setLoading(true);
      try {
        const payload = await api.serviceDeskSummary();
        if (!cancelled) setData(payload);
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
        <div className="h-8 w-60 rounded bg-slate-700/40 mb-6" />
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {[...Array(4)].map((_, index) => (
            <div key={index} className="h-28 rounded-2xl bg-slate-800/60" />
          ))}
        </div>
      </div>
    );
  }

  if (!data) {
    return <p className="text-slate-500">Falha ao carregar Service Desk.</p>;
  }

  return (
    <div>
      <div className="mb-6">
        <h1 className="text-2xl font-bold flex items-center gap-2">
          <Ticket className="text-blue-400" />
          Service Desk
        </h1>
        <p className="text-sm text-slate-500 mt-1">
          Leitura operacional dos chamados para mostrar onde ainda falta correlacao com ativos e identidades.
        </p>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <StatCard label="Tickets" value={data.total_tickets} />
        <StatCard label="Abertos" value={data.open_tickets} />
        <StatCard label="Ligados a ativos" value={`${data.linked_asset_pct}%`} />
        <StatCard label="Ligados a identidades" value={`${data.linked_requester_pct}%`} />
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <section className="rounded-2xl border border-slate-700/50 bg-slate-800/60 p-5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-4">Buckets operacionais</h2>
          <div className="space-y-3">
            {data.buckets.map((bucket) => (
              <div key={bucket.bucket} className="rounded-lg bg-slate-700/30 px-4 py-3">
                <div className="flex justify-between text-sm text-slate-200">
                  <span>{BUCKET_LABELS[bucket.bucket] || bucket.bucket}</span>
                  <span>{bucket.total}</span>
                </div>
                <p className="mt-1 text-[11px] text-slate-500">abertos={bucket.open}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="rounded-2xl border border-slate-700/50 bg-slate-800/60 p-5">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-4">Tickets recentes</h2>
          <div className="space-y-3">
            {data.recent_tickets.map((ticket) => (
              <div key={ticket.id} className="rounded-lg bg-slate-700/30 px-4 py-3">
                <div className="flex items-center justify-between gap-3">
                  <p className="text-sm font-medium text-slate-100">{ticket.title || `Ticket ${ticket.id}`}</p>
                  <span className="rounded bg-slate-700 px-2 py-0.5 text-[10px] uppercase text-slate-300">
                    {BUCKET_LABELS[ticket.bucket] || ticket.bucket}
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-slate-500">
                  status={ticket.status} | asset_link={ticket.has_asset_link ? 'yes' : 'no'} | requester_link=
                  {ticket.has_requester_link ? 'yes' : 'no'}
                </p>
                <p className="mt-1 text-[11px] text-slate-500">
                  criado={ticket.date_creation ? new Date(ticket.date_creation).toLocaleString('pt-BR') : 'n/a'}
                </p>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}

function StatCard({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded-xl border border-slate-700/50 bg-slate-800/60 px-4 py-3">
      <p className="text-lg font-bold text-slate-100">{value}</p>
      <p className="text-[10px] uppercase tracking-wider text-slate-500">{label}</p>
    </div>
  );
}

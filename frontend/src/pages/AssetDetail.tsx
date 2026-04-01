import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { AlertTriangle, ArrowLeft, Cpu, Monitor, Network, Package, Search, ShieldAlert, ShieldCheck, Ticket, Users, Wifi } from 'lucide-react';

import { api } from '../api/client';

export default function AssetDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [swFilter, setSwFilter] = useState('');

  useEffect(() => {
    api.assetFullProfile(Number(id)).then(setData).catch(console.error).finally(() => setLoading(false));
  }, [id]);

  if (loading) {
    return (
      <div className="animate-pulse">
        <div className="h-8 bg-slate-700/40 rounded w-64 mb-4" />
        <div className="h-96 bg-slate-800/60 rounded-2xl" />
      </div>
    );
  }
  if (!data) return <p className="text-slate-500">Asset nao encontrado</p>;

  const {
    asset,
    network,
    sessions,
    alerts,
    monitors,
    softwares,
    tickets,
    inferences,
    fingerprint,
    protocol_status,
    attribute_facts,
    network_interfaces,
    attachments,
    source_snapshots,
    collection_state,
  } = data;

  const filteredSw = (softwares || []).filter(
    (s: any) =>
      !swFilter ||
      s.name?.toLowerCase().includes(swFilter.toLowerCase()) ||
      s.publisher?.toLowerCase().includes(swFilter.toLowerCase()),
  );

  return (
    <div>
      <button onClick={() => navigate(-1)} className="flex items-center gap-1 text-sm text-slate-500 hover:text-slate-300 mb-4 transition-colors">
        <ArrowLeft size={16} /> Voltar
      </button>

      <div className="flex items-center gap-4 mb-6">
        <div className="w-12 h-12 rounded-xl bg-gradient-to-br from-blue-500 to-indigo-600 flex items-center justify-center text-xl font-bold shadow-lg">
          {asset.device_type === 'server' ? 'SRV' : 'AST'}
        </div>
        <div>
          <h1 className="text-2xl font-bold text-slate-100">{asset.name || asset.hostname || `Asset ${asset.id}`}</h1>
          <p className="text-sm text-slate-500">{asset.ip || '-'} | {asset.os_name || '-'} | {asset.device_type || '-'}</p>
          {fingerprint?.category && (
            <p className="text-[11px] text-slate-500 mt-1">
              {fingerprint.category} / {fingerprint.subcategory || '-'} / {fingerprint.asset_profile || '-'} / {fingerprint.criticality || '-'}
            </p>
          )}
        </div>
        <AssetStatusBadge status={asset.online_status} />
      </div>

      {(inferences || []).length > 0 && (
        <div className="space-y-2 mb-6">
          {(inferences || []).map((inf: any, index: number) => (
            <div key={index} className={`flex items-center gap-2 p-3 rounded-xl text-sm ${inf.severity === 'critical' ? 'bg-red-500/10 border border-red-500/30 text-red-400' : 'bg-amber-500/10 border border-amber-500/30 text-amber-400'}`}>
              <AlertTriangle size={16} />
              <span className="font-semibold">{inf.label}:</span>
              <span>{inf.detail}</span>
            </div>
          ))}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Section title="Fingerprint e classificacao" icon={<ShieldCheck size={16} />}>
          <InfoRow label="Categoria" value={fingerprint?.category} />
          <InfoRow label="Subcategoria" value={fingerprint?.subcategory} />
          <InfoRow label="Perfil" value={fingerprint?.asset_profile} />
          <InfoRow label="Role" value={fingerprint?.role} />
          <InfoRow label="Criticidade" value={fingerprint?.criticality} />
          <InfoRow label="Confianca" value={fingerprint?.classification_confidence != null ? `${fingerprint.classification_confidence}%` : null} />
          <InfoRow label="Status" value={fingerprint?.fingerprint_status} />
          <InfoRow label="Ultima classificacao" value={formatDateTime(fingerprint?.last_classified_at)} />
          <InfoRow label="Proxima revalidacao" value={formatDateTime(fingerprint?.next_revalidate_at)} />
          {(fingerprint?.classification_reasons || []).length > 0 && (
            <div className="mt-3 flex flex-wrap gap-2">
              {(fingerprint.classification_reasons || []).map((reason: string) => (
                <span key={reason} className="px-2 py-1 rounded bg-slate-700/40 text-[10px] text-slate-300">{reason}</span>
              ))}
            </div>
          )}
        </Section>

        <Section title="Protocolos e retries" icon={<Network size={16} />}>
          {(collection_state || []).length === 0 ? <p className="text-slate-600 text-sm">Sem estado de coleta</p> : (
            <div className="space-y-2">
              {(collection_state || []).map((state: any) => (
                <div key={state.protocol} className="bg-slate-700/30 rounded-lg p-3">
                  <div className="flex items-center justify-between">
                    <p className="text-sm font-medium text-slate-200 uppercase">{state.protocol}</p>
                    <span className="text-[10px] text-slate-400">{state.eligibility_status}</span>
                  </div>
                  <p className="text-[10px] text-slate-500 mt-1">
                    sucesso: {formatDateTime(state.last_success_at) || 'n/a'} | falhas: {state.failure_count ?? 0}
                  </p>
                  <p className="text-[10px] text-slate-500">
                    proximo retry: {formatDateTime(state.next_retry_at) || 'n/a'}
                  </p>
                  {state.last_error && <p className="text-[10px] text-red-400 mt-1">{state.last_error}</p>}
                </div>
              ))}
            </div>
          )}
        </Section>

        <Section title="Informacoes do ativo" icon={<Monitor size={16} />}>
          <InfoRow label="Hostname" value={asset.hostname} />
          <InfoRow label="IP" value={asset.ip} />
          <InfoRow label="Serial" value={asset.serial} />
          <InfoRow label="GLPI ID" value={asset.glpi_id} />
          <InfoRow label="Fabricante" value={asset.manufacturer} />
          <InfoRow label="Modelo" value={asset.model} />
          <InfoRow label="Tipo" value={asset.device_type} />
          <InfoRow label="CPU" value={asset.cpu} />
          <InfoRow label="RAM" value={asset.ram_gb ? `${asset.ram_gb} GB` : null} />
          <InfoRow label="Disco total" value={asset.storage_total ? `${Math.round(asset.storage_total / 1024)} GB` : null} />
          <InfoRow label="Disco livre" value={asset.storage_free ? `${Math.round(asset.storage_free / 1024)} GB` : null} />
          <InfoRow label="SO" value={asset.os_name} />
          <InfoRow label="Antivirus" value={asset.antivirus_name} />
          <InfoRow label="AV ativo" value={asset.has_antivirus ? (asset.antivirus_is_active ? 'Sim' : 'Nao') : null} />
          <InfoRow label="MAC" value={asset.mac_address} />
          <InfoRow label="Usuario GLPI" value={asset.glpi_user} />
          <InfoRow label="Descoberta" value={asset.discovery_method} />
          <InfoRow label="Primeiro visto" value={formatDate(asset.first_seen)} />
          <InfoRow label="Ultimo visto" value={formatDate(asset.last_seen)} />
          <InfoRow label="Ultima telemetria" value={formatDateTime(asset.last_telemetry_at) || 'Sem telemetria'} />
        </Section>

        <Section title="Interfaces e conectividade" icon={<Wifi size={16} />}>
          {(network || []).length === 0 ? <p className="text-slate-600 text-sm">Sem interfaces</p> : (
            <div className="space-y-2">
              {(network || []).map((n: any, index: number) => (
                <div key={index} className="bg-slate-700/30 rounded-lg p-3">
                  <p className="text-sm font-medium text-slate-200">{n.port_name || 'Interface'}</p>
                  <p className="text-[10px] text-slate-500">IP: {n.ip_address || '-'} | MAC: {n.mac_address || '-'}</p>
                </div>
              ))}
            </div>
          )}
        </Section>

        <Section title={`Interfaces enriquecidas (${(network_interfaces || []).length})`} icon={<Network size={16} />}>
          {(network_interfaces || []).length === 0 ? <p className="text-slate-600 text-sm">Sem interfaces SNMP enriquecidas</p> : (
            <div className="space-y-2">
              {(network_interfaces || []).map((iface: any, index: number) => (
                <div key={`${iface.if_index}-${index}`} className="bg-slate-700/30 rounded-lg p-3">
                  <p className="text-sm font-medium text-slate-200">{iface.name || `ifIndex ${iface.if_index}`}</p>
                  <p className="text-[10px] text-slate-500">admin={iface.admin_status || 'n/a'} | oper={iface.oper_status || 'n/a'} | vlan={iface.vlan || 'n/a'}</p>
                  <p className="text-[10px] text-slate-500">mac={iface.mac_address || 'n/a'} | speed={iface.speed_bps || 0}bps | mtu={iface.mtu || 'n/a'}</p>
                </div>
              ))}
            </div>
          )}
        </Section>

        <Section title="Fatos consolidados" icon={<Cpu size={16} />}>
          {(attribute_facts || []).length === 0 ? <p className="text-slate-600 text-sm">Sem fatos de fingerprint</p> : (
            <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
              {(attribute_facts || []).slice(0, 30).map((fact: any, index: number) => (
                <div key={`${fact.namespace}-${fact.attribute_key}-${index}`} className="bg-slate-700/30 rounded-lg p-3">
                  <p className="text-sm font-medium text-slate-200">{fact.namespace}.{fact.attribute_key}</p>
                  <p className="text-[10px] text-slate-500">
                    {fact.normalized_value || JSON.stringify(fact.attribute_value_json)} | fonte={fact.source_system} | conf={fact.confidence_score}
                  </p>
                </div>
              ))}
            </div>
          )}
        </Section>

        <Section title={`Monitores (${(monitors || []).length})`} icon={<Monitor size={16} />}>
          {(monitors || []).length === 0 ? <p className="text-slate-600 text-sm">Sem monitores vinculados</p> : (
            <div className="space-y-2">
              {(monitors || []).map((m: any, index: number) => (
                <div key={index} className="bg-slate-700/30 rounded-lg p-3">
                  <p className="text-sm font-medium text-slate-200">{m.product_code || 'Monitor'}</p>
                  <p className="text-[10px] text-slate-500">{m.manufacturer || '-'} | Serial: {m.serial || '-'}</p>
                </div>
              ))}
            </div>
          )}
        </Section>

        <Section title="Sessoes observadas" icon={<Users size={16} />}>
          {(sessions || []).length === 0 ? <p className="text-slate-600 text-sm">Sem sessoes</p> : (
            <div className="space-y-2">
              {(sessions || []).slice(0, 10).map((s: any, index: number) => (
                <div key={index} className="flex justify-between items-center bg-slate-700/30 rounded-lg p-3">
                  <div>
                    <p className="text-sm font-medium text-slate-200">{s.username || s.display_name || '-'}</p>
                    <p className="text-[10px] text-slate-500">{s.discovery_method || '-'}</p>
                  </div>
                  <span className="text-[10px] text-slate-500">{formatDate(s.last_seen) || '-'}</span>
                </div>
              ))}
            </div>
          )}
        </Section>
      </div>

      <div className="mt-6 grid grid-cols-1 xl:grid-cols-2 gap-6">
        <Section title="Attachments e VLANs" icon={<Network size={16} />}>
          {(attachments || []).length === 0 ? <p className="text-slate-600 text-sm">Sem attachments enriquecidos</p> : (
            <div className="space-y-2">
              {(attachments || []).map((item: any, index: number) => (
                <div key={`${item.switch_name}-${item.switch_port}-${index}`} className="bg-slate-700/30 rounded-lg p-3">
                  <p className="text-sm font-medium text-slate-200">{item.switch_name || item.ap_name || 'path'}</p>
                  <p className="text-[10px] text-slate-500">porta={item.switch_port || 'n/a'} | vlan={item.vlan || 'n/a'} | ssid={item.ssid || 'n/a'}</p>
                </div>
              ))}
            </div>
          )}
        </Section>

        <Section title="Snapshots por fonte" icon={<ShieldCheck size={16} />}>
          <SourceSnapshotBlock title="GLPI administrativo" items={source_snapshots?.glpi_admin || []} />
          <SourceSnapshotBlock title="Endpoint" items={source_snapshots?.endpoint || []} />
          <SourceSnapshotBlock title="Network" items={source_snapshots?.network || []} />
        </Section>
      </div>

      <div className="mt-6 grid grid-cols-1 xl:grid-cols-2 gap-6">
        <Section title={`Chamados GLPI (${(tickets || []).length})`} icon={<Ticket size={16} />}>
          {(tickets || []).length === 0 ? <p className="text-slate-600 text-sm">Sem chamados vinculados</p> : (
            <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
              {(tickets || []).map((t: any) => (
                <div key={t.id} className="bg-slate-700/30 rounded-lg p-3">
                  <div className="flex items-center gap-2 mb-1">
                    <TicketStatusBadge status={t.status} />
                    <span className="text-xs text-slate-500">#{t.glpi_id}</span>
                  </div>
                  <p className="text-sm text-slate-200 truncate">{t.title}</p>
                  <p className="text-[10px] text-slate-600 mt-1">
                    Aberto: {formatDate(t.date_creation) || '-'}
                    {t.date_solved && ` | Resolvido: ${formatDate(t.date_solved)}`}
                  </p>
                </div>
              ))}
            </div>
          )}
        </Section>

        <Section title="Alertas" icon={<ShieldAlert size={16} />}>
          {(alerts || []).length === 0 ? <p className="text-slate-600 text-sm">Sem alertas</p> : (
            <div className="space-y-2">
              {(alerts || []).map((al: any, index: number) => (
                <div key={index} className="bg-red-500/5 border border-red-500/20 rounded-lg p-3">
                  <p className="text-sm font-medium text-red-400">{al.title}</p>
                  <p className="text-xs text-slate-500 mt-1">{al.description}</p>
                </div>
              ))}
            </div>
          )}
        </Section>
      </div>

      <div className="mt-6">
        <Section title={`Softwares instalados (${(softwares || []).length})`} icon={<Package size={16} />}>
          {(softwares || []).length === 0 ? <p className="text-slate-600 text-sm">Sem softwares inventariados</p> : (
            <>
              <div className="mb-3 relative">
                <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
                <input
                  type="text"
                  placeholder="Filtrar software..."
                  value={swFilter}
                  onChange={(e) => setSwFilter(e.target.value)}
                  className="w-full pl-9 pr-3 py-2 bg-slate-900 border border-slate-600 rounded-lg text-xs text-slate-200 focus:outline-none focus:border-blue-500"
                />
              </div>
              <div className="max-h-80 overflow-y-auto pr-1">
                <table className="w-full text-xs">
                  <thead className="sticky top-0 bg-slate-800">
                    <tr className="text-slate-500 text-left">
                      <th className="px-3 py-2">Nome</th>
                      <th className="px-3 py-2">Versao</th>
                      <th className="px-3 py-2">Fabricante</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredSw.slice(0, 200).map((s: any, index: number) => (
                      <tr key={index} className="border-b border-slate-700/30 hover:bg-slate-700/20">
                        <td className="px-3 py-1.5 text-slate-200">{s.name}</td>
                        <td className="px-3 py-1.5 text-slate-400">{s.version || '-'}</td>
                        <td className="px-3 py-1.5 text-slate-500">{s.publisher || '-'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {filteredSw.length > 200 && <p className="text-[10px] text-slate-600 text-center mt-2">Mostrando 200 de {filteredSw.length}</p>}
              </div>
            </>
          )}
        </Section>
      </div>
    </div>
  );
}

function Section({ title, icon, children }: { title: string; icon?: any; children: any }) {
  return (
    <div className="bg-slate-800/60 border border-slate-700/50 rounded-2xl p-5">
      <h2 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-4 flex items-center gap-2">{icon}{title}</h2>
      {children}
    </div>
  );
}

function InfoRow({ label, value }: { label: string; value: any }) {
  if (!value && value !== 0) return null;
  return (
    <div className="flex justify-between py-1.5 border-b border-slate-700/30 last:border-0 gap-4">
      <span className="text-xs text-slate-500">{label}</span>
      <span className="text-xs text-slate-200 font-medium text-right max-w-[60%] break-words">{String(value)}</span>
    </div>
  );
}

function TicketStatusBadge({ status }: { status: number }) {
  const map: Record<number, { label: string; color: string }> = {
    1: { label: 'Novo', color: 'bg-blue-500/20 text-blue-400' },
    2: { label: 'Em andamento', color: 'bg-amber-500/20 text-amber-400' },
    3: { label: 'Planejado', color: 'bg-purple-500/20 text-purple-400' },
    4: { label: 'Pendente', color: 'bg-orange-500/20 text-orange-400' },
    5: { label: 'Resolvido', color: 'bg-emerald-500/20 text-emerald-400' },
    6: { label: 'Fechado', color: 'bg-slate-600/40 text-slate-400' },
  };
  const tone = map[status] || { label: `Status ${status}`, color: 'bg-slate-700 text-slate-400' };
  return <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${tone.color}`}>{tone.label}</span>;
}

function AssetStatusBadge({ status }: { status?: string }) {
  if (status === 'online') {
    return <span className="ml-auto px-3 py-1 rounded-full text-xs font-bold bg-emerald-500/20 text-emerald-400">Online</span>;
  }
  if (status === 'offline') {
    return <span className="ml-auto px-3 py-1 rounded-full text-xs font-bold bg-slate-700 text-slate-300">Offline</span>;
  }
  return <span className="ml-auto px-3 py-1 rounded-full text-xs font-bold bg-amber-500/20 text-amber-300">Sem telemetria</span>;
}

function SourceSnapshotBlock({ title, items }: { title: string; items: any[] }) {
  return (
    <div className="mb-4 last:mb-0">
      <p className="text-[11px] uppercase tracking-wider text-slate-500 mb-2">{title}</p>
      {items.length === 0 ? (
        <p className="text-[11px] text-slate-600">Sem snapshot</p>
      ) : (
        <div className="space-y-2">
          {items.slice(0, 2).map((item, index) => (
            <pre key={index} className="bg-slate-900/70 rounded-lg p-3 text-[10px] text-slate-300 overflow-x-auto">
              {JSON.stringify(item, null, 2)}
            </pre>
          ))}
        </div>
      )}
    </div>
  );
}

function formatDate(value?: string | null) {
  return value ? new Date(value).toLocaleDateString('pt-BR') : null;
}

function formatDateTime(value?: string | null) {
  return value ? new Date(value).toLocaleString('pt-BR') : null;
}

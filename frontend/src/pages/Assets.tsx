import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, AssetListResponse, DashboardResponse } from '../api/client';
import OperationalHealthBanner from '../components/OperationalHealthBanner';
import { Search, ShieldCheck, Wifi, WifiOff } from 'lucide-react';

export default function Assets() {
  const [data, setData] = useState<AssetListResponse>({ items: [], total: 0, limit: 200, offset: 0 });
  const [search, setSearch] = useState('');
  const [activeSearch, setActiveSearch] = useState('');
  const [dashboard, setDashboard] = useState<DashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [lastUpdatedAt, setLastUpdatedAt] = useState<string | null>(null);
  const navigate = useNavigate();

  const load = async (q?: string, silent = false) => {
    if (silent) setRefreshing(true);
    else setLoading(true);
    try {
      const params = new URLSearchParams();
      if (q) params.set('search', q);
      params.set('limit', '200');
      const [assetsPayload, dashboardPayload] = await Promise.all([
        api.assets(params.toString()),
        api.dashboard(),
      ]);
      setData(assetsPayload);
      setDashboard(dashboardPayload);
      setLastUpdatedAt(new Date().toISOString());
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    load(activeSearch, false);
    const timer = setInterval(() => load(activeSearch, true), 60000);
    return () => clearInterval(timer);
  }, [activeSearch]);

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    const nextSearch = search.trim();
    if (nextSearch === activeSearch) {
      load(nextSearch, false);
      return;
    }
    setActiveSearch(nextSearch);
  };

  return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold">Inventario de ativos</h1>
          <p className="text-sm text-slate-500 mt-1">Inventario canonico global com status operacional derivado de prod</p>
          <p className="text-[11px] text-slate-500 mt-2">
            Registros: {data.total} | Operacao: PROD | Ultima atualizacao:{' '}
            {lastUpdatedAt ? new Date(lastUpdatedAt).toLocaleString('pt-BR') : 'n/a'}
            {refreshing && ' | atualizando...'}
          </p>
          {dashboard && (
            <p className="text-[11px] text-slate-500 mt-1">
              Sinteticos excluidos: {dashboard.excluded_synthetic_assets} | Sem IP: {dashboard.assets_without_ip} | Descoberta viva: {dashboard.observed_assets_24h} observados / {dashboard.asset_observations_24h} observacoes 24h
            </p>
          )}
        </div>
        <div className="flex items-center gap-3">
          <form onSubmit={handleSearch} className="flex gap-2">
            <div className="relative">
              <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Buscar por nome, IP, serial..."
                className="pl-9 pr-4 py-2 bg-slate-800 border border-slate-700 rounded-xl text-sm text-slate-200 placeholder-slate-500 focus:outline-none focus:border-blue-500 w-72 transition-colors"
              />
            </div>
            <button type="submit" className="px-4 py-2 bg-blue-600 hover:bg-blue-500 rounded-xl text-sm font-medium transition-colors">
              Buscar
            </button>
          </form>
        </div>
      </div>

      <OperationalHealthBanner
        operationalHealth={dashboard?.operational_health}
        onlineWindowMinutes={dashboard?.online_window_minutes}
        className="mb-6"
      />

      <div className="bg-slate-800/60 border border-slate-700/50 rounded-2xl overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-slate-700/50 text-left text-xs text-slate-500 uppercase tracking-wider">
              <th className="px-5 py-3">Status</th>
              <th className="px-5 py-3">Nome</th>
              <th className="px-5 py-3">IP</th>
              <th className="px-5 py-3">Tipo</th>
              <th className="px-5 py-3">Classe</th>
              <th className="px-5 py-3">Criticidade</th>
              <th className="px-5 py-3">Confianca</th>
              <th className="px-5 py-3">OS</th>
              <th className="px-5 py-3">Fabricante</th>
              <th className="px-5 py-3">Cobertura</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              [...Array(5)].map((_, i) => (
                <tr key={i} className="border-b border-slate-700/30">
                  <td colSpan={10} className="px-5 py-4">
                    <div className="h-4 bg-slate-700/40 rounded animate-pulse" />
                  </td>
                </tr>
              ))
            ) : data.items.length === 0 ? (
              <tr>
                <td colSpan={10} className="px-5 py-12 text-center text-slate-600">Nenhum ativo encontrado</td>
              </tr>
            ) : (
              data.items.map((a: any) => (
                <tr
                  key={a.id}
                  onClick={() => navigate(`/assets/${a.id}`)}
                  className="border-b border-slate-700/30 hover:bg-slate-700/30 cursor-pointer transition-colors"
                >
                  <td className="px-5 py-3">
                    <AssetOnlineStatus status={a.online_status} />
                  </td>
                  <td className="px-5 py-3 font-medium text-slate-200">{a.name || a.hostname || '-'}</td>
                  <td className="px-5 py-3 font-mono text-xs text-slate-400">{a.ip || '-'}</td>
                  <td className="px-5 py-3"><TypeBadge type={a.device_type} /></td>
                  <td className="px-5 py-3 text-xs text-slate-300">
                    <div>{a.category || '-'}</div>
                    <div className="text-[10px] text-slate-500">{a.subcategory || a.asset_profile || '-'}</div>
                  </td>
                  <td className="px-5 py-3"><CriticalityBadge level={a.criticality} /></td>
                  <td className="px-5 py-3"><ConfidenceBadge confidence={a.classification_confidence} status={a.fingerprint_status} /></td>
                  <td className="px-5 py-3 text-slate-400 text-xs truncate max-w-[180px]">{a.os_name || '-'}</td>
                  <td className="px-5 py-3 text-slate-400 text-xs">{a.manufacturer || '-'}</td>
                  <td className="px-5 py-3 text-[10px] text-slate-500">
                    <CoverageHints sourceCoverage={a.source_coverage} subnet={a.subnet} />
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

function ConfidenceBadge({ confidence, status }: { confidence?: number | null; status?: string | null }) {
  if (confidence == null) {
    return <span className="text-[10px] text-slate-500">n/a</span>;
  }
  const tone =
    confidence >= 85 ? 'bg-emerald-500/20 text-emerald-400' : confidence >= 60 ? 'bg-amber-500/20 text-amber-300' : 'bg-slate-700/60 text-slate-400';
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold ${tone}`}>
      <ShieldCheck size={12} />
      {confidence.toFixed(0)}% {status ? `· ${status}` : ''}
    </span>
  );
}

function CriticalityBadge({ level }: { level?: string | null }) {
  const tones: Record<string, string> = {
    critical: 'bg-red-500/20 text-red-400',
    high: 'bg-orange-500/20 text-orange-300',
    medium: 'bg-amber-500/20 text-amber-300',
    low: 'bg-slate-700/60 text-slate-400',
  };
  return (
    <span className={`px-2 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wider ${tones[level || ''] || tones.low}`}>
      {level || 'n/a'}
    </span>
  );
}

function CoverageHints({ sourceCoverage, subnet }: { sourceCoverage?: Record<string, any> | null; subnet?: string | null }) {
  const hints = [];
  if (sourceCoverage?.snmp) hints.push('SNMP');
  if (sourceCoverage?.wmi) hints.push('WMI');
  if (sourceCoverage?.glpi_agent) hints.push('GLPI Agent');
  if (sourceCoverage?.glpi_admin) hints.push('GLPI');
  return (
    <div>
      <div>{hints.length ? hints.join(' | ') : 'sem fonte rica'}</div>
      <div className="font-mono text-[10px] text-slate-600">{subnet || '-'}</div>
    </div>
  );
}

function AssetOnlineStatus({ status }: { status?: string }) {
  if (status === 'online') {
    return <span className="inline-flex items-center gap-1.5 text-emerald-400 text-xs"><Wifi size={14} /> Online</span>;
  }
  if (status === 'offline') {
    return <span className="inline-flex items-center gap-1.5 text-slate-400 text-xs"><WifiOff size={14} /> Offline</span>;
  }
  return <span className="inline-flex items-center gap-1.5 text-amber-300 text-xs"><WifiOff size={14} /> Sem telemetria</span>;
}

function TypeBadge({ type }: { type?: string }) {
  const colors: Record<string, string> = {
    workstation: 'bg-blue-500/20 text-blue-400',
    server: 'bg-purple-500/20 text-purple-400',
    printer: 'bg-amber-500/20 text-amber-400',
    switch: 'bg-emerald-500/20 text-emerald-400',
  };
  return (
    <span className={`px-2 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wider ${colors[type || ''] || 'bg-slate-700/60 text-slate-400'}`}>
      {type || 'unknown'}
    </span>
  );
}

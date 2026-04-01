import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import { Search as SearchIcon, Users, Monitor } from 'lucide-react';

export default function SearchPage() {
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();
  const navigateIdentity = (username: string) => {
    navigate(`/identities/${encodeURIComponent(username)}`);
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    setLoading(true);
    try {
      const data = await api.search(query);
      setResults(data);
    } catch (err) {
      console.error(err);
    }
    setLoading(false);
  };

  return (
    <div>
      <h1 className="text-2xl font-bold mb-1">Busca Global</h1>
      <p className="text-sm text-slate-500 mb-6">Pesquisa cross-entity: identidades + assets</p>

      <form onSubmit={handleSearch} className="mb-8">
        <div className="relative max-w-xl">
          <SearchIcon size={20} className="absolute left-4 top-1/2 -translate-y-1/2 text-slate-500" />
          <input type="text" value={query} onChange={e => setQuery(e.target.value)}
            placeholder="Digite para buscar..."
            className="w-full pl-12 pr-4 py-3 bg-slate-800 border border-slate-700 rounded-2xl text-slate-200 placeholder-slate-500 focus:outline-none focus:border-blue-500 transition-colors" />
        </div>
      </form>

      {loading && <p className="text-slate-500 animate-pulse">Buscando...</p>}

      {results && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="bg-slate-800/60 border border-slate-700/50 rounded-2xl p-5">
            <h2 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-4 flex items-center gap-2">
              <Users size={14} /> Identidades ({results.identities.count})
            </h2>
            <div className="space-y-2">
              {results.identities.items.length === 0 ? <p className="text-sm text-slate-600">Nenhuma</p> :
                results.identities.items.map((i: any) => (
                  <div key={i.username} onClick={() => navigateIdentity(i.username)} className="bg-slate-700/30 hover:bg-slate-700/50 cursor-pointer transition-colors rounded-lg p-3">
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-sm font-mono text-blue-400">{i.username}</p>
                      <ContextBadge contexts={i.contexts || []} />
                    </div>
                    <p className="text-xs text-slate-500 mt-1">{i.display_name || i.dn || '—'}</p>
                  </div>
                ))}
            </div>
          </div>

          <div className="bg-slate-800/60 border border-slate-700/50 rounded-2xl p-5">
            <h2 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-4 flex items-center gap-2">
              <Monitor size={14} /> Assets ({results.assets.count})
            </h2>
            <div className="space-y-2">
              {results.assets.items.length === 0 ? <p className="text-sm text-slate-600">Nenhum</p> :
                results.assets.items.map((a: any) => (
                  <div key={a.id} onClick={() => navigate(`/assets/${a.id}`)} className="bg-slate-700/30 hover:bg-slate-700/50 cursor-pointer transition-colors rounded-lg p-3 flex justify-between">
                    <div>
                      <p className="text-sm font-medium text-slate-200">{a.name || a.hostname}</p>
                      <p className="text-xs text-slate-500">{a.ip} | {a.os_name || '—'}</p>
                    </div>
                    <span className={`text-[10px] ${
                      a.online_status === 'online' ? 'text-emerald-400' :
                      a.online_status === 'offline' ? 'text-slate-400' : 'text-amber-300'
                    }`}>
                      {formatOnlineStatus(a.online_status)}
                    </span>
                  </div>
                ))}
            </div>
          </div>
        </div>
      )}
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

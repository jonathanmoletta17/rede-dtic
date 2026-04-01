import { useEffect, useState } from 'react';
import { api } from '../api/client';
import { KeyRound, Plus, Trash2, X } from 'lucide-react';

export default function Credentials() {
  const [creds, setCreds] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [showModal, setShowModal] = useState(false);

  const load = () => {
    setLoading(true);
    api.credentials().then(setCreds).catch(console.error).finally(() => setLoading(false));
  };

  useEffect(() => { load(); }, []);

  const handleDelete = async (id: number) => {
    if (!confirm('Remover esta credencial?')) return;
    await api.deleteCredential(id);
    load();
  };

  return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2"><KeyRound className="text-amber-400" /> Credenciais</h1>
          <p className="text-sm text-slate-500 mt-1">Cofre de credenciais para scan — {creds.length} registradas</p>
        </div>
        <button onClick={() => setShowModal(true)}
          className="flex items-center gap-2 px-4 py-2 bg-blue-600 hover:bg-blue-500 rounded-xl text-sm font-medium transition-colors">
          <Plus size={16} /> Nova Credencial
        </button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {loading ? [...Array(3)].map((_, i) => <div key={i} className="h-32 bg-slate-800/60 rounded-2xl animate-pulse" />) :
          creds.length === 0 ? (
            <div className="col-span-full bg-slate-800/60 border border-slate-700/50 rounded-2xl p-12 text-center">
              <KeyRound size={48} className="mx-auto text-slate-700 mb-3" />
              <p className="text-slate-500">Nenhuma credencial cadastrada</p>
            </div>
          ) : creds.map((c: any) => (
            <div key={c.id} className="bg-slate-800/60 border border-slate-700/50 rounded-2xl p-5 group relative">
              <button onClick={() => handleDelete(c.id)}
                className="absolute top-3 right-3 p-1.5 rounded-lg opacity-0 group-hover:opacity-100 hover:bg-red-500/20 text-red-400 transition-all">
                <Trash2 size={14} />
              </button>
              <div className="flex items-center gap-2 mb-3">
                <span className="px-2 py-0.5 rounded text-[10px] font-bold uppercase bg-amber-500/20 text-amber-400">{c.cred_type}</span>
                {c.label && <span className="text-sm font-medium text-slate-300">{c.label}</span>}
              </div>
              <p className="text-xs font-mono text-blue-400">{c.username}</p>
              {c.domain && <p className="text-[10px] text-slate-500 mt-1">Domínio: {c.domain}</p>}
              <p className="text-[10px] text-slate-600 mt-2">{new Date(c.created_at).toLocaleString('pt-BR')}</p>
            </div>
          ))}
      </div>

      {showModal && <CreateModal onClose={() => { setShowModal(false); load(); }} />}
    </div>
  );
}

function CreateModal({ onClose }: { onClose: () => void }) {
  const [form, setForm] = useState({ label: '', username: '', password: '', domain: '', cred_type: 'windows' });
  const [saving, setSaving] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    await api.createCredential(form);
    onClose();
  };

  return (
    <div className="fixed inset-0 bg-black/60 backdrop-blur-sm flex items-center justify-center z-50">
      <div className="bg-slate-800 border border-slate-700 rounded-2xl p-6 w-full max-w-md shadow-2xl">
        <div className="flex justify-between items-center mb-5">
          <h2 className="text-lg font-bold">Nova Credencial</h2>
          <button onClick={onClose} className="p-1 hover:bg-slate-700 rounded-lg"><X size={18} /></button>
        </div>
        <form onSubmit={submit} className="space-y-4">
          <Field label="Label" value={form.label} onChange={(v: string) => setForm(f => ({ ...f, label: v }))} />
          <Field label="Username" value={form.username} onChange={(v: string) => setForm(f => ({ ...f, username: v }))} required />
          <Field label="Password" value={form.password} onChange={(v: string) => setForm(f => ({ ...f, password: v }))} type="password" required />
          <Field label="Domínio" value={form.domain} onChange={(v: string) => setForm(f => ({ ...f, domain: v }))} />
          <div>
            <label className="text-xs text-slate-400 mb-1 block">Tipo</label>
            <select value={form.cred_type} onChange={e => setForm(f => ({ ...f, cred_type: e.target.value }))}
              className="w-full px-3 py-2 bg-slate-900 border border-slate-600 rounded-xl text-sm">
              <option value="windows">Windows</option>
              <option value="snmp">SNMP</option>
              <option value="local">Local</option>
            </select>
          </div>
          <button type="submit" disabled={saving}
            className="w-full py-2.5 bg-blue-600 hover:bg-blue-500 rounded-xl text-sm font-medium transition-colors disabled:opacity-50">
            {saving ? 'Salvando...' : 'Criar Credencial'}
          </button>
        </form>
      </div>
    </div>
  );
}

function Field({ label, value, onChange, type = 'text', required = false }: any) {
  return (
    <div>
      <label className="text-xs text-slate-400 mb-1 block">{label}</label>
      <input type={type} value={value} onChange={e => onChange(e.target.value)} required={required}
        className="w-full px-3 py-2 bg-slate-900 border border-slate-600 rounded-xl text-sm text-slate-200 focus:outline-none focus:border-blue-500 transition-colors" />
    </div>
  );
}

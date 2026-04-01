import { NavLink } from 'react-router-dom';
import {
  LayoutDashboard,
  Monitor,
  Users,
  ShieldAlert,
  Search,
  Crosshair,
  Activity,
  CircleGauge,
  Ticket,
  Radar,
  KeyRound,
} from 'lucide-react';

const links = [
  { to: '/', icon: LayoutDashboard, label: 'Command Center' },
  { to: '/coverage', icon: CircleGauge, label: 'Cobertura' },
  { to: '/assets', icon: Monitor, label: 'Ativos' },
  { to: '/network-discovery', icon: Radar, label: 'Rede e Descoberta' },
  { to: '/identities', icon: Users, label: 'Identidade e Acesso' },
  { to: '/identity-auth', icon: KeyRound, label: 'Falhas e Lockouts' },
  { to: '/alerts', icon: ShieldAlert, label: 'Deteccoes' },
  { to: '/service-desk', icon: Ticket, label: 'Service Desk' },
  { to: '/telemetry', icon: Activity, label: 'Diagnostico' },
  { to: '/search', icon: Search, label: 'Busca' },
];

export default function Sidebar() {
  return (
    <aside className="w-64 min-h-screen bg-slate-800 border-r border-slate-700/50 flex flex-col shrink-0">
      <div className="p-5 border-b border-slate-700/50 flex items-center gap-3">
        <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-blue-500 to-indigo-600 flex items-center justify-center shadow-lg shadow-blue-900/40">
          <Crosshair className="w-5 h-5 text-white" />
        </div>
        <div>
          <h1 className="text-lg font-bold bg-clip-text text-transparent bg-gradient-to-r from-blue-400 to-indigo-400">
            XDR Platform
          </h1>
          <span className="text-[10px] text-slate-500 font-medium tracking-wider uppercase">
            Inventario Global + Prod
          </span>
        </div>
      </div>

      <nav className="flex-1 p-3 space-y-1">
        {links.map(({ to, icon: Icon, label }) => (
          <NavLink
            key={to}
            to={to}
            end={to === '/'}
            className={({ isActive }) =>
              `flex items-center gap-3 px-4 py-2.5 rounded-xl text-sm font-medium transition-all duration-200 ${
                isActive
                  ? 'bg-blue-600/90 text-white shadow-lg shadow-blue-900/40'
                  : 'text-slate-400 hover:bg-slate-700/50 hover:text-slate-200'
              }`
            }
          >
            <Icon size={18} />
            {label}
          </NavLink>
        ))}
      </nav>

      <div className="p-4 border-t border-slate-700/50 text-[10px] text-slate-600 text-center">
        XDR Platform v1.1 | contrato honesto
      </div>
    </aside>
  );
}

import { Routes, Route } from 'react-router-dom';
import Sidebar from './components/Sidebar';
import CommandCenter from './pages/CommandCenter';
import Coverage from './pages/Coverage';
import Assets from './pages/Assets';
import AssetDetail from './pages/AssetDetail';
import Identities from './pages/Identities';
import IdentityDetail from './pages/IdentityDetail';
import Alerts from './pages/Alerts';
import Correlation from './pages/Correlation';
import Credentials from './pages/Credentials';
import SearchPage from './pages/Search';
import ServiceDesk from './pages/ServiceDesk';
import Telemetry from './pages/Telemetry';
import NetworkDiscovery from './pages/NetworkDiscovery';
import AuthFailuresLockouts from './pages/AuthFailuresLockouts';

export default function App() {
  return (
    <div className="min-h-screen bg-slate-900 text-slate-100 flex">
      <Sidebar />
      <main className="flex-1 overflow-auto">
        <div className="p-6 lg:p-8 max-w-[1600px]">
          <Routes>
            <Route path="/" element={<CommandCenter />} />
            <Route path="/coverage" element={<Coverage />} />
            <Route path="/assets" element={<Assets />} />
            <Route path="/assets/:id" element={<AssetDetail />} />
            <Route path="/identities" element={<Identities />} />
            <Route path="/identity-auth" element={<AuthFailuresLockouts />} />
            <Route path="/identities/:username" element={<IdentityDetail />} />
            <Route path="/alerts" element={<Alerts />} />
            <Route path="/service-desk" element={<ServiceDesk />} />
            <Route path="/network-discovery" element={<NetworkDiscovery />} />
            <Route path="/correlation" element={<Correlation />} />
            <Route path="/telemetry" element={<Telemetry />} />
            <Route path="/credentials" element={<Credentials />} />
            <Route path="/search" element={<SearchPage />} />
          </Routes>
        </div>
      </main>
    </div>
  );
}

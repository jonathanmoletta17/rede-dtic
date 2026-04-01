import { Link } from 'react-router-dom';
import { AlertTriangle } from 'lucide-react';
import { DashboardOperationalHealth } from '../api/client';

interface OperationalHealthBannerProps {
  operationalHealth?: DashboardOperationalHealth | null;
  onlineWindowMinutes?: number;
  className?: string;
}

function isDegraded(operationalHealth?: DashboardOperationalHealth | null, onlineWindowMinutes = 30) {
  if (!operationalHealth) return false;

  if (operationalHealth.healthy_sources === 0) return true;
  if (operationalHealth.offline_sources > 0) return true;
  if (operationalHealth.stale_sources > 0) return true;
  if (!operationalHealth.last_ingest_at) return true;

  const lastIngestAt = new Date(operationalHealth.last_ingest_at).getTime();
  if (Number.isNaN(lastIngestAt)) return true;

  const maxAgeMs = onlineWindowMinutes * 60 * 1000;
  return Date.now() - lastIngestAt > maxAgeMs;
}

export default function OperationalHealthBanner({
  operationalHealth,
  onlineWindowMinutes = 30,
  className,
}: OperationalHealthBannerProps) {
  if (!isDegraded(operationalHealth, onlineWindowMinutes)) {
    return null;
  }

  return (
    <div
      className={`rounded-2xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-amber-100 ${
        className || ''
      }`.trim()}
    >
      <div className="flex items-start gap-3">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
        <div>
          <p className="font-medium">Operacao PROD degradada ou sem ingestao recente.</p>
          <p className="mt-1 text-xs text-amber-100/80">
            Inventario permanece global, mas status online e cobertura dependem da coleta operacional em prod.
            Healthy={operationalHealth?.healthy_sources ?? 0}, stale={operationalHealth?.stale_sources ?? 0},
            offline={operationalHealth?.offline_sources ?? 0}, ultimo ingest={' '}
            {operationalHealth?.last_ingest_at
              ? new Date(operationalHealth.last_ingest_at).toLocaleString('pt-BR')
              : 'n/a'}
            .
          </p>
          <Link to="/telemetry" className="mt-2 inline-flex text-xs font-medium text-amber-200 underline underline-offset-4">
            Abrir diagnostico operacional
          </Link>
        </div>
      </div>
    </div>
  );
}

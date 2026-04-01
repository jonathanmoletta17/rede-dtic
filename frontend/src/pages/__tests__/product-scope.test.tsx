import type { ReactNode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import CommandCenter from '../CommandCenter';
import Assets from '../Assets';
import Identities from '../Identities';
import IdentityDetail from '../IdentityDetail';
import Telemetry from '../Telemetry';
import { api } from '../../api/client';
import type { DashboardResponse } from '../../api/client';

const navigateMock = vi.fn();

vi.mock('../../api/client', () => ({
  api: {
    dashboard: vi.fn(),
    assets: vi.fn(),
    dataQuality: vi.fn(),
    fingerprintCoverage: vi.fn(),
    collectionHealth: vi.fn(),
    identityMetrics: vi.fn(),
    identityProfile: vi.fn(),
    telemetryStatus: vi.fn(),
    telemetrySources: vi.fn(),
    telemetryPipelineMetrics: vi.fn(),
    telemetryCoverage: vi.fn(),
  },
}));

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');
  return {
    ...actual,
    useNavigate: () => navigateMock,
  };
});

function makeDashboard(
  overrides: Partial<DashboardResponse> = {},
): DashboardResponse {
  return {
    total_assets: 42,
    online_assets: 7,
    online_assets_30m: 7,
    assets_with_signal_24h: 9,
    glpi_assets: 40,
    non_glpi_assets: 2,
    excluded_synthetic_assets: 3,
    assets_without_ip: 2,
    total_monitors: 12,
    monitored_assets: 9,
    glpi_monitors: 12,
    observed_assets_total: 17,
    observed_assets_24h: 4,
    asset_observations_total: 120,
    asset_observations_24h: 8,
    known_collectors: 3,
    collectors_with_signal_24h: 1,
    collectors_without_signal_24h: 2,
    legacy_collectors_hidden: 0,
    scan_jobs_24h: 1,
    scan_alive_hosts_24h: 4,
    scan_new_assets_24h: 2,
    total_identities: 18,
    active_identities: 14,
    total_alerts: 2,
    identity_coverage_pct: 50,
    asset_coverage_pct: 21.4,
    identity_ad_coverage_pct: 12.5,
    linked_tickets_pct: 0,
    ad_sync_status: 'healthy',
    ad_sync_mode: 'manual-run',
    ad_last_sync_at: '2026-03-16T08:45:00Z',
    ad_sync_age_minutes: 15,
    last_observation_at: '2026-03-16T08:55:00Z',
    environment_scope: 'prod',
    inventory_scope: 'global',
    operational_scope: 'prod',
    online_window_minutes: 30,
    last_data_refresh_at: '2026-03-16T09:00:00Z',
    operational_health: {
      healthy_sources: 2,
      stale_sources: 0,
      offline_sources: 0,
      last_ingest_at: '2026-03-16T08:55:00Z',
    },
    manufacturers: { Dell: 10 },
    subnets: { '10.0.0.0/24': 12 },
    recent_scans: [
      {
        id: 91,
        target: '10.0.0.0/24',
        status: 'completed',
        total_hosts: 8,
        scanned_hosts: 8,
        alive_hosts: 4,
        hosts_success: 4,
        created_at: '2026-03-16T08:58:00Z',
      },
    ],
    ...overrides,
  };
}

function renderWithRouter(ui: ReactNode) {
  return render(<MemoryRouter>{ui}</MemoryRouter>);
}

describe('product scope pages', () => {
  afterEach(() => {
    cleanup();
  });

  beforeEach(() => {
    vi.clearAllMocks();
    navigateMock.mockReset();
  });

  it('hides environment selector on CommandCenter and separates canonical inventory from operational discovery', async () => {
    vi.mocked(api.dashboard).mockResolvedValue(
      makeDashboard({
        asset_observations_24h: 0,
        observed_assets_24h: 0,
        operational_health: {
          healthy_sources: 0,
          stale_sources: 1,
          offline_sources: 2,
          last_ingest_at: null,
        },
      }),
    );

    renderWithRouter(<CommandCenter />);

    await screen.findByText('Command Center');
    expect(screen.queryAllByRole('combobox')).toHaveLength(0);
    expect(screen.getByText(/Operacao PROD degradada ou sem ingestao recente/i)).toBeInTheDocument();
    expect(screen.getByText(/Inventario: GLOBAL/i)).toBeInTheDocument();
    expect(screen.getByText('Inventario Canonico')).toBeInTheDocument();
    expect(screen.getByText('Descoberta Operacional')).toBeInTheDocument();
    expect(screen.getByText('Ativos canonicos')).toBeInTheDocument();
    expect(screen.getByText('Dispositivos observados 24h')).toBeInTheDocument();
    expect(screen.getByText('Varreduras Recentes')).toBeInTheDocument();
    expect(screen.getByText(/Descoberta operacional sem observacoes recentes/i)).toBeInTheDocument();
  });

  it('keeps Assets fixed to product scope and navigates without environment querystring', async () => {
    vi.mocked(api.dashboard).mockResolvedValue(
      makeDashboard({
        operational_health: {
          healthy_sources: 0,
          stale_sources: 0,
          offline_sources: 1,
          last_ingest_at: '2026-03-16T07:00:00Z',
        },
      }),
    );
    vi.mocked(api.assets).mockResolvedValue({
      items: [
        {
          id: 1,
          ip: '10.0.0.10',
          hostname: 'srv-01',
          name: 'srv-01',
          os_name: 'Linux',
          device_type: 'server',
          is_online: true,
          online_status: 'online',
          last_telemetry_at: '2026-03-16T08:59:00Z',
          subnet: '10.0.0.0/24',
          manufacturer: 'Dell',
          last_seen: '2026-03-16T08:58:00Z',
          fingerprint_status: 'classified',
          category: 'endpoint',
          subcategory: 'server',
          asset_profile: 'windows_server',
          criticality: 'high',
          classification_confidence: 92,
          source_coverage: { glpi_agent: true, glpi_admin: true, snmp: false, wmi: false },
        },
      ],
      total: 1,
      limit: 200,
      offset: 0,
    });

    renderWithRouter(<Assets />);

    await screen.findByText('srv-01');
    expect(screen.queryAllByRole('combobox')).toHaveLength(0);
    expect(screen.getByText(/Operacao PROD degradada ou sem ingestao recente/i)).toBeInTheDocument();
    expect(screen.getByText('endpoint')).toBeInTheDocument();
    expect(screen.getByText('high')).toBeInTheDocument();
    expect(screen.getByText(/92%/i)).toBeInTheDocument();
    expect(screen.getByText(/GLPI Agent/i)).toBeInTheDocument();

    await userEvent.click(screen.getByText('srv-01'));

    expect(navigateMock).toHaveBeenCalledWith('/assets/1');
    expect(String(navigateMock.mock.calls[0][0])).not.toContain('environment=');
  });

  it('keeps environment selector only on diagnostic telemetry page', async () => {
    vi.mocked(api.telemetryStatus).mockResolvedValue({
      opensearch_reachable: true,
      dataprepper_reachable: true,
      ingest_enabled: true,
      environment_scope: 'lab',
      online_window_minutes: 30,
      total_sources: 2,
      healthy_sources: 1,
      stale_sources: 1,
      offline_sources: 0,
      clock_skew_sources: 0,
      skew_alert_open_count: 0,
      legacy_hidden_count: 0,
      view_scope: 'operational',
      status_basis: 'heartbeat',
      kpi_basis: 'coverage',
      generated_at: '2026-03-16T09:00:00Z',
    });
    vi.mocked(api.telemetrySources).mockResolvedValue({
      items: [],
      total: 0,
      environment_scope: 'lab',
      view_scope: 'operational',
      legacy_hidden_count: 0,
      generated_at: '2026-03-16T09:00:00Z',
    });
    vi.mocked(api.telemetryPipelineMetrics).mockResolvedValue({
      items: [],
      total: 0,
      generated_at: '2026-03-16T09:00:00Z',
    });
    vi.mocked(api.telemetryCoverage).mockResolvedValue({
      total_assets: 10,
      assets_with_signal_24h: 5,
      coverage_pct: 50,
      observed_assets_total: 0,
      observed_assets_with_signal_24h: 0,
      observed_only_assets: 0,
      matching_conflicts: 0,
      unclassified_assets: 0,
      classified_by_cidr_count: 0,
      classified_by_sensor_map_count: 0,
      classified_by_source_system_count: 0,
      environment_scope: 'lab',
      by_segment: [],
      gaps: [],
      generated_at: '2026-03-16T09:00:00Z',
      inventory_base: {},
      observed_base: {},
      classification: {},
    });

    renderWithRouter(<Telemetry />);

    await waitFor(() => {
      expect(api.telemetryStatus).toHaveBeenCalled();
    });

    expect(screen.getByText(/LAB e PROD aqui sao diagnostico de coleta/i)).toBeInTheDocument();
    expect(screen.getAllByRole('combobox')).toHaveLength(2);
  });

  it('renders AD sync and risk panels on identities page', async () => {
    vi.mocked(api.identityMetrics).mockResolvedValue({
      items: [
        {
          tenant: 'dtic',
          username: 'user-a',
          display_name: 'User A',
          dn: 'CN=User A,OU=DPO,OU=CC,DC=PPIRATINI,DC=INTRA,DC=RS,DC=GOV,DC=BR',
          is_active: true,
          last_logon_timestamp: 1770000000,
          siem_last_logon_ts: null,
          risk_score: 0,
          is_service_account: false,
          bad_pwd_count: 5,
          siem_failed_logon_24h: 0,
          contexts: ['dtic'],
          context_count: 1,
          primary_context: 'dtic',
          glpi_ids_by_context: { dtic: 1 },
          active_conflict: false,
          display_name_conflict: false,
        },
      ],
      total: 1,
      limit: 500,
      offset: 0,
    });
    vi.mocked(api.dataQuality).mockResolvedValue({
      total_assets: 830,
      synthetic_assets_excluded: 8,
      assets_without_ip: 41,
      total_identities: 1462,
      identities_with_dn: 779,
      identities_with_last_logon: 720,
      identities_with_bad_pwd: 32,
      identities_disabled: 122,
      identities_service_accounts: 3,
      identities_locked: 1,
      identity_ad_coverage_pct: 53.3,
      identity_last_logon_coverage_pct: 49.2,
      ad_sync_mode: 'manual-run',
      ad_sync_scope_tenant: 'dtic',
      ad_last_sync_at: '2026-03-17T18:23:25Z',
      ad_sync_age_minutes: 12,
      ad_sync_expected_interval_minutes: 240,
      ad_sync_is_stale: false,
      ad_sync_status: 'healthy',
      top_bad_password_users: [
        {
          username: 'user-a',
          display_name: 'User A',
          bad_pwd_count: 5,
          is_service_account: false,
          is_active: true,
          last_logon_timestamp: 1770000000,
          dn: 'CN=User A,OU=DPO,OU=CC,DC=PPIRATINI,DC=INTRA,DC=RS,DC=GOV,DC=BR',
        },
      ],
      top_organizational_units: [{ ou: 'CC / DPO', count: 12 }],
      total_tickets: 4052,
      linked_asset_tickets: 0,
      linked_requester_tickets: 0,
      linked_tickets_pct: 0,
    });

    renderWithRouter(<Identities />);

    await screen.findByText(/Top usuarios com erro de senha/i);
    expect(screen.getByText('HEALTHY')).toBeInTheDocument();
    expect(screen.getByText('CC / DPO')).toBeInTheDocument();
    expect(screen.getAllByText('User A').length).toBeGreaterThan(0);
    expect(screen.getByText(/Execucao manual/i)).toBeInTheDocument();
  });

  it('renders AD attributes and context panels on identity detail', async () => {
    vi.mocked(api.identityProfile).mockResolvedValue({
      identity: {
        id: 1,
        tenant: 'dtic',
        username: 'user-a',
        display_name: 'User A',
        email: 'user-a@example.local',
        dn: 'CN=User A,OU=DPO,OU=CC,DC=PPIRATINI,DC=INTRA,DC=RS,DC=GOV,DC=BR',
        is_active: true,
        admin_count: 0,
        last_logon_timestamp: 1770000000,
        risk_score: 0,
        is_service_account: false,
        bad_pwd_count: 5,
        logon_count: 10,
        pwd_last_set: 1770000100,
        bad_password_time: 1770000200,
        account_expires: null,
        password_expiry: null,
        lockout_time: 0,
        last_seen: '2026-03-17T18:23:25Z',
        glpi_id: 10,
        contexts: ['dtic', 'sis'],
        context_count: 2,
        primary_context: 'dtic',
        glpi_ids_by_context: { dtic: 10, sis: 1180 },
        active_conflict: false,
        display_name_conflict: false,
      },
      context_details: [
        {
          id: 1,
          tenant: 'dtic',
          username: 'user-a',
          display_name: 'User A',
          email: 'user-a@example.local',
          dn: 'CN=User A,OU=DPO,OU=CC,DC=PPIRATINI,DC=INTRA,DC=RS,DC=GOV,DC=BR',
          is_active: true,
          risk_score: 0,
          bad_pwd_count: 5,
          logon_count: 10,
          last_logon_timestamp: 1770000000,
          pwd_last_set: 1770000100,
          account_expires: null,
          password_expiry: null,
          bad_password_time: 1770000200,
          lockout_time: 0,
          is_service_account: false,
          last_seen: '2026-03-17T18:23:25Z',
          glpi_id: 10,
        },
      ],
      siem_data: {
        failed_logon_24h: 2,
        last_logon_event: '2026-03-17T18:00:00Z',
        last_failed_event: '2026-03-17T17:55:00Z',
      },
      inferences: [],
      ad_incidents: [],
      correlated_assets: [],
      associated_assets: [],
      recent_events: [],
      recent_tickets: [],
    });

    render(
      <MemoryRouter initialEntries={['/identities/user-a']}>
        <Routes>
          <Route path="/identities/:username" element={<IdentityDetail />} />
        </Routes>
      </MemoryRouter>,
    );

    await screen.findByText('Perfil canônico');
    expect(screen.getByText('DN (AD)')).toBeInTheDocument();
    expect(screen.getByText('Pwd last set')).toBeInTheDocument();
    expect(screen.getAllByText('Contextos').length).toBeGreaterThan(0);
    expect(screen.getByText(/Falhas 24h \(SIEM\)/i)).toBeInTheDocument();
  });
});

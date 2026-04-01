const BASE = '/api/v1';

export type EnvironmentScope = 'prod' | 'lab' | 'all';

export interface DashboardOperationalHealth {
  healthy_sources: number;
  stale_sources: number;
  offline_sources: number;
  last_ingest_at: string | null;
}

export interface DashboardResponse {
  total_assets: number;
  online_assets: number;
  online_assets_30m: number;
  assets_with_signal_24h: number;
  glpi_assets: number;
  non_glpi_assets: number;
  excluded_synthetic_assets: number;
  assets_without_ip: number;
  total_monitors: number;
  monitored_assets: number;
  glpi_monitors: number;
  observed_assets_total: number;
  observed_assets_24h: number;
  asset_observations_total: number;
  asset_observations_24h: number;
  known_collectors: number;
  collectors_with_signal_24h: number;
  collectors_without_signal_24h: number;
  legacy_collectors_hidden: number;
  scan_jobs_24h: number;
  scan_alive_hosts_24h: number;
  scan_new_assets_24h: number;
  total_identities: number;
  active_identities: number;
  total_alerts: number;
  identity_coverage_pct: number;
  asset_coverage_pct: number;
  identity_ad_coverage_pct: number;
  linked_tickets_pct: number;
  ad_sync_status: 'healthy' | 'stale' | 'missing' | string;
  ad_sync_mode: 'scheduled' | 'manual-run' | string;
  ad_last_sync_at: string | null;
  ad_sync_age_minutes: number | null;
  last_observation_at: string | null;
  environment_scope: EnvironmentScope;
  inventory_scope: string;
  operational_scope: string;
  online_window_minutes: number;
  last_data_refresh_at: string | null;
  operational_health: DashboardOperationalHealth;
  manufacturers: Record<string, number>;
  subnets: Record<string, number>;
  recent_scans: Array<{
    id: number;
    target: string;
    status: string;
    total_hosts: number;
    scanned_hosts: number;
    alive_hosts: number;
    hosts_success: number;
    created_at: string | null;
  }>;
}

export interface AssetListItem {
  id: number;
  ip: string | null;
  hostname: string | null;
  name: string | null;
  os_name: string | null;
  device_type: string | null;
  is_online: boolean;
  online_status: 'online' | 'offline' | 'no_telemetry';
  last_telemetry_at: string | null;
  subnet: string | null;
  manufacturer: string | null;
  last_seen: string | null;
  fingerprint_status?: string | null;
  category?: string | null;
  subcategory?: string | null;
  asset_profile?: string | null;
  criticality?: string | null;
  classification_confidence?: number | null;
  source_coverage?: Record<string, any> | null;
}

export interface AssetFingerprintPayload {
  fingerprint?: {
    category?: string | null;
    subcategory?: string | null;
    asset_profile?: string | null;
    role?: string | null;
    criticality?: string | null;
    classification_confidence?: number | null;
    fingerprint_status?: string | null;
    classification_reasons?: string[];
    last_classified_at?: string | null;
    next_revalidate_at?: string | null;
    source_coverage?: Record<string, any>;
  };
  protocol_status?: Record<string, any>;
  attribute_facts?: Array<Record<string, any>>;
  network_interfaces?: Array<Record<string, any>>;
  attachments?: Array<Record<string, any>>;
  software_inventory?: Array<Record<string, any>>;
  source_snapshots?: Record<string, any>;
  collection_state?: Array<Record<string, any>>;
}

export interface FingerprintCoverageResponse {
  total_assets: number;
  fingerprinted_assets: number;
  classified_assets: number;
  partial_assets: number;
  conflicted_assets: number;
  coverage_pct: number;
  snmp_assets: number;
  wmi_assets: number;
  glpi_agent_assets: number;
  network_interfaces: number;
}

export interface CollectionHealthResponse {
  total_states: number;
  retry_due: number;
  by_protocol: Record<string, Record<string, number>>;
  recent_runs: Array<Record<string, any>>;
}

export interface ScanJobResponse {
  id: number;
  target: string;
  target_type: string;
  profile: string;
  status: string;
  threads: number;
  total_hosts: number;
  scanned_hosts: number;
  alive_hosts: number;
  hosts_success: number;
  hosts_denied: number;
  monitors_found: number;
  progress: number;
  arq_job_id: string | null;
  error_message: string | null;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface CollectionCredential {
  id: number;
  protocol: 'snmp' | 'wmi';
  label: string;
  is_active: boolean;
  priority: number;
  scope_type: string;
  scope_value: string | null;
  username: string | null;
  domain: string | null;
  settings_json: Record<string, any>;
  has_secret: boolean;
  has_secondary_secret: boolean;
  legacy_credential_id: number | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface AssetListResponse {
  items: AssetListItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface DataQualityResponse {
  total_assets: number;
  synthetic_assets_excluded: number;
  assets_without_ip: number;
  total_identities: number;
  identities_with_dn: number;
  identities_with_last_logon: number;
  identities_with_bad_pwd: number;
  identities_disabled: number;
  identities_service_accounts: number;
  identities_locked: number;
  identity_ad_coverage_pct: number;
  identity_last_logon_coverage_pct: number;
  ad_sync_mode: 'scheduled' | 'manual-run' | string;
  ad_sync_scope_tenant: string;
  ad_last_sync_at: string | null;
  ad_sync_age_minutes: number | null;
  ad_sync_expected_interval_minutes: number;
  ad_sync_is_stale: boolean;
  ad_sync_status: 'healthy' | 'stale' | 'missing' | string;
  top_bad_password_users: Array<{
    username: string;
    display_name: string | null;
    bad_pwd_count: number;
    is_service_account: boolean;
    is_active: boolean;
    last_logon_timestamp: number | null;
    dn: string | null;
  }>;
  top_organizational_units: Array<{
    ou: string;
    count: number;
  }>;
  total_tickets: number;
  linked_asset_tickets: number;
  linked_requester_tickets: number;
  linked_tickets_pct: number;
}

export interface IdentityProfileResponse {
  identity: {
    id: number;
    tenant?: string | null;
    username: string;
    display_name?: string | null;
    email?: string | null;
    dn?: string | null;
    is_active: boolean;
    admin_count: number;
    last_logon_timestamp?: number | null;
    risk_score: number;
    is_service_account: boolean;
    bad_pwd_count: number;
    logon_count: number;
    pwd_last_set?: number | null;
    bad_password_time?: number | null;
    account_expires?: number | null;
    password_expiry?: number | null;
    lockout_time?: number | null;
    last_seen?: string | null;
    glpi_id?: number | null;
    contexts: string[];
    context_count: number;
    primary_context?: string | null;
    glpi_ids_by_context: Record<string, number | null>;
    active_conflict: boolean;
    display_name_conflict: boolean;
  };
  context_details: Array<{
    id: number;
    tenant?: string | null;
    username: string;
    display_name?: string | null;
    email?: string | null;
    dn?: string | null;
    is_active: boolean;
    risk_score: number;
    bad_pwd_count: number;
    logon_count: number;
    last_logon_timestamp?: number | null;
    pwd_last_set?: number | null;
    account_expires?: number | null;
    password_expiry?: number | null;
    bad_password_time?: number | null;
    lockout_time?: number | null;
    is_service_account: boolean;
    last_seen?: string | null;
    glpi_id?: number | null;
  }>;
  siem_data: {
    failed_logon_24h: number;
    last_logon_event: string | null;
    last_failed_event: string | null;
  };
  inferences: Array<{
    severity: string;
    label: string;
    detail: string;
  }>;
  ad_incidents: Array<{
    severity?: string;
    title?: string;
    label?: string;
    description?: string;
    detail?: string;
  }>;
  correlated_assets: Array<any>;
  associated_assets: Array<any>;
  recent_events: Array<any>;
  recent_tickets: Array<any>;
}

export interface ServiceDeskBucket {
  bucket: 'auth' | 'network' | 'device' | 'other';
  total: number;
  open: number;
}

export interface ServiceDeskResponse {
  total_tickets: number;
  open_tickets: number;
  linked_asset_tickets: number;
  linked_requester_tickets: number;
  linked_asset_pct: number;
  linked_requester_pct: number;
  buckets: ServiceDeskBucket[];
  recent_tickets: Array<{
    id: number;
    title: string | null;
    status: number;
    bucket: ServiceDeskBucket['bucket'];
    has_asset_link: boolean;
    has_requester_link: boolean;
    date_creation: string | null;
    date_solved: string | null;
  }>;
}

export interface AuthSignalsResponse {
  window_hours: number;
  generated_at: string;
  summary: {
    failed_logon_24h: number;
    lockout_events_24h: number;
    logon_success_24h: number;
    distinct_failed_users_24h: number;
    identities_with_bad_pwd_now: number;
    locked_identities_now: number;
  };
  top_failed_users_24h: Array<{
    username: string;
    display_name?: string | null;
    failed_logon_24h: number;
    bad_pwd_count: number;
    lockout_time: number;
    last_logon_timestamp?: number | null;
    is_active: boolean;
    is_service_account: boolean;
    risk_score: number;
    contexts: string[];
  }>;
  locked_identities: Array<{
    username: string;
    display_name?: string | null;
    is_active: boolean;
    is_service_account: boolean;
    bad_pwd_count: number;
    lockout_time: number;
    last_logon_timestamp?: number | null;
    risk_score: number;
    contexts: string[];
  }>;
  recent_auth_events: Array<{
    timestamp: string | null;
    event_type: string;
    username?: string | null;
    object_id?: string | null;
    source?: string | null;
    severity?: string | null;
    details?: string | null;
  }>;
}

export interface FetchApiOptions extends RequestInit {
  timeoutMs?: number;
}

export async function fetchApi<T = any>(path: string, options: FetchApiOptions = {}): Promise<T> {
  const { timeoutMs, signal: externalSignal, headers, ...requestOptions } = options;
  const abortController = new AbortController();
  let timeoutId: ReturnType<typeof setTimeout> | null = null;
  let timedOut = false;
  let removeAbortListener: (() => void) | null = null;

  if (externalSignal) {
    if (externalSignal.aborted) {
      abortController.abort();
    } else {
      const onAbort = () => abortController.abort();
      externalSignal.addEventListener('abort', onAbort, { once: true });
      removeAbortListener = () => externalSignal.removeEventListener('abort', onAbort);
    }
  }

  if (typeof timeoutMs === 'number' && timeoutMs > 0) {
    timeoutId = setTimeout(() => {
      timedOut = true;
      abortController.abort();
    }, timeoutMs);
  }

  try {
    const res = await fetch(`${BASE}${path}`, {
      headers: { 'Content-Type': 'application/json', ...headers },
      ...requestOptions,
      signal: abortController.signal,
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new Error(body.detail || `HTTP ${res.status}`);
    }
    return res.json();
  } catch (error) {
    if (timedOut) {
      throw new Error(`Request timeout after ${timeoutMs}ms`);
    }
    throw error;
  } finally {
    if (timeoutId) clearTimeout(timeoutId);
    if (removeAbortListener) removeAbortListener();
  }
}

export const api = {
  dashboard: () => fetchApi<DashboardResponse>('/dashboard'),
  
  assets: (params?: string) => fetchApi<AssetListResponse>(`/assets${params ? `?${params}` : ''}`),
  assetDetail: (id: number) => fetchApi(`/assets/${id}`),
  assetFullProfile: (id: number) => fetchApi(`/assets/${id}/full-profile`),
  assetFingerprint: (id: number) => fetchApi<AssetFingerprintPayload>(`/assets/${id}/fingerprint`),
  reprocessAsset: (id: number) => fetchApi(`/assets/${id}/reprocess`, { method: 'POST' }),
  reprocessAssetBatch: (asset_ids?: number[]) =>
    fetchApi(`/assets/reprocess-batch`, { method: 'POST', body: JSON.stringify({ asset_ids: asset_ids || [] }) }),
  
  identityMetrics: (params?: string, mode: 'canonical' | 'raw' = 'canonical') => {
    const search = new URLSearchParams(params || '');
    if (!search.has('mode')) search.set('mode', mode);
    const qs = search.toString();
    return fetchApi(`/metrics/identities${qs ? `?${qs}` : ''}`);
  },
  identityProfile: (username: string, tenant?: string, mode: 'canonical' | 'raw' = 'canonical') => {
    const params = new URLSearchParams();
    if (tenant) params.set('tenant', tenant);
    params.set('mode', mode);
    const qs = params.toString();
    return fetchApi<IdentityProfileResponse>(`/identities/${encodeURIComponent(username)}/full-profile${qs ? `?${qs}` : ''}`);
  },
  
  alerts: (params?: string) => fetchApi(`/alerts${params ? `?${params}` : ''}`),
  resolveAlert: (id: number) => fetchApi(`/alerts/${id}/resolve`, { method: 'PUT' }),
  
  metricsSummary: () => fetchApi('/metrics/summary'),
  dataQuality: () => fetchApi<DataQualityResponse>('/metrics/data-quality'),
  serviceDeskSummary: (options?: FetchApiOptions) =>
    fetchApi<ServiceDeskResponse>('/metrics/service-desk', options),
  authSignals: (hours = 24, limitUsers = 15, limitEvents = 120, options?: FetchApiOptions) =>
    fetchApi<AuthSignalsResponse>(
      `/metrics/auth-signals?hours=${encodeURIComponent(hours)}&limit_users=${encodeURIComponent(limitUsers)}&limit_events=${encodeURIComponent(limitEvents)}`,
      options,
    ),
  fingerprintCoverage: () => fetchApi<FingerprintCoverageResponse>('/metrics/fingerprint-coverage'),
  collectionHealth: () => fetchApi<CollectionHealthResponse>('/metrics/collection-health'),
  mismatches: (mode: 'canonical' | 'raw' = 'canonical') =>
    fetchApi(`/correlation/mismatches?mode=${mode}`),
  search: (q: string, mode: 'canonical' | 'raw' = 'canonical') =>
    fetchApi(`/search?q=${encodeURIComponent(q)}&mode=${mode}`),
  telemetryStatus: (
    environment: EnvironmentScope = 'prod',
    view: 'operational' | 'audit' = 'operational',
  ) =>
    fetchApi(
      `/telemetry/status?environment=${encodeURIComponent(environment)}&view=${encodeURIComponent(view)}`,
    ),
  telemetrySources: (
    environment: EnvironmentScope = 'prod',
    view: 'operational' | 'audit' = 'operational',
  ) =>
    fetchApi(
      `/telemetry/sources?environment=${encodeURIComponent(environment)}&view=${encodeURIComponent(view)}`,
    ),
  telemetryPipelineMetrics: () => fetchApi('/telemetry/pipeline-metrics'),
  telemetryCoverage: (environment: EnvironmentScope = 'prod') =>
    fetchApi(`/telemetry/coverage?environment=${encodeURIComponent(environment)}`),
  
  credentials: () => fetchApi('/credentials'),
  createCredential: (data: any) => fetchApi('/credentials', { method: 'POST', body: JSON.stringify(data) }),
  deleteCredential: (id: number) => fetchApi(`/credentials/${id}`, { method: 'DELETE' }),
  collectionCredentials: (protocol?: 'snmp' | 'wmi') =>
    fetchApi<CollectionCredential[]>(`/collection-credentials${protocol ? `?protocol=${protocol}` : ''}`),
  createCollectionCredential: (data: any) =>
    fetchApi<CollectionCredential>('/collection-credentials', { method: 'POST', body: JSON.stringify(data) }),
  deleteCollectionCredential: (id: number) =>
    fetchApi(`/collection-credentials/${id}`, { method: 'DELETE' }),
  scans: (params?: string) => fetchApi<ScanJobResponse[]>(`/scans${params ? `?${params}` : ''}`),
};

import os
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "INFO"
    
    # DB Settings
    DATABASE_URL: str
    
    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    
    # Security
    CREDENTIAL_ENCRYPTION_KEY: str = ""
    
    # GLPI API Instances
    DTIC_GLPI_URL: str = ""
    DTIC_GLPI_APP_TOKEN: str = ""
    DTIC_GLPI_USER_TOKEN: str = ""
    
    SIS_GLPI_URL: str = ""
    SIS_GLPI_APP_TOKEN: str = ""
    SIS_GLPI_USER_TOKEN: str = ""
    
    # MySQL Databases
    DB_HOST_DTIC: str = ""
    DB_PORT_DTIC: int = 3306
    DB_NAME_DTIC: str = ""
    DB_USER_DTIC: str = ""
    DB_PASS_DTIC: str = ""
    
    DB_HOST_SIS: str = ""
    DB_PORT_SIS: int = 3306
    DB_NAME_SIS: str = ""
    DB_USER_SIS: str = ""
    DB_PASS_SIS: str = ""
    
    # App general settings
    API_V1_STR: str = "/api/v1"
    PROJECT_NAME: str = "XDR Platform"
    SCAN_ENGINE_ENABLED: bool = False
    SCAN_ALLOWED_TARGETS: str = ""
    SCAN_MAINTENANCE_WINDOW_UTC: str = ""
    SCAN_RATE_LIMIT_PER_HOUR: int = 4
    SCAN_MAX_TARGET_HOSTS: int = 1024
    SCAN_NMAP_TIMEOUT_SECONDS: int = 900
    SCAN_NMAP_HOST_TIMEOUT: str = "3s"
    SCAN_DEFAULT_TENANT: str = "dtic"
    SCAN_EXECUTOR_MODE: str = "external"
    SCAN_DISCOVERY_BACKEND: str = "ping"
    SCAN_RUNNER_POLL_SECONDS: int = 5
    SCAN_PING_TIMEOUT_SECONDS: int = 1
    SCAN_TCP_PROBE_TIMEOUT_SECONDS: float = 0.6
    SCAN_PING_CONCURRENCY: int = 64

    # Active Directory / LDAP ingest
    AD_LDAP_ENABLED: bool = False
    AD_LDAP_INTERVAL_SECONDS: int = 14400
    AD_LDAP_HOST: str = ""
    AD_LDAP_PORT: int = 636
    AD_LDAP_USE_SSL: bool = True
    AD_LDAP_START_TLS: bool = False
    AD_LDAP_VERIFY_TLS: bool = False
    AD_LDAP_CA_CERT_FILE: str = ""
    AD_LDAP_BIND_USER: str = ""
    AD_LDAP_BIND_PASSWORD: str = ""
    AD_LDAP_TENANT: str = "dtic"
    AD_LDAP_DOMAIN: str = ""
    AD_LDAP_BASE_DN: str = ""
    AD_LDAP_GROUP_BASE_DN: str = ""
    AD_LDAP_USER_FILTER: str = "(&(objectCategory=person)(objectClass=user))"
    AD_LDAP_GROUP_FILTER: str = "(objectClass=group)"
    AD_LDAP_PAGE_SIZE: int = 500
    AD_LDAP_SIZE_LIMIT: int = 0
    AD_LDAP_SAMPLE_LIMIT: int = 10
    AD_LDAP_CONNECT_TIMEOUT_SECONDS: int = 5
    AD_LDAP_RECEIVE_TIMEOUT_SECONDS: int = 30
    AD_LDAP_INCLUDE_DISABLED: bool = True

    # Telemetry stack (OpenSearch + Data Prepper)
    OPENSEARCH_URL: str = "http://localhost:9200"
    OPENSEARCH_USERNAME: str = ""
    OPENSEARCH_PASSWORD: str = ""
    OPENSEARCH_VERIFY_TLS: bool = False
    TELEMETRY_INGEST_ENABLED: bool = True
    TELEMETRY_INGEST_INTERVAL_SECONDS: int = 60
    TELEMETRY_INGEST_BATCH_SIZE: int = 500
    TELEMETRY_INGEST_LOOKBACK_MINUTES: int = 60
    TELEMETRY_INGEST_OVERLAP_SECONDS: int = 300
    TELEMETRY_ONLINE_WINDOW_MINUTES: int = 30
    TELEMETRY_LEGACY_OFFLINE_HOURS: int = 6
    TELEMETRY_CLOCK_SKEW_TOLERANCE_SECONDS: int = 120
    TELEMETRY_CLOCK_SKEW_AUTORECOVERY_CYCLES: int = 3
    TELEMETRY_INDEX_FLOW: str = "xdr-flow-*"
    TELEMETRY_INDEX_NSM: str = "xdr-nsm-*"
    TELEMETRY_INDEX_ENDPOINT: str = "xdr-endpoint-*"
    DATAPREPPER_HEALTH_URL: str = "http://localhost:4900/list"

    # Observation ingest (phase 1 discovery)
    OBSERVATION_INGEST_ENABLED: bool = True
    OBSERVATION_INGEST_INTERVAL_SECONDS: int = 60
    OBSERVATION_INGEST_BATCH_SIZE: int = 500
    OBSERVATION_INGEST_LOOKBACK_MINUTES: int = 60
    OBSERVATION_INGEST_OVERLAP_SECONDS: int = 300
    OBSERVATION_INDEX_FLOW: str = "xdr-flow-*"
    OBSERVATION_INDEX_DHCP: str = "xdr-dhcp-*"
    OBSERVATION_INDEX_DNS: str = "xdr-dns-*"
    OBSERVATION_CONTEXT_MAP: dict[str, dict[str, str]] = {}
    OBSERVATION_RECONCILE_ENABLED: bool = True
    OBSERVATION_RECONCILE_LIMIT: int = 1000

    # Deep fingerprint / enrichment
    FINGERPRINT_ENABLED: bool = True
    FINGERPRINT_DISPATCH_INTERVAL_SECONDS: int = 300
    FINGERPRINT_MERGE_INTERVAL_SECONDS: int = 600
    FINGERPRINT_REVALIDATE_INTERVAL_SECONDS: int = 1800
    FINGERPRINT_PROTOCOL_BATCH_SIZE: int = 25

    model_config = SettingsConfigDict(
        env_file=os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), ".env"),
        env_file_encoding='utf-8',
        case_sensitive=True,
        extra='ignore'
    )

settings = Settings()

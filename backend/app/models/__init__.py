# Central import point — ensures all ORM models are registered with SQLAlchemy metadata
from app.models.base import Base
from app.models.organization import Entity, Location, Department
from app.models.asset import Asset, AssetInterface, AssetInterfaceIP, Monitor
from app.models.identity import Identity, Group
from app.models.correlation import Correlation, ObservedSession
from app.models.security import Event, Alert
from app.models.scan import ScanJob, ScanResult, Credential, Subnet
from app.models.ticket import Ticket
from app.models.software import Software
from app.models.telemetry import TelemetryPipelineState, TelemetrySourceHeartbeat
from app.models.observation import (
    AssetObservation,
    ObservedAsset,
    ObservedAssetLink,
    AssetIdentifier,
    IdentityObservation,
    AssetIdentityLink,
    NetworkAttachment,
    AssetInventoryGLPI,
    AssetInventoryEndpoint,
    AssetInventoryNetwork,
    ObservationContextMap,
)
from app.models.fingerprint import (
    AssetFingerprint,
    AssetAttributeFact,
    AssetNetworkInterface,
    CollectionRun,
    AssetCollectionState,
    CollectionCredential,
)

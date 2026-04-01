import logging

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.asset import Asset
from app.models.correlation import Correlation
from app.models.identity import Identity
from app.services.product_scope_service import ProductScopeService

logger = logging.getLogger(__name__)


class CorrelationService:
    @staticmethod
    async def run_exact_match(db: AsyncSession):
        """Create correlations by exact username against glpi_user/contact in the same tenant."""
        # Remove legacy correlations that bind identity and asset from different tenants.
        stale_cross_tenant_ids = (
            await db.execute(
                select(Correlation.id)
                .join(Identity, Identity.id == Correlation.identity_id)
                .join(Asset, Asset.id == Correlation.asset_id)
                .where(Identity.tenant.is_not(None), Asset.tenant.is_not(None), Identity.tenant != Asset.tenant)
            )
        ).scalars().all()
        if stale_cross_tenant_ids:
            await db.execute(delete(Correlation).where(Correlation.id.in_(stale_cross_tenant_ids)))
            await db.commit()
            logger.info("Correlation: removed %s stale cross-tenant links", len(stale_cross_tenant_ids))

        existing = (await db.execute(select(Correlation))).scalars().all()
        existing_pairs = {(c.identity_id, c.asset_id) for c in existing}

        identities = (await db.execute(select(Identity).where(Identity.is_active == True))).scalars().all()
        assets = (
            await db.execute(select(Asset).where(*ProductScopeService.product_asset_filters(Asset)))
        ).scalars().all()

        asset_by_identity_key: dict[tuple[str, str], list[Asset]] = {}
        for asset in assets:
            tenant_key = (asset.tenant or "").strip().lower()
            glpi_user = (asset.glpi_user or "").strip().lower()
            contact = (asset.contact or "").strip().lower()
            if glpi_user:
                asset_by_identity_key.setdefault((tenant_key, glpi_user), []).append(asset)
            if contact:
                asset_by_identity_key.setdefault((tenant_key, contact), []).append(asset)

        created = 0
        for identity in identities:
            key = (
                (identity.tenant or "").strip().lower(),
                (identity.username or "").strip().lower(),
            )
            matched_assets = asset_by_identity_key.get(key, [])
            for asset in matched_assets:
                if (identity.id, asset.id) in existing_pairs:
                    continue
                db.add(
                    Correlation(
                        identity_id=identity.id,
                        asset_id=asset.id,
                        confidence_score=100,
                        correlation_rule="exact_username_glpi_user_or_contact_match",
                        assignment_type="auto",
                    )
                )
                existing_pairs.add((identity.id, asset.id))
                created += 1

        if created:
            await db.commit()
            logger.info("Correlation: created %s new exact matches", created)
        return created

    @staticmethod
    async def get_orphans(db: AsyncSession):
        """Get identities without assets and assets without identities."""
        correlated_identity_ids = (await db.execute(select(Correlation.identity_id).distinct())).scalars().all()
        correlated_asset_ids = (await db.execute(select(Correlation.asset_id).distinct())).scalars().all()

        orphan_identities = (
            await db.execute(
                select(Identity)
                .where(Identity.is_active == True, ~Identity.id.in_(correlated_identity_ids or [0]))
                .order_by(Identity.last_logon_timestamp.desc().nullslast())
            )
        ).scalars().all()

        orphan_assets = (
            await db.execute(
                select(Asset)
                .where(
                    *ProductScopeService.product_asset_filters(Asset),
                    ~Asset.id.in_(correlated_asset_ids or [0]),
                )
                .order_by(Asset.last_seen.desc().nullslast())
            )
        ).scalars().all()

        return orphan_identities, orphan_assets

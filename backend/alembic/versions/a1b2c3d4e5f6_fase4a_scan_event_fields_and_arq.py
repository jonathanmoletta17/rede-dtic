"""fase4a: scan/event fields, arq_job_id, and encrypt existing credentials

Revision ID: a1b2c3d4e5f6
Revises: 39c4c2ce678a
Create Date: 2026-03-12 22:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
import os

# revision identifiers
revision = 'a1b2c3d4e5f6'
down_revision = '39c4c2ce678a'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── ScanJob: new columns ──────────────────────────────────────────────
    op.add_column('xdr_scan_job', sa.Column('target_value', sa.String(500), nullable=True))
    op.add_column('xdr_scan_job', sa.Column('config', postgresql.JSONB(), nullable=True))
    op.add_column('xdr_scan_job', sa.Column('hosts_success', sa.Integer(), server_default='0', nullable=True))
    op.add_column('xdr_scan_job', sa.Column('hosts_denied', sa.Integer(), server_default='0', nullable=True))
    op.add_column('xdr_scan_job', sa.Column('monitors_found', sa.Integer(), server_default='0', nullable=True))
    op.add_column('xdr_scan_job', sa.Column('arq_job_id', sa.String(255), nullable=True))

    # ── ScanResult: new columns ───────────────────────────────────────────
    op.add_column('xdr_scan_result', sa.Column('asset_id', sa.Integer(),
        sa.ForeignKey('xdr_asset.id', ondelete='SET NULL'), nullable=True))
    op.add_column('xdr_scan_result', sa.Column('protocol_used', sa.String(50), nullable=True))
    op.add_column('xdr_scan_result', sa.Column('raw_data', postgresql.JSONB(), nullable=True))
    op.add_column('xdr_scan_result', sa.Column('error_message', sa.Text(), nullable=True))
    op.create_index('ix_xdr_scan_result_asset_id', 'xdr_scan_result', ['asset_id'])
    op.create_index('ix_xdr_scan_result_scan_id', 'xdr_scan_result', ['scan_id'])

    # ── Event: new columns (asset_id, identity_id, raw_data) ──────────────
    op.add_column('xdr_event', sa.Column('asset_id', sa.Integer(),
        sa.ForeignKey('xdr_asset.id', ondelete='SET NULL'), nullable=True))
    op.add_column('xdr_event', sa.Column('identity_id', sa.Integer(),
        sa.ForeignKey('xdr_identity.id', ondelete='SET NULL'), nullable=True))
    op.add_column('xdr_event', sa.Column('raw_data', postgresql.JSONB(), nullable=True))
    op.create_index('ix_xdr_event_asset_id', 'xdr_event', ['asset_id'])
    op.create_index('ix_xdr_event_identity_id', 'xdr_event', ['identity_id'])

    # ── Encrypt existing credentials (Gap 3 fix) ─────────────────────────
    key = os.environ.get("CREDENTIAL_ENCRYPTION_KEY", "")
    if key:
        from cryptography.fernet import Fernet
        fernet = Fernet(key.encode())
        conn = op.get_bind()

        rows = conn.execute(sa.text(
            "SELECT id, password_encrypted FROM xdr_credential "
            "WHERE password_encrypted IS NOT NULL AND password_encrypted != ''"
        )).fetchall()

        for row in rows:
            try:
                # Try to decrypt — if it works, already encrypted
                fernet.decrypt(row[1].encode())
            except Exception:
                # Plain text — encrypt it
                encrypted = fernet.encrypt(row[1].encode()).decode()
                conn.execute(sa.text(
                    "UPDATE xdr_credential SET password_encrypted = :pwd WHERE id = :id"
                ), {"pwd": encrypted, "id": row[0]})


def downgrade() -> None:
    # Event
    op.drop_index('ix_xdr_event_identity_id', 'xdr_event')
    op.drop_index('ix_xdr_event_asset_id', 'xdr_event')
    op.drop_column('xdr_event', 'raw_data')
    op.drop_column('xdr_event', 'identity_id')
    op.drop_column('xdr_event', 'asset_id')

    # ScanResult
    op.drop_index('ix_xdr_scan_result_scan_id', 'xdr_scan_result')
    op.drop_index('ix_xdr_scan_result_asset_id', 'xdr_scan_result')
    op.drop_column('xdr_scan_result', 'error_message')
    op.drop_column('xdr_scan_result', 'raw_data')
    op.drop_column('xdr_scan_result', 'protocol_used')
    op.drop_column('xdr_scan_result', 'asset_id')

    # ScanJob
    op.drop_column('xdr_scan_job', 'arq_job_id')
    op.drop_column('xdr_scan_job', 'monitors_found')
    op.drop_column('xdr_scan_job', 'hosts_denied')
    op.drop_column('xdr_scan_job', 'hosts_success')
    op.drop_column('xdr_scan_job', 'config')
    op.drop_column('xdr_scan_job', 'target_value')

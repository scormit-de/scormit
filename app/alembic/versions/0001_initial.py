"""Initiales Schema von Scormit (Stufe 1).

Nutzer-, Token-, Einstellungs- und Audit-Tabellen nach HTML-Share (ohne
Seiten/Freigaben), dazu die Kurs-Tabellen aus ADR 0002/0003.

Revision ID: 0001
Revises: 
Create Date: 2026-11-07 21:45:39.279355+00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0001'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('users',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('email', sa.String(), nullable=True),
    sa.Column('first_name', sa.String(), nullable=False),
    sa.Column('last_name', sa.String(), nullable=False),
    sa.Column('is_system', sa.Boolean(), nullable=False),
    sa.Column('password_hash', sa.String(), nullable=True),
    sa.Column('role', sa.String(), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('must_change_pw', sa.Boolean(), nullable=False),
    sa.Column('theme_pref', sa.String(), nullable=True),
    sa.Column('invited_by', sa.BigInteger(), nullable=True),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('terms_accepted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('terms_accepted_version', sa.String(length=20), nullable=True),
    sa.Column('iserv_uuid', sa.String(), nullable=True),
    sa.Column('iserv_linked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('iserv_last_login_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('signup_code_id', sa.BigInteger(), nullable=True),
    sa.Column('mfa_required', sa.Boolean(), server_default='false', nullable=False),
    sa.CheckConstraint("role IN ('superadmin','admin','teacher')", name=op.f('ck_users_role')),
    sa.CheckConstraint("theme_pref IN ('light','dark')", name=op.f('ck_users_theme_pref')),
    sa.ForeignKeyConstraint(['invited_by'], ['users.id'], name=op.f('fk_users_invited_by_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users'))
    )
    # Partial unique für Soft-Delete-Wiedereinführbarkeit (aus HTML-Share)
    op.create_index('uq_users_email_active', 'users', [sa.text('lower(email)')], unique=True,
                    postgresql_where=sa.text('deleted_at IS NULL'))
    op.create_index('uq_users_iserv_uuid_active', 'users', ['iserv_uuid'], unique=True,
                    postgresql_where=sa.text('deleted_at IS NULL AND iserv_uuid IS NOT NULL'))
    op.create_table('signup_invites',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('kind', sa.String(), nullable=False),
    sa.Column('label', sa.String(), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_by', sa.BigInteger(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("kind IN ('batch','pool')", name=op.f('ck_signup_invites_kind')),
    sa.CheckConstraint('length(label) > 0', name=op.f('ck_signup_invites_label_nonempty')),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_signup_invites_created_by_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_signup_invites'))
    )
    op.create_table('signup_codes',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('invite_id', sa.BigInteger(), nullable=False),
    sa.Column('token_hash', sa.String(), nullable=False),
    sa.Column('token_enc', sa.String(), nullable=False),
    sa.Column('prefix', sa.String(length=12), nullable=False),
    sa.Column('max_uses', sa.Integer(), nullable=False),
    sa.Column('used_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('max_uses BETWEEN 1 AND 200', name=op.f('ck_signup_codes_max_uses')),
    sa.CheckConstraint('used_count >= 0 AND used_count <= max_uses', name=op.f('ck_signup_codes_used_count')),
    sa.ForeignKeyConstraint(['invite_id'], ['signup_invites.id'], name=op.f('fk_signup_codes_invite_id_signup_invites'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_signup_codes')),
    sa.UniqueConstraint('token_hash', name=op.f('uq_signup_codes_token_hash'))
    )
    # Zyklus users -> signup_codes -> signup_invites -> users: FK nachträglich
    op.create_foreign_key(op.f('fk_users_signup_code_id_signup_codes'), 'users', 'signup_codes',
                          ['signup_code_id'], ['id'], ondelete='SET NULL')
    op.create_index('ix_users_signup_code', 'users', ['signup_code_id'])
    op.create_index('ix_signup_codes_invite', 'signup_codes', ['invite_id'])
    op.create_table('api_tokens',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('user_id', sa.BigInteger(), nullable=False),
    sa.Column('name', sa.String(), nullable=False),
    sa.Column('token_hash', sa.String(), nullable=False),
    sa.Column('prefix', sa.String(), nullable=False),
    sa.Column('scopes', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('use_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('reminder_sent_for', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('length(name) > 0', name=op.f('ck_api_tokens_name_nonempty')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_api_tokens_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_api_tokens')),
    sa.UniqueConstraint('token_hash', name=op.f('uq_api_tokens_token_hash'))
    )
    op.create_index('ix_api_tokens_user', 'api_tokens', ['user_id'], postgresql_where=sa.text('revoked_at IS NULL'))
    op.create_table('app_settings',
    sa.Column('key', sa.String(), nullable=False),
    sa.Column('value', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_by', sa.BigInteger(), nullable=True),
    sa.ForeignKeyConstraint(['updated_by'], ['users.id'], name=op.f('fk_app_settings_updated_by_users')),
    sa.PrimaryKeyConstraint('key', name=op.f('pk_app_settings'))
    )
    op.create_table('audit_log',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('actor_user_id', sa.BigInteger(), nullable=True),
    sa.Column('action', sa.String(), nullable=False),
    sa.Column('target_type', sa.String(), nullable=True),
    sa.Column('target_id', sa.BigInteger(), nullable=True),
    sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('ip', sa.String(), nullable=True),
    sa.Column('user_agent', sa.String(), nullable=True),
    sa.ForeignKeyConstraint(['actor_user_id'], ['users.id'], name=op.f('fk_audit_log_actor_user_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_audit_log'))
    )
    op.create_index('ix_audit_log_actor_user_id', 'audit_log', ['actor_user_id', sa.text('occurred_at DESC')])
    op.create_index('ix_audit_log_action', 'audit_log', ['action', sa.text('occurred_at DESC')])
    op.create_index('ix_audit_log_occurred_at', 'audit_log', ['occurred_at'])
    op.create_table('courses',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('draft', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('revision', sa.Integer(), server_default='1', nullable=False),
    sa.Column('created_by', sa.BigInteger(), nullable=True),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_courses_created_by_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_courses'))
    )
    op.create_index('ix_courses_active', 'courses', ['deleted_at'], unique=False, postgresql_where=sa.text('deleted_at IS NULL'))
    op.create_table('media_assets',
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('mime', sa.String(length=100), nullable=False),
    sa.Column('bytes', sa.BigInteger(), nullable=False),
    sa.Column('width', sa.Integer(), nullable=True),
    sa.Column('height', sa.Integer(), nullable=True),
    sa.Column('uploaded_by', sa.BigInteger(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['uploaded_by'], ['users.id'], name=op.f('fk_media_assets_uploaded_by_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('sha256', name=op.f('pk_media_assets'))
    )
    op.create_table('role_scopes',
    sa.Column('role', sa.String(), nullable=False),
    sa.Column('scope', sa.String(), nullable=False),
    sa.Column('granted_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('granted_by', sa.BigInteger(), nullable=True),
    sa.ForeignKeyConstraint(['granted_by'], ['users.id'], name=op.f('fk_role_scopes_granted_by_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('role', 'scope', name=op.f('pk_role_scopes'))
    )
    op.create_table('sessions',
    sa.Column('token', sa.String(), nullable=False),
    sa.Column('user_id', sa.BigInteger(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ip_hash', sa.String(), nullable=True),
    sa.Column('user_agent', sa.String(), nullable=True),
    sa.Column('mfa_valid_until', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_sessions_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('token', name=op.f('pk_sessions'))
    )
    op.create_table('user_recovery_codes',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('user_id', sa.BigInteger(), nullable=False),
    sa.Column('code_hash', sa.String(length=64), nullable=False),
    sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_user_recovery_codes_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_user_recovery_codes')),
    sa.UniqueConstraint('code_hash', name=op.f('uq_user_recovery_codes_code_hash'))
    )
    op.create_index(op.f('ix_user_recovery_codes_user_id'), 'user_recovery_codes', ['user_id'], unique=False)
    op.create_table('user_tokens',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('user_id', sa.BigInteger(), nullable=False),
    sa.Column('token_hash', sa.String(), nullable=False),
    sa.Column('kind', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_by', sa.BigInteger(), nullable=True),
    sa.CheckConstraint("kind IN ('invite','password_reset')", name=op.f('ck_user_tokens_kind')),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_user_tokens_created_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_user_tokens_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_user_tokens')),
    sa.UniqueConstraint('token_hash', name=op.f('uq_user_tokens_token_hash'))
    )
    op.create_index('ix_user_tokens_user_kind', 'user_tokens', ['user_id', 'kind'], postgresql_where=sa.text('used_at IS NULL'))
    op.create_table('user_totp',
    sa.Column('user_id', sa.BigInteger(), nullable=False),
    sa.Column('secret_enc', sa.String(), nullable=False),
    sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_counter', sa.BigInteger(), server_default='0', nullable=False),
    sa.Column('failed_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('locked_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_user_totp_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', name=op.f('pk_user_totp'))
    )
    op.create_table('course_media',
    sa.Column('course_id', sa.UUID(), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], name=op.f('fk_course_media_course_id_courses'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['sha256'], ['media_assets.sha256'], name=op.f('fk_course_media_sha256_media_assets'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('course_id', 'sha256', name=op.f('pk_course_media'))
    )
    op.create_index(op.f('ix_course_media_sha256'), 'course_media', ['sha256'], unique=False)
    op.create_table('course_members',
    sa.Column('course_id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.BigInteger(), nullable=False),
    sa.Column('role', sa.String(length=10), nullable=False),
    sa.Column('added_by', sa.BigInteger(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("role IN ('owner','editor','viewer')", name=op.f('ck_course_members_role')),
    sa.ForeignKeyConstraint(['added_by'], ['users.id'], name=op.f('fk_course_members_added_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], name=op.f('fk_course_members_course_id_courses'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_course_members_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('course_id', 'user_id', name=op.f('pk_course_members'))
    )
    op.create_index(op.f('ix_course_members_user_id'), 'course_members', ['user_id'], unique=False)
    op.create_table('course_versions',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('course_id', sa.UUID(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('note', sa.String(length=500), nullable=True),
    sa.Column('source', sa.String(length=10), nullable=False),
    sa.Column('created_by', sa.BigInteger(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('git_commit', sa.String(length=40), nullable=True),
    sa.CheckConstraint("source IN ('manual','export','restore','mcp')", name=op.f('ck_course_versions_source')),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], name=op.f('fk_course_versions_course_id_courses'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_course_versions_created_by_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_course_versions')),
    sa.UniqueConstraint('course_id', 'number', name='course_number')
    )
    op.create_table('export_jobs',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('course_id', sa.UUID(), nullable=False),
    sa.Column('version_number', sa.Integer(), nullable=False),
    sa.Column('format', sa.String(length=10), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('bytes', sa.BigInteger(), nullable=True),
    sa.Column('error', sa.String(length=1000), nullable=True),
    sa.Column('requested_by', sa.BigInteger(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("format IN ('scorm12','scorm2004','html')", name=op.f('ck_export_jobs_format')),
    sa.CheckConstraint("status IN ('queued','running','done','failed')", name=op.f('ck_export_jobs_status')),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], name=op.f('fk_export_jobs_course_id_courses'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['requested_by'], ['users.id'], name=op.f('fk_export_jobs_requested_by_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_export_jobs'))
    )
    op.create_index(op.f('ix_export_jobs_course_id'), 'export_jobs', ['course_id'], unique=False)
    op.create_table('h5p_contents',
    sa.Column('content_id', sa.String(length=64), nullable=False),
    sa.Column('course_id', sa.UUID(), nullable=False),
    sa.Column('library', sa.String(length=100), nullable=False),
    sa.Column('created_by', sa.BigInteger(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['course_id'], ['courses.id'], name=op.f('fk_h5p_contents_course_id_courses'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_h5p_contents_created_by_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('content_id', name=op.f('pk_h5p_contents'))
    )
    op.create_index(op.f('ix_h5p_contents_course_id'), 'h5p_contents', ['course_id'], unique=False)


def downgrade() -> None:
    op.drop_constraint(op.f('fk_users_signup_code_id_signup_codes'), 'users', type_='foreignkey')
    op.drop_index(op.f('ix_h5p_contents_course_id'), table_name='h5p_contents')
    op.drop_table('h5p_contents')
    op.drop_index(op.f('ix_export_jobs_course_id'), table_name='export_jobs')
    op.drop_table('export_jobs')
    op.drop_table('course_versions')
    op.drop_index(op.f('ix_course_members_user_id'), table_name='course_members')
    op.drop_table('course_members')
    op.drop_index(op.f('ix_course_media_sha256'), table_name='course_media')
    op.drop_table('course_media')
    op.drop_table('user_totp')
    op.drop_table('user_tokens')
    op.drop_index(op.f('ix_user_recovery_codes_user_id'), table_name='user_recovery_codes')
    op.drop_table('user_recovery_codes')
    op.drop_table('sessions')
    op.drop_table('role_scopes')
    op.drop_table('media_assets')
    op.drop_index('ix_courses_active', table_name='courses', postgresql_where=sa.text('deleted_at IS NULL'))
    op.drop_table('courses')
    op.drop_table('audit_log')
    op.drop_table('app_settings')
    op.drop_table('api_tokens')
    op.drop_table('signup_codes')
    op.drop_table('signup_invites')
    op.drop_table('users')


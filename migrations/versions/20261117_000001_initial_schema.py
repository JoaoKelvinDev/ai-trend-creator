"""Initial schema migration.

Revision ID: 000001
Revises:
Create Date: 2026-11-17 00:00:00

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '000001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ──────────────────────────────────────────────
    # Enums - create types explicitly first
    # ──────────────────────────────────────────────

    op.execute("""
        CREATE TYPE trend_source_enum AS ENUM ('youtube', 'rss', 'manual');
    """)

    op.execute("""
        CREATE TYPE trend_language_enum AS ENUM ('pt', 'en', 'es');
    """)

    op.execute("""
        CREATE TYPE niche_category_enum AS ENUM (
            'tecnologia', 'ciencia', 'saude', 'financas', 'educacao',
            'entretenimento', 'esportes', 'moda', 'viagens', 'culinaria', 'outros'
        );
    """)

    op.execute("""
        CREATE TYPE candidate_status_enum AS ENUM (
            'discovered', 'scored', 'selected', 'scripted', 'storyboarded',
            'generating_assets', 'rendering', 'quality_check', 'pending_approval',
            'rejected', 'revision_requested', 'approved', 'ready_for_manual_post',
            'manually_published', 'failed_retryable', 'failed_terminal'
        );
    """)

    op.execute("""
        CREATE TYPE video_state_enum AS ENUM (
            'DISCOVERED', 'SCORED', 'SELECTED', 'SCRIPTED', 'STORYBOARDED',
            'GENERATING_ASSETS', 'RENDERING', 'QUALITY_CHECK', 'PENDING_APPROVAL',
            'REJECTED', 'REVISION_REQUESTED', 'APPROVED', 'READY_FOR_MANUAL_POST',
            'MANUALLY_PUBLISHED', 'PUBLISHING', 'PUBLISHED', 'FAILED_RETRYABLE', 'FAILED_TERMINAL'
        );
    """)

    op.execute("""
        CREATE TYPE approval_decision_enum AS ENUM ('approve', 'reject', 'request_revision');
    """)

    op.execute("""
        CREATE TYPE visual_kind_enum AS ENUM (
            'local_ai_image', 'original_motion_graphic', 'licensed_user_asset',
            'text_card', 'local_ai_video'
        );
    """)

    op.execute("""
        CREATE TYPE job_kind_enum AS ENUM (
            'discovery', 'scoring', 'scripting', 'storyboarding',
            'asset_generation', 'rendering', 'quality_check',
            'telegram_notify', 'export'
        );
    """)

    op.execute("""
        CREATE TYPE job_status_enum AS ENUM (
            'pending', 'running', 'completed', 'failed', 'retrying', 'cancelled'
        );
    """)

    op.execute("""
        CREATE TYPE publication_mode_enum AS ENUM ('assisted', 'official');
    """)

    op.execute("""
        CREATE TYPE publication_status_enum AS ENUM (
            'pending', 'exported', 'publishing', 'published', 'failed'
        );
    """)

    op.execute("""
        CREATE TYPE media_asset_kind_enum AS ENUM (
            'image', 'audio', 'video_clip', 'thumbnail', 'subtitle', 'manifest'
        );
    """)

    op.execute("""
        CREATE TYPE license_type_enum AS ENUM (
            'CC0', 'CC-BY', 'CC-BY-SA', 'CC-BY-NC', 'GPL-3.0',
            'MIT', 'Apache-2.0', 'custom', 'unknown', 'proprietary'
        );
    """)

    # ──────────────────────────────────────────────
    # Tabelas
    # ──────────────────────────────────────────────

    # niches
    op.create_table(
        'niches',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('gen_random_uuid()')),
        sa.Column('slug', sa.String(50), nullable=False, unique=True),
        sa.Column('enabled', sa.Boolean(), nullable=False, default=True),
        sa.Column('weight', sa.Float(), nullable=False, default=1.0),
        sa.Column('restrictions', postgresql.JSONB(), nullable=False, default={}),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()),
    )
    op.create_index('ix_niches_slug', 'niches', ['slug'])

    # source_configs
    op.create_table(
        'source_configs',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('gen_random_uuid()')),
        sa.Column('provider', sa.String(50), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False, default=True),
        sa.Column('configuration_json', postgresql.JSONB(), nullable=False, default={}),
        sa.Column('last_sync_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.UniqueConstraint('provider', name='uq_source_config_provider'),
    )
    op.create_index('ix_source_config_provider_enabled', 'source_configs', ['provider', 'enabled'])

    # trend_items
    op.create_table(
        'trend_items',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('gen_random_uuid()')),
        sa.Column('provider', sa.String(50), nullable=False),
        sa.Column('source_id', sa.String(200), nullable=False),
        sa.Column('original_url', sa.Text(), nullable=False),
        sa.Column('canonical_key', sa.String(500), nullable=False),
        sa.Column('title', sa.String(500), nullable=False),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('discovered_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('language', sa.String(10), nullable=False, default='pt'),
        sa.Column('niche_guess', sa.String(50), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.UniqueConstraint('provider', 'source_id', name='uq_trend_item_provider_source'),
    )
    op.create_index('ix_trend_item_discovered_niche', 'trend_items', ['discovered_at', 'niche_guess'])
    op.create_index('ix_trend_item_canonical_key', 'trend_items', ['canonical_key'])

    # trend_snapshots
    op.create_table(
        'trend_snapshots',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('gen_random_uuid()')),
        sa.Column('trend_item_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('captured_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('views', sa.Integer(), nullable=True),
        sa.Column('likes', sa.Integer(), nullable=True),
        sa.Column('comments', sa.Integer(), nullable=True),
        sa.Column('shares', sa.Integer(), nullable=True),
        sa.Column('raw_metrics_json', postgresql.JSONB(), nullable=False, default={}),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['trend_item_id'], ['trend_items.id'], ondelete='CASCADE'),
    )
    op.create_index('ix_trend_snapshot_item_captured', 'trend_snapshots', ['trend_item_id', 'captured_at'])

    # trend_clusters
    op.create_table(
        'trend_clusters',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('gen_random_uuid()')),
        sa.Column('cluster_key', sa.String(500), nullable=False),
        sa.Column('title', sa.String(500), nullable=False),
        sa.Column('niche_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.ForeignKeyConstraint(['niche_id'], ['niches.id'], ondelete='SET NULL'),
    )
    op.create_index('ix_trend_cluster_niche', 'trend_clusters', ['niche_id'])
    op.create_index('ix_trend_cluster_key', 'trend_clusters', ['cluster_key'])

    # trend_cluster_items
    op.create_table(
        'trend_cluster_items',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('gen_random_uuid()')),
        sa.Column('cluster_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('trend_item_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['cluster_id'], ['trend_clusters.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['trend_item_id'], ['trend_items.id'], ondelete='CASCADE'),
        sa.UniqueConstraint('cluster_id', 'trend_item_id', name='uq_cluster_item'),
    )
    op.create_index('ix_trend_cluster_item_cluster', 'trend_cluster_items', ['cluster_id'])
    op.create_index('ix_trend_cluster_item_trend', 'trend_cluster_items', ['trend_item_id'])

    # content_candidates
    op.create_table(
        'content_candidates',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('gen_random_uuid()')),
        sa.Column('cluster_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('score', sa.Float(), nullable=False),
        sa.Column('confidence', sa.Float(), nullable=False),
        sa.Column('rationale', sa.Text(), nullable=False),
        sa.Column('evidence_json', postgresql.JSONB(), nullable=False, default={}),
        sa.Column('selected_for_date', sa.Date(), nullable=True),
        sa.Column('status', sa.Enum('discovered', 'scored', 'selected', 'scripted', 'storyboarded',
            'generating_assets', 'rendering', 'quality_check', 'pending_approval',
            'rejected', 'revision_requested', 'approved', 'ready_for_manual_post',
            'manually_published', 'failed_retryable', 'failed_terminal',
            name='candidate_status_enum', create_type=False), nullable=False, default='discovered'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.ForeignKeyConstraint(['cluster_id'], ['trend_clusters.id'], ondelete='CASCADE'),
    )
    op.create_index('ix_candidate_date_status', 'content_candidates', ['selected_for_date', 'status'])
    op.create_index('ix_candidate_cluster', 'content_candidates', ['cluster_id'])

    # video_projects
    op.create_table(
        'video_projects',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('gen_random_uuid()')),
        sa.Column('candidate_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False, default=1),
        sa.Column('state', sa.Enum('DISCOVERED', 'SCORED', 'SELECTED', 'SCRIPTED', 'STORYBOARDED',
            'GENERATING_ASSETS', 'RENDERING', 'QUALITY_CHECK', 'PENDING_APPROVAL',
            'REJECTED', 'REVISION_REQUESTED', 'APPROVED', 'READY_FOR_MANUAL_POST',
            'MANUALLY_PUBLISHED', 'PUBLISHING', 'PUBLISHED', 'FAILED_RETRYABLE', 'FAILED_TERMINAL',
            name='video_state_enum', create_type=False), nullable=False, default='DISCOVERED'),
        sa.Column('target_duration_s', sa.Integer(), nullable=False, default=30),
        sa.Column('video_hash', sa.String(64), nullable=True),
        sa.Column('version', sa.Integer(), nullable=False, default=1),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.ForeignKeyConstraint(['candidate_id'], ['content_candidates.id'], ondelete='CASCADE'),
        sa.UniqueConstraint('candidate_id', 'revision', name='uq_project_candidate_revision'),
    )
    op.create_index('ix_project_candidate_state', 'video_projects', ['candidate_id', 'state'])

    # scripts
    op.create_table(
        'scripts',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('gen_random_uuid()')),
        sa.Column('project_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('outline_json', postgresql.JSONB(), nullable=False, default={}),
        sa.Column('script_text', sa.Text(), nullable=False),
        sa.Column('citations_json', postgresql.JSONB(), nullable=False, default={}),
        sa.Column('duration_estimate_s', sa.Float(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.ForeignKeyConstraint(['project_id'], ['video_projects.id'], ondelete='CASCADE'),
        sa.UniqueConstraint('project_id', 'revision', name='uq_script_project_revision'),
    )
    op.create_index('ix_script_project', 'scripts', ['project_id'])

    # media_assets
    op.create_table(
        'media_assets',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('gen_random_uuid()')),
        sa.Column('owner_project_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('kind', sa.Enum('image', 'audio', 'video_clip', 'thumbnail', 'subtitle', 'manifest',
            name='media_asset_kind_enum', create_type=False), nullable=False),
        sa.Column('uri', sa.Text(), nullable=False),
        sa.Column('sha256', sa.String(64), nullable=False),
        sa.Column('mime', sa.String(100), nullable=False),
        sa.Column('width', sa.Integer(), nullable=True),
        sa.Column('height', sa.Integer(), nullable=True),
        sa.Column('duration_ms', sa.Integer(), nullable=True),
        sa.Column('provider', sa.String(50), nullable=False),
        sa.Column('model', sa.String(100), nullable=False),
        sa.Column('license_ref', sa.String(100), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.ForeignKeyConstraint(['owner_project_id'], ['video_projects.id'], ondelete='CASCADE'),
    )
    op.create_index('ix_asset_project_kind', 'media_assets', ['owner_project_id', 'kind'])
    op.create_index('ix_asset_sha256', 'media_assets', ['sha256'])

    # storyboard_scenes
    op.create_table(
        'storyboard_scenes',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('gen_random_uuid()')),
        sa.Column('project_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('order_index', sa.Integer(), nullable=False),
        sa.Column('start_ms', sa.Integer(), nullable=False),
        sa.Column('duration_ms', sa.Integer(), nullable=False),
        sa.Column('visual_kind', sa.Enum('local_ai_image', 'original_motion_graphic', 'licensed_user_asset',
            'text_card', 'local_ai_video',
            name='visual_kind_enum', create_type=False), nullable=False),
        sa.Column('prompt', sa.Text(), nullable=True),
        sa.Column('asset_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.ForeignKeyConstraint(['project_id'], ['video_projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['asset_id'], ['media_assets.id'], ondelete='SET NULL'),
        sa.UniqueConstraint('project_id', 'revision', 'order_index', name='uq_scene_project_rev_order'),
    )
    op.create_index('ix_scene_project_rev', 'storyboard_scenes', ['project_id', 'revision'])
    op.create_index('ix_scene_asset', 'storyboard_scenes', ['asset_id'])

    # jobs
    op.create_table(
        'jobs',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('gen_random_uuid()')),
        sa.Column('kind', sa.Enum('discovery', 'scoring', 'scripting', 'storyboarding',
            'asset_generation', 'rendering', 'quality_check',
            'telegram_notify', 'export',
            name='job_kind_enum', create_type=False), nullable=False),
        sa.Column('project_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('status', sa.Enum('pending', 'running', 'completed', 'failed', 'retrying', 'cancelled',
            name='job_status_enum', create_type=False), nullable=False, default='pending'),
        sa.Column('attempts', sa.Integer(), nullable=False, default=0),
        sa.Column('max_attempts', sa.Integer(), nullable=False, default=3),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('error_type', sa.String(100), nullable=True),
        sa.Column('idempotency_key', sa.String(200), nullable=False, unique=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.ForeignKeyConstraint(['project_id'], ['video_projects.id'], ondelete='SET NULL'),
    )
    op.create_index('ix_job_kind_status', 'jobs', ['kind', 'status'])
    op.create_index('ix_job_project', 'jobs', ['project_id'])
    op.create_index('ix_job_idempotency', 'jobs', ['idempotency_key'])

    # approval_requests
    op.create_table(
        'approval_requests',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('gen_random_uuid()')),
        sa.Column('project_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('video_sha256', sa.String(64), nullable=False),
        sa.Column('telegram_message_id', sa.Integer(), nullable=True),
        sa.Column('telegram_chat_id', sa.Integer(), nullable=True),
        sa.Column('status', sa.String(50), nullable=False, default='pending'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.ForeignKeyConstraint(['project_id'], ['video_projects.id'], ondelete='CASCADE'),
        sa.UniqueConstraint('project_id', 'revision', name='uq_approval_project_revision'),
    )
    op.create_index('ix_approval_project', 'approval_requests', ['project_id'])
    op.create_index('ix_approval_status', 'approval_requests', ['status'])

    # approval_decisions
    op.create_table(
        'approval_decisions',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('gen_random_uuid()')),
        sa.Column('approval_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('actor_id', sa.Integer(), nullable=False),
        sa.Column('action', sa.Enum('approve', 'reject', 'request_revision',
            name='approval_decision_enum', create_type=False), nullable=False),
        sa.Column('feedback', sa.Text(), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(['approval_id'], ['approval_requests.id'], ondelete='CASCADE'),
    )
    op.create_index('ix_approval_decision_approval', 'approval_decisions', ['approval_id'])

    # publication_jobs
    op.create_table(
        'publication_jobs',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('gen_random_uuid()')),
        sa.Column('project_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('destination', sa.String(50), nullable=False, default='tiktok'),
        sa.Column('mode', sa.Enum('assisted', 'official',
            name='publication_mode_enum', create_type=False), nullable=False, default='assisted'),
        sa.Column('status', sa.Enum('pending', 'exported', 'publishing', 'published', 'failed',
            name='publication_status_enum', create_type=False), nullable=False, default='pending'),
        sa.Column('external_id', sa.String(200), nullable=True),
        sa.Column('exported_path', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.ForeignKeyConstraint(['project_id'], ['video_projects.id'], ondelete='CASCADE'),
        sa.UniqueConstraint('project_id', 'revision', 'destination', name='uq_pub_project_rev_dest'),
    )
    op.create_index('ix_publication_project', 'publication_jobs', ['project_id'])
    op.create_index('ix_publication_status', 'publication_jobs', ['status'])

    # workflow_events
    op.create_table(
        'workflow_events',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('gen_random_uuid()')),
        sa.Column('aggregate_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('event_type', sa.String(100), nullable=False),
        sa.Column('payload_json', postgresql.JSONB(), nullable=False, default={}),
        sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index('ix_workflow_aggregate_occurred', 'workflow_events', ['aggregate_id', 'occurred_at'])

    # daily_quotas
    op.create_table(
        'daily_quotas',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('gen_random_uuid()')),
        sa.Column('local_date', sa.Date(), nullable=False, unique=True),
        sa.Column('candidates_created', sa.Integer(), nullable=False, default=0),
        sa.Column('regen_count', sa.Integer(), nullable=False, default=0),
        sa.Column('source_calls_json', postgresql.JSONB(), nullable=False, default={}),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()),
    )
    op.create_index('ix_daily_quota_date', 'daily_quotas', ['local_date'])

    # model_registry
    op.create_table(
        'model_registry',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('gen_random_uuid()')),
        sa.Column('provider', sa.String(50), nullable=False),
        sa.Column('model_id', sa.String(200), nullable=False),
        sa.Column('version', sa.String(50), nullable=False),
        sa.Column('license', sa.String(100), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False, default=True),
        sa.Column('health_status', sa.String(50), nullable=False, default='unknown'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.UniqueConstraint('provider', 'model_id', 'version', name='uq_model_registry'),
    )
    op.create_index('ix_model_registry_provider', 'model_registry', ['provider'])


def downgrade() -> None:
    # Dropar tabelas na ordem inversa (respeitando FKs)
    op.drop_table('model_registry')
    op.drop_table('daily_quotas')
    op.drop_table('workflow_events')
    op.drop_table('publication_jobs')
    op.drop_table('approval_decisions')
    op.drop_table('approval_requests')
    op.drop_table('jobs')
    op.drop_table('media_assets')
    op.drop_table('storyboard_scenes')
    op.drop_table('scripts')
    op.drop_table('video_projects')
    op.drop_table('content_candidates')
    op.drop_table('trend_cluster_items')
    op.drop_table('trend_clusters')
    op.drop_table('trend_snapshots')
    op.drop_table('trend_items')
    op.drop_table('source_configs')
    op.drop_table('niches')

    # Dropar enums
    enums_to_drop = [
        'license_type_enum',
        'media_asset_kind_enum',
        'publication_status_enum',
        'publication_mode_enum',
        'job_status_enum',
        'job_kind_enum',
        'visual_kind_enum',
        'approval_decision_enum',
        'video_state_enum',
        'candidate_status_enum',
        'niche_category_enum',
        'trend_language_enum',
        'trend_source_enum',
    ]
    for enum_name in enums_to_drop:
        op.execute(f'DROP TYPE IF EXISTS {enum_name}')
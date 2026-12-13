"""Initial PostGIS schema for COASTWISE / REEFGUARD

Revision ID: 0001_initial_postgis
Revises:
Create Date: 2026-12-13 10:20:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import geoalchemy2
from sqlalchemy.dialects import postgresql

revision: str = '0001_initial_postgis'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute('CREATE EXTENSION IF NOT EXISTS postgis;')

    op.create_table(
        'basins',
        sa.Column('id', sa.String(length=64), nullable=False),
        sa.Column('name', sa.String(length=160), nullable=False),
        sa.Column('center_lon', sa.Float(), nullable=False),
        sa.Column('center_lat', sa.Float(), nullable=False),
        sa.Column('default_zoom', sa.Float(), nullable=False),
        sa.Column(
            'boundary_geom',
            geoalchemy2.types.Geometry(
                geometry_type='MULTIPOLYGON',
                srid=4326,
                from_text='ST_GeomFromEWKT',
                name='geometry',
                nullable=False,
            ),
            nullable=False,
        ),
        sa.Column('active_pass_label', sa.String(length=160), nullable=True),
        sa.Column('metadata_json', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('center_lon >= -180 AND center_lon <= 180', name='ck_basins_center_lon'),
        sa.CheckConstraint('center_lat >= -90 AND center_lat <= 90', name='ck_basins_center_lat'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
    )
    op.create_index('ix_basins_name', 'basins', ['name'], unique=False)

    op.create_table(
        'satellite_scenes',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('scene_identifier', sa.String(length=160), nullable=False),
        sa.Column('sensor', sa.String(length=64), nullable=False),
        sa.Column('platform', sa.String(length=64), nullable=False),
        sa.Column('acquired_at_utc', sa.DateTime(timezone=True), nullable=False),
        sa.Column('cloud_cover_pct', sa.Float(), nullable=True),
        sa.Column('processing_level', sa.String(length=32), nullable=False),
        sa.Column(
            'footprint_geom',
            geoalchemy2.types.Geometry(
                geometry_type='POLYGON',
                srid=4326,
                from_text='ST_GeomFromEWKT',
                name='geometry',
                nullable=False,
            ),
            nullable=False,
        ),
        sa.Column('metadata_json', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("sensor IN ('Sentinel-2 MSI', 'Sentinel-1 SAR')", name='ck_satellite_scenes_sensor'),
        sa.CheckConstraint('cloud_cover_pct IS NULL OR (cloud_cover_pct >= 0 AND cloud_cover_pct <= 100)', name='ck_satellite_scenes_cloud_cover'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('scene_identifier'),
    )
    op.create_index('ix_satellite_scenes_acquired_at', 'satellite_scenes', ['acquired_at_utc'], unique=False)
    op.create_index('ix_satellite_scenes_sensor', 'satellite_scenes', ['sensor'], unique=False)

    op.create_table(
        'model_versions',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('version_tag', sa.String(length=64), nullable=False),
        sa.Column('architecture', sa.String(length=120), nullable=False),
        sa.Column('task_type', sa.String(length=64), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('metrics_json', sa.JSON(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('version_tag'),
    )
    op.create_index('ix_model_versions_is_active', 'model_versions', ['is_active'], unique=False)

    op.create_table(
        'detections',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('external_code', sa.String(length=64), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('basin_id', sa.String(length=64), nullable=False),
        sa.Column('model_version_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('detected_at_utc', sa.DateTime(timezone=True), nullable=False),
        sa.Column('latitude', sa.Float(), nullable=False),
        sa.Column('longitude', sa.Float(), nullable=False),
        sa.Column(
            'location_geom',
            geoalchemy2.types.Geometry(
                geometry_type='POINT',
                srid=4326,
                from_text='ST_GeomFromEWKT',
                name='geometry',
                nullable=False,
            ),
            nullable=False,
        ),
        sa.Column(
            'boundary_geom',
            geoalchemy2.types.Geometry(
                geometry_type='POLYGON',
                srid=4326,
                from_text='ST_GeomFromEWKT',
                name='geometry',
                nullable=False,
            ),
            nullable=False,
        ),
        sa.Column('detection_class', sa.String(length=32), nullable=False),
        sa.Column('confidence_score', sa.Float(), nullable=False),
        sa.Column('class_probabilities_json', sa.JSON(), nullable=False),
        sa.Column('estimated_area_m2', sa.Float(), nullable=False),
        sa.Column('estimated_mass_kg', sa.Float(), nullable=False),
        sa.Column('satellite_source', sa.String(length=64), nullable=False),
        sa.Column('processing_status', sa.String(length=48), nullable=False),
        sa.Column('is_synthetic', sa.Boolean(), nullable=False),
        sa.Column('provenance_json', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("detection_class IN ('plastic', 'seaweed', 'foam', 'wave_glint')", name='ck_detections_class'),
        sa.CheckConstraint('confidence_score >= 0.0 AND confidence_score <= 1.0', name='ck_detections_confidence'),
        sa.CheckConstraint('estimated_area_m2 >= 0.0', name='ck_detections_area'),
        sa.CheckConstraint('estimated_mass_kg >= 0.0', name='ck_detections_mass'),
        sa.CheckConstraint('latitude >= -90 AND latitude <= 90', name='ck_detections_lat'),
        sa.CheckConstraint('longitude >= -180 AND longitude <= 180', name='ck_detections_lon'),
        sa.ForeignKeyConstraint(['basin_id'], ['basins.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['model_version_id'], ['model_versions.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('external_code'),
    )
    op.create_index('ix_detections_basin_detected_at', 'detections', ['basin_id', 'detected_at_utc'], unique=False)
    op.create_index('ix_detections_class_conf', 'detections', ['detection_class', 'confidence_score'], unique=False)

    op.create_table(
        'detection_sources',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('detection_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('scene_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('sensor_role', sa.String(length=32), nullable=False),
        sa.Column('contribution_weight', sa.Float(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('contribution_weight >= 0.0 AND contribution_weight <= 1.0', name='ck_detection_sources_weight'),
        sa.ForeignKeyConstraint(['detection_id'], ['detections.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['scene_id'], ['satellite_scenes.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('detection_id', 'scene_id', name='uq_detection_sources_det_scene'),
    )
    op.create_index('ix_detection_sources_detection_id', 'detection_sources', ['detection_id'], unique=False)
    op.create_index('ix_detection_sources_scene_id', 'detection_sources', ['scene_id'], unique=False)

    op.create_table(
        'spectral_measurements',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('detection_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('scene_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('band_name', sa.String(length=24), nullable=False),
        sa.Column('wavelength_nm', sa.Integer(), nullable=True),
        sa.Column('observed_value', sa.Float(), nullable=False),
        sa.Column('plastic_ref_value', sa.Float(), nullable=True),
        sa.Column('seaweed_ref_value', sa.Float(), nullable=True),
        sa.Column('unit', sa.String(length=32), nullable=False),
        sa.Column('fdi', sa.Float(), nullable=True),
        sa.Column('ndvi', sa.Float(), nullable=True),
        sa.Column('ndwi', sa.Float(), nullable=True),
        sa.Column('measured_at_utc', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['detection_id'], ['detections.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['scene_id'], ['satellite_scenes.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('detection_id', 'band_name', name='uq_spectral_measurements_det_band'),
    )
    op.create_index('ix_spectral_measurements_detection_id', 'spectral_measurements', ['detection_id'], unique=False)

    op.create_table(
        'metocean_observations',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('basin_id', sa.String(length=64), nullable=False),
        sa.Column('observed_at_utc', sa.DateTime(timezone=True), nullable=False),
        sa.Column('latitude', sa.Float(), nullable=False),
        sa.Column('longitude', sa.Float(), nullable=False),
        sa.Column(
            'location_geom',
            geoalchemy2.types.Geometry(
                geometry_type='POINT',
                srid=4326,
                from_text='ST_GeomFromEWKT',
                name='geometry',
                nullable=False,
            ),
            nullable=False,
        ),
        sa.Column('current_speed_ms', sa.Float(), nullable=False),
        sa.Column('current_speed_unit', sa.String(length=16), nullable=False),
        sa.Column('current_direction_deg', sa.Float(), nullable=False),
        sa.Column('wind_speed_ms', sa.Float(), nullable=False),
        sa.Column('wind_speed_unit', sa.String(length=16), nullable=False),
        sa.Column('wind_direction_deg', sa.Float(), nullable=False),
        sa.Column('wave_height_m', sa.Float(), nullable=True),
        sa.Column('wave_height_unit', sa.String(length=16), nullable=False),
        sa.Column('stokes_drift_ms', sa.Float(), nullable=True),
        sa.Column('stokes_drift_unit', sa.String(length=16), nullable=False),
        sa.Column('sst_c', sa.Float(), nullable=True),
        sa.Column('sst_unit', sa.String(length=16), nullable=False),
        sa.Column('source_provider', sa.String(length=64), nullable=False),
        sa.Column('quality_flag', sa.String(length=32), nullable=False),
        sa.Column('quality_metadata_json', sa.JSON(), nullable=False),
        sa.Column('is_synthetic', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("source_provider IN ('Copernicus Marine', 'INCOIS', 'ERA5')", name='ck_metocean_source_provider'),
        sa.CheckConstraint('current_speed_ms >= 0', name='ck_metocean_current_speed'),
        sa.CheckConstraint('current_direction_deg >= 0 AND current_direction_deg <= 360', name='ck_metocean_current_dir'),
        sa.CheckConstraint('wind_speed_ms >= 0', name='ck_metocean_wind_speed'),
        sa.CheckConstraint('wind_direction_deg >= 0 AND wind_direction_deg <= 360', name='ck_metocean_wind_dir'),
        sa.CheckConstraint('wave_height_m IS NULL OR wave_height_m >= 0', name='ck_metocean_wave_h'),
        sa.ForeignKeyConstraint(['basin_id'], ['basins.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_metocean_basin_observed_at', 'metocean_observations', ['basin_id', 'observed_at_utc'], unique=False)
    op.create_index('ix_metocean_provider', 'metocean_observations', ['source_provider'], unique=False)

    op.create_table(
        'drift_runs',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('run_code', sa.String(length=64), nullable=False),
        sa.Column('detection_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('opendrift_model', sa.String(length=96), nullable=False),
        sa.Column('windage_factor', sa.Float(), nullable=False),
        sa.Column('stokes_drift_enabled', sa.Boolean(), nullable=False),
        sa.Column('duration_hours', sa.Integer(), nullable=False),
        sa.Column('particle_count', sa.Integer(), nullable=False),
        sa.Column('started_at_utc', sa.DateTime(timezone=True), nullable=False),
        sa.Column('completed_at_utc', sa.DateTime(timezone=True), nullable=True),
        sa.Column('status', sa.String(length=32), nullable=False),
        sa.Column('config_json', sa.JSON(), nullable=False),
        sa.Column('results_metadata_json', sa.JSON(), nullable=False),
        sa.Column(
            'trajectory_geom',
            geoalchemy2.types.Geometry(
                geometry_type='LINESTRING',
                srid=4326,
                from_text='ST_GeomFromEWKT',
                name='geometry',
                nullable=False,
            ),
            nullable=False,
        ),
        sa.Column('is_synthetic', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('windage_factor >= 0.0 AND windage_factor <= 0.2', name='ck_drift_runs_windage'),
        sa.CheckConstraint('duration_hours > 0', name='ck_drift_runs_duration'),
        sa.CheckConstraint('particle_count > 0', name='ck_drift_runs_particles'),
        sa.CheckConstraint("status IN ('queued', 'running', 'completed', 'failed')", name='ck_drift_runs_status'),
        sa.ForeignKeyConstraint(['detection_id'], ['detections.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('run_code'),
    )
    op.create_index('ix_drift_runs_detection_id', 'drift_runs', ['detection_id'], unique=False)
    op.create_index('ix_drift_runs_status', 'drift_runs', ['status'], unique=False)

    op.create_table(
        'drift_trajectories',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('drift_run_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('particle_id', sa.Integer(), nullable=False),
        sa.Column('forecast_hour', sa.Integer(), nullable=False),
        sa.Column('timestamp_utc', sa.DateTime(timezone=True), nullable=False),
        sa.Column('latitude', sa.Float(), nullable=False),
        sa.Column('longitude', sa.Float(), nullable=False),
        sa.Column(
            'position_geom',
            geoalchemy2.types.Geometry(
                geometry_type='POINT',
                srid=4326,
                from_text='ST_GeomFromEWKT',
                name='geometry',
                nullable=False,
            ),
            nullable=False,
        ),
        sa.Column('particle_status', sa.String(length=32), nullable=False),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("particle_status IN ('floating', 'stranding_risk', 'stranded')", name='ck_drift_traj_particle_status'),
        sa.ForeignKeyConstraint(['drift_run_id'], ['drift_runs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('drift_run_id', 'particle_id', 'forecast_hour', name='uq_drift_traj_run_particle_hour'),
    )
    op.create_index('ix_drift_traj_run_hour', 'drift_trajectories', ['drift_run_id', 'forecast_hour'], unique=False)

    op.create_table(
        'coastal_hotspots',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('sector_code', sa.String(length=64), nullable=False),
        sa.Column('sector_name', sa.String(length=200), nullable=False),
        sa.Column('state_or_region', sa.String(length=120), nullable=False),
        sa.Column('basin_id', sa.String(length=64), nullable=False),
        sa.Column('latitude', sa.Float(), nullable=False),
        sa.Column('longitude', sa.Float(), nullable=False),
        sa.Column(
            'location_geom',
            geoalchemy2.types.Geometry(
                geometry_type='POINT',
                srid=4326,
                from_text='ST_GeomFromEWKT',
                name='geometry',
                nullable=False,
            ),
            nullable=False,
        ),
        sa.Column(
            'segment_geom',
            geoalchemy2.types.Geometry(
                geometry_type='LINESTRING',
                srid=4326,
                from_text='ST_GeomFromEWKT',
                name='geometry',
                nullable=False,
            ),
            nullable=False,
        ),
        sa.Column('estimated_beaching_probability', sa.Float(), nullable=False),
        sa.Column('expected_arrival_window', sa.String(length=64), nullable=False),
        sa.Column('peak_forecast_hour', sa.Integer(), nullable=False),
        sa.Column('risk_category', sa.String(length=16), nullable=False),
        sa.Column('priority_score', sa.Float(), nullable=False),
        sa.Column('estimated_load_kg_per_km', sa.Float(), nullable=False),
        sa.Column('coastline_length_km', sa.Float(), nullable=False),
        sa.Column('ecological_sensitivity', sa.JSON(), nullable=False),
        sa.Column('verification_status', sa.String(length=48), nullable=False),
        sa.Column('linked_detection_codes', sa.JSON(), nullable=False),
        sa.Column('recommended_action', sa.Text(), nullable=False),
        sa.Column('is_synthetic', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('estimated_beaching_probability >= 0.0 AND estimated_beaching_probability <= 1.0', name='ck_coastal_hotspots_prob'),
        sa.CheckConstraint("risk_category IN ('P1', 'P2', 'P3')", name='ck_coastal_hotspots_risk_cat'),
        sa.CheckConstraint("verification_status IN ('Pending Verification', 'Field Team Dispatched', 'Verified Plastic', 'Natural Debris')", name='ck_coastal_hotspots_verif_status'),
        sa.CheckConstraint('priority_score >= 0.0', name='ck_coastal_hotspots_priority'),
        sa.ForeignKeyConstraint(['basin_id'], ['basins.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('sector_code'),
    )
    op.create_index('ix_coastal_hotspots_basin_risk', 'coastal_hotspots', ['basin_id', 'risk_category'], unique=False)
    op.create_index('ix_coastal_hotspots_status', 'coastal_hotspots', ['verification_status'], unique=False)

    op.create_table(
        'hotspot_status_history',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('hotspot_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('previous_status', sa.String(length=48), nullable=True),
        sa.Column('new_status', sa.String(length=48), nullable=False),
        sa.Column('changed_by', sa.String(length=120), nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('changed_at_utc', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['hotspot_id'], ['coastal_hotspots.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_hotspot_status_history_hotspot_id', 'hotspot_status_history', ['hotspot_id', 'changed_at_utc'], unique=False)

    op.create_table(
        'knowledge_documents',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('title', sa.String(length=300), nullable=False),
        sa.Column('source_url', sa.String(length=500), nullable=True),
        sa.Column('file_reference', sa.String(length=500), nullable=True),
        sa.Column('publisher', sa.String(length=160), nullable=True),
        sa.Column('publication_date', sa.Date(), nullable=True),
        sa.Column('document_type', sa.String(length=64), nullable=False),
        sa.Column('metadata_json', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_knowledge_documents_type', 'knowledge_documents', ['document_type'], unique=False)

    op.create_table(
        'document_chunks',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('document_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('chunk_index', sa.Integer(), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('embedding', sa.JSON(), nullable=True),
        sa.Column('metadata_json', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['document_id'], ['knowledge_documents.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('document_id', 'chunk_index', name='uq_document_chunks_doc_idx'),
    )
    op.create_index('ix_document_chunks_document_id', 'document_chunks', ['document_id'], unique=False)


def downgrade() -> None:
    op.drop_table('document_chunks')
    op.drop_table('knowledge_documents')
    op.drop_table('hotspot_status_history')
    op.drop_table('coastal_hotspots')
    op.drop_table('drift_trajectories')
    op.drop_table('drift_runs')
    op.drop_table('metocean_observations')
    op.drop_table('spectral_measurements')
    op.drop_table('detection_sources')
    op.drop_table('detections')
    op.drop_table('model_versions')
    op.drop_table('satellite_scenes')
    op.drop_table('basins')

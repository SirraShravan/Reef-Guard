"""Idempotent demonstration seed script for COASTWISE / REEFGUARD PostGIS database.

IMPORTANT PROVENANCE NOTICE:
All records inserted by this script are clearly marked with `is_synthetic=True`
(and `is_simulated=True` for drift trajectories). They are demonstration
records for development and schema verification, never real satellite observations.
"""

from datetime import date, datetime, timezone

from geoalchemy2.elements import WKTElement
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, verify_postgis_extension
from app.models import (
    Basin,
    CoastalHotspot,
    Detection,
    DetectionSource,
    DocumentChunk,
    DriftRun,
    DriftTrajectory,
    HotspotStatusHistory,
    KnowledgeDocument,
    MetoceanObservation,
    ModelVersion,
    SatelliteScene,
    SpectralMeasurement,
)


def _wkt(wkt_str: str) -> WKTElement:
    return WKTElement(wkt_str, srid=4326)


def seed_database(db: Session) -> dict[str, int]:
    now = datetime(2026, 12, 12, 5, 12, tzinfo=timezone.utc)
    counts = {'basins': 0, 'detections': 0, 'metocean': 0, 'drift_runs': 0, 'hotspots': 0}

    # 1. Basins
    basins_data = [
        (
            'bay_of_bengal',
            'Bay of Bengal (East Coast)',
            82.4,
            15.6,
            5.8,
            'S2B_MSI_T44QKE · 05:12 UTC (DEMO)',
            'MULTIPOLYGON (((79.5 10.0, 90.0 10.0, 90.0 21.5, 79.5 21.5, 79.5 10.0)))',
        ),
        (
            'arabian_sea',
            'Arabian Sea (West Coast)',
            71.8,
            16.5,
            5.8,
            'S1A_SAR_IW_042 · 01:18 UTC (DEMO)',
            'MULTIPOLYGON (((66.0 8.0, 76.5 8.0, 76.5 23.0, 66.0 23.0, 66.0 8.0)))',
        ),
        (
            'andaman_sea',
            'Andaman & Nicobar Archipelago',
            93.2,
            11.4,
            6.2,
            'S2A_MSI_T46QDJ · 04:20 UTC (DEMO)',
            'MULTIPOLYGON (((91.5 6.5, 95.5 6.5, 95.5 14.5, 91.5 14.5, 91.5 6.5)))',
        ),
    ]
    for bid, name, clon, clat, zoom, pass_lbl, wkt in basins_data:
        if not db.get(Basin, bid):
            db.add(
                Basin(
                    id=bid,
                    name=name,
                    center_lon=clon,
                    center_lat=clat,
                    default_zoom=zoom,
                    boundary_geom=_wkt(wkt),
                    active_pass_label=pass_lbl,
                    metadata_json={'is_synthetic_demo': True},
                )
            )
            counts['basins'] += 1

    # 2. Model Version
    mv = db.scalar(select(ModelVersion).where(ModelVersion.version_tag == 'marida-unet-fdi-v2.1-demo'))
    if not mv:
        mv = ModelVersion(
            name='MARIDA-FDI Multi-Sensor Classifier',
            version_tag='marida-unet-fdi-v2.1-demo',
            architecture='U-Net + SAR Fusion Head',
            task_type='semantic_segmentation',
            description='Demonstration model metadata for candidate floating debris aggregations.',
            metrics_json={'f1_macro': 0.89, 'note': 'demonstration_metadata'},
            is_active=True,
        )
        db.add(mv)
        db.flush()

    # 3. Satellite Scene
    scene_id_str = 'S2B_MSIL2A_20261212T051200_DEMO_T44QKE'
    scene = db.scalar(
        select(SatelliteScene).where(SatelliteScene.scene_identifier == scene_id_str)
    )
    if not scene:
        scene = SatelliteScene(
            scene_identifier=scene_id_str,
            sensor='Sentinel-2 MSI',
            platform='Sentinel-2B',
            acquired_at_utc=now,
            cloud_cover_pct=8.4,
            processing_level='L2A',
            footprint_geom=_wkt('POLYGON ((81.5 15.5, 83.8 15.5, 83.8 17.5, 81.5 17.5, 81.5 15.5))'),
            metadata_json={'is_synthetic_demo': True},
        )
        db.add(scene)
        db.flush()

    # 4. Demonstration Detections
    demo_detections = [
        (
            'DET-2026-0842',
            'Godavari Plume Aggregation Alpha (Demo)',
            'bay_of_bengal',
            16.42,
            82.65,
            'plastic',
            0.94,
            18400.0,
            4250.0,
            'Multi-Sensor Fusion',
            'POLYGON ((82.56 16.39, 82.69 16.37, 82.74 16.43, 82.63 16.47, 82.56 16.39))',
        ),
        (
            'DET-2026-0901',
            'Mumbai Offshore Gyre Debris Belt (Demo)',
            'arabian_sea',
            18.85,
            72.18,
            'plastic',
            0.91,
            15800.0,
            3720.0,
            'Multi-Sensor Fusion',
            'POLYGON ((72.09 18.82, 72.22 18.80, 72.27 18.86, 72.16 18.90, 72.09 18.82))',
        ),
        (
            'DET-2026-0912',
            'Little Andaman Drift Corridor (Demo)',
            'andaman_sea',
            10.75,
            92.95,
            'plastic',
            0.90,
            13100.0,
            2950.0,
            'Sentinel-2 MSI',
            'POLYGON ((92.87 10.72, 92.98 10.70, 93.03 10.76, 92.93 10.79, 92.87 10.72))',
        ),
    ]

    created_detections: dict[str, Detection] = {}
    for code, name, bid, lat, lon, dclass, conf, area, mass, src, poly_wkt in demo_detections:
        det = db.scalar(select(Detection).where(Detection.external_code == code))
        if not det:
            det = Detection(
                external_code=code,
                name=name,
                basin_id=bid,
                model_version_id=mv.id,
                detected_at_utc=now,
                latitude=lat,
                longitude=lon,
                location_geom=_wkt(f'POINT ({lon} {lat})'),
                boundary_geom=_wkt(poly_wkt),
                detection_class=dclass,
                confidence_score=conf,
                class_probabilities_json={'plastic': conf, 'seaweed': 0.04, 'foam': 0.03, 'wave_glint': 0.01},
                estimated_area_m2=area,
                estimated_mass_kg=mass,
                satellite_source=src,
                processing_status='demo_seeded',
                is_synthetic=True,
                provenance_json={
                    'is_synthetic': True,
                    'scientific_note': 'Candidate floating debris aggregation; not confirmed polymer identification.',
                },
            )
            db.add(det)
            db.flush()
            db.add(DetectionSource(detection_id=det.id, scene_id=scene.id, sensor_role='primary', contribution_weight=1.0))
            db.add(
                SpectralMeasurement(
                    detection_id=det.id,
                    scene_id=scene.id,
                    band_name='B8',
                    wavelength_nm=842,
                    observed_value=0.148,
                    plastic_ref_value=0.148,
                    seaweed_ref_value=0.195,
                    unit='reflectance_sr-1',
                    fdi=0.068,
                    ndvi=0.24,
                    ndwi=-0.18,
                    measured_at_utc=now,
                )
            )
            counts['detections'] += 1
        created_detections[code] = det

    # 5. Demonstration Met-Ocean Observations
    if db.scalar(select(MetoceanObservation).limit(1)) is None:
        for bid, lat, lon, cs, cd, ws, wd, wh, stokes, sst, prov in [
            ('bay_of_bengal', 16.0, 83.0, 0.81, 235.0, 7.6, 45.0, 1.6, 0.09, 28.4, 'Copernicus Marine'),
            ('arabian_sea', 18.5, 72.0, 0.61, 112.0, 8.3, 310.0, 2.0, 0.11, 27.9, 'ERA5'),
            ('andaman_sea', 10.9, 93.1, 0.88, 272.0, 5.9, 68.0, 1.2, 0.07, 29.1, 'INCOIS'),
        ]:
            db.add(
                MetoceanObservation(
                    basin_id=bid,
                    observed_at_utc=now,
                    latitude=lat,
                    longitude=lon,
                    location_geom=_wkt(f'POINT ({lon} {lat})'),
                    current_speed_ms=cs,
                    current_direction_deg=cd,
                    wind_speed_ms=ws,
                    wind_direction_deg=wd,
                    wave_height_m=wh,
                    stokes_drift_ms=stokes,
                    sst_c=sst,
                    source_provider=prov,
                    quality_flag='demo_synthetic',
                    quality_metadata_json={'is_synthetic': True},
                    is_synthetic=True,
                )
            )
            counts['metocean'] += 1

    # 6. Demonstration OpenDrift Run
    det_bob = created_detections['DET-2026-0842']
    if not db.scalar(select(DriftRun).where(DriftRun.run_code == 'OD-BOB-01-DEMO')):
        run = DriftRun(
            run_code='OD-BOB-01-DEMO',
            detection_id=det_bob.id,
            opendrift_model='OpenDrift PlastDrift v2.4',
            windage_factor=0.015,
            stokes_drift_enabled=True,
            duration_hours=120,
            particle_count=2500,
            started_at_utc=now,
            completed_at_utc=now,
            status='completed',
            config_json={'is_synthetic': True, 'windage': 0.015, 'stokes': True},
            results_metadata_json={'is_synthetic': True, 'stranding_fraction': 0.42},
            trajectory_geom=_wkt('LINESTRING (82.65 16.42, 82.42 16.50, 82.18 16.58)'),
            is_synthetic=True,
        )
        db.add(run)
        db.flush()
        db.add(
            DriftTrajectory(
                drift_run_id=run.id,
                particle_id=1,
                forecast_hour=48,
                timestamp_utc=datetime(2026, 12, 14, 5, 12, tzinfo=timezone.utc),
                latitude=16.51,
                longitude=82.38,
                position_geom=_wkt('POINT (82.38 16.51)'),
                particle_status='stranding_risk',
                is_simulated=True,
            )
        )
        counts['drift_runs'] += 1

    # 7. Demonstration Coastal Hotspots + Status History
    for scode, sname, region, bid, lat, lon, prob, win, peak, rcat, pscore, load, clen, tags, action in [
        (
            'HS-BOB-01',
            'Coringa – Godavari Estuary Sector (Demo)',
            'Andhra Pradesh',
            'bay_of_bengal',
            16.62,
            82.22,
            0.91,
            '36h – 60h',
            48,
            'P1',
            91.0,
            310.0,
            18.4,
            ['Mangrove Sanctuary', 'Artisanal Fishery'],
            'Deploy drone recon & coastal vessel intercept at Yanam–Coringa spit.',
        ),
        (
            'HS-AS-01',
            'Versova – Madh Island Shoreline (Demo)',
            'Maharashtra',
            'arabian_sea',
            19.12,
            72.79,
            0.88,
            '42h – 66h',
            48,
            'P1',
            88.0,
            290.0,
            12.6,
            ['High-Density Urban', 'Mangrove Belt'],
            'Activate municipal beach skimming & collection.',
        ),
    ]:
        if not db.scalar(select(CoastalHotspot).where(CoastalHotspot.sector_code == scode)):
            hs = CoastalHotspot(
                sector_code=scode,
                sector_name=sname,
                state_or_region=region,
                basin_id=bid,
                latitude=lat,
                longitude=lon,
                location_geom=_wkt(f'POINT ({lon} {lat})'),
                segment_geom=_wkt(f'LINESTRING ({lon + 0.04} {lat + 0.12}, {lon} {lat}, {lon - 0.04} {lat - 0.12})'),
                estimated_beaching_probability=prob,
                expected_arrival_window=win,
                peak_forecast_hour=peak,
                risk_category=rcat,
                priority_score=pscore,
                estimated_load_kg_per_km=load,
                coastline_length_km=clen,
                ecological_sensitivity=tags,
                verification_status='Pending Verification',
                linked_detection_codes=['DET-2026-0842'],
                recommended_action=action,
                is_synthetic=True,
            )
            db.add(hs)
            db.flush()
            db.add(
                HotspotStatusHistory(
                    hotspot_id=hs.id,
                    previous_status=None,
                    new_status='Pending Verification',
                    changed_by='seed_script_demo',
                    notes='Initial demonstration hotspot record (synthetic).',
                    changed_at_utc=now,
                )
            )
            counts['hotspots'] += 1

    # 8. RAG Knowledge Document + Chunk
    if db.scalar(select(KnowledgeDocument).limit(1)) is None:
        doc = KnowledgeDocument(
            title='Finding Plastic Patches in Coastal Waters using Optical Satellite Data (FDI)',
            source_url='https://doi.org/10.1038/s41598-020-62298-z',
            publisher='Scientific Reports',
            publication_date=date(2020, 4, 23),
            document_type='peer_reviewed_paper',
            metadata_json={'authors': 'Biermann et al.'},
        )
        db.add(doc)
        db.flush()
        db.add(
            DocumentChunk(
                document_id=doc.id,
                chunk_index=0,
                content='The Floating Debris Index (FDI) leverages Sentinel-2 NIR and SWIR bands to separate floating plastics from Sargassum and sea foam.',
                embedding=None,
                metadata_json={'section': 'Abstract'},
            )
        )

    db.commit()
    return counts


if __name__ == '__main__':
    with SessionLocal() as session:
        pg_ver = verify_postgis_extension(session)
        print(f'Connected to PostGIS: {pg_ver}')
        inserted = seed_database(session)
        print(f'Seed completed (synthetic demo records): {inserted}')

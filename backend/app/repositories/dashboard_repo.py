from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.basin import Basin
from app.models.detection import Detection
from app.models.drift import DriftRun
from app.models.hotspot import CoastalHotspot
from app.models.metocean import MetoceanObservation


class DashboardRepository:
    def get_summary_metrics(self, db: Session) -> dict[str, int | datetime | None]:
        total_detections = int(db.scalar(select(func.count(Detection.id))) or 0)
        synthetic_detections = int(
            db.scalar(select(func.count(Detection.id)).where(Detection.is_synthetic.is_(True)))
            or 0
        )
        total_basins = int(db.scalar(select(func.count(Basin.id))) or 0)
        total_hotspots = int(db.scalar(select(func.count(CoastalHotspot.id))) or 0)
        completed_drift_runs = int(
            db.scalar(select(func.count(DriftRun.id)).where(DriftRun.status == 'completed')) or 0
        )

        latest_detection_ts = db.scalar(select(func.max(Detection.detected_at_utc)))
        latest_metocean_ts = db.scalar(select(func.max(MetoceanObservation.observed_at_utc)))
        candidates = [ts for ts in (latest_detection_ts, latest_metocean_ts) if ts is not None]
        latest_observation_utc = max(candidates) if candidates else None

        return {
            'total_detections': total_detections,
            'total_basins': total_basins,
            'total_coastal_hotspots': total_hotspots,
            'completed_drift_runs': completed_drift_runs,
            'synthetic_detections': synthetic_detections,
            'real_detections': total_detections - synthetic_detections,
            'latest_observation_utc': latest_observation_utc,
        }

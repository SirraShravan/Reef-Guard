from typing import Any

from geoalchemy2.shape import to_shape
from shapely.geometry import mapping


def geom_to_geojson(geom: Any) -> dict[str, Any] | None:
    """Convert a GeoAlchemy2 WKBElement/WKTElement to a GeoJSON geometry dict."""
    if geom is None:
        return None
    shapely_geom = to_shape(geom)
    return dict(mapping(shapely_geom))

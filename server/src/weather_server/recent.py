"""Rolling rain and wind figures per station, held in memory for the status route."""

from datetime import datetime, timedelta
from typing import Any, Dict, Optional, Tuple

RAIN_WINDOW = timedelta(hours=24)
WIND_WINDOW = timedelta(hours=1)


class RecentWeather:
    """The last 24 hours of rain and wind per station, keyed by reading time.

    Keying by time makes a re-sent batch harmless: the collector retries a batch
    whose response it lost, and the same reading must not count twice.

    covered_from is the earliest moment the window is complete from. Before the
    API has seen 24 hours, the rain figure covers less than a day, and callers
    say so rather than show a short total as a full one.
    """

    def __init__(self, covered_from: datetime):
        self.covered_from = covered_from
        self._readings: Dict[str, Dict[datetime, Tuple[Optional[float], Optional[float]]]] = {}

    def add(self, station_id: str, moment: datetime, rain: Optional[float], wind: Optional[float]) -> None:
        self._readings.setdefault(station_id, {})[moment] = (rain, wind)

    def summary(self, station_id: str, now: datetime) -> Dict[str, Any]:
        readings = self._readings.get(station_id, {})
        rain_start = now - RAIN_WINDOW
        for moment in [m for m in readings if m < rain_start]:
            del readings[moment]

        rain = [r for r, _ in readings.values() if r is not None]
        wind_start = now - WIND_WINDOW
        wind = [w for m, (_, w) in readings.items() if m >= wind_start and w is not None]

        result: Dict[str, Any] = {"rain_since": max(rain_start, self.covered_from).isoformat()}
        if rain:
            result["rain_24h_mm"] = round(sum(rain), 2)
        if wind:
            result["wind_avg_1h"] = round(sum(wind) / len(wind), 2)
            result["wind_gust_1h"] = round(max(wind), 2)
        return result

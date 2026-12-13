"""Tests for the in-memory station status route."""

from datetime import timedelta

from fastapi.testclient import TestClient

from conftest import BASE, batch, reading
from weather_server.api import app as app_module


def test_status_is_empty_before_any_contact(client):
    body = client.get("/api/v1/stations/status").json()

    assert body["stations"] == {}
    assert body["started_at"]


def test_a_batch_records_contact_and_the_newest_reading(client, auth):
    payload = batch([reading(0, temperature=10.0), reading(60, temperature=12.5)])
    client.post("/api/v1/weather/batch", json=payload, headers=auth)

    piw = client.get("/api/v1/stations/status").json()["stations"]["piw"]

    assert piw["weather_received_at"]
    assert piw["weather"]["temperature"] == 12.5


def test_a_batch_of_only_bad_readings_still_counts_as_contact(client, auth):
    client.post("/api/v1/weather/batch", json=batch([reading(pressure=1.0)]), headers=auth)

    piw = client.get("/api/v1/stations/status").json()["stations"]["piw"]

    assert piw["weather_received_at"]
    assert "weather" not in piw


def snapshot(offset_seconds, temperature):
    return {
        "timestamp": (BASE + timedelta(seconds=offset_seconds)).isoformat(),
        "station_id": "piw",
        "cpu_percent": 5.0,
        "memory_percent": 40.0,
        "disk_percent": 30.0,
        "temperature": temperature,
    }


def test_a_health_batch_records_the_newest_snapshot(client, auth):
    payload = {"snapshots": [snapshot(0, 45.0), snapshot(30, 47.0)], "station_id": "piw", "batch_id": "h1"}

    client.post("/api/v1/health/system", json=payload, headers=auth)

    piw = client.get("/api/v1/stations/status").json()["stations"]["piw"]
    assert piw["health"]["temperature"] == 47.0
    assert piw["health_received_at"]


def test_a_failed_store_records_no_contact(client, auth, influx):
    influx.write_batch.return_value = False

    client.post("/api/v1/weather/batch", json=batch([reading()]), headers=auth)

    assert client.get("/api/v1/stations/status").json()["stations"] == {}


def test_status_sums_rain_and_summarises_wind(client, auth, now):
    readings = [
        reading(1800, rain_total=0.28, wind_speed=2.0),
        reading(1815, rain_total=0.0, wind_speed=6.0),
        reading(1830, rain_total=0.56, wind_speed=4.0),
    ]
    client.post("/api/v1/weather/batch", json=batch(readings), headers=auth)

    recent = client.get("/api/v1/stations/status").json()["stations"]["piw"]["recent"]

    assert recent["rain_24h_mm"] == 0.84
    assert recent["wind_avg_1h"] == 4.0
    assert recent["wind_gust_1h"] == 6.0


def test_a_resent_batch_does_not_count_rain_twice(client, auth):
    payload = batch([reading(0, rain_total=0.28)])
    client.post("/api/v1/weather/batch", json=payload, headers=auth)
    client.post("/api/v1/weather/batch", json=payload, headers=auth)

    recent = client.get("/api/v1/stations/status").json()["stations"]["piw"]["recent"]

    assert recent["rain_24h_mm"] == 0.28


def test_rain_older_than_a_day_and_wind_older_than_an_hour_drop_out(client, auth):
    # BASE is an hour ago, so -23.5 h lands 24.5 h ago and -0.5 h lands 1.5 h ago.
    readings = [
        reading(-23.5 * 3600, rain_total=1.0),
        reading(-0.5 * 3600, rain_total=0.5, wind_speed=9.0),
        reading(1800, rain_total=0.2, wind_speed=3.0),
    ]
    client.post("/api/v1/weather/batch", json=batch(readings), headers=auth)

    recent = client.get("/api/v1/stations/status").json()["stations"]["piw"]["recent"]

    assert recent["rain_24h_mm"] == 0.7
    assert recent["wind_gust_1h"] == 3.0


def test_rain_since_is_the_start_time_until_the_window_is_seeded(client, auth):
    client.post("/api/v1/weather/batch", json=batch([reading()]), headers=auth)

    body = client.get("/api/v1/stations/status").json()

    assert body["stations"]["piw"]["recent"]["rain_since"] == body["started_at"]


def test_startup_seeds_the_window_from_influxdb(config, influx, auth, now):
    influx.get_recent_weather = lambda station_id, window: [
        {"time": now - timedelta(hours=3), "rain_total": 1.2, "wind_speed": 1.0},
    ]
    with TestClient(app_module.create_app(config)) as seeded:
        seeded.post("/api/v1/weather/batch", json=batch([reading(0, rain_total=0.3)]), headers=auth)
        body = seeded.get("/api/v1/stations/status").json()

    recent = body["stations"]["piw"]["recent"]
    assert recent["rain_24h_mm"] == 1.5
    assert recent["rain_since"] < body["started_at"]

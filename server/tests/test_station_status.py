"""Tests for the in-memory station status route."""

from datetime import timedelta

from conftest import BASE, batch, reading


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

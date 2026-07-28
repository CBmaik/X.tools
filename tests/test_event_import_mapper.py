"""Tests for event import mapping and merge semantics."""
from utils.event_import_mapper import (
    cloud_row_to_event,
    event_record_is_incomplete,
)


def test_cloud_row_to_event_maps_api_fields():
    row = {
        "modelEventIdentifier": "AlarmOverVoltage",
        "modelEventName": "过压告警",
        "outputPointIdentifierList": ["Ala_OverVoltage"],
        "conditionValueList": ["Ala_OverVoltage = 1"],
    }
    ev = cloud_row_to_event(row, 1234567890)
    assert ev is not None
    assert ev["code"] == "AlarmOverVoltage"
    assert ev["type"] == "Alert"
    assert ev["expression"] == "Ala_OverVoltage = 1"
    assert ev["outParams"][0]["key"] == "Ala_OverVoltage"


def test_cloud_row_to_event_maps_opt8_string_output_params():
    row = {
        "identifier": "tripId",
        "type": "ALARM",
        "outputParams": "protectRecord",
        "expression": "tripId > 0",
    }
    ev = cloud_row_to_event(row, 1000)
    assert ev is not None
    assert ev["code"] == "tripId"
    assert ev["type"] == "ALARM"
    assert ev["expression"] == "tripId > 0"
    assert ev["outParams"][0]["key"] == "protectRecord"


def test_event_record_is_incomplete_detects_stub():
    assert event_record_is_incomplete({"code": "AlarmX", "type": "", "expression": "", "outParams": []})
    assert not event_record_is_incomplete({
        "code": "AlarmX",
        "type": "Alert",
        "expression": "Ala_X == 1",
        "outParams": [{"key": "Ala_X", "val": "Ala_X", "ts": 1}],
    })

"""Outbound pipeline mid-build backpressure and publish defaults."""

from __future__ import annotations

from concurrent.futures import Future
from types import SimpleNamespace
from unittest.mock import MagicMock



class _FakePool:
    def submit(self, fn, *args, **kwargs):
        fut = Future()
        try:
            fut.set_result(fn(*args, **kwargs))
        except Exception as exc:
            fut.set_exception(exc)
        return fut


def test_max_devs_default_is_two_with_fault_fallback(monkeypatch):
    monkeypatch.delenv("MQTT_PUBLISH_MAX_DEVS_PER_MESSAGE", raising=False)
    from utils.mqtt_engine import publish_backpressure as bp
    import time

    monkeypatch.setattr(bp, "_PUBLISH_TIER", "default")
    monkeypatch.setattr(bp, "_BROKER_FAULT_UNTIL", 0.0)
    assert bp.max_devs_per_message() == 2

    monkeypatch.setattr(bp, "_PUBLISH_TIER", "conservative")
    monkeypatch.setattr(bp, "_BROKER_FAULT_UNTIL", time.time() + 3600.0)
    assert bp.max_devs_per_message() == 1


def test_outbound_pipeline_stops_new_submit_when_backlogged(monkeypatch):
    from utils.mqtt_engine.outbound_pipeline import MqttOutboundPipeline, PublishFileRequest
    from utils.mqtt_engine import publish_backpressure as bp

    ctx = MagicMock()
    ctx.tab_title = "t"
    ctx.build_message.side_effect = lambda *a, **k: {"opt": 1, "data": {"devs": []}}
    ctx.publish.return_value = True
    ctx.publish_batch.return_value = 1

    pipeline = MqttOutboundPipeline(ctx, worker_pool=_FakePool())

    calls = {"n": 0}

    def defer_side_effect(stats, *, connected=True):
        # First call in publish_files (pre-check): allow
        # Later calls in _build_parallel: defer after first submit wave
        calls["n"] += 1
        return calls["n"] > 2

    monkeypatch.setattr(bp, "should_defer_outbound_publish", defer_side_effect)
    monkeypatch.setattr(bp, "publish_merge_allowed", lambda default=False: False)
    monkeypatch.setattr(bp, "effective_outbound_build_parallel", lambda *, base, queue_stats=None: 2)

    monkeypatch.setattr(
        "utils.disabled_files_store.is_file_disabled",
        lambda *a, **k: False,
    )
    monkeypatch.setattr(
        "utils.tab_device_listing.device_path_exists",
        lambda *a, **k: True,
    )

    publish_queue = MagicMock()
    publish_queue.get_stats.return_value = {
        "queue_depth": 0,
        "pending": 0,
        "max_depth": 10,
    }
    client = SimpleNamespace(_x_publish_queue=publish_queue, is_connected=lambda: True)

    requests = [PublishFileRequest(f"f{i}.json") for i in range(8)]
    published = pipeline.publish_files(client, "topic/x", requests)

    # Mid-build stop should prevent assembling all 8
    assert ctx.build_message.call_count < 8
    assert published >= 0

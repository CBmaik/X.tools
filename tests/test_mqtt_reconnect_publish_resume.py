"""MQTT 重连后发布恢复单元测试。"""

from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch


from utils.mqtt.mqtt_connection_manager import MqttConnectionManager
from utils.mqtt.mqtt_publish_lifecycle_mixin import MqttPublishLifecycleMixin
from utils.mqtt_engine.publish_queue import MqttPublishQueue, mqtt_client_publish


class _ResumeHarness(MqttPublishLifecycleMixin):
    """最小 harness，用于测试 resume_after_reconnect。"""

    def __init__(self):
        self.tab_title = "测试页签"
        self.is_publishing = True
        self.publish_mode = "自动"
        self.client = None
        self.period_groups_cache = None
        self._start_auto_publishing = MagicMock()
        self._publish_message = MagicMock()

    def _is_client_connected(self) -> bool:
        client = self.client
        if client is None:
            return False
        is_connected = getattr(client, "is_connected", None)
        return bool(is_connected()) if callable(is_connected) else False


class TestConnectSuccessQueueReattach:
    def test_slot_on_connect_success_reattaches_publish_queue(self):
        manager = MqttConnectionManager.__new__(MqttConnectionManager)
        manager.client_id = "tab-a"
        manager.client = MagicMock()
        manager.publish_queue = MagicMock()
        manager.connection_start_time = None
        manager.reconnect_interval = 5
        manager._broker_fault_until = 0.0
        manager._stop_reconnect = MagicMock()
        manager.reset_counts = MagicMock()
        manager._update_status = MagicMock()
        manager.connected = MagicMock()
        manager._is_stopped = lambda: False
        manager._session_intent_active = lambda: True

        MqttConnectionManager._slot_on_connect_success(manager)

        manager.publish_queue.set_client.assert_called_once_with(manager.client)
        manager.connected.emit.assert_called_once_with("tab-a")


class TestResumeAfterReconnect:
    def test_resume_reattaches_queue_and_restarts_auto_when_scheduler_missing(self):
        harness = _ResumeHarness()
        client = MagicMock()
        client.is_connected.return_value = True
        queue = MqttPublishQueue("tab-a")
        client._x_publish_queue = queue
        harness.client = client

        with patch(
            "utils.mqtt_engine.publish_scheduler.global_publish_scheduler"
        ) as scheduler:
            scheduler.has_active_owner.return_value = False
            assert harness.resume_after_reconnect() is True

        assert queue._client is client
        harness._start_auto_publishing.assert_called_once()

    def test_resume_skips_auto_restart_when_scheduler_active(self):
        harness = _ResumeHarness()
        harness.period_groups_cache = {60000: {"a.db": ["k1"]}}
        client = MagicMock()
        client.is_connected.return_value = True
        queue = MqttPublishQueue("tab-a")
        client._x_publish_queue = queue
        harness.client = client

        with patch(
            "utils.mqtt_engine.publish_scheduler.global_publish_scheduler"
        ) as scheduler:
            scheduler.has_active_owner.return_value = True
            assert harness.resume_after_reconnect() is True

        harness._start_auto_publishing.assert_not_called()

    def test_resume_manual_mode_schedules_publish_when_timer_inactive(self):
        harness = _ResumeHarness()
        harness.publish_mode = "手动"
        client = MagicMock()
        client.is_connected.return_value = True
        queue = MqttPublishQueue("tab-a")
        client._x_publish_queue = queue
        harness.client = client
        harness._manual_cycle_timer = None

        assert harness.resume_after_reconnect() is True
        harness._publish_message.assert_called_once()


class TestPublishQueueDetachReattach:
    def test_detached_queue_publish_fails_until_reattached(self):
        queue = MqttPublishQueue("tab-a")
        client = MagicMock()
        client.is_connected.return_value = True
        publish_info = SimpleNamespace(rc=0)
        client.publish.return_value = publish_info

        queue.set_client(client)
        queue.set_client(None)
        assert queue._client_detached is True

        # 异步入队仍会成功，但 sync wire 会失败
        async_result = mqtt_client_publish(client, "t/a", b"payload", wait=False)
        assert async_result.rc == 0
        assert async_result.queued is True

        sync_result = mqtt_client_publish(
            client, "t/a", b"payload", wait=True, force_wait=True
        )
        assert sync_result.rc == 1

        queue.set_client(client)
        assert queue._client_detached is False
        sync_result = mqtt_client_publish(
            client, "t/a", b"payload", wait=True, force_wait=True
        )
        assert sync_result.rc == 0


class TestWireSuccessTimestamp:
    def test_after_wire_success_updates_publish_mgr_last_publish_time(self, monkeypatch):
        from utils.mqtt.mqtt_publish_handler import MqttPublishHandler

        publish_mgr = SimpleNamespace(last_publish_time=0)
        publish_mgr.record_wire_publish_success = (
            MqttPublishLifecycleMixin.record_wire_publish_success.__get__(publish_mgr)
        )
        mqtt_client = SimpleNamespace(publish_manager=publish_mgr)
        mqtt_manager = MagicMock()
        mqtt_manager.get_client.return_value = mqtt_client
        monkeypatch.setattr(
            "utils.mqtt.global_mqtt_manager",
            mqtt_manager,
        )

        handler = MqttPublishHandler()
        before = publish_mgr.last_publish_time
        handler._after_wire_success(
            {
                "tab_title": "测试页签",
                "filename": "device.db",
                "topic": "t/a",
                "message": {"opt": 1},
            }
        )
        assert publish_mgr.last_publish_time > before


class TestDisconnectSessionSummary:
    def test_log_disconnect_session_summary_includes_queue_stats(self):
        manager = MqttConnectionManager.__new__(MqttConnectionManager)
        manager.client_id = "tab-perf"
        manager.connection_start_time = time.time() - 610.0
        manager.publish_queue = MqttPublishQueue("tab-perf")
        manager.parent = MagicMock(return_value=None)

        with patch("utils.mqtt.mqtt_connection_manager.logger") as mock_logger:
            manager._log_disconnect_session_summary(7)

        mock_logger.info.assert_called_once()
        msg = mock_logger.info.call_args[0][0]
        assert "MQTT断线会话摘要 rc=7" in msg
        assert "session_sec=" in msg
        assert "wire_success=" in msg
        assert "queue_depth=" in msg
        assert "client_id=tab-perf" in msg

"""MQTT performance engine package.

Submodules are imported lazily so importing ``utils.mqtt_engine`` does not
eagerly construct the MQTT facade and trigger publish-context cycles.
"""

from __future__ import annotations

from importlib import import_module

_EXPORTS = {
    "global_debounced_config_writer": ".debounced_config_writer",
    "loads": ".serde",
    "dumps": ".serde",
    "using_orjson": ".serde",
    "global_mqtt_worker_pool": ".worker_pool",
    "GlobalMqttWorkerPool": ".worker_pool",
    "MqttInboundPipeline": ".inbound_pipeline",
    "MqttEventBridge": ".event_bridge",
    "PublishContext": ".publish_context",
    "MqttOutboundPipeline": ".outbound_pipeline",
    "PublishFileRequest": ".outbound_pipeline",
    "MqttPublishQueue": ".publish_queue",
    "mqtt_client_publish": ".publish_queue",
    "global_io_worker_pool": ".io_worker_pool",
    "GlobalIoWorkerPool": ".io_worker_pool",
    "DeviceFileIndex": ".device_file_index",
    "classify_inbound_priority": ".inbound_priority",
    "PRIORITY_HIGH": ".inbound_priority",
    "PRIORITY_MEDIUM": ".inbound_priority",
    "PRIORITY_LOW": ".inbound_priority",
    "global_publish_scheduler": ".publish_scheduler",
    "MqttPublishScheduler": ".publish_scheduler",
    "publish_merge_enabled": ".qos_policy",
    "mqtt_clean_session": ".qos_policy",
    "resolve_publish_qos": ".qos_policy",
    "resolve_subscribe_qos": ".qos_policy",
    "merge_publish_messages": ".message_merge",
    "can_merge_messages": ".message_merge",
    "inbound_max_queue": ".performance_config",
    "inbound_batch_size": ".performance_config",
    "worker_max_threads": ".performance_config",
    "publish_inflight": ".performance_config",
    "publish_max_queued": ".performance_config",
    "io_worker_max_threads": ".performance_config",
    "inbound_low_queue_max": ".performance_config",
}

__all__ = list(_EXPORTS)


def __getattr__(name: str):
    module_name = _EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = import_module(module_name, __name__)
    value = getattr(module, name)
    globals()[name] = value
    return value

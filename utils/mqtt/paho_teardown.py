"""Paho MQTT client teardown — loop_stop/disconnect can block for seconds on the GUI thread."""

from __future__ import annotations

import threading

from utils.logger import global_logger as logger


def release_paho_client_blocking(client) -> None:
    """Run on a worker thread; blocking Paho calls are safe here."""
    if client is None:
        return
    try:
        client.loop_stop()
    except Exception as exc:
        logger.debug(f"Paho loop_stop: {exc}")
    try:
        client.disconnect()
    except Exception as exc:
        logger.debug(f"Paho disconnect: {exc}")


def release_paho_client_async(client, *, thread_name: str = "mqtt-paho-teardown") -> None:
    """Fire-and-forget Paho teardown so the GUI thread is not blocked."""
    if client is None:
        return
    threading.Thread(
        target=release_paho_client_blocking,
        args=(client,),
        daemon=True,
        name=thread_name,
    ).start()

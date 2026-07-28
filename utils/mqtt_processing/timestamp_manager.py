import time
import math

ONLINE_STATUS_POINT_KEY = "@online_status"


class TimestampManager:
    """
    时间戳管理器，负责处理MQTT消息中的时间戳生成和管理
    - 整分钟时间戳计算
    - 当前时间戳获取
    - 报文根级 ts 与 @online_status 始终使用精确当前时间戳
    """

    def __init__(self, config=None):
        self.config = config if config else {}

    def get_current_minute_ts(self):
        """
        获取当前整分钟的毫秒级时间戳
        修复：当接近下一个整分钟时返回下一分钟的时间戳，确保整分钟发布的消息时间戳准确

        Returns:
            int: 整分钟的毫秒级时间戳
        """
        now = time.time()
        # 计算当前分钟的起始时间
        current_minute = math.floor(now / 60) * 60
        # 计算距离下一个整分钟的时间差（秒）
        time_to_next_minute = (current_minute + 60) - now
        # 如果距离下一个整分钟小于1秒，则返回下一分钟的时间戳
        if time_to_next_minute < 1:
            return int((current_minute + 60) * 1000)
        # 否则返回当前整分钟的时间戳
        return int(current_minute * 1000)

    def get_current_timestamp(self):
        """
        获取当前精确时间戳（毫秒）

        Returns:
            int: 当前精确时间戳（毫秒）
        """
        return int(time.time() * 1000)

    def update_message_timestamps(self, message, is_whole_minute=False):
        """
        更新消息中的所有时间戳字段

        Args:
            message: 要更新时间戳的消息
            is_whole_minute: 是否使用整分钟时间戳

        Returns:
            dict: 更新时间戳后的消息
        """
        if is_whole_minute:
            batch_ts = self.get_current_minute_ts()
        else:
            batch_ts = self.get_current_timestamp()
        now_ts = self.get_current_timestamp()

        # 报文根级 ts（与 msgId 同级）始终用精确当前时间；测点/事件仍用 batch_ts
        if "ts" in message:
            message["ts"] = now_ts

        if "data" in message and "devs" in message["data"]:
            for dev in message["data"]["devs"]:
                if "points" in dev and isinstance(dev["points"], list):
                    for point in dev["points"]:
                        if "ts" not in point:
                            continue
                        if point.get("key") == ONLINE_STATUS_POINT_KEY:
                            point["ts"] = now_ts
                        else:
                            point["ts"] = batch_ts

                if "event" in dev and isinstance(dev["event"], list):
                    for event in dev["event"]:
                        if "ts" in event:
                            event["ts"] = batch_ts
                        if "outParams" in event and isinstance(event["outParams"], list):
                            for out_param in event["outParams"]:
                                if "ts" in out_param:
                                    out_param["ts"] = batch_ts

        return message

import time


class TimestampCache:
    def get_now(self):
        return time.time()


global_timestamp_cache = TimestampCache()


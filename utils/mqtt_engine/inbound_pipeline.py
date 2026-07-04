"""入站 Pipeline：Paho 入队 → 优先级队列 → 全局 Worker 池批量 drain。"""



import threading

from collections import deque



from utils.logger import global_logger as logger



from .inbound_priority import PRIORITY_HIGH, PRIORITY_LOW, PRIORITY_MEDIUM, classify_inbound_priority

from .performance_config import inbound_batch_size, inbound_low_queue_max, inbound_max_queue

from .worker_pool import global_mqtt_worker_pool



DEFAULT_BATCH_SIZE = 32

DEFAULT_MAX_QUEUE = 500

MAX_PAYLOAD_BYTES = 1024 * 1024





class MqttInboundPipeline:

    """单 Tab 入站队列；按 opt 优先级 drain；L1 Worker 池执行业务。"""



    def __init__(

        self,

        client_id,

        process_fn,

        *,

        max_queue=None,

        batch_size=None,

        worker_pool=None,

    ):

        self.client_id = client_id

        self._process_fn = process_fn

        self._max_queue = max_queue if max_queue is not None else inbound_max_queue(DEFAULT_MAX_QUEUE)

        self._batch_size = batch_size if batch_size is not None else DEFAULT_BATCH_SIZE

        self._low_max = inbound_low_queue_max(self._max_queue)

        from utils.runtime_tuning import mqtt_inbound_max_payload_bytes

        self._max_payload_bytes = mqtt_inbound_max_payload_bytes()

        self._worker_pool = worker_pool or global_mqtt_worker_pool

        self._queues = {

            PRIORITY_HIGH: deque(),

            PRIORITY_MEDIUM: deque(),

            PRIORITY_LOW: deque(),

        }

        self._lock = threading.Lock()

        self._drain_scheduled = False

        self._closed = False

        self._dropped_count = 0

        self._dropped_low_count = 0



    @property

    def queue_depth(self):

        with self._lock:

            return sum(len(q) for q in self._queues.values())



    @property

    def dropped_count(self):

        return self._dropped_count



    @property

    def dropped_low_count(self):

        return self._dropped_low_count



    def enqueue(self, msg):

        """Paho on_message 调用；线程安全、极轻量。"""

        if self._closed:

            return False

        if not msg or not getattr(msg, "topic", None):

            return False

        if len(msg.payload) > self._max_payload_bytes:

            return False



        priority = classify_inbound_priority(msg)



        with self._lock:

            if priority == PRIORITY_LOW and len(self._queues[PRIORITY_LOW]) >= self._low_max:

                self._dropped_count += 1

                self._dropped_low_count += 1

                return False



            total = sum(len(q) for q in self._queues.values())

            if total >= self._max_queue:

                if priority == PRIORITY_LOW:

                    self._dropped_count += 1

                    self._dropped_low_count += 1

                    return False

                if self._queues[PRIORITY_LOW]:

                    self._queues[PRIORITY_LOW].popleft()

                    self._dropped_count += 1

                    self._dropped_low_count += 1

                else:

                    self._dropped_count += 1

                    return False



            self._queues[priority].append(msg)

            need_schedule = not self._drain_scheduled

            if need_schedule:

                self._drain_scheduled = True



        if need_schedule:

            self._worker_pool.submit(self._drain)

        return True



    def close(self):

        self._closed = True

        with self._lock:

            for queue in self._queues.values():

                queue.clear()



    def get_stats(self):

        with self._lock:

            depths = {

                name: len(q)

                for name, q in zip(("high", "medium", "low"), self._queues.values())

            }

        return {

            "queue_depth": sum(depths.values()),

            "queue_high": depths["high"],

            "queue_medium": depths["medium"],

            "queue_low": depths["low"],

            "dropped": self._dropped_count,

            "dropped_low": self._dropped_low_count,

            "closed": self._closed,

        }



    def _pop_batch(self):

        batch = []

        batch_limit = inbound_batch_size(self._batch_size)

        with self._lock:

            for priority in (PRIORITY_HIGH, PRIORITY_MEDIUM, PRIORITY_LOW):

                queue = self._queues[priority]

                while queue and len(batch) < batch_limit:

                    batch.append(queue.popleft())

                if len(batch) >= batch_limit:

                    break

        return batch



    def _drain(self):

        try:

            while not self._closed:

                batch = self._pop_batch()

                if not batch:

                    reschedule = False

                    with self._lock:

                        self._drain_scheduled = False

                        if any(self._queues.values()) and not self._closed:

                            self._drain_scheduled = True

                            reschedule = True

                    if reschedule:

                        self._worker_pool.submit(self._drain)

                    return



                for msg in batch:

                    try:

                        self._process_fn(msg)

                    except Exception as e:

                        logger.error(

                            f"入站消息处理失败: {e}，主题: {getattr(msg, 'topic', '?')}，"

                            f"客户端ID: {self.client_id}",

                            exc_info=True,

                        )

        except Exception as e:

            logger.error(f"入站 Pipeline drain 异常: {e}，客户端ID: {self.client_id}", exc_info=True)

            with self._lock:

                self._drain_scheduled = False



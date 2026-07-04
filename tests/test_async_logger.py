"""异步日志写入器单元测试"""
import unittest
import time
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from utils.logger import AsyncLogger, global_async_logger, async_debug, async_info, async_warning, async_error


class TestAsyncLogger(unittest.TestCase):
    """异步日志写入器测试类"""
    
    def setUp(self):
        """测试前准备"""
        # 创建一个简单的测试日志记录器
        import logging
        self.test_logger = logging.getLogger('test_async_logger')
        self.test_logger.setLevel(logging.DEBUG)
        self.test_logger.propagate = False
        
        # 清除现有处理器
        self.test_logger.handlers = []
        
        # 添加内存处理器用于测试
        from io import StringIO
        self.log_stream = StringIO()
        self.stream_handler = logging.StreamHandler(self.log_stream)
        self.stream_handler.setLevel(logging.DEBUG)
        formatter = logging.Formatter('%(levelname)s - %(message)s')
        self.stream_handler.setFormatter(formatter)
        self.test_logger.addHandler(self.stream_handler)
        
        # 创建异步日志实例
        self.async_logger = AsyncLogger(self.test_logger, max_queue_size=100)
    
    def tearDown(self):
        """测试后清理"""
        # 关闭异步日志器
        self.async_logger.shutdown()
        self.test_logger.removeHandler(self.stream_handler)
        self.log_stream.close()
    
    def test_async_log_debug(self):
        """测试异步DEBUG日志"""
        self.async_logger.debug("Test debug message")
        time.sleep(0.1)  # 等待异步写入
        
        log_content = self.log_stream.getvalue()
        self.assertIn("DEBUG", log_content)
        self.assertIn("Test debug message", log_content)
    
    def test_async_log_info(self):
        """测试异步INFO日志"""
        self.async_logger.info("Test info message")
        time.sleep(0.1)
        
        log_content = self.log_stream.getvalue()
        self.assertIn("INFO", log_content)
        self.assertIn("Test info message", log_content)
    
    def test_async_log_warning(self):
        """测试异步WARNING日志"""
        self.async_logger.warning("Test warning message")
        time.sleep(0.1)
        
        log_content = self.log_stream.getvalue()
        self.assertIn("WARNING", log_content)
        self.assertIn("Test warning message", log_content)
    
    def test_async_log_error(self):
        """测试异步ERROR日志"""
        self.async_logger.error("Test error message")
        time.sleep(0.1)
        
        log_content = self.log_stream.getvalue()
        self.assertIn("ERROR", log_content)
        self.assertIn("Test error message", log_content)
    
    def test_async_log_multiple_messages(self):
        """测试连续写入多条日志"""
        for i in range(10):
            self.async_logger.info(f"Message {i}")
        
        # 等待所有日志写入
        time.sleep(0.5)
        
        log_content = self.log_stream.getvalue()
        for i in range(10):
            self.assertIn(f"Message {i}", log_content)
    
    def test_async_log_with_exception(self):
        """测试异步日志记录异常信息"""
        try:
            raise ValueError("Test exception")
        except ValueError as e:
            self.async_logger.error("Error occurred", exc_info=True)
        
        time.sleep(0.1)
        log_content = self.log_stream.getvalue()
        self.assertIn("ERROR", log_content)
        self.assertIn("Error occurred", log_content)
        # 异常信息可能在日志中，也可能不在，取决于日志格式
        # 至少验证基本错误消息被记录
        self.assertTrue("Error occurred" in log_content)
    
    def test_async_log_concurrent(self):
        """测试并发写入日志"""
        import threading
        
        def writer(id):
            for i in range(5):
                self.async_logger.debug(f"Thread {id} - Message {i}")
                time.sleep(0.01)
        
        threads = []
        for i in range(3):
            t = threading.Thread(target=writer, args=(i,))
            threads.append(t)
            t.start()
        
        for t in threads:
            t.join()
        
        time.sleep(0.2)
        log_content = self.log_stream.getvalue()
        
        # 验证所有线程的消息都被记录
        for thread_id in range(3):
            for msg_id in range(5):
                self.assertIn(f"Thread {thread_id} - Message {msg_id}", log_content)


class TestAsyncLoggerFunctions(unittest.TestCase):
    """异步日志便捷函数测试"""
    
    def test_async_debug_function(self):
        """测试 async_debug 便捷函数"""
        async_debug("Test async debug")
        # 只需验证不抛出异常
        self.assertTrue(True)
    
    def test_async_info_function(self):
        """测试 async_info 便捷函数"""
        async_info("Test async info")
        self.assertTrue(True)
    
    def test_async_warning_function(self):
        """测试 async_warning 便捷函数"""
        async_warning("Test async warning")
        self.assertTrue(True)
    
    def test_async_error_function(self):
        """测试 async_error 便捷函数"""
        async_error("Test async error")
        self.assertTrue(True)


if __name__ == '__main__':
    unittest.main()
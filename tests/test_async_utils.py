"""异步工具模块单元测试"""
import unittest
import time
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from typing import Any, Dict, List
from utils.async_utils import run_async, AsyncResult, create_async_result, global_async_worker


class TestAsyncUtils(unittest.TestCase):
    """异步工具模块测试类"""
    
    def setUp(self):
        """测试前准备"""
        self.test_result = None
        self.test_error = None
        self.callback_called = False
    
    def tearDown(self):
        """测试后清理"""
        self.test_result = None
        self.test_error = None
        self.callback_called = False
    
    def test_run_async_with_callback(self):
        """测试异步执行带回调"""
        def test_function(x: int, y: int) -> int:
            time.sleep(0.1)  # 模拟耗时操作
            return x + y
        
        def callback(result: AsyncResult) -> None:
            self.callback_called = True
            if result['success']:
                self.test_result = result['data']
            else:
                self.test_error = result['error']
        
        run_async(test_function, 3, 5, callback=callback)
        
        # 等待异步任务完成
        time.sleep(0.5)
        
        self.assertTrue(self.callback_called)
        self.assertIsNone(self.test_error)
        self.assertEqual(self.test_result, 8)
    
    def test_run_async_with_exception(self):
        """测试异步执行抛出异常"""
        def test_function() -> None:
            time.sleep(0.1)
            raise ValueError("Test exception")
        
        def callback(result: AsyncResult) -> None:
            self.callback_called = True
            if not result['success']:
                self.test_error = result['error']
        
        run_async(test_function, callback=callback)
        
        time.sleep(0.5)
        
        self.assertTrue(self.callback_called)
        self.assertIsNotNone(self.test_error)
        self.assertIsInstance(self.test_error, str)
        self.assertIn("Test exception", self.test_error)
    
    def test_run_async_with_kwargs(self):
        """测试异步执行带关键字参数"""
        def test_function(a: int, b: int, multiplier: int = 1) -> int:
            time.sleep(0.1)
            return (a + b) * multiplier
        
        def callback(result: AsyncResult) -> None:
            self.callback_called = True
            if result['success']:
                self.test_result = result['data']
        
        run_async(test_function, 2, 3, multiplier=4, callback=callback)
        
        time.sleep(0.5)
        
        self.assertTrue(self.callback_called)
        self.assertEqual(self.test_result, 20)
    
    def test_async_result_properties(self):
        """测试AsyncResult属性"""
        result = create_async_result(success=True, data="test_data")
        
        self.assertTrue(result['success'])
        self.assertEqual(result['data'], "test_data")
        self.assertIsNone(result['error'])
        
        error_result = create_async_result(success=False, error="test error")
        
        self.assertFalse(error_result['success'])
        self.assertIsNone(error_result['data'])
        self.assertIsInstance(error_result['error'], str)
    
    def test_multiple_async_tasks(self):
        """测试并发执行多个异步任务"""
        results: List[int] = []
        
        def test_function(id: int) -> int:
            time.sleep(0.1)
            return id
        
        def callback_factory(task_id: int):
            def callback(result: AsyncResult) -> None:
                if result['success']:
                    results.append((task_id, result['data']))
            return callback
        
        # 启动多个异步任务
        for i in range(5):
            run_async(test_function, i, callback=callback_factory(i))
        
        # 等待所有任务完成
        time.sleep(0.5)
        
        self.assertEqual(len(results), 5)
        # 验证所有任务都执行了
        task_ids = [r[0] for r in results]
        self.assertEqual(set(task_ids), {0, 1, 2, 3, 4})


if __name__ == '__main__':
    unittest.main()
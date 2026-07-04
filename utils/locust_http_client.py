import json
import time
from typing import Dict, Any, Optional, Tuple

# 使用requests.Session作为基础
import requests
from requests import RequestException, Timeout, ConnectionError
from requests.auth import HTTPBasicAuth

# 使用全局日志管理器
from utils.logger import global_logger as logger
from utils.http.http_metrics_collector import RequestMetrics, global_http_metrics_collector

MAX_AUTO_JSON_PARSE_CHARS = 2_000_000
MAX_JSON_LOG_CHARS = 200_000


def _response_likely_json(content_type: str, body: str) -> bool:
    """根据 Content-Type 与正文前缀判断是否应尝试 JSON 解析。"""
    ct = (content_type or "").lower()
    if "json" in ct:
        return True
    stripped = (body or "").lstrip()
    if not stripped:
        return False
    if stripped[0] in "{[":
        return True
    if stripped.startswith("encoding:"):
        return False
    return False


def _response_likely_chintm(body: str) -> bool:
    """正文是否为 chintm/chintd 专有文本格式。"""
    return (body or "").lstrip().startswith("encoding:")


class LocustHttpClient:
    """
    基于Locust的HTTP客户端类，用于发送HTTP请求
    - 支持GET、POST、PUT、DELETE、PATCH等HTTP请求方法
    - 支持自定义headers
    - 支持超时设置
    - 支持JSON数据格式
    - 支持认证和代理设置
    - 提供完整的错误处理和日志记录
    - 内置性能指标收集
    
    使用示例:
        # 创建HTTP客户端实例
        client = LocustHttpClient(timeout=30)
        
        # 发送GET请求
        response = client.get('https://api.example.com/users', params={'page': 1})
        print(response['status_code'])
        print(response['json'])
        
        # 发送POST请求
        response = client.post('https://api.example.com/users', data={'name': 'John', 'email': 'john@example.com'})
        print(response['status_code'])
        print(response['json'])
        
        # 获取全局性能指标
        metrics = LocustHttpClient.get_global_metrics()
        print(f"平均响应时间: {metrics['avg_response_time_ms']}ms")
        print(f"成功率: {metrics['success_rate']}%")
    """
    
    # 实例级别的指标
    _instance_metrics = RequestMetrics()
    
    def __init__(self, timeout: int = 15, auth: Optional[Tuple[str, str]] = None, 
                 proxies: Optional[Dict[str, str]] = None):
        """
        初始化HTTP客户端
        
        Args:
            timeout (int): 传给 ``requests`` 的超时秒数（对单次 connect / read 生效）。
                若域名解析出多个目标地址（常见为 IPv6 与 IPv4 各一条），底层会**依次**
                尝试建立连接，每个地址各受该超时约束，因此**墙钟总耗时**可能明显大于
                ``timeout``（例如约 ``timeout × 2``），而异常信息里的 ``connect timeout=…``
                仍表示**单次**连接尝试的上限。
            auth (tuple, optional): 认证信息，格式为(username, password)
            proxies (dict, optional): 代理设置，格式为{'http': 'http://proxy:port', 'https': 'https://proxy:port'}
        """
        self.timeout = timeout
        self.auth = auth
        self.proxies = proxies
        self.default_headers = {
            "Content-Type": "application/json"
        }
        
        # 创建requests.Session实例（Locust也是基于requests构建的）
        self.session = requests.Session()
        
        # 实例级别的指标
        self._instance_metrics = RequestMetrics()
        
        # 设置代理
        if proxies:
            self.session.proxies.update(proxies)
        
        logger.info(f"LocustHttpClient初始化完成，超时时间: {timeout}秒")
    
    def _request(self, method: str, url: str, data: Optional[Dict] = None, 
                 headers: Optional[Dict] = None, params: Optional[Dict] = None,
                 parse_json: bool = True) -> Dict[str, Any]:
        """
        通用请求处理方法
        
        Args:
            method (str): HTTP方法
            url (str): 请求URL
            data (dict, optional): 请求数据
            headers (dict, optional): 请求headers，会与默认headers合并
            params (dict, optional): URL参数
            parse_json (bool): 是否尝试将响应体解析为 JSON；为 False 时仅返回 content
        
        Returns:
            dict: 响应结果，包含status_code、headers、content等
        """
        start_time = time.time()
        response_time = 0.0
        status_code = None
        error_msg = None
        
        try:
            # 合并headers
            request_headers = self.default_headers.copy()
            if headers:
                request_headers.update(headers)
            
            # 对于GET请求，移除Content-Type头
            if method.upper() == 'GET':
                request_headers.pop('Content-Type', None)
            
            # 构建请求参数
            request_kwargs = {
                'url': url,
                'headers': request_headers,
                'params': params,
                'timeout': self.timeout
            }
            
            # 添加认证信息
            if self.auth:
                request_kwargs['auth'] = HTTPBasicAuth(self.auth[0], self.auth[1])
            
            # 添加请求数据
            if data:
                request_kwargs['json'] = data
                # 仅在debug级别记录请求JSON数据
                logger.debug(f"请求JSON数据: {json.dumps(data, indent=2)}")
            
            # 发送请求
            logger.debug(f"发送{method.upper()}请求: {url}")
            logger.debug(f"请求参数: {params}, 请求headers: {request_headers}")
            
            # 使用Locust的session发送请求
            response = self.session.request(method.upper(), **request_kwargs)
            
            # 计算响应时间
            response_time = (time.time() - start_time) * 1000  # 转换为毫秒
            status_code = response.status_code
            
            # 处理响应
            response_data = {
                'status_code': response.status_code,
                'headers': dict(response.headers),
                'content': response.text
            }
            
            # 尝试解析 JSON 响应（仅当调用方需要且响应形态像 JSON）
            response_data["json"] = None
            ct = (response.headers or {}).get("Content-Type", "")
            body_text = response.text or ""
            if (
                parse_json
                and len(body_text) <= MAX_AUTO_JSON_PARSE_CHARS
                and _response_likely_json(ct, body_text)
            ):
                try:
                    response_data["json"] = response.json()
                except (json.JSONDecodeError, ValueError, TypeError) as parse_err:
                    body_preview = body_text[:2000]
                    log_msg = (
                        f"响应体 JSON 解析失败: {parse_err}; "
                        f"Content-Type={ct}; 正文前缀={body_preview!r}"
                    )
                    if _response_likely_chintm(body_text):
                        logger.debug(log_msg)
                    else:
                        logger.warning(log_msg)
            elif parse_json and body_text.strip():
                if len(body_text) > MAX_AUTO_JSON_PARSE_CHARS:
                    logger.warning(
                        f"跳过 JSON 解析（响应过大）: Content-Type={ct}; "
                        f"长度={len(body_text)} 字符"
                    )
                else:
                    logger.debug(
                        f"跳过 JSON 解析（非 JSON 响应）: Content-Type={ct}; "
                        f"正文前缀={body_text[:200]!r}"
                    )

            # 打印响应日志（减少冗余）
            logger.info(f"请求成功: {url}, 状态码: {response.status_code}, 响应时间: {response_time:.2f}ms")
            parsed_json = response_data.get("json")
            if parsed_json is not None:
                try:
                    json_text = json.dumps(
                        parsed_json, ensure_ascii=False, indent=2, default=str
                    )
                except (TypeError, ValueError):
                    json_text = str(parsed_json)
                if len(json_text) <= MAX_JSON_LOG_CHARS:
                    # LoggerManager 仅支持单条 message，不支持 stdlib 的 "%s", args 形式
                    logger.info(f"响应JSON:\n{json_text}")
                else:
                    logger.info(f"响应JSON长度: {len(json_text)} 字符，跳过全文日志")
            logger.debug(f"响应头: {dict(response.headers)}")
            # 仅在debug级别记录响应内容，避免大量输出
            if len(response.text) < 1000:  # 限制响应内容长度
                logger.debug(f"响应内容: {response.text}")
            else:
                logger.debug(f"响应内容长度: {len(response.text)} 字符")
            
            # 记录指标
            self._record_metrics(method, url, response_time, status_code)
            
            return response_data
        
        except Timeout as e:
            elapsed_sec = time.time() - start_time
            response_time = elapsed_sec * 1000
            error_msg = f"请求超时: {str(e)}"
            logger.error(
                f"请求超时: {url}, 实际耗时约 {elapsed_sec:.1f}s, 错误: {str(e)}"
            )
            self._record_metrics(method, url, response_time, error=error_msg)
            return {
                'status_code': None,
                'headers': None,
                'content': None,
                'json': None,
                'error': error_msg
            }
        
        except ConnectionError as e:
            elapsed_sec = time.time() - start_time
            response_time = elapsed_sec * 1000
            error_msg = f"连接错误: {str(e)}"
            logger.error(
                f"连接错误: {url}, 实际耗时约 {elapsed_sec:.1f}s, 错误: {str(e)}"
            )
            self._record_metrics(method, url, response_time, error=error_msg)
            return {
                'status_code': None,
                'headers': None,
                'content': None,
                'json': None,
                'error': error_msg
            }
        
        except RequestException as e:
            elapsed_sec = time.time() - start_time
            response_time = elapsed_sec * 1000
            error_msg = f"请求异常: {str(e)}"
            logger.error(
                f"请求失败: {url}, 实际耗时约 {elapsed_sec:.1f}s, 错误: {str(e)}"
            )
            self._record_metrics(method, url, response_time, error=error_msg)
            return {
                'status_code': None,
                'headers': None,
                'content': None,
                'json': None,
                'error': error_msg
            }
        
        except Exception as e:
            response_time = (time.time() - start_time) * 1000
            error_msg = f"未知错误: {str(e)}"
            logger.error(f"请求发生未知错误: {url}, 错误: {str(e)}", exc_info=True)
            self._record_metrics(method, url, response_time, error=error_msg)
            return {
                'status_code': None,
                'headers': None,
                'content': None,
                'json': None,
                'error': error_msg
            }
    
    def _record_metrics(self, method: str, url: str, response_time: float, 
                        status_code: Optional[int] = None, error: Optional[str] = None):
        """记录性能指标"""
        # 记录到实例指标
        self._instance_metrics.record_request(response_time, status_code, error)
        
        # 记录到全局指标收集器
        global_http_metrics_collector.record_request(method, url, response_time, status_code, error)
    
    def get(self, url: str, headers: Optional[Dict] = None, 
            params: Optional[Dict] = None,
            parse_json: bool = True) -> Dict[str, Any]:
        """
        发送HTTP GET请求
        
        Args:
            url (str): 请求URL
            headers (dict, optional): 请求headers，会与默认headers合并
            params (dict, optional): URL参数
            parse_json (bool): 是否尝试将响应体解析为 JSON
        
        Returns:
            dict: 响应结果，包含status_code、headers、content等
        """
        return self._request(
            'GET', url, headers=headers, params=params, parse_json=parse_json
        )
    
    def post(self, url: str, data: Optional[Dict] = None, 
             headers: Optional[Dict] = None, params: Optional[Dict] = None) -> Dict[str, Any]:
        """
        发送HTTP POST请求
        
        Args:
            url (str): 请求URL
            data (dict, optional): 请求数据
            headers (dict, optional): 请求headers，会与默认headers合并
            params (dict, optional): URL参数
        
        Returns:
            dict: 响应结果，包含status_code、headers、content等
        """
        return self._request('POST', url, data=data, headers=headers, params=params)
    
    def put(self, url: str, data: Optional[Dict] = None, 
            headers: Optional[Dict] = None, params: Optional[Dict] = None) -> Dict[str, Any]:
        """
        发送HTTP PUT请求
        
        Args:
            url (str): 请求URL
            data (dict, optional): 请求数据
            headers (dict, optional): 请求headers，会与默认headers合并
            params (dict, optional): URL参数
        
        Returns:
            dict: 响应结果，包含status_code、headers、content等
        """
        return self._request('PUT', url, data=data, headers=headers, params=params)
    
    def delete(self, url: str, headers: Optional[Dict] = None, 
               params: Optional[Dict] = None) -> Dict[str, Any]:
        """
        发送HTTP DELETE请求
        
        Args:
            url (str): 请求URL
            headers (dict, optional): 请求headers，会与默认headers合并
            params (dict, optional): URL参数
        
        Returns:
            dict: 响应结果，包含status_code、headers、content等
        """
        return self._request('DELETE', url, headers=headers, params=params)
    
    def patch(self, url: str, data: Optional[Dict] = None, 
              headers: Optional[Dict] = None, params: Optional[Dict] = None) -> Dict[str, Any]:
        """
        发送HTTP PATCH请求
        
        Args:
            url (str): 请求URL
            data (dict, optional): 请求数据
            headers (dict, optional): 请求headers，会与默认headers合并
            params (dict, optional): URL参数
        
        Returns:
            dict: 响应结果，包含status_code、headers、content等
        """
        return self._request('PATCH', url, data=data, headers=headers, params=params)
    
    def set_timeout(self, timeout: int):
        """
        设置请求超时时间
        
        Args:
            timeout (int): 超时时间（秒）
        """
        self.timeout = timeout
        logger.info(f"设置超时时间: {timeout}秒")
    
    @classmethod
    def get_global_metrics(cls) -> Dict[str, Any]:
        """
        获取全局性能指标
        
        Returns:
            dict: 全局性能指标数据
        """
        return global_http_metrics_collector.get_global_metrics()
    
    @classmethod
    def reset_global_metrics(cls):
        """重置全局性能指标"""
        global_http_metrics_collector.reset_global_metrics()
        logger.info("全局性能指标已重置")
    
    def close(self):
        """关闭客户端，释放资源"""
        if hasattr(self.session, 'close'):
            self.session.close()
        logger.info("LocustHttpClient已关闭")

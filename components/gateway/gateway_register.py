from PyQt6.QtCore import pyqtSignal
from utils.async_task import AsyncTask, AsyncTaskFinishedSignal
from utils.locust_http_client import LocustHttpClient
from utils.crypto_utils import decrypt_dev_sec
from utils.logger import global_logger
import time
import hashlib
import hmac
import base64
import json

class GatewayRegisterSignal(AsyncTaskFinishedSignal):
    """网关注册信号类，扩展自AsyncTaskFinishedSignal
    
    用于传递网关注册的结果信息
    """
    register_result = pyqtSignal(bool, str, str, dict)  # 成功标志, 消息, 展示内容, 手动表单预填


class GatewayRegisterTask(AsyncTask):
    """网关注册异步任务类
    
    用于在后台线程执行网关注册的HTTP请求，避免阻塞主线程
    """
    def __init__(self, signal: GatewayRegisterSignal, device_key, product_key, prod_secret, platform_address):
        """
        初始化网关注册异步任务
        
        Args:
            signal: 信号实例，用于传递任务结果
            device_key: 设备key
            product_key: 产品key
            prod_secret: 产品密钥
            platform_address: 平台地址
        """
        super().__init__(signal)
        self.signal = signal
        self.device_key = device_key
        self.product_key = product_key
        self.prod_secret = prod_secret
        self.platform_address = platform_address
    
    def _run(self):
        """执行网关注册任务
        
        在后台线程中执行HTTP请求，完成网关注册和三端认证
        """
        try:
            # 创建HTTP客户端实例
            client = LocustHttpClient()
            display_content = ""
            
            # === 第一步：发送注册请求，获取devSec ===
            # 获取当前时间戳（毫秒）
            current_time = int(time.time() * 1000)
            
            # 收集需要签名的参数（按字母顺序排序）
            params = {
                "devKey": self.device_key,
                "prodKey": self.product_key,
                "time": current_time
            }
            
            # 过滤空值并按字母顺序排序
            sorted_params = sorted([(k, v) for k, v in params.items() if v], key=lambda x: x[0])
            
            # 拼接参数名和值
            sign_data = "".join([f"{k}{v}" for k, v in sorted_params])
            
            # 生成sign值
            key = self.prod_secret.encode("utf-8")
            data = sign_data.encode("utf-8")
            
            # 创建HMAC-SHA256对象
            hmac_obj = hmac.new(key, data, hashlib.sha256)
            
            # 计算HMAC并进行base64编码
            hmac_bytes = hmac_obj.digest()
            sign = base64.b64encode(hmac_bytes).decode("utf-8")
            
            # 构建注册请求体
            register_request_body = {
                "devs": [
                    {
                        "prodKey": self.product_key,
                        "devKey": self.device_key,
                        "time": current_time,
                        "sign": sign
                    }
                ]
            }
            
            # 发送注册POST请求
            register_response = client.post(f"{self.platform_address}/api/iotCloudGateway/v1/register", data=register_request_body)
            
            # 处理注册响应
            if register_response['status_code'] == 200:
                # 注册请求成功，提取devSec
                try:
                    register_json = register_response.get('json', {})
                    
                    # 从data.devs[0].devSec中提取devSec字段
                    data = register_json.get('data', {})
                    devs = data.get('devs', [])
                    
                    if not devs:
                        # 未获取到devs数组
                        global_logger.warning("注册成功，但未获取到devs数组")
                        self.signal.register_result.emit(True, "网关注册成功，但未获取到devs数组！", "", {})
                        return
                    
                    # 获取第一个设备的devSec字段
                    dev_sec = devs[0].get('devSec')
                    
                    if not dev_sec:
                        # 未获取到devSec
                        global_logger.warning("注册成功，但未获取到devSec")
                        self.signal.register_result.emit(True, "网关注册成功，但未获取到devSec！", "", {})
                        return
                    
                    global_logger.info(f"注册成功，获取到devSec：{dev_sec}")
                    
                    # 解密devSec
                    decrypted_dev_sec = decrypt_dev_sec(dev_sec, self.prod_secret)
                    global_logger.info(f"解密后的devSec：{decrypted_dev_sec}")
                    
                    # === 第二步：发送三端认证请求 ===
                    # 构建三端认证请求URL
                    triad_auth_url = f"{self.platform_address}/api/iotCloudGateway/v1/triadAuth"
                    
                    # 获取当前时间戳（毫秒）
                    triad_auth_time = int(time.time() * 1000)
                    
                    # 三端认证请求参数
                    triad_params = {
                        "devKey": self.device_key,
                        "prodKey": self.product_key,
                        "protoc": "MQTT",
                        "protoCntVer": "3.1.1",
                        "time": triad_auth_time
                    }
                    
                    # 过滤空值并按字母顺序排序
                    triad_sorted_params = sorted([(k, v) for k, v in triad_params.items() if v], key=lambda x: x[0])
                    
                    # 拼接参数名和值
                    triad_sign_data = "".join([f"{k}{v}" for k, v in triad_sorted_params])
                    
                    # 生成三端认证sign值（使用解密后的devSec作为密钥）
                    triad_key = decrypted_dev_sec.encode("utf-8")
                    triad_data = triad_sign_data.encode("utf-8")
                    
                    # 创建HMAC-SHA256对象
                    triad_hmac_obj = hmac.new(triad_key, triad_data, hashlib.sha256)
                    
                    # 计算HMAC并进行base64编码
                    triad_hmac_bytes = triad_hmac_obj.digest()
                    triad_sign = base64.b64encode(triad_hmac_bytes).decode("utf-8")
                    
                    # 构建三端认证请求体
                    triad_request_body = {
                        "devs": [
                            {
                                "prodKey": self.product_key,
                                "devKey": self.device_key,
                                "protoc": "MQTT",
                                "protoCntVer": "3.1.1",
                                "time": triad_auth_time,
                                "sign": triad_sign
                            }
                        ]
                    }
                    
                    # 发送三端认证POST请求
                    triad_response = client.post(triad_auth_url, data=triad_request_body)
                    
                    # 处理三端认证响应
                    if triad_response['status_code'] == 200:
                        # 三端认证请求成功
                        global_logger.info(f"三端认证成功：{triad_response['content']}")
                        
                        try:
                            # 解析三端认证响应
                            triad_json = triad_response.get('json', {})
                            
                            # 提取data.devs.info值
                            data = triad_json.get('data', {})
                            devs = data.get('devs', [])
                            
                            if devs:
                                info = devs[0].get('info')
                                
                                if info:
                                    global_logger.info(f"获取到info值：{info}")
                                    
                                    # 解密info值
                                    decrypted_info = decrypt_dev_sec(info, decrypted_dev_sec)
                                    global_logger.info(f"解密后的info值：{decrypted_info}")
                                    
                                    # 格式化展示内容
                                    try:
                                        # 尝试将解密后的字符串解析为JSON对象
                                        info_dict = json.loads(decrypted_info)
                                        # 将JSON对象转换为键值对格式
                                        formatted_text = "\n".join([f"{key}：{value}" for key, value in info_dict.items()])
                                        display_content = formatted_text
                                    except json.JSONDecodeError:
                                        # 如果不是JSON格式，直接显示原内容
                                        display_content = decrypted_info
                                else:
                                    global_logger.warning("三端认证成功，但未获取到info字段")
                                    display_content = "三端认证成功，但未获取到info字段"
                            else:
                                global_logger.warning("三端认证成功，但未获取到devs数组")
                                display_content = "三端认证成功，但未获取到devs数组"
                        except Exception as e:
                            error_msg = f"处理三端认证响应异常：{str(e)}"
                            global_logger.error(error_msg, exc_info=True)
                            display_content = error_msg
                            
                        # 构建ReportTopic信息
                        report_topic = f"persistent://aiot/mqtt/iot/{self.product_key}/{self.device_key}/report"
                        # 在display_content末尾添加ReportTopic信息
                        display_content += f"\nReportTopic：{report_topic}"
                        
                        # 构建SetTopic信息（将report替换为set）
                        set_topic = report_topic.replace("/report", "/set")
                        # 在ReportTopic下方添加SetTopic信息
                        display_content += f"\nSetTopic：{set_topic}"
                        
                        # 发送成功信号
                        self.signal.register_result.emit(True, "网关三端认证成功！", display_content, {})
                    else:
                        # 三端认证请求失败
                        triad_error_msg = triad_response.get('content', '未知错误')
                        global_logger.error(f"三端认证失败：{triad_error_msg}")
                        display_content = "三端认证失败，未获取到info值"
                        self.signal.register_result.emit(False, f"网关三端认证失败：{triad_error_msg}", display_content, {})
                except Exception as e:
                    error_msg = f"处理注册响应失败：{str(e)}"
                    global_logger.error(error_msg, exc_info=True)
                    self.signal.register_result.emit(False, f"处理注册响应异常：{str(e)}", "", {})
            else:
                # 注册请求失败
                error_msg = register_response.get('content', '未知错误')
                global_logger.error(f"注册失败：{error_msg}")
                self.signal.register_result.emit(False, f"网关注册失败：{error_msg}", "", {})
        except Exception as e:
            error_msg = f"注册异常：{str(e)}"
            global_logger.error(error_msg, exc_info=True)
            self.signal.register_result.emit(False, error_msg, "", {})

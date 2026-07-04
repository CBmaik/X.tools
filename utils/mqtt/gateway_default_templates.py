"""网关默认测点/服务模板（opt=8 EdgeSync 建库时使用）。"""

_gateway_default_model_point_rows_cache = None
_gateway_default_service_rows_cache = None


def load_gateway_default_model_point_rows():
    """返回 deviceModelPoint/pageList 风格的行列表；首次调用时构建并缓存。"""
    global _gateway_default_model_point_rows_cache
    if _gateway_default_model_point_rows_cache is not None:
        return _gateway_default_model_point_rows_cache

    pairs = [
        ("Software", "当前软件版本", "读", None),
        ("Firmware", "当前固件版本", "读", None),
        ("Hardware", "当前硬件版本", "读", None),
        ("CpuClockSpeed", "CPU主频", "读", "MHz"),
        ("Connection", "当前上网方式", "读", None),
        ("HttpClientMode", "http模式", "读写", None),
        ("Log", "log开关", "读写", None),
        ("Reset", "复位", "写", None),
        ("Led", "led控制", "写", None),
        ("ServerCardServerCard", "ModbusTcp端口", "读", None),
        ("ServerCard", "ModbusTcp绑定网卡", "读", None),
        ("CellularNumber", "4G卡号", "读", None),
        ("CellularRssi", "4G信号强度", "读", None),
        ("CellularSpec", "4G硬件规格", "读", None),
        ("WifiStaRssi", "作为Station时信号强度", "读", None),
        ("Priority", "上网方式优先级设置", "读写", None),
        ("WifiStaSsid", "Station ssid", "读", None),
        ("WifiApPwd", "网关热点密码", "读写", None),
        ("ServerMode", "ModbusTcp模式", "读", None),
        ("DNS", "DNS服务器", "读写", None),
        ("EthMac", "当前上网MAC地址", "读", None),
        ("EdgeIP", "当前上网IP", "读", None),
        ("CPUProcessTop10", "前10进程CPU各自占比", "读", None),
        ("Disk", "磁盘占用率", "读", "%"),
        ("Memory", "内存占用率", "读", "%"),
        ("CPU", "CPU占用率", "读", "%"),
        ("DiskSize", "磁盘大小", "读", "MB"),
        ("MemorySize", "内存大小", "读", "MB"),
        ("CPUCores", "CPU核心数", "读", None),
        ("WifiApSsid", "网关热点名称", "读写", None),
        ("WifiSpec", "WiFi硬件规格", "读", None),
        ("@online_status", "设备连接状态", "读", None),
    ]
    _mpt = {
        "Software": "STRING", "Firmware": "STRING", "Hardware": "STRING",
        "CpuClockSpeed": "INT", "Connection": "INT", "HttpClientMode": "INT",
        "Log": "INT", "Reset": "INT", "Led": "INT",
        "ServerCardServerCard": "INT", "ServerCard": "STRING",
        "CellularNumber": "STRING", "CellularRssi": "INT", "CellularSpec": "STRING",
        "WifiStaRssi": "INT", "Priority": "INT", "WifiStaSsid": "STRING",
        "WifiApPwd": "STRING", "ServerMode": "INT", "DNS": "STRING",
        "EthMac": "STRING", "EdgeIP": "STRING", "CPUProcessTop10": "STRING",
        "Disk": "INT", "Memory": "INT", "CPU": "INT", "DiskSize": "INT",
        "MemorySize": "INT", "CPUCores": "INT", "WifiApSsid": "STRING",
        "WifiSpec": "STRING", "@online_status": "ENUM",
    }
    _gateway_default_model_point_rows_cache = [
        {
            "modelPointIdentifier": ident,
            "modelPointName": name,
            "modelPointRwType": rw,
            "modelPointUnitAbbr": unit,
            "modelPointDataType": _mpt.get(ident, "INT"),
        }
        for ident, name, rw, unit in pairs
    ]
    return _gateway_default_model_point_rows_cache


def load_gateway_default_service_rows():
    """返回 deviceModelService/pageList 风格的行列表；首次调用时构建并缓存。"""
    global _gateway_default_service_rows_cache
    if _gateway_default_service_rows_cache is not None:
        return _gateway_default_service_rows_cache

    _gateway_default_service_rows_cache = [
        {
            "modelServiceIdentifier": "SetReset",
            "modelServiceName": "SetReset",
            "inputPointIdentifierList": ["Reset"],
            "outputPointIdentifierList": [],
        },
        {
            "modelServiceIdentifier": "SetLog",
            "modelServiceName": "SetLog",
            "inputPointIdentifierList": ["Log"],
            "outputPointIdentifierList": [],
        },
        {
            "modelServiceIdentifier": "setHttpClientMode",
            "modelServiceName": "setHttpClientMode",
            "inputPointIdentifierList": ["HttpClientMode"],
            "outputPointIdentifierList": [],
        },
        {
            "modelServiceIdentifier": "LedCmd",
            "modelServiceName": "LedCmd",
            "inputPointIdentifierList": ["Led"],
            "outputPointIdentifierList": [],
        },
    ]
    return _gateway_default_service_rows_cache

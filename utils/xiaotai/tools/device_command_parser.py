"""设备命令解析器 - 解析用户自然语言中的设备操作命令"""
from __future__ import annotations

import re
from enum import Enum
from typing import TypedDict, Optional


class CommandType(Enum):
    """命令类型枚举"""
    UNKNOWN = 0
    CREATE_DEVICE = 1
    CREATE_DEVICES_BATCH = 2
    DELETE_DEVICE = 3
    DELETE_DEVICES_BATCH = 4
    UPDATE_DEVICE = 5
    QUERY_DEVICE = 6
    QUERY_DEVICES = 7
    CREATE_POINT = 8
    DELETE_POINT = 9


class ParsedCommand(TypedDict):
    """解析后的命令对象"""
    command_type: CommandType
    device_name: Optional[str]
    device_id: Optional[int]
    device_count: Optional[int]
    device_prefix: Optional[str]
    point_name: Optional[str]
    new_device_name: Optional[str]
    raw_command: str


class DeviceCommandParser:
    """设备命令解析器"""
    
    _instance: "DeviceCommandParser | None" = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        self._patterns = [
            # 批量创建设备：新增20个设备
            (r'^(?:新增|添加|创建)(\d+)\s*个?\s*(?:设备|device)$', CommandType.CREATE_DEVICES_BATCH),
            # 批量创建设备（带前缀）：新增20个设备，前缀为sensor
            (r'^(?:新增|添加|创建)(\d+)\s*个?\s*(?:设备|device).*前缀(?:为|是)?\s*(\S+)', CommandType.CREATE_DEVICES_BATCH),
            # 创建单个设备：创建设备sensor_1
            (r'^(?:新增|添加|创建)\s*(?:设备\s*)?(\S+)', CommandType.CREATE_DEVICE),
            # 删除设备：删除设备sensor_1
            (r'^(?:删除|移除)\s*(?:设备\s*)?(\S+)', CommandType.DELETE_DEVICE),
            # 删除设备ID：删除设备ID:123
            (r'^(?:删除|移除)\s*设备ID[\s:]*(\d+)', CommandType.DELETE_DEVICE),
            # 修改设备名称：修改设备sensor_1为sensor_new
            (r'^(?:修改|更新|编辑)\s*(?:设备\s*)?(\S+)\s*为\s*(\S+)', CommandType.UPDATE_DEVICE),
            # 查询设备列表：查询设备、查看设备、列出设备
            (r'^(?:查询|查看|列出)\s*(?:所有)?\s*(?:设备|device)s?$', CommandType.QUERY_DEVICES),
            # 查询单个设备：查看设备sensor_1
            (r'^(?:查询|查看)\s*(?:设备\s*)?(\S+)', CommandType.QUERY_DEVICE),
            # 新增测点：在sensor_1新增测点temp
            (r'^(?:在|向|给)\s*(\S+)\s*(?:新增|添加)\s*(?:测点\s*)?(\S+)', CommandType.CREATE_POINT),
            # 删除测点：删除sensor_1的测点temp
            (r'^(?:删除|移除)\s*(\S+)\s*的?\s*(?:测点\s*)?(\S+)', CommandType.DELETE_POINT),
        ]
    
    def parse(self, input_text: str) -> ParsedCommand:
        """
        解析用户输入的命令
        
        Args:
            input_text: 用户输入的文本
            
        Returns:
            解析后的命令对象
        """
        input_text = input_text.strip()
        
        for pattern, command_type in self._patterns:
            match = re.match(pattern, input_text, re.IGNORECASE)
            if match:
                return self._build_command(command_type, match.groups(), input_text)
        
        return ParsedCommand(
            command_type=CommandType.UNKNOWN,
            device_name=None,
            device_id=None,
            device_count=None,
            device_prefix=None,
            point_name=None,
            new_device_name=None,
            raw_command=input_text
        )
    
    def _build_command(
        self,
        command_type: CommandType,
        groups: tuple,
        raw_command: str
    ) -> ParsedCommand:
        """根据匹配结果构建命令对象"""
        cmd = ParsedCommand(
            command_type=command_type,
            device_name=None,
            device_id=None,
            device_count=None,
            device_prefix=None,
            point_name=None,
            new_device_name=None,
            raw_command=raw_command
        )
        
        if command_type == CommandType.CREATE_DEVICES_BATCH:
            if len(groups) >= 1:
                cmd["device_count"] = int(groups[0])
            if len(groups) >= 2:
                cmd["device_prefix"] = groups[1]
        
        elif command_type == CommandType.CREATE_DEVICE:
            cmd["device_name"] = groups[0]
        
        elif command_type == CommandType.DELETE_DEVICE:
            # 判断是设备名称还是设备ID
            value = groups[0]
            if value.isdigit():
                cmd["device_id"] = int(value)
            else:
                cmd["device_name"] = value
        
        elif command_type == CommandType.UPDATE_DEVICE:
            if len(groups) >= 2:
                cmd["device_name"] = groups[0]
                cmd["new_device_name"] = groups[1]
        
        elif command_type == CommandType.QUERY_DEVICE:
            cmd["device_name"] = groups[0]
        
        elif command_type == CommandType.CREATE_POINT:
            if len(groups) >= 2:
                cmd["device_name"] = groups[0]
                cmd["point_name"] = groups[1]
        
        elif command_type == CommandType.DELETE_POINT:
            if len(groups) >= 2:
                cmd["device_name"] = groups[0]
                cmd["point_name"] = groups[1]
        
        return cmd
    
    def is_device_command(self, input_text: str) -> bool:
        """
        判断是否为设备操作命令
        
        Args:
            input_text: 用户输入的文本
            
        Returns:
            是否为设备命令
        """
        parsed = self.parse(input_text)
        return parsed["command_type"] != CommandType.UNKNOWN


# 创建单例实例
device_command_parser = DeviceCommandParser()
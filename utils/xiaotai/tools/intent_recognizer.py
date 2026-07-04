"""意图识别器 - 基于关键词匹配的自然语言理解"""
from __future__ import annotations

import re
from enum import Enum
from typing import TypedDict, Optional, Any, Dict


class IntentType(Enum):
    """意图类型枚举"""
    UNKNOWN = 0
    
    # 设备操作
    CREATE_DEVICE = 1
    DELETE_DEVICE = 2
    QUERY_DEVICE = 3
    UPDATE_DEVICE = 4
    
    # 测点操作
    CREATE_POINT = 5
    DELETE_POINT = 6
    UPDATE_POINT = 7
    QUERY_POINT = 8


class ParsedIntent(TypedDict):
    """解析后的意图对象"""
    intent: IntentType
    entities: dict[str, Any]  # 提取的实体
    confidence: float         # 置信度 (0-1)
    raw_input: str


class IntentRecognizer:
    """意图识别器 - 基于关键词匹配的自然语言理解"""
    
    _instance: "IntentRecognizer | None" = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        # 意图关键词配置
        self._intent_keywords: Dict[IntentType, list[str]] = {
            IntentType.CREATE_DEVICE: ['创建', '新建', '添加', '增加', '新增', '建立'],
            IntentType.DELETE_DEVICE: ['删除', '移除', '删掉', '清除', '删掉'],
            IntentType.QUERY_DEVICE: ['查询', '查看', '看看', '显示', '有哪些', '多少', '统计'],
            IntentType.UPDATE_DEVICE: ['修改', '更新', '改名', '重命名', '变更'],
            IntentType.CREATE_POINT: ['添加测点', '新增测点', '创建测点', '增加测点'],
            IntentType.DELETE_POINT: ['删除测点', '移除测点', '删掉测点'],
            IntentType.UPDATE_POINT: ['更新测点', '修改测点', '设置测点', '更改测点'],
            IntentType.QUERY_POINT: ['查看测点', '查询测点', '显示测点'],
        }
        
        # 实体关键词
        self._entity_keywords = {
            'device': ['设备', 'device', 'Device'],
            'point': ['测点', 'point', 'Point', '参数', '数据点'],
        }
    
    def recognize(self, input_text: str, context: Optional[Dict] = None) -> ParsedIntent:
        """
        识别用户意图
        
        Args:
            input_text: 用户输入的文本
            context: 对话上下文（可选）
            
        Returns:
            解析后的意图对象
        """
        input_text = input_text.strip()
        
        # 1. 识别意图
        intent, confidence = self._identify_intent(input_text)
        
        if intent == IntentType.UNKNOWN:
            return ParsedIntent(
                intent=IntentType.UNKNOWN,
                entities={},
                confidence=0.0,
                raw_input=input_text
            )
        
        # 2. 提取实体
        entities = self._extract_entities(input_text, intent, context)
        
        return ParsedIntent(
            intent=intent,
            entities=entities,
            confidence=confidence,
            raw_input=input_text
        )
    
    def _identify_intent(self, input_text: str) -> tuple[IntentType, float]:
        """
        识别用户意图类型
        
        Args:
            input_text: 用户输入的文本
            
        Returns:
            (意图类型, 置信度)
        """
        scores: Dict[IntentType, int] = {}
        
        for intent, keywords in self._intent_keywords.items():
            score = 0
            for keyword in keywords:
                if keyword in input_text:
                    score += 1
            
            # 检查是否包含相关实体关键词
            if intent in [IntentType.CREATE_DEVICE, IntentType.DELETE_DEVICE, 
                         IntentType.QUERY_DEVICE, IntentType.UPDATE_DEVICE]:
                for entity_kw in self._entity_keywords['device']:
                    if entity_kw in input_text:
                        score += 1
            
            if intent in [IntentType.CREATE_POINT, IntentType.DELETE_POINT,
                         IntentType.UPDATE_POINT, IntentType.QUERY_POINT]:
                for entity_kw in self._entity_keywords['point']:
                    if entity_kw in input_text:
                        score += 1
            
            if score > 0:
                scores[intent] = score
        
        if not scores:
            return IntentType.UNKNOWN, 0.0
        
        # 找到最高分的意图
        max_score = max(scores.values())
        best_intent = max(scores, key=scores.get)
        
        # 计算置信度
        confidence = min(max_score / 5, 1.0)
        
        return best_intent, confidence
    
    def _extract_entities(self, input_text: str, intent: IntentType, 
                         context: Optional[Dict] = None) -> Dict[str, Any]:
        """
        从输入文本中提取实体
        
        Args:
            input_text: 用户输入的文本
            intent: 已识别的意图
            context: 对话上下文
            
        Returns:
            提取的实体字典
        """
        entities: Dict[str, Any] = {}
        
        # 提取数字（用于数量）
        numbers = re.findall(r'(\d+)', input_text)
        if numbers:
            entities['count'] = int(numbers[0])
        
        # 提取设备名称（支持多种格式）
        device_name = self._extract_device_name(input_text)
        if device_name:
            entities['device_name'] = device_name
        
        # 提取测点名称
        point_name = self._extract_point_name(input_text)
        if point_name:
            entities['point_name'] = point_name
        
        # 提取测点值
        point_value = self._extract_point_value(input_text)
        if point_value is not None:
            entities['point_value'] = point_value
        
        # 提取新设备名称（用于重命名）
        new_name = self._extract_new_name(input_text)
        if new_name:
            entities['new_device_name'] = new_name
        
        # 使用上下文补全实体
        if context:
            if 'device_name' not in entities and 'last_device' in context:
                entities['device_name'] = context['last_device']
        
        return entities
    
    def _extract_device_name(self, input_text: str) -> Optional[str]:
        """提取设备名称"""
        # 模式1: 设备名称在"设备"关键词后面
        pattern1 = r'设备[\s:：]*([a-zA-Z0-9_]+)'
        match = re.search(pattern1, input_text)
        if match:
            return match.group(1)
        
        # 模式2: 直接匹配字母数字下划线组合（可能是设备名）
        pattern2 = r'([a-zA-Z][a-zA-Z0-9_]*)'
        matches = re.findall(pattern2, input_text)
        for match in matches:
            if len(match) >= 2 and match.lower() not in ['device', 'point']:
                return match
        
        return None
    
    def _extract_point_name(self, input_text: str) -> Optional[str]:
        """提取测点名称"""
        # 模式1: 测点名称在"测点"关键词后面
        pattern1 = r'测点[\s:：]*([a-zA-Z0-9_]+)'
        match = re.search(pattern1, input_text)
        if match:
            return match.group(1)
        
        # 模式2: 在设置/更新场景中提取名称
        pattern2 = r'(?:设置|更新|修改)[\s:：]*([a-zA-Z0-9_]+)[\s=]*'
        match = re.search(pattern2, input_text)
        if match:
            return match.group(1)
        
        return None
    
    def _extract_point_value(self, input_text: str) -> Optional[Any]:
        """提取测点值"""
        # 模式1: key=value 格式
        pattern1 = r'([a-zA-Z0-9_]+)\s*=\s*([^,\s]+)'
        match = re.search(pattern1, input_text)
        if match:
            try:
                return int(match.group(2))
            except ValueError:
                try:
                    return float(match.group(2))
                except ValueError:
                    return match.group(2)
        
        # 模式2: "值为XXX" 格式
        pattern2 = r'值[\s:：]*([\d.]+)'
        match = re.search(pattern2, input_text)
        if match:
            try:
                return int(match.group(1))
            except ValueError:
                return float(match.group(1))
        
        return None
    
    def _extract_new_name(self, input_text: str) -> Optional[str]:
        """提取新名称（用于重命名）"""
        # 模式: "为XXX" 或 "改为XXX"
        pattern = r'(?:为|改为)\s*([a-zA-Z0-9_]+)'
        match = re.search(pattern, input_text)
        if match:
            return match.group(1)
        
        return None
    
    def is_device_intent(self, input_text: str) -> bool:
        """
        判断是否为设备相关意图
        
        Args:
            input_text: 用户输入的文本
            
        Returns:
            是否为设备相关意图
        """
        parsed = self.recognize(input_text)
        return parsed['intent'] != IntentType.UNKNOWN and parsed['confidence'] >= 0.3


# 创建单例实例
intent_recognizer = IntentRecognizer()
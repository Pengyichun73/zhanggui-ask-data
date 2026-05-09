# -*- coding: utf-8 -*-
"""
处理器模块

负责处理和执行命令。
"""

from smart_customer_ai.dialogue_understanding.processor.command_processor import (
    CommandProcessor,
    ProcessorConfig,
    ProcessResult,
)

__all__ = [
    "CommandProcessor",
    "ProcessorConfig",
    "ProcessResult",
]

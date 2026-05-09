# -*- coding: utf-8 -*-
"""
smart_customer_ai API模块

提供基于FastAPI的Web服务接口。
"""

from smart_customer_ai.api.server import SmartCostomerServer, create_app

__all__ = [
    "SmartCostomerServer",
    "create_app",
]

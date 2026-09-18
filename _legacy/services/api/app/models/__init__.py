"""所有 ORM 模型统一导出，确保 Base.metadata 能发现全部表"""
from app.models.audit import AuditLog
from app.models.kpi import KpiSnapshot
from app.models.material import MaterialBoard, MaterialFile
from app.models.survey import SurveySubmission
from app.models.system import SystemGroup, SystemItem
from app.models.task import Task

__all__ = [
    "SystemGroup",
    "SystemItem",
    "Task",
    "KpiSnapshot",
    "SurveySubmission",
    "AuditLog",
    "MaterialFile",
    "MaterialBoard",
]

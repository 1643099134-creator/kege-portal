"""资料看板库：文件与看板模型（文件落磁盘，元数据入库）"""
from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, Integer, String

from app.database import Base


class MaterialFile(Base):
    __tablename__ = "material_file"

    id = Column(String(40), primary_key=True)          # 服务器生成 uuid
    name = Column(String(255), nullable=False)         # 文件名（含扩展名）
    ext = Column(String(16), default="")
    kind = Column(String(16), default="other")         # pdf/ppt/excel/word/html/image/other
    size = Column(Integer, default=0)                  # 字节
    category = Column(String(32), default="其他")
    stored_name = Column(String(160), nullable=False)  # 磁盘文件名
    created_at = Column(DateTime, default=datetime.utcnow)


class MaterialBoard(Base):
    __tablename__ = "material_board"

    id = Column(String(40), primary_key=True)
    name = Column(String(128), nullable=False)
    client = Column(String(128), default="")
    note = Column(String(255), default="")
    material_ids = Column(JSON, default=list)          # 关联 MaterialFile.id
    created_at = Column(DateTime, default=datetime.utcnow)

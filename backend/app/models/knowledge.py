import uuid
from datetime import date
from typing import TYPE_CHECKING, Any

from sqlalchemy import Date, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.config import get_settings
from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

_settings = get_settings()

if _settings.enable_pgvector:
    from pgvector.sqlalchemy import Vector

    EmbeddingColumnType: Any = Vector(1536)
else:
    # Portable JSON array fallback so schema setup works even before pgvector is installed
    EmbeddingColumnType = JSON

if TYPE_CHECKING:
    pass


class KnowledgeDocument(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = 'knowledge_documents'

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    file_reference: Mapped[str | None] = mapped_column(String(500), nullable=True)
    publisher: Mapped[str | None] = mapped_column(String(160), nullable=True)
    publication_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    document_type: Mapped[str] = mapped_column(String(64), nullable=False, default='paper')
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    chunks: Mapped[list['DocumentChunk']] = relationship(
        back_populates='document',
        cascade='all, delete-orphan',
    )

    __table_args__ = (
        Index('ix_knowledge_documents_type', 'document_type'),
    )


class DocumentChunk(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = 'document_chunks'

    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey('knowledge_documents.id', ondelete='CASCADE'),
        nullable=False,
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[Any | None] = mapped_column(EmbeddingColumnType, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    document: Mapped['KnowledgeDocument'] = relationship(back_populates='chunks')

    __table_args__ = (
        UniqueConstraint('document_id', 'chunk_index', name='uq_document_chunks_doc_idx'),
        Index('ix_document_chunks_document_id', 'document_id'),
    )

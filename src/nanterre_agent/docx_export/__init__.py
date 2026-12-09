"""Générateurs de documents Word (.docx) pour toutes les sorties de l'agent."""

from .assignments import export_assignments_docx
from .calendar_doc import export_calendar_docx
from .custom_doc import export_custom_report_docx
from .documents_doc import export_documents_docx

__all__ = [
    "export_assignments_docx",
    "export_calendar_docx",
    "export_custom_report_docx",
    "export_documents_docx",
]

"""Fraud investigation agent: turns a fraud alert into an evidence-backed case file."""

from .agent import Case, Evidence, FraudInvestigator
from .tools import InvestigationTools

__all__ = ["Case", "Evidence", "FraudInvestigator", "InvestigationTools"]
__version__ = "0.1.0"

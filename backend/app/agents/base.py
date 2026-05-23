"""
BaseAgent — abstract foundation for all pipeline agents.

Agents are stateless. Each call to run() is independent; no mutable
instance state should be used. The class exists purely to provide a
consistent logger and a documented contract.
"""

import logging
from abc import ABC, abstractmethod


class BaseAgent(ABC):
    """
    Abstract base for all Text-to-SQL pipeline agents.

    Subclasses must implement:
        name    — human-readable identifier used in logs and traces
        run()   — execute the agent's single responsibility
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable agent name (used in logs and pipeline traces)."""

    @property
    def logger(self) -> logging.Logger:
        return logging.getLogger(f"parseqri.agent.{self.name}")

    def log_start(self, detail: str = "") -> None:
        msg = f"[{self.name}] starting"
        if detail:
            msg += f" — {detail}"
        self.logger.debug(msg)

    def log_done(self, detail: str = "") -> None:
        msg = f"[{self.name}] done"
        if detail:
            msg += f" — {detail}"
        self.logger.debug(msg)

    def log_warn(self, detail: str) -> None:
        self.logger.warning(f"[{self.name}] {detail}")

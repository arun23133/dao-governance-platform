import os
from dataclasses import dataclass

from .validation import require_number


@dataclass(frozen=True)
class Config:
    host: str = "127.0.0.1"
    port: int = 8772
    data_path: str = "data/dao.json"
    max_body_bytes: int = 262144
    # Initial DAO parameters. These live in persisted state after first run
    # and can later be changed by passed parameter-change proposals.
    quorum_pct: float = 20.0               # % of snapshot power that must vote
    approval_threshold_pct: float = 50.0   # for/(for+against) must exceed this
    voting_period_hours: float = 72.0
    timelock_hours: float = 48.0           # delay between queue and execution
    execution_grace_hours: float = 24 * 14  # queued proposals expire after this
    proposal_threshold_tokens: float = 100.0  # voting power needed to propose
    max_treasury_deposit: float = 1000000.0

    def __post_init__(self):
        if not isinstance(self.host, str) or not self.host.strip():
            raise ValueError("host must be a non-empty string")
        if isinstance(self.port, bool) or not isinstance(self.port, int) \
                or not 0 <= self.port <= 65535:
            raise ValueError("port must be between 0 and 65535")
        if not isinstance(self.data_path, str) or not self.data_path.strip():
            raise ValueError("data_path must be a non-empty string")
        if isinstance(self.max_body_bytes, bool) \
                or not isinstance(self.max_body_bytes, int) \
                or self.max_body_bytes <= 0:
            raise ValueError("max_body_bytes must be a positive integer")
        try:
            require_number(self.quorum_pct, "quorum_pct",
                           minimum=0, maximum=100, exclusive_minimum=True)
            require_number(self.approval_threshold_pct,
                           "approval_threshold_pct", minimum=0, maximum=100,
                           exclusive_minimum=True)
            require_number(self.voting_period_hours, "voting_period_hours",
                           minimum=0, maximum=24 * 30,
                           exclusive_minimum=True)
            require_number(self.timelock_hours, "timelock_hours",
                           minimum=0, maximum=24 * 30)
            require_number(self.execution_grace_hours,
                           "execution_grace_hours", minimum=0,
                           exclusive_minimum=True)
            require_number(self.proposal_threshold_tokens,
                           "proposal_threshold_tokens", minimum=0)
            require_number(self.max_treasury_deposit, "max_treasury_deposit",
                           minimum=0, exclusive_minimum=True)
        except Exception as exc:
            raise ValueError(str(exc)) from exc

    def initial_parameters(self):
        return {
            "quorum_pct": self.quorum_pct,
            "approval_threshold_pct": self.approval_threshold_pct,
            "voting_period_hours": self.voting_period_hours,
            "timelock_hours": self.timelock_hours,
            "proposal_threshold_tokens": self.proposal_threshold_tokens,
        }

    @classmethod
    def from_env(cls):
        def env_int(name, default):
            raw = os.getenv(name)
            if raw is None:
                return default
            try:
                return int(raw)
            except ValueError as exc:
                raise ValueError(f"{name} must be an integer, got {raw!r}") from exc

        return cls(
            host=os.getenv("DAO_HOST", "127.0.0.1"),
            port=env_int("DAO_PORT", 8772),
            data_path=os.getenv("DAO_DATA", "data/dao.json"),
        )

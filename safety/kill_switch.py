from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class KillSwitchRegistry:
    """Global and per-run emergency stop controller."""

    global_active: bool = False
    global_reason: str = ""
    run_switches: dict[str, str] = field(default_factory=dict)

    def set_global(self, active: bool, reason: str = "") -> None:
        self.global_active = active
        self.global_reason = reason if active else ""

    def set_run(self, run_id: str, active: bool, reason: str = "") -> None:
        if active:
            self.run_switches[run_id] = reason or "Operator aborted run"
        else:
            self.run_switches.pop(run_id, None)

    def is_killed(self, run_id: str) -> tuple[bool, str]:
        if self.global_active:
            return True, self.global_reason or "Global kill switch active"
        if run_id in self.run_switches:
            return True, self.run_switches[run_id]
        return False, ""

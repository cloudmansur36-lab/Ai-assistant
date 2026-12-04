"""Voice session state machine.

States and legal transitions are explicit so that:
  * a take-over cannot be reported before the provider confirms it,
  * audio can never be sent after a session ended, and
  * duplicate control messages cannot move a session backwards.
"""
from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import datetime, timezone


class SessionState(str, enum.Enum):
    CREATED = "created"
    CONNECTING = "connecting"
    ACTIVE = "active"
    AI_STOPPED = "ai_stopped"
    TRANSFERRING = "transferring"
    TRANSFERRED = "transferred"
    ENDED = "ended"
    FAILED = "failed"


TRANSITIONS: dict[SessionState, set[SessionState]] = {
    SessionState.CREATED: {SessionState.CONNECTING, SessionState.FAILED, SessionState.ENDED},
    SessionState.CONNECTING: {SessionState.ACTIVE, SessionState.FAILED, SessionState.ENDED},
    SessionState.ACTIVE: {
        SessionState.AI_STOPPED,
        SessionState.TRANSFERRING,
        SessionState.ENDED,
        SessionState.FAILED,
    },
    SessionState.AI_STOPPED: {SessionState.ACTIVE, SessionState.TRANSFERRING, SessionState.ENDED},
    SessionState.TRANSFERRING: {SessionState.TRANSFERRED, SessionState.ACTIVE, SessionState.FAILED},
    SessionState.TRANSFERRED: {SessionState.ENDED},
    SessionState.ENDED: set(),
    SessionState.FAILED: {SessionState.ENDED},
}


class InvalidTransition(Exception):
    pass


def now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class CallSession:
    call_id: str
    provider: str
    state: SessionState = SessionState.CREATED
    started_at: datetime = field(default_factory=now)
    ended_at: datetime | None = None
    language: str | None = None
    segments_written: int = 0
    audio_in_frames: int = 0
    audio_out_frames: int = 0
    ai_seconds: float = 0.0
    takeover_method: str | None = None
    last_error: str | None = None
    history: list[str] = field(default_factory=list)

    def transition(self, new_state: SessionState) -> None:
        if new_state == self.state:
            return
        if new_state not in TRANSITIONS.get(self.state, set()):
            raise InvalidTransition(f"{self.state.value} -> {new_state.value} is not allowed")
        self.history.append(f"{self.state.value}->{new_state.value}")
        self.state = new_state
        if new_state in {SessionState.ENDED, SessionState.FAILED}:
            self.ended_at = now()

    @property
    def duration_seconds(self) -> float:
        end = self.ended_at or now()
        return max(0.0, (end - self.started_at).total_seconds())

    @property
    def accepts_audio(self) -> bool:
        """Caller audio may keep flowing while a transfer is being set up."""
        return self.state in {SessionState.ACTIVE, SessionState.AI_STOPPED}

    @property
    def accepts_ai_audio(self) -> bool:
        """AI output is only allowed while the AI owns the conversation."""
        return self.state is SessionState.ACTIVE

    def snapshot(self) -> dict:
        return {
            "call_id": self.call_id,
            "provider": self.provider,
            "state": self.state.value,
            "language": self.language,
            "duration_seconds": round(self.duration_seconds, 2),
            "ai_seconds": round(self.ai_seconds, 2),
            "segments_written": self.segments_written,
            "audio_in_frames": self.audio_in_frames,
            "audio_out_frames": self.audio_out_frames,
            "takeover_method": self.takeover_method,
            "last_error": self.last_error,
        }

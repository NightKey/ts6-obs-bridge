from enum import Enum
from typing import Any


class UserStatus(Enum):
    Quiet = "quiet"
    StartSpeaking = "startSpeaking"
    Speaking = "speaking"
    StopSpeaking = "stopSpeaking"
    Muted = "muted"
    Blinking = "blinking"
    Left = "left"

    def __eq__(self, other: Any) -> bool:
        if not isinstance(other, UserStatus): return False
        return self.name == other.name

    def __ne__(self, other: Any):
        return not self == other

    def __hash__(self):
        return hash(self.name)

    @staticmethod
    def from_string(string: str) -> 'UserStatus':
        if string == "quiet": return UserStatus.Quiet
        if string == "startSpeaking": return UserStatus.StartSpeaking
        if string == "speaking": return UserStatus.Speaking
        if string == "stopSpeaking": return UserStatus.StopSpeaking
        if string == "muted": return UserStatus.Muted
        if string == "left": return UserStatus.Left
        if string == "blinking": return UserStatus.Blinking
        raise NotImplementedError

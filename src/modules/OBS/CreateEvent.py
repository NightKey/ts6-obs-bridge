from dataclasses import dataclass
from threading import Event

@dataclass
class CreateEvent:
    marker: Event = Event()
    __user_name__: str | None = None
    last_thrown: Exception | None = None

    @property
    def is_set(self) -> bool:
        return self.marker.is_set()

    @property
    def target_user(self) -> str:
        if self.__user_name__ is None:
            raise ValueError("User name not set")
        return self.__user_name__

    def set(self, user_name: str) -> None:
        self.__user_name__ = user_name
        self.marker.set()

    def __clear(self) -> None:
        self.__user_name__ = None

    def clear(self) -> None:
        self.__clear()
        self.last_thrown = None
        self.marker.clear()

    def fail(self, exception: Exception) -> None:
        self.__clear()
        self.last_thrown = exception
        self.marker.clear()
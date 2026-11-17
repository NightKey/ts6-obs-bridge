from dataclasses import dataclass
from threading import Event

@dataclass
class CopyEvent:
    marker: Event = Event()
    __target_user__: str | None = None
    __new_group__: str | None = None
    last_result: bool = False
    last_thrown: Exception | None = None

    @property
    def is_set(self) -> bool:
        return self.marker.is_set()

    @property
    def target_user(self) -> str:
        if self.__target_user__ is None:
            raise ValueError("Target user not set")
        return self.__target_user__

    @property
    def new_group(self) -> str:
        if self.__new_group__ is None:
            raise ValueError("New name not set")
        return self.__new_group__

    def set(self, target_user: str, new_name: str) -> None:
        self.__target_user__ = target_user
        self.__new_group__ = new_name
        self.marker.set()

    def __clear(self, result: bool) -> None:
        self.__target_user__ = None
        self.__new_group__ = None
        self.last_result = result

    def clear(self, result: bool) -> None:
        self.__clear(result)
        self.last_thrown = None
        self.marker.clear()

    def fail(self, exception: Exception) -> None:
        self.__clear(False)
        self.last_thrown = exception
        self.marker.clear()
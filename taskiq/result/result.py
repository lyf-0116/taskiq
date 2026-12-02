import builtins
import json
import pickle
import sys
from typing import Any, Generic, TypeVar

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from taskiq.serialization import exception_to_python, prepare_exception

if sys.version_info >= (3, 11):
    from typing import Self
else:
    from typing_extensions import Self

_ReturnType = TypeVar("_ReturnType")


class TaskiqResult(BaseModel, Generic[_ReturnType]):
    """Result of a remote task invocation."""

    is_err: bool
    # Log is a deprecated field. It would be removed in future releases of not,
    # if we find a way to capture logs in async environment.
    log: str | None = None
    return_value: _ReturnType
    queue_time: float = 0.0
    execution_time: float
    labels: dict[str, Any] = Field(default_factory=dict)

    error: BaseException | None = None

    is_expired: bool = False
    is_abandoned: bool = False
    is_timeout: bool = False
    is_retry: bool = False
    is_final: bool = True
    save_result: bool = Field(default=True, exclude=True)
    ack_result: bool = Field(default=True, exclude=True)

    model_config = ConfigDict(arbitrary_types_allowed=True)

    @field_serializer("error")
    def serialize_error(self, value: BaseException) -> Any:
        """
        Serialize error field.

        :returns: Any
        :param value: exception to serialize.
        """
        if value:
            return prepare_exception(value, json)

        return None

    def raise_for_error(self) -> "Self":
        """Raise exception if `error`.

        :raises error: task execution exception
        :returns: TaskiqResult
        """
        if self.error is not None:
            raise self.error
        return self

    def __getstate__(self) -> dict[Any, Any]:
        dict = super().__getstate__()
        vals: builtins.dict[str, Any] = dict["__dict__"]

        if "error" in vals and vals["error"] is not None:
            vals["error"] = prepare_exception(
                vals["error"],
                pickle,
            )

        return dict

    @field_validator("error", mode="before")
    @classmethod
    def _validate_error(cls, value: Any) -> BaseException | None:
        return exception_to_python(value)

    @model_validator(mode="after")
    def _sync_timeout_flag(self) -> "Self":
        """Keep the aggregate timeout flag consistent with its causes."""
        if (self.is_expired or self.is_abandoned) and not self.is_timeout:
            self.is_timeout = True
        return self

    @property
    def queued_time(self) -> float:
        """Alias for the time spent waiting before execution started."""
        return self.queue_time

    @property
    def timed_out(self) -> bool:
        """Alias for the aggregate timeout state."""
        return self.is_timeout

    @property
    def is_timed_out(self) -> bool:
        """Alias for the aggregate timeout state."""
        return self.is_timeout

    @property
    def expired(self) -> bool:
        """Alias for the expired-before-start state."""
        return self.is_expired

    @property
    def abandoned(self) -> bool:
        """Alias for the abandoned-while-running state."""
        return self.is_abandoned

import uuid
from unittest.mock import AsyncMock

import pytest

from taskiq.exceptions import TaskiqAbandonedError, TaskiqExpiredError
from taskiq.formatters.json_formatter import JSONFormatter
from taskiq.message import TaskiqMessage
from taskiq.middlewares.simple_retry_middleware import SimpleRetryMiddleware
from taskiq.result import TaskiqResult


@pytest.fixture
def broker() -> AsyncMock:
    mocked_broker = AsyncMock()
    mocked_broker.id_generator = lambda: uuid.uuid4().hex
    mocked_broker.formatter = JSONFormatter()
    mocked_broker.find_task = lambda task_name: None
    return mocked_broker


async def test_successful_retry(broker: AsyncMock) -> None:
    middleware = SimpleRetryMiddleware()
    middleware.set_broker(broker)
    await middleware.on_error(
        TaskiqMessage(
            task_id="test_id",
            task_name="meme",
            labels={
                "retry_on_error": "True",
            },
            args=[],
            kwargs={},
        ),
        TaskiqResult(is_err=True, return_value=None, execution_time=0.0),
        Exception(),
    )
    resend: TaskiqMessage = broker.kick.await_args.args[0]
    assert resend.task_name == "meme"
    assert resend.labels["_retries"] == "1"


async def test_no_retry(broker: AsyncMock) -> None:
    middleware = SimpleRetryMiddleware()
    middleware.set_broker(broker)
    await middleware.on_error(
        TaskiqMessage(
            task_id="test_id",
            task_name="meme",
            labels={},
            args=[],
            kwargs={},
        ),
        TaskiqResult(is_err=True, return_value=None, execution_time=0.0),
        Exception(),
    )
    broker.kick.assert_not_called()


async def test_max_retries(broker: AsyncMock) -> None:
    middleware = SimpleRetryMiddleware(default_retry_count=3)
    middleware.set_broker(broker)
    await middleware.on_error(
        TaskiqMessage(
            task_id="test_id",
            task_name="meme",
            labels={
                "retry_on_error": "True",
                "_retries": "2",
            },
            args=[],
            kwargs={},
        ),
        TaskiqResult(is_err=True, return_value=None, execution_time=0.0),
        Exception(),
    )
    broker.kick.assert_not_called()


async def test_expired_retry_uses_separate_counter(broker: AsyncMock) -> None:
    """Expiry before execution is counted apart from runtime failures."""
    middleware = SimpleRetryMiddleware()
    middleware.set_broker(broker)
    result = TaskiqResult(is_err=False, return_value=None, execution_time=0.0)

    await middleware.on_error(
        TaskiqMessage(
            task_id="test_id",
            task_name="meme",
            labels={
                "retry_on_error": "True",
                "_retries": "2",
            },
            args=[],
            kwargs={},
        ),
        result,
        TaskiqExpiredError(timeout=0.3),
    )

    resend: TaskiqMessage = broker.kick.await_args.args[0]
    assert resend.labels["_expired_retries"] == "1"
    assert resend.labels["_timeout_retries"] == "1"
    assert resend.labels["_timeouts"] == "1"
    assert resend.labels["_retries"] == "2"
    assert result.is_retry


async def test_abandoned_task_is_not_retried(broker: AsyncMock) -> None:
    """A task abandoned mid-run must not be redelivered."""
    middleware = SimpleRetryMiddleware()
    middleware.set_broker(broker)
    result = TaskiqResult(is_err=False, return_value=None, execution_time=0.0)

    await middleware.on_error(
        TaskiqMessage(
            task_id="test_id",
            task_name="meme",
            labels={"retry_on_error": "True"},
            args=[],
            kwargs={},
        ),
        result,
        TaskiqAbandonedError(timeout=0.3),
    )

    broker.kick.assert_not_called()
    assert not result.save_result
    assert not result.ack_result
    assert result.is_final

"""The only place that talks to OpenAI.

Every call asks for a Pydantic model, so the answer is always structured data and
never free text. Tokens are counted per model so each run can show its cost.
"""

from __future__ import annotations

import threading
from typing import TypeVar

import openai
from pydantic import BaseModel, ValidationError

from .stopping import StopSign

T = TypeVar("T", bound=BaseModel)
MAX_PARALLEL_CALLS = 8


class LLMError(Exception):
    """One answer could not be obtained. The message is written for the person using the app."""


class LLM:
    def __init__(
        self,
        api_key: str,
        fast_model: str,
        lead_model: str,
        reasoning_effort: str | None = None,
        client: openai.OpenAI | None = None,
    ):
        self.fast_model, self.lead_model = fast_model, lead_model
        self.stop = StopSign()  # replaced by the run's own stop sign
        self._effort = reasoning_effort
        self._client = client or openai.OpenAI(api_key=api_key, timeout=180.0, max_retries=6)
        self._slots = threading.BoundedSemaphore(MAX_PARALLEL_CALLS)
        self._lock = threading.Lock()
        self.usage: dict[str, dict[str, int]] = {}
        self.stopped_because: str | None = None  # set when no further call can succeed

    @property
    def usable(self) -> bool:
        return self.stopped_because is None

    def ask(self, schema: type[T], instructions: str, content: str, lead: bool = False) -> T:
        if self.stopped_because:
            raise LLMError(self.stopped_because)
        model = self.lead_model if lead else self.fast_model
        options = {"reasoning": {"effort": self._effort}} if self._effort else {}
        with self._slots:
            self.stop.check()
            try:
                response = self._client.responses.parse(
                    model=model,
                    instructions=instructions,
                    input=content,
                    text_format=schema,
                    store=False,  # do not keep the request at OpenAI
                    **options,
                )
            except (openai.AuthenticationError, openai.PermissionDeniedError) as error:
                raise self._stop("OpenAI refused the key. Enter it again (OPENAI_API_KEY).") from error
            except openai.NotFoundError as error:
                raise self._stop(f"This OpenAI key cannot use the model {model!r}. Choose another one.") from error
            except openai.RateLimitError as error:
                if getattr(error, "code", None) == "insufficient_quota":
                    raise self._stop("The OpenAI account has no credit left.") from error
                raise LLMError("OpenAI is limiting requests right now.") from error
            except openai.BadRequestError as error:
                raise LLMError(f"OpenAI rejected the request: {error.message}") from error
            except openai.APIConnectionError as error:
                raise LLMError("OpenAI could not be reached.") from error
            except openai.APIError as error:
                raise LLMError(f"OpenAI had a problem ({type(error).__name__}).") from error
            except ValidationError as error:
                raise LLMError("The AI model's answer was cut off or not in the expected format.") from error
        self._count(model, response.usage)
        if response.output_parsed is None:
            raise LLMError("The AI model gave no usable answer for this item.")
        return response.output_parsed

    def _stop(self, reason: str) -> LLMError:
        self.stopped_because = reason
        return LLMError(reason)

    def _count(self, model: str, usage) -> None:
        if usage is None:
            return
        with self._lock:
            totals = self.usage.setdefault(model, {"input": 0, "output": 0, "calls": 0})
            totals["input"] += usage.input_tokens
            totals["output"] += usage.output_tokens
            totals["calls"] += 1

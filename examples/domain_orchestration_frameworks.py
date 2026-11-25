"""Research-only typed interpretation and reference-only manager-review coordination."""

from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache
import os
from pathlib import Path
import re
from typing import Callable, Protocol, TypedDict

from pydantic import BaseModel


Transport = Callable[[str, dict], dict]
REFERENCE = re.compile(r"[a-f0-9]{32,64}\Z")
FINGERPRINT = re.compile(r"[a-f0-9]{64}\Z")


class InterpretationRejected(ValueError):
    """A shared output validator rejected a single model response."""


class ReviewConflict(ValueError):
    """A manager decision is missing, stale, cancelled or mismatched."""


def quiet_frameworks():
    # Only experimental entry points invoke this. No policy or environment change reaches production.
    os.environ.update(
        LANGSMITH_TRACING="false",
        LANGSMITH_TRACING_V2="false",
        LANGCHAIN_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
        LANGSMITH_TELEMETRY_ENABLED="false",
        LANGGRAPH_TELEMETRY_ENABLED="false",
        LOGFIRE_SEND_TO_LOGFIRE="false",
        OTEL_SDK_DISABLED="true",
        PYDANTIC_AI_NO_BANNER="1",
    )


def pydanticai(prompt: str, output_type: type[BaseModel], transport: Transport) -> BaseModel:
    quiet_frameworks()
    from pydantic_ai import Agent, ToolOutput
    from pydantic_ai.exceptions import UnexpectedModelBehavior, UsageLimitExceeded
    from pydantic_ai.messages import ModelResponse, ToolCallPart, UserPromptPart
    from pydantic_ai.models.function import FunctionModel
    from pydantic_ai.usage import UsageLimits

    schema = output_type.model_json_schema()

    def propose(messages, info):
        parts = [part for message in messages for part in message.parts]
        if len(parts) != 1 or not isinstance(parts[0], UserPromptPart) or parts[0].content != prompt:
            raise RuntimeError("The experimental framework changed the matched prompt.")
        if len(info.output_tools) != 1 or info.function_tools:
            raise RuntimeError("Only one typed output and no executable tools are allowed.")
        raw = transport(parts[0].content, schema)
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, raw)], model_name="local-matched-transport")

    Agent.instrument_all(False)
    agent = Agent(FunctionModel(propose, model_name="local-matched-transport"),
                  output_type=ToolOutput(output_type, name="propose"), retries=0)
    try:
        return agent.run_sync(prompt, usage_limits=UsageLimits(request_limit=1, tool_calls_limit=0)).output
    except (UnexpectedModelBehavior, UsageLimitExceeded) as error:
        raise InterpretationRejected("The typed output was rejected after the single allowed request.") from error


@dataclass(frozen=True)
class InterpretationContext:
    prompt: str
    schema: type[BaseModel]
    transport: Transport


class InterpretationState(TypedDict, total=False):
    proposal: dict


@cache
def interpretation_graph():
    quiet_frameworks()
    from langgraph.graph import END, START, StateGraph
    from langgraph.runtime import Runtime

    def propose(_state: InterpretationState, runtime: Runtime[InterpretationContext]) -> dict:
        config = runtime.context
        result = pydanticai(config.prompt, config.schema, config.transport)
        return {"proposal": result.model_dump(mode="python")}

    return (StateGraph(InterpretationState, context_schema=InterpretationContext)
            .add_node("structured_interpretation", propose)
            .add_edge(START, "structured_interpretation")
            .add_edge("structured_interpretation", END)
            .compile())


def interpret(arm: str, prompt: str, output_type: type[BaseModel], transport: Transport) -> BaseModel:
    """Invoke exactly the same one-shot prompt and native output schema in arms B, C and D."""
    from pydantic import ValidationError

    try:
        if arm == "B":
            return output_type.model_validate(transport(prompt, output_type.model_json_schema()))
        if arm == "C":
            return pydanticai(prompt, output_type, transport)
        if arm == "D":
            quiet_frameworks()
            from langsmith import tracing_context

            with tracing_context(enabled=False):
                values = interpretation_graph().invoke(
                    {}, context=InterpretationContext(prompt, output_type, transport),
                    config={"recursion_limit": 4},
                )
            return output_type.model_validate(values["proposal"])
    except ValidationError as error:
        raise InterpretationRejected("The shared typed output did not validate.") from error
    raise ValueError("Choose experimental arm B, C or D.")


@dataclass(frozen=True)
class ReviewRecord:
    fingerprint: str
    receipt_ref: str | None = None

    def __post_init__(self):
        if not FINGERPRINT.fullmatch(self.fingerprint) or (
            self.receipt_ref is not None and not REFERENCE.fullmatch(self.receipt_ref)
        ):
            raise ValueError("The application returned an invalid review reference.")


class ReviewAuthority(Protocol):
    """A read must check current access. Applying must atomically revalidate and be idempotent."""

    def read(self, actor: str, review_ref: str) -> ReviewRecord: ...

    def apply_if_current(self, actor: str, review_ref: str, fingerprint: str) -> str: ...


@dataclass(frozen=True)
class ReviewRuntime:
    actor: str


class ReviewState(TypedDict, total=False):
    review_ref: str
    fingerprint: str
    decision: str
    receipt_ref: str
    status: str


@dataclass(frozen=True)
class WorkflowOutcome:
    status: str
    review_ref: str
    receipt_ref: str | None


class Workflow:
    """Pause on a reviewed application reference. The app owns permissions, guards and effects."""

    def __init__(self, checkpointer, authority: ReviewAuthority):
        quiet_frameworks()
        from langgraph.graph import END, START, StateGraph
        from langgraph.runtime import Runtime
        from langgraph.types import interrupt

        self.authority = authority

        def manager_review(state: ReviewState) -> dict:
            decision = interrupt({"review_ref": state["review_ref"], "fingerprint": state["fingerprint"]})
            if decision not in ("approve", "cancel"):
                raise ReviewConflict("Use an explicit manager action.")
            return {"decision": decision}

        def dispatch(state: ReviewState, runtime: Runtime[ReviewRuntime]) -> dict:
            if state["decision"] == "cancel":
                return {"status": "cancelled"}
            actor = runtime.context.actor
            review_ref, fingerprint = state["review_ref"], state["fingerprint"]
            record = self.authority.read(actor, review_ref)
            if record.fingerprint != fingerprint:
                raise ReviewConflict("The review changed. A new manager review is required.")
            receipt = record.receipt_ref or self.authority.apply_if_current(actor, review_ref, fingerprint)
            if not REFERENCE.fullmatch(receipt):
                raise ValueError("The application returned an invalid result identifier.")
            return {"receipt_ref": receipt, "status": "applied"}

        self.graph = (StateGraph(ReviewState, context_schema=ReviewRuntime)
                      .add_node("manager_review", manager_review)
                      .add_node("authorized_application_dispatch", dispatch)
                      .add_edge(START, "manager_review")
                      .add_edge("manager_review", "authorized_application_dispatch")
                      .add_edge("authorized_application_dispatch", END)
                      .compile(checkpointer=checkpointer))

    @classmethod
    @contextmanager
    def local(cls, path: Path, authority: ReviewAuthority):
        quiet_frameworks()
        from langgraph.checkpoint.sqlite import SqliteSaver

        with SqliteSaver.from_conn_string(str(path)) as checkpointer:
            yield cls(checkpointer, authority)

    @staticmethod
    def _config(thread: str) -> dict:
        if not REFERENCE.fullmatch(thread):
            raise ValueError("Use an opaque experimental thread identifier.")
        return {"configurable": {"thread_id": thread}, "recursion_limit": 6}

    @staticmethod
    def _outcome(values: ReviewState) -> WorkflowOutcome:
        return WorkflowOutcome(values.get("status", "pending_review"), values["review_ref"], values.get("receipt_ref"))

    def start(self, *, thread: str, actor: str, review_ref: str) -> WorkflowOutcome:
        from langsmith import tracing_context

        if not REFERENCE.fullmatch(review_ref):
            raise ValueError("Use an opaque application review identifier.")
        config = self._config(thread)
        with tracing_context(enabled=False):
            record = self.authority.read(actor, review_ref)
            previous = self.graph.get_state(config).values
            if previous:
                if previous["review_ref"] != review_ref or previous["fingerprint"] != record.fingerprint:
                    raise ReviewConflict("This thread is bound to a different review.")
                if previous.get("status") == "applied" and previous.get("receipt_ref") != record.receipt_ref:
                    raise ReviewConflict("The checkpoint result is no longer current in the application.")
                if record.receipt_ref is not None:
                    return WorkflowOutcome("applied", review_ref, record.receipt_ref)
                return self._outcome(previous)
            if record.receipt_ref is not None:
                return WorkflowOutcome("applied", review_ref, record.receipt_ref)
            values = self.graph.invoke({"review_ref": review_ref, "fingerprint": record.fingerprint},
                                       config, context=ReviewRuntime(actor), durability="sync")
            return self._outcome(values)

    def decide(self, *, thread: str, actor: str, decision: str, fingerprint: str) -> WorkflowOutcome:
        from langgraph.types import Command
        from langsmith import tracing_context

        if decision not in ("approve", "cancel"):
            raise ReviewConflict("Use an explicit manager action.")
        config = self._config(thread)
        with tracing_context(enabled=False):
            state = self.graph.get_state(config)
            if not state.values:
                raise ReviewConflict("Open a review before entering a manager decision.")
            values = state.values
            record = self.authority.read(actor, values["review_ref"])
            if fingerprint != values["fingerprint"] or record.fingerprint != fingerprint:
                raise ReviewConflict("The decision does not match the current review.")
            if record.receipt_ref is not None and decision == "cancel":
                raise ReviewConflict("The application already recorded approval.")
            if values.get("status") == "cancelled" and decision == "approve":
                raise ReviewConflict("Open a new review after cancelling.")
            if values.get("status") == "applied" and values.get("receipt_ref") != record.receipt_ref:
                raise ReviewConflict("The checkpoint result is no longer current in the application.")
            if values.get("status") is not None:
                return self._outcome(values)
            if values.get("decision") is not None and values["decision"] != decision:
                raise ReviewConflict("The manager decision is already recorded.")
            # A recorded decision can resume after the application effect but before
            # checkpoint publication. The authoritative review can return its receipt.
            request = None if values.get("decision") is not None else Command(resume=decision)
            result = self.graph.invoke(request, config, context=ReviewRuntime(actor), durability="sync")
            return self._outcome(result)

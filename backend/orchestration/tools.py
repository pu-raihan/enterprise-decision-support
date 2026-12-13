from __future__ import annotations

from pydantic import ValidationError

from backend.orchestration.contracts import (
    ExecutionContext,
    ToolContract,
    ToolInput,
    ToolOutput,
    ToolProtocol,
)
from backend.orchestration.errors import (
    DuplicateToolRegistrationError,
    InvalidExecutionContextError,
    InvalidToolContractError,
    InvalidToolInputError,
    InvalidToolOutputError,
    MissingPermissionError,
    ToolExecutionError,
    ToolNotFoundError,
)


class ToolRegistry:
    """Explicit in-memory registry that enforces tool capability permissions."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolProtocol] = {}

    def register(self, tool: ToolProtocol) -> None:
        raw_contract = getattr(tool, "contract", None)
        try:
            contract = ToolContract.model_validate(raw_contract.model_dump())
        except (AttributeError, ValidationError, TypeError) as exc:
            raise InvalidToolContractError(exc) from exc

        tool_id = contract.tool_id
        if tool_id in self._tools:
            raise DuplicateToolRegistrationError(tool_id)
        setattr(tool, "contract", contract)
        self._tools[tool_id] = tool

    def get(self, tool_id: str) -> ToolProtocol:
        tool = self._tools.get(tool_id)
        if tool is None:
            raise ToolNotFoundError(tool_id)
        return tool

    def invoke(
        self,
        context: ExecutionContext,
        tool_id: str,
        input: ToolInput | dict[str, object],
    ) -> ToolOutput:
        try:
            validated_context = ExecutionContext.model_validate(context.model_dump())
        except (AttributeError, ValidationError, TypeError) as exc:
            raise InvalidExecutionContextError(exc) from exc

        tool = self.get(tool_id)
        contract = tool.contract

        if (
            tool_id not in validated_context.allowed_tool_ids
            or contract.required_capability not in validated_context.allowed_capabilities
        ):
            raise MissingPermissionError(tool_id)

        try:
            if isinstance(input, ToolInput):
                validated_input = ToolInput.model_validate(input.model_dump())
            else:
                validated_input = ToolInput.model_validate(input)
        except (ValidationError, TypeError) as exc:
            raise InvalidToolInputError(tool_id, exc) from exc

        missing_input_keys = set(contract.input_keys).difference(validated_input.values)
        if missing_input_keys:
            raise InvalidToolInputError(
                tool_id,
                f"Missing input keys: {sorted(missing_input_keys)}",
            )

        unknown_input_keys = set(validated_input.values).difference(contract.input_keys)
        if unknown_input_keys:
            raise InvalidToolInputError(
                tool_id,
                f"Unexpected input keys: {sorted(unknown_input_keys)}",
            )

        try:
            output = tool.execute(validated_context, validated_input)
        except (MissingPermissionError, ToolNotFoundError):
            raise
        except Exception as exc:
            raise ToolExecutionError(tool_id, exc) from exc

        try:
            if isinstance(output, ToolOutput):
                validated_output = ToolOutput.model_validate(output.model_dump())
            elif isinstance(output, dict):
                validated_output = ToolOutput.model_validate(output)
            else:
                raise TypeError("tool output must be ToolOutput or a mapping")
        except (ValidationError, TypeError) as exc:
            raise InvalidToolOutputError(tool_id, exc) from exc

        missing_output_keys = set(contract.output_keys).difference(validated_output.values)
        if missing_output_keys:
            raise InvalidToolOutputError(
                tool_id,
                f"Missing output keys: {sorted(missing_output_keys)}",
            )

        unknown_output_keys = set(validated_output.values).difference(contract.output_keys)
        if unknown_output_keys:
            raise InvalidToolOutputError(
                tool_id,
                f"Unexpected output keys: {sorted(unknown_output_keys)}",
            )
        return validated_output

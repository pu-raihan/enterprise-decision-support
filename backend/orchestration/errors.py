class OrchestrationError(Exception):
    """Base class for orchestration foundation failures."""


class InvalidWorkflowStateError(OrchestrationError):
    def __init__(self, message: str, cause: object | None = None) -> None:
        self.cause = cause
        super().__init__(message)


class MissingPermissionError(OrchestrationError):
    def __init__(self, tool_id: str) -> None:
        self.tool_id = tool_id
        super().__init__(f"Tool '{tool_id}' is not permitted by the execution context")


class ToolNotFoundError(OrchestrationError):
    def __init__(self, tool_id: str) -> None:
        self.tool_id = tool_id
        super().__init__(f"No tool is registered with identifier '{tool_id}'")


class ToolExecutionError(OrchestrationError):
    def __init__(self, tool_id: str, cause: object) -> None:
        self.tool_id = tool_id
        self.cause = cause
        super().__init__(f"Tool '{tool_id}' failed during execution")


class PendingHumanCheckpointError(OrchestrationError):
    def __init__(self) -> None:
        super().__init__("The workflow is waiting for a valid human checkpoint response")


class InvalidToolContractError(OrchestrationError):
    def __init__(self, cause: object) -> None:
        self.cause = cause
        super().__init__("Invalid tool contract")


class DuplicateToolRegistrationError(OrchestrationError):
    def __init__(self, tool_id: str) -> None:
        self.tool_id = tool_id
        super().__init__(f"Tool '{tool_id}' is already registered")


class InvalidExecutionContextError(OrchestrationError):
    def __init__(self, cause: object) -> None:
        self.cause = cause
        super().__init__("Invalid tool execution context")


class InvalidToolInputError(OrchestrationError):
    def __init__(self, tool_id: str, cause: object) -> None:
        self.tool_id = tool_id
        self.cause = cause
        super().__init__(f"Invalid input for tool '{tool_id}'")


class InvalidToolOutputError(OrchestrationError):
    def __init__(self, tool_id: str, cause: object) -> None:
        self.tool_id = tool_id
        self.cause = cause
        super().__init__(f"Invalid output from tool '{tool_id}'")

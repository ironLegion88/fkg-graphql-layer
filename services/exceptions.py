"""Errors expressed by the database-neutral service boundary."""

from enum import Enum


class GraphQLErrorCode(str, Enum):
    NOT_FOUND = "NOT_FOUND"
    INVALID_CURSOR = "INVALID_CURSOR"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    TIMEOUT = "TIMEOUT"
    CANCELLED = "CANCELLED"
    FORBIDDEN = "FORBIDDEN"
    STORE_NOT_READY = "STORE_NOT_READY"
    ONTOLOGY_INCONSISTENT = "ONTOLOGY_INCONSISTENT"
    REASONER_UNAVAILABLE = "REASONER_UNAVAILABLE"
    EXPLANATION_UNAVAILABLE = "EXPLANATION_UNAVAILABLE"
    UNSUPPORTED_SEMANTIC_CONSTRUCT = "UNSUPPORTED_SEMANTIC_CONSTRUCT"
    BACKEND_UNAVAILABLE = "BACKEND_UNAVAILABLE"
    INVALID_PREDICATE = "INVALID_PREDICATE"
    QUERY_TOO_COMPLEX = "QUERY_TOO_COMPLEX"
    TRAVERSAL_LIMIT = "TRAVERSAL_LIMIT"
    PATH_BUDGET_EXHAUSTED = "PATH_BUDGET_EXHAUSTED"


class GraphServiceError(Exception):
    """Base exception for graph operations that cannot be completed."""
    def __init__(self, message: str, code: GraphQLErrorCode = GraphQLErrorCode.INTERNAL_ERROR):
        super().__init__(message)
        self.code = code
        self.message = message


class EntityNotFoundError(GraphServiceError):
    """Raised when a requested entity does not exist."""
    def __init__(self, message: str):
        super().__init__(message, GraphQLErrorCode.NOT_FOUND)


class InvalidArgumentError(GraphServiceError):
    """Raised when an invalid argument such as a malformed IRI is supplied."""
    def __init__(self, message: str):
        super().__init__(message, GraphQLErrorCode.INVALID_ARGUMENT)


class InvalidTraversalError(GraphServiceError):
    """Raised when graph traversal options or cursors are invalid."""
    def __init__(self, message: str, code: GraphQLErrorCode = GraphQLErrorCode.INVALID_ARGUMENT):
        super().__init__(message, code)


class InvalidCursorError(InvalidTraversalError):
    """Raised when a traversal pagination cursor is malformed or mismatched."""
    def __init__(self, message: str):
        super().__init__(message, GraphQLErrorCode.INVALID_CURSOR)


class InvalidPredicateError(InvalidTraversalError):
    """Raised when a requested predicate is not traversable in the active profile."""
    def __init__(self, message: str):
        super().__init__(message, GraphQLErrorCode.INVALID_PREDICATE)


class TraversalLimitError(GraphServiceError):
    """Raised when a traversal exceeds a server-enforced limit."""
    def __init__(self, message: str):
        super().__init__(message, GraphQLErrorCode.TRAVERSAL_LIMIT)


class PathBudgetExhaustedError(GraphServiceError):
    """Raised when shortest-path search exhausts its visited-node budget."""
    def __init__(self, message: str):
        super().__init__(message, GraphQLErrorCode.PATH_BUDGET_EXHAUSTED)


class GraphTimeoutError(GraphServiceError):
    """Raised when a graph operation exceeds its execution deadline."""
    def __init__(self, message: str):
        super().__init__(message, GraphQLErrorCode.TIMEOUT)


class GraphBackendError(GraphServiceError):
    """Raised when the backing graph database rejects or fails a request."""
    def __init__(self, message: str):
        super().__init__(message, GraphQLErrorCode.INTERNAL_ERROR)


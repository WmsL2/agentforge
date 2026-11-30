"""API dependencies.

Dependency injection factories for services, repositories, and authentication.
"""
# ruff: noqa: I001 - Imports structured for Jinja2 template conditionals

from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends
from fastapi import WebSocket, Cookie, WebSocketException
from fastapi.security import OAuth2PasswordBearer

from app.core.config import settings
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import async_session_maker, get_db_session

DBSession = Annotated[AsyncSession, Depends(get_db_session)]
from uuid import UUID

from app.db.session import get_db_context
from fastapi import Request

from app.clients.redis import RedisClient


async def get_redis(request: Request) -> RedisClient:
    """Get Redis client from lifespan state."""
    return request.state.redis  # type: ignore[no-any-return]


Redis = Annotated[RedisClient, Depends(get_redis)]


from app.services.user import UserService
from app.services.session import SessionService
from app.services.conversation import ConversationService
from app.services.workspace.authorization import WorkspaceAuthorizationService
from app.services.workspace.service import WorkspaceService
from app.services.knowledge.service import KnowledgeBaseService
from app.services.knowledge.document_parser import KnowledgeDocumentParser
from app.services.knowledge.document_service import KnowledgeDocumentService
from app.services.knowledge.document_storage import KnowledgeDocumentStorage
from app.services.knowledge.chunking import ChunkingConfig
from app.services.knowledge.indexing_service import KnowledgeIndexingService
from app.services.knowledge.embedding import OpenAIEmbeddingProvider
from app.services.knowledge.retrieval_service import KnowledgeRetrievalService
from app.services.knowledge.agent_service import KnowledgeAgentService
from app.integrations.celery.knowledge_index_dispatcher import CeleryKnowledgeIndexDispatcher
from app.services.workflow import (
    AgentNodeExecutor,
    ApprovalNodeExecutor,
    DeterministicNodeExecutor,
    DispatchingNodeExecutor,
    KnowledgeNodeExecutor,
    WorkflowEngine,
    WorkflowExecutionObserver,
    WorkflowApprovalService,
    WorkflowAsyncRunService,
    WorkflowRunService,
    WorkflowService,
)
from app.integrations.celery import CeleryWorkflowDispatcher
from app.services.workflow import WorkflowExecutionDispatcher
from app.worker.celery_app import celery_app
from app.services.workflow.application.observability import (
    SQLAlchemyWorkflowExecutionObserver,
    WorkflowToolExecutionObserver,
)
from app.services.workflow.execution.executor.agent.knowledge import (
    WorkflowAgentKnowledgeComposition,
)
from app.services.agent_runtime import AgentRunner
from app.services.agent_runtime.runner.implementations import (
    LangGraphAgentRunner,
    LangGraphToolAdapter,
)
from app.services.tool import ToolExecutionService, ToolRegistry
from app.services.tool.definition.validation import ToolSchemaValidator


def get_user_service(db: DBSession) -> UserService:
    """Create UserService instance with database session."""
    return UserService(db)


def get_session_service(db: DBSession) -> SessionService:
    """Create SessionService instance with database session."""
    return SessionService(db)


UserSvc = Annotated[UserService, Depends(get_user_service)]
SessionSvc = Annotated[SessionService, Depends(get_session_service)]


def get_conversation_service(db: DBSession) -> ConversationService:
    """Create ConversationService instance with database session."""
    return ConversationService(db)


ConversationSvc = Annotated[ConversationService, Depends(get_conversation_service)]


def get_workspace_authorization_service(db: DBSession) -> WorkspaceAuthorizationService:
    """Create the workspace authorization boundary for a request session."""
    return WorkspaceAuthorizationService(db)


WorkspaceAuthorizationSvc = Annotated[
    WorkspaceAuthorizationService,
    Depends(get_workspace_authorization_service),
]


def get_workspace_service(
    db: DBSession, authorization_service: WorkspaceAuthorizationSvc
) -> WorkspaceService:
    """Create the Workspace application service for a request session."""
    return WorkspaceService(db=db, authorization=authorization_service)


WorkspaceSvc = Annotated[WorkspaceService, Depends(get_workspace_service)]


def get_knowledge_base_service(
    db: DBSession, authorization_service: WorkspaceAuthorizationSvc
) -> KnowledgeBaseService:
    """Create the Knowledge Base application service for a request session."""
    return KnowledgeBaseService(db=db, authorization=authorization_service)


KnowledgeBaseSvc = Annotated[KnowledgeBaseService, Depends(get_knowledge_base_service)]


def get_knowledge_document_service(
    db: DBSession, authorization_service: WorkspaceAuthorizationSvc
) -> KnowledgeDocumentService:
    return KnowledgeDocumentService(
        db=db,
        authorization=authorization_service,
        storage=KnowledgeDocumentStorage(settings.MEDIA_DIR),
        parser=KnowledgeDocumentParser(),
    )


KnowledgeDocumentSvc = Annotated[KnowledgeDocumentService, Depends(get_knowledge_document_service)]


def get_knowledge_indexing_service(
    db: DBSession, authorization_service: WorkspaceAuthorizationSvc
) -> KnowledgeIndexingService:
    return KnowledgeIndexingService(
        db,
        authorization_service,
        CeleryKnowledgeIndexDispatcher(celery_app),
        chunking_config=ChunkingConfig(
            chunk_size=settings.KNOWLEDGE_CHUNK_SIZE,
            overlap=settings.KNOWLEDGE_CHUNK_OVERLAP,
            max_chunks=settings.KNOWLEDGE_MAX_CHUNKS,
        ),
        embedding_model=settings.EMBEDDING_MODEL,
        embedding_dimensions=settings.EMBEDDING_DIMENSIONS,
    )


KnowledgeIndexingSvc = Annotated[KnowledgeIndexingService, Depends(get_knowledge_indexing_service)]


def get_knowledge_retrieval_service() -> KnowledgeRetrievalService:
    """Compose retrieval without opening a request-long database session."""

    def provider_factory() -> OpenAIEmbeddingProvider:
        return OpenAIEmbeddingProvider(
            api_key=settings.EMBEDDING_API_KEY,
            model=settings.EMBEDDING_MODEL,
            dimensions=settings.EMBEDDING_DIMENSIONS,
            base_url=settings.EMBEDDING_BASE_URL,
            batch_size=settings.EMBEDDING_BATCH_SIZE,
            timeout_seconds=settings.EMBEDDING_REQUEST_TIMEOUT_SECONDS,
            max_retries=settings.EMBEDDING_MAX_RETRIES,
        )

    return KnowledgeRetrievalService(
        async_session_maker,
        provider_factory,
        embedding_model=settings.EMBEDDING_MODEL,
        embedding_dimensions=settings.EMBEDDING_DIMENSIONS,
        embedding_timeout_seconds=settings.EMBEDDING_REQUEST_TIMEOUT_SECONDS,
        db_statement_timeout_ms=settings.KNOWLEDGE_RETRIEVAL_DB_TIMEOUT_MS,
    )


KnowledgeRetrievalSvc = Annotated[
    KnowledgeRetrievalService,
    Depends(get_knowledge_retrieval_service),
]


def get_knowledge_agent_service(
    retrieval_service: KnowledgeRetrievalSvc,
) -> KnowledgeAgentService:
    """Create an isolated Knowledge Agent composition for one HTTP request."""

    def runner_factory(tools, recursion_limit):
        return LangGraphAgentRunner(
            model_factory=LangGraphAgentRunner.create_isolated_model,
            tools=tools,
            recursion_limit=recursion_limit,
        )

    return KnowledgeAgentService(
        retrieval_service,
        runner_factory,
        enabled=settings.KNOWLEDGE_AGENT_ENABLED,
        timeout_seconds=settings.KNOWLEDGE_AGENT_TIMEOUT_SECONDS,
        maximum_tool_calls=settings.KNOWLEDGE_AGENT_MAX_TOOL_CALLS,
        model_api_key_configured=bool(settings.LLM_API_KEY),
    )


KnowledgeAgentSvc = Annotated[
    KnowledgeAgentService,
    Depends(get_knowledge_agent_service),
]


def get_workflow_service(
    db: DBSession, authorization_service: WorkspaceAuthorizationSvc
) -> WorkflowService:
    return WorkflowService(db, authorization=authorization_service)


WorkflowSvc = Annotated[WorkflowService, Depends(get_workflow_service)]


def get_workflow_execution_observer() -> WorkflowExecutionObserver:
    """Create an observer with its own short-lived database sessions."""
    return SQLAlchemyWorkflowExecutionObserver(async_session_maker)


WorkflowExecutionObserverDep = Annotated[
    WorkflowExecutionObserver,
    Depends(get_workflow_execution_observer),
]


def get_tool_registry(request: Request) -> ToolRegistry:
    """Get the application-scoped ToolRegistry from lifespan state."""
    return request.state.tool_registry


ToolRegistryDep = Annotated[ToolRegistry, Depends(get_tool_registry)]


def get_tool_execution_service(
    registry: ToolRegistryDep,
    observer: WorkflowExecutionObserverDep,
) -> ToolExecutionService:
    """Compose the production Tool Platform execution boundary."""
    return ToolExecutionService(
        registry=registry,
        validator=ToolSchemaValidator(),
        observer=WorkflowToolExecutionObserver(observer),
    )


ToolExecutionServiceDep = Annotated[
    ToolExecutionService,
    Depends(get_tool_execution_service),
]


def get_langgraph_agent_runner(
    registry: ToolRegistryDep,
    tool_execution_service: ToolExecutionServiceDep,
) -> AgentRunner:
    """Create the production LangGraph runner with all registered tools."""
    adapter = LangGraphToolAdapter(tool_execution_service)
    tools = tuple(adapter.adapt(definition) for definition in registry.definitions())
    return LangGraphAgentRunner(tools=tools)


LangGraphRunnerDep = Annotated[AgentRunner, Depends(get_langgraph_agent_runner)]


def get_workflow_engine(
    langgraph_runner: LangGraphRunnerDep,
    observer: WorkflowExecutionObserverDep,
    knowledge_retrieval_service: KnowledgeRetrievalSvc,
    registry: ToolRegistryDep,
) -> WorkflowEngine:
    """Compose the production workflow engine and its node executors."""
    deterministic_executor = DeterministicNodeExecutor()
    agent_executor = AgentNodeExecutor(
        {"langgraph": langgraph_runner},
        observer=observer,
        knowledge=WorkflowAgentKnowledgeComposition(
            knowledge_retrieval_service,
            registry,
            lambda tools, limit: LangGraphAgentRunner(
                model_factory=LangGraphAgentRunner.create_isolated_model,
                tools=tools,
                recursion_limit=limit,
            ),
            tool_observer=WorkflowToolExecutionObserver(observer),
        ),
    )
    approval_executor = ApprovalNodeExecutor(observer=observer)
    knowledge_executor = KnowledgeNodeExecutor(knowledge_retrieval_service)
    dispatching_executor = DispatchingNodeExecutor(
        deterministic_executor=deterministic_executor,
        agent_executor=agent_executor,
        approval_executor=approval_executor,
        knowledge_executor=knowledge_executor,
    )
    return WorkflowEngine(dispatching_executor, observer=observer)


WorkflowEngineDep = Annotated[WorkflowEngine, Depends(get_workflow_engine)]


def get_workflow_approval_service(
    db: DBSession,
    workflow_service: WorkflowSvc,
    engine: WorkflowEngineDep,
    observer: WorkflowExecutionObserverDep,
) -> WorkflowApprovalService:
    return WorkflowApprovalService(
        db=db, workflow_service=workflow_service, engine=engine, observer=observer
    )


WorkflowApprovalSvc = Annotated[WorkflowApprovalService, Depends(get_workflow_approval_service)]


def get_workflow_approval_async_service(
    db: DBSession,
    workflow_service: WorkflowSvc,
    observer: WorkflowExecutionObserverDep,
) -> WorkflowApprovalService:
    """Compose only validation dependencies; workers own runtime/tool startup."""
    validation_engine = WorkflowEngine(
        DispatchingNodeExecutor(
            deterministic_executor=DeterministicNodeExecutor(),
            agent_executor=AgentNodeExecutor({}, observer=observer),
            approval_executor=ApprovalNodeExecutor(observer=observer),
        ),
        observer=observer,
    )
    return WorkflowApprovalService(
        db=db,
        workflow_service=workflow_service,
        engine=validation_engine,
        observer=observer,
    )


WorkflowApprovalAsyncSvc = Annotated[
    WorkflowApprovalService, Depends(get_workflow_approval_async_service)
]


def get_workflow_run_service(
    db: DBSession,
    workflow_service: WorkflowSvc,
    engine: WorkflowEngineDep,
) -> WorkflowRunService:
    return WorkflowRunService(db=db, workflow_service=workflow_service, engine=engine)


WorkflowRunSvc = Annotated[WorkflowRunService, Depends(get_workflow_run_service)]


def get_workflow_execution_dispatcher() -> WorkflowExecutionDispatcher:
    """Create the broker adapter without publishing during dependency construction."""
    return CeleryWorkflowDispatcher(celery_app)


WorkflowExecutionDispatcherDep = Annotated[
    WorkflowExecutionDispatcher,
    Depends(get_workflow_execution_dispatcher),
]


def get_workflow_async_run_service(
    db: DBSession,
    workflow_service: WorkflowSvc,
    dispatcher: WorkflowExecutionDispatcherDep,
) -> WorkflowAsyncRunService:
    return WorkflowAsyncRunService(
        db=db,
        workflow_service=workflow_service,
        dispatcher=dispatcher,
    )


WorkflowAsyncRunSvc = Annotated[
    WorkflowAsyncRunService,
    Depends(get_workflow_async_run_service),
]


from app.services.file_upload import FileUploadService


def get_file_upload_service(db: DBSession) -> FileUploadService:
    """Create FileUploadService instance with database session."""
    return FileUploadService(db)


FileUploadSvc = Annotated[FileUploadService, Depends(get_file_upload_service)]

from app.core.exceptions import AuthenticationError, AuthorizationError, NotFoundError
from app.core.security import verify_token
from app.db.models.user import User, UserRole

oauth2_scheme = OAuth2PasswordBearer(tokenUrl=f"{settings.API_V1_STR}/auth/login")


async def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    user_service: UserSvc,
) -> User:
    """Get current authenticated user from JWT token.

    Returns the full User object including role information.

    Raises:
        AuthenticationError: If token is invalid or user not found.
    """

    payload = verify_token(token)
    if payload is None:
        raise AuthenticationError(message="Invalid or expired token")

    if payload.get("type") != "access":
        raise AuthenticationError(message="Invalid token type")

    user_id = payload.get("sub")
    if user_id is None:
        raise AuthenticationError(message="Invalid token payload")

    try:
        user = await user_service.get_by_id(UUID(user_id))
    except (ValueError, TypeError, NotFoundError):
        raise AuthenticationError(message="Invalid or expired token") from None
    if user is None or not user.is_active:
        raise AuthenticationError(message="User account is disabled")

    return user


class RoleChecker:
    """Dependency class for role-based access control.

    Usage:
        # Require admin role
        @router.get("/admin-only")
        async def admin_endpoint(
            user: Annotated[User, Depends(RoleChecker(UserRole.ADMIN))]
        ):
            ...

        # Require any authenticated user
        @router.get("/users")
        async def users_endpoint(
            user: Annotated[User, Depends(get_current_user)]
        ):
            ...
    """

    def __init__(self, required_role: UserRole) -> None:
        self.required_role = required_role

    async def __call__(
        self,
        user: Annotated[User, Depends(get_current_user)],
    ) -> User:
        """Check if user has the required role.

        Raises:
            AuthorizationError: If user doesn't have the required role.
        """
        if not user.has_role(self.required_role):
            raise AuthorizationError(
                message=f"Role '{self.required_role.value}' required for this action"
            )
        return user


async def get_current_active_superuser(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Get current user and verify they are a superuser.

    Raises:
        AuthorizationError: If user is not a superuser.
    """
    if not current_user.has_role(UserRole.ADMIN):
        raise AuthorizationError(message="Admin privileges required")
    return current_user


CurrentUser = Annotated[User, Depends(get_current_user)]
CurrentSuperuser = Annotated[User, Depends(get_current_active_superuser)]
CurrentAdmin = Annotated[User, Depends(RoleChecker(UserRole.ADMIN))]


# is_app_admin is a global flag on the User model — independent of team
# membership. Routes guarded by this dep (e.g. /admin/users) stay reachable
# even when teams are disabled, so the dep itself must not be gated.
async def _require_app_admin(user: CurrentUser) -> User:
    """Raises 403 unless the user has the is_app_admin flag set."""
    if not getattr(user, "is_app_admin", False):
        raise AuthorizationError(message="App admin privileges required")
    return user


CurrentAppAdmin = Annotated[User, Depends(_require_app_admin)]


_WS_TOKEN_PROTOCOL_PREFIX = "access_token."


def _extract_ws_auth(websocket: WebSocket) -> tuple[str | None, str | None]:
    """Parse Sec-WebSocket-Protocol header for an auth token + app subprotocol.

    Clients pass the token as a subprotocol of the form
    ``access_token.<JWT>`` alongside an optional application subprotocol
    (e.g. ``chat``). Returns (token, app_subprotocol) — either may be None.
    """
    raw = ",".join(websocket.headers.getlist("sec-websocket-protocol"))
    token: str | None = None
    app_subprotocol: str | None = None

    for proto in (p.strip() for p in raw.split(",") if p.strip()):
        if proto.startswith(_WS_TOKEN_PROTOCOL_PREFIX):
            if token is not None:
                raise WebSocketException(code=4001, reason="Ambiguous authentication token")
            token = proto[len(_WS_TOKEN_PROTOCOL_PREFIX) :]
        elif proto == "chat":
            app_subprotocol = proto

    return token, app_subprotocol


async def get_current_user_ws(
    websocket: WebSocket,
    access_token: str | None = Cookie(None),
) -> User:
    """Authenticate a WebSocket connection.

    Token sources, checked in order:
    1. ``Sec-WebSocket-Protocol`` header, in the form ``access_token.<JWT>``.
       The chosen application subprotocol (e.g. ``chat``) is echoed back on
       ``accept()`` via ``websocket.state.accept_subprotocol``.
    2. Same-origin ``access_token`` cookie (fallback for same-origin clients).

    Tokens in query strings are NOT accepted — they leak into logs and
    Referer headers.

    The token is validated by the same authority as ``get_current_user``: the
    IdP's keys under delegated auth, this backend's ``SECRET_KEY`` otherwise.
    The two must not diverge — a WebSocket that trusts a different issuer than
    the REST API is an authentication bypass on whichever side is weaker.

    Raises:
        WebSocketException: If token is invalid or user not found. Raising the
            WebSocket-native exception lets Starlette close the handshake cleanly
            (close code 4001) — raising an HTTP-domain exception here instead
            bubbles up unhandled and yields an HTTP 500 on the WS upgrade.
    """

    subprotocol_token, app_subprotocol = _extract_ws_auth(websocket)
    websocket.state.accept_subprotocol = app_subprotocol

    origins = websocket.headers.getlist("origin")
    if origins:
        origin = origins[0]
        try:
            parsed = urlsplit(origin)
            valid_origin = (
                len(origins) == 1
                and parsed.scheme in {"http", "https"}
                and bool(parsed.hostname)
                and parsed.username is None
                and (parsed.port is None or 1 <= parsed.port <= 65535)
                and origin == f"{parsed.scheme}://{parsed.netloc}"
                and not any(char.isspace() or char in ",\\" for char in origin)
                and origin in settings.CORS_ORIGINS
            )
        except ValueError:
            valid_origin = False
        if not valid_origin:
            raise WebSocketException(code=4003, reason="Origin rejected")
    elif not subprotocol_token:
        raise WebSocketException(code=4003, reason="Origin required")
    if subprotocol_token == "":
        raise WebSocketException(code=4001, reason="Missing authentication token")
    auth_token = subprotocol_token or access_token

    if not auth_token:
        raise WebSocketException(code=4001, reason="Missing authentication token")

    payload = verify_token(auth_token)
    if payload is None:
        raise WebSocketException(code=4001, reason="Invalid or expired token")

    if payload.get("type") != "access":
        raise WebSocketException(code=4001, reason="Invalid token type")

    user_id = payload.get("sub")
    if user_id is None:
        raise WebSocketException(code=4001, reason="Invalid token payload")

    async with get_db_context() as db:
        user_service = UserService(db)
        try:
            user = await user_service.get_by_id(UUID(user_id))
        except (ValueError, TypeError, NotFoundError):
            raise WebSocketException(code=4001, reason="User not found") from None

        if user is None or not user.is_active:
            raise WebSocketException(code=4001, reason="User account is disabled")

        await db.refresh(user)
        db.expunge(user)
        return user


CurrentUserWS = Annotated[User, Depends(get_current_user_ws)]

import secrets

from fastapi.security import APIKeyHeader


api_key_header = APIKeyHeader(name=settings.API_KEY_HEADER, auto_error=False)


async def verify_api_key(
    api_key: Annotated[str | None, Depends(api_key_header)],
) -> str:
    """Verify API key from header.

    Uses constant-time comparison to prevent timing attacks.

    Raises:
        AuthenticationError: If API key is missing.
        AuthorizationError: If API key is invalid.
    """
    if api_key is None:
        raise AuthenticationError(message="API Key header missing")
    if not api_key.isascii() or not secrets.compare_digest(
        api_key.encode("ascii"), settings.API_KEY.encode("utf-8")
    ):
        raise AuthorizationError(message="Invalid API Key")
    return api_key


ValidAPIKey = Annotated[str, Depends(verify_api_key)]

from app.services.admin import AdminService


def get_admin_service(db: DBSession) -> AdminService:
    """Create AdminService instance — used by admin REST routes (always
    available, independent of the optional SQLAdmin UI)."""
    return AdminService(db)


AdminSvc = Annotated[AdminService, Depends(get_admin_service)]

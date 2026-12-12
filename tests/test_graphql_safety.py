from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
import strawberry
from graphql import parse
from strawberry.schema.config import StrawberryConfig

from api.graphql_schema import schema
from api.security import GraphQLSafetyExtension
from domain.models import GraphEntity
from domain.ontology_profile import load_ontology_profile
from services.graph_service import GraphService
from tests.fakes import FakeGraphRepository


@strawberry.type
class _DepthNode:
    id: str

    @strawberry.field
    def child(self) -> _DepthNode | None:
        return None


@strawberry.type
class _DepthQuery:
    @strawberry.field
    def root(self) -> _DepthNode:
        return _DepthNode(id="root")


@pytest.fixture
def fake_service() -> GraphService:
    entities = [
        GraphEntity("node:1", "Node", "Unknown", None, {}),
    ]
    repo = FakeGraphRepository(entities, [])
    return GraphService(repo, load_ontology_profile())

@pytest.mark.asyncio
async def test_budget_exhausted_on_massive_aliases(fake_service: GraphService) -> None:
    # 101 aliases to break the 100 max fields limit
    aliases = "\n".join([f"f{i}: expand(id: $id, relation: \"hasMaker\") {{ id }}" for i in range(105)])
    query_massive = f"query Spam($id: ID!) {{\n{aliases}\n}}"
    
    result = await schema.execute(
        query_massive,
        variable_values={"id": "node:1"},
        context_value={"graph_service": fake_service}
    )
    assert result.errors
    assert "Query complexity exceeds maximum allowed fields" in str(result.errors[0])
    assert result.errors[0].extensions["code"] == "BUDGET_EXHAUSTED"

@pytest.mark.asyncio
async def test_unauthorized_if_invalid_role(fake_service: GraphService) -> None:
    query = """
    query {
        get_active_profile {
            metadata {
                title
            }
        }
    }
    """
    # Overriding the 'role' context value
    result = await schema.execute(
        query,
        context_value={"graph_service": fake_service, "role": "hacker"}
    )
    # The role 'hacker' is invalid and not "operator"
    assert result.errors
    assert "Unauthorized access" in str(result.errors[0])
    assert result.errors[0].extensions["code"] == "FORBIDDEN"

@pytest.mark.asyncio
async def test_deadline_injected_and_timeout(fake_service: GraphService) -> None:
    query = """
    query {
        get_active_profile {
            metadata {
                title
            }
        }
    }
    """
    ctx = {"graph_service": fake_service}
    result = await schema.execute(
        query,
        context_value=ctx
    )
    assert not result.errors
    assert "deadline" in ctx
    assert "role" in ctx
    assert ctx["role"] == "operator"
    assert ctx["deadline"] > time.monotonic()


@pytest.mark.asyncio
async def test_fragment_spread_is_counted_per_alias(fake_service: GraphService) -> None:
    aliases = "\n".join(
        f'f{i}: expand_graph(id: $id) {{ ...ExpansionFields }}' for i in range(40)
    )
    query = f"""
    query FragmentAliasSpam($id: ID!) {{
        {aliases}
    }}

    fragment ExpansionFields on GraphExpansion {{
        center {{ id label }}
        nodes {{ id label }}
        relationships {{ relation predicate_iri }}
    }}
    """
    result = await schema.execute(
        query,
        variable_values={"id": "node:1"},
        context_value={"graph_service": fake_service},
    )
    assert result.errors
    assert "Query complexity exceeds maximum allowed fields" in str(result.errors[0])
    assert result.errors[0].extensions["code"] == "BUDGET_EXHAUSTED"


@pytest.mark.asyncio
async def test_fragment_spread_enforces_depth_at_every_callsite() -> None:
    depth_schema = strawberry.Schema(
        query=_DepthQuery,
        extensions=[GraphQLSafetyExtension],
        config=StrawberryConfig(auto_camel_case=False),
    )
    query = """
    query DeepFragmentReuse {
        ok: root {
            ...ThreeLevels
        }
        deep: root {
            child {
                child {
                    child {
                        child {
                            ...ThreeLevels
                        }
                    }
                }
            }
        }
    }

    fragment ThreeLevels on _DepthNode {
        child {
            child {
                id
            }
        }
    }
    """
    result = await depth_schema.execute(query)
    assert result.errors
    assert "Query depth exceeds maximum allowed depth" in str(result.errors[0])
    assert result.errors[0].extensions["code"] == "BUDGET_EXHAUSTED"


@pytest.mark.asyncio
async def test_cyclic_fragment_terminates_cleanly(fake_service: GraphService) -> None:
    cyclic_query = """
    query CyclicQuery {
        get_entity(id: "node:1") {
            ...FragA
        }
    }

    fragment FragA on Entity {
        id
        ...FragB
    }

    fragment FragB on Entity {
        label
        ...FragA
    }
    """
    result = await schema.execute(
        cyclic_query,
        context_value={"graph_service": fake_service},
    )
    assert result.errors

    doc = parse(cyclic_query)
    ctx = SimpleNamespace(errors=None, graphql_document=doc, operation_name=None)
    extension = GraphQLSafetyExtension()
    extension.execution_context = ctx  # type: ignore[assignment]
    validator = extension.on_validate()
    next(validator)
    for _ in validator:
        pass

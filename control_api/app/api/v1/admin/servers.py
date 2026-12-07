"""Admin server CRUD and sync."""

import uuid

from fastapi import APIRouter, Response, status

from app.api.deps import AdminDep, CacheDep, DbSession, NodeFactoryDep
from app.schemas.server import ServerAdmin, ServerCreate, ServerUpdate, SyncResult
from app.services.server_service import ServerService

router = APIRouter(prefix="/servers", tags=["admin-servers"])


@router.get("", response_model=list[ServerAdmin])
async def list_servers(admin: AdminDep, db: DbSession, cache: CacheDep) -> list[ServerAdmin]:
    """All servers."""
    return [ServerAdmin.model_validate(s) for s in await ServerService(db, cache).list_all()]


@router.post("", response_model=ServerAdmin, status_code=status.HTTP_201_CREATED)
async def create_server(
    body: ServerCreate, admin: AdminDep, db: DbSession, cache: CacheDep, nodes: NodeFactoryDep
) -> ServerAdmin:
    """Register a server; the node agent's `/info` provides its public key, port and subnet."""
    server = await ServerService(db, cache, node_factory=nodes).create(body, admin.id)
    return ServerAdmin.model_validate(server)


@router.get("/{server_id}", response_model=ServerAdmin)
async def get_server(server_id: uuid.UUID, admin: AdminDep, db: DbSession, cache: CacheDep) -> ServerAdmin:
    """One server."""
    return ServerAdmin.model_validate(await ServerService(db, cache).get(server_id))


@router.patch("/{server_id}", response_model=ServerAdmin)
async def update_server(
    server_id: uuid.UUID, body: ServerUpdate, admin: AdminDep, db: DbSession, cache: CacheDep
) -> ServerAdmin:
    """Partial update (set status=maintenance to drain)."""
    return ServerAdmin.model_validate(await ServerService(db, cache).update(server_id, body, admin.id))


@router.delete("/{server_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_server(
    server_id: uuid.UUID, admin: AdminDep, db: DbSession, cache: CacheDep, nodes: NodeFactoryDep
) -> Response:
    """Delete a server and its peers."""
    await ServerService(db, cache, node_factory=nodes).delete(server_id, admin.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{server_id}/sync", response_model=SyncResult)
async def sync_server(
    server_id: uuid.UUID, admin: AdminDep, db: DbSession, cache: CacheDep, nodes: NodeFactoryDep
) -> SyncResult:
    """Reconcile DB peers with the node."""
    service = ServerService(db, cache, node_factory=nodes)
    return await service.reconcile(await service.get(server_id))

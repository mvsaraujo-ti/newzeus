from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.admin_auth import get_current_admin, require_profile
from app.database.config import get_db
from app.models import SistemaInstitucional, UsuarioAdmin
from app.schemas import (
    SistemaInstitucionalCreate,
    SistemaInstitucionalPatch,
    SistemaInstitucionalStatus,
)
from app.services.admin_service import registrar_auditoria
from app.services.catalogo_sistemas_service import (
    atualizar_sistema,
    buscar_sistema,
    criar_sistema,
    listar_sistemas,
    serializar_sistema,
    snapshot_sistema,
)


router = APIRouter(prefix="/admin/api/systems", tags=["admin-systems"])
Admin = Annotated[UsuarioAdmin, Depends(get_current_admin)]
Administrador = Annotated[UsuarioAdmin, Depends(require_profile("administrador"))]
Database = Annotated[Session, Depends(get_db)]


def _buscar_ou_404(session: Session, sistema_id: int) -> SistemaInstitucional:
    sistema = buscar_sistema(session, sistema_id)
    if sistema is None:
        raise HTTPException(status_code=404, detail="Sistema não encontrado.")
    return sistema


def _salvar(session: Session) -> None:
    try:
        session.commit()
    except IntegrityError as erro:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="A alteração conflita com um registro já cadastrado.",
        ) from erro


def _flush(session: Session) -> None:
    try:
        session.flush()
    except IntegrityError as erro:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="A alteração conflita com um registro já cadastrado.",
        ) from erro


@router.get("")
def obter_sistemas(
    session: Database,
    _usuario: Admin,
    busca: Annotated[str | None, Query(max_length=120)] = None,
    categoria: Annotated[str | None, Query(max_length=100)] = None,
    ativo: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    sistemas = listar_sistemas(
        session,
        busca=busca,
        categoria=categoria,
        ativo=ativo,
        limit=limit,
        offset=offset,
    )
    return [serializar_sistema(sistema) for sistema in sistemas]


@router.post("", status_code=201)
def cadastrar_sistema(
    dados: SistemaInstitucionalCreate,
    session: Database,
    usuario: Admin,
):
    sistema = criar_sistema(dados.model_dump())
    session.add(sistema)
    _flush(session)
    registrar_auditoria(
        session,
        usuario.id,
        "cadastro",
        "sistema_institucional",
        sistema.id,
        depois=snapshot_sistema(sistema),
    )
    _salvar(session)
    return serializar_sistema(sistema)


@router.get("/{sistema_id}")
def obter_sistema(sistema_id: int, session: Database, _usuario: Admin):
    return serializar_sistema(_buscar_ou_404(session, sistema_id))


@router.patch("/{sistema_id}")
def editar_sistema(
    sistema_id: int,
    dados: SistemaInstitucionalPatch,
    session: Database,
    usuario: Admin,
):
    sistema = _buscar_ou_404(session, sistema_id)
    alteracoes = dados.model_dump(exclude_unset=True)
    if not alteracoes:
        raise HTTPException(status_code=422, detail="Informe ao menos um campo.")

    antes = snapshot_sistema(sistema)
    atualizar_sistema(sistema, alteracoes)
    depois = snapshot_sistema(sistema)
    if antes == depois:
        return serializar_sistema(sistema)

    _flush(session)
    registrar_auditoria(
        session,
        usuario.id,
        "edicao",
        "sistema_institucional",
        sistema.id,
        antes=antes,
        depois=depois,
    )
    _salvar(session)
    return serializar_sistema(sistema)


@router.patch("/{sistema_id}/status")
def alterar_status_sistema(
    sistema_id: int,
    dados: SistemaInstitucionalStatus,
    session: Database,
    usuario: Administrador,
):
    sistema = _buscar_ou_404(session, sistema_id)
    if sistema.ativo == dados.ativo:
        return serializar_sistema(sistema)

    antes = snapshot_sistema(sistema)
    sistema.ativo = dados.ativo
    _flush(session)
    registrar_auditoria(
        session,
        usuario.id,
        "reativacao" if dados.ativo else "desativacao",
        "sistema_institucional",
        sistema.id,
        antes=antes,
        depois=snapshot_sistema(sistema),
    )
    _salvar(session)
    return serializar_sistema(sistema)
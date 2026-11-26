from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.models import SistemaAlias, SistemaInstitucional
from app.services.text_normalizer import normalizar_texto


def serializar_sistema(sistema: SistemaInstitucional) -> dict[str, Any]:
    return {
        "id": sistema.id,
        "nome": sistema.nome,
        "sigla": sistema.sigla,
        "finalidade": sistema.finalidade,
        "descricao": sistema.descricao,
        "url_oficial": sistema.url_oficial,
        "categoria": sistema.categoria,
        "aliases": [alias.alias for alias in sistema.aliases],
        "setor_responsavel_requisicoes": sistema.setor_responsavel_requisicoes,
        "setor_responsavel_incidentes": sistema.setor_responsavel_incidentes,
        "informacoes_requisicao": sistema.informacoes_requisicao,
        "informacoes_incidente": sistema.informacoes_incidente,
        "ativo": sistema.ativo,
        "criado_em": sistema.criado_em.isoformat() if sistema.criado_em else None,
        "atualizado_em": (
            sistema.atualizado_em.isoformat() if sistema.atualizado_em else None
        ),
    }


def snapshot_sistema(sistema: SistemaInstitucional) -> dict[str, Any]:
    resultado = serializar_sistema(sistema)
    resultado.pop("id")
    resultado.pop("criado_em")
    resultado.pop("atualizado_em")
    return resultado


def buscar_sistema(session: Session, sistema_id: int) -> SistemaInstitucional | None:
    return session.scalar(
        select(SistemaInstitucional)
        .options(selectinload(SistemaInstitucional.aliases))
        .where(SistemaInstitucional.id == sistema_id)
    )


def listar_sistemas(
    session: Session,
    busca: str | None = None,
    categoria: str | None = None,
    ativo: bool | None = None,
    limit: int = 200,
    offset: int = 0,
) -> list[SistemaInstitucional]:
    consulta = select(SistemaInstitucional).options(
        selectinload(SistemaInstitucional.aliases)
    )
    if busca:
        termo = busca.strip()
        if termo:
            termo_normalizado = normalizar_texto(termo)
            consulta = consulta.where(
                or_(
                    SistemaInstitucional.nome.ilike(f"%{termo}%"),
                    SistemaInstitucional.sigla.ilike(f"%{termo}%"),
                    SistemaInstitucional.finalidade.ilike(f"%{termo}%"),
                    SistemaInstitucional.descricao.ilike(f"%{termo}%"),
                    SistemaInstitucional.categoria.ilike(f"%{termo}%"),
                    SistemaInstitucional.aliases.any(
                        SistemaAlias.alias_normalizado.contains(termo_normalizado)
                    ),
                )
            )
    if categoria:
        consulta = consulta.where(SistemaInstitucional.categoria == categoria.strip())
    if ativo is not None:
        consulta = consulta.where(SistemaInstitucional.ativo.is_(ativo))
    return list(
        session.scalars(
            consulta.order_by(SistemaInstitucional.nome, SistemaInstitucional.id)
            .limit(limit)
            .offset(offset)
        ).all()
    )


def criar_sistema(
    dados: dict[str, Any],
) -> SistemaInstitucional:
    valores = dict(dados)
    aliases = valores.pop("aliases", [])
    sistema = SistemaInstitucional(**valores)
    sistema.aliases = [
        SistemaAlias(alias=alias, alias_normalizado=normalizar_texto(alias))
        for alias in aliases
    ]
    return sistema


def atualizar_sistema(
    sistema: SistemaInstitucional,
    alteracoes: dict[str, Any],
) -> None:
    valores = dict(alteracoes)
    aliases_informados = "aliases" in valores
    aliases = valores.pop("aliases", None)
    for campo, valor in valores.items():
        setattr(sistema, campo, valor)
    if aliases_informados:
        sistema.aliases = [
            SistemaAlias(alias=alias, alias_normalizado=normalizar_texto(alias))
            for alias in aliases or []
        ]
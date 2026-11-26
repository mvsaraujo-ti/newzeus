from contextlib import asynccontextmanager

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import admin_auth
from app.database.config import Base, get_db
from app.database.migrations import criar_tabelas_catalogo_sistemas
from app.main import app
from app.models import Auditoria, SistemaInstitucional, UsuarioAdmin
from app.schemas import SistemaInstitucionalCreate
from app.services.auth_service import hash_senha


@pytest.fixture
def catalog_client(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override_get_db():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    @asynccontextmanager
    async def no_lifespan(_app):
        yield

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(app.router, "lifespan_context", no_lifespan)
    monkeypatch.setattr(admin_auth, "_tentativas_login", {})

    with factory.begin() as session:
        session.add_all(
            [
                UsuarioAdmin(
                    nome="Admin Catálogo",
                    usuario="admin.catalogo",
                    senha_hash=hash_senha("senha-admin-catalogo-segura-2026"),
                    perfil="administrador",
                    ativo=True,
                ),
                UsuarioAdmin(
                    nome="Operador Catálogo",
                    usuario="operador.catalogo",
                    senha_hash=hash_senha("senha-operador-catalogo-segura"),
                    perfil="operador",
                    ativo=True,
                ),
            ]
        )

    with TestClient(app) as client:
        yield client, factory

    app.dependency_overrides.clear()
    engine.dispose()


def fazer_login(client, usuario="admin.catalogo", senha="senha-admin-catalogo-segura-2026"):
    csrf = client.get("/admin/api/csrf").json()["csrf_token"]
    return client.post(
        "/admin/api/login",
        json={"usuario": usuario, "senha": senha},
        headers={"X-CSRF-Token": csrf},
    )


def request_autenticada(client, method, path, **kwargs):
    csrf = client.get("/admin/api/session").json()["csrf_token"]
    headers = kwargs.pop("headers", {})
    headers["X-CSRF-Token"] = csrf
    return client.request(method, path, headers=headers, **kwargs)


def test_schema_valida_url_e_normaliza_aliases():
    sistema = SistemaInstitucionalCreate(
        nome="  Sistema Institucional  ",
        url_oficial="https://sistemas.tjma.jus.br/portal",
        aliases=["ZEUS", " zeus ", "Sistema Zeus"],
    )

    assert sistema.nome == "Sistema Institucional"
    assert sistema.aliases == ["ZEUS", "Sistema Zeus"]
    with pytest.raises(ValueError):
        SistemaInstitucionalCreate(nome="Sistema", url_oficial="javascript:alert(1)")
    with pytest.raises(ValueError):
        SistemaInstitucionalCreate(nome="   ")


def test_api_administra_sistema_filtra_consulta_e_audita(catalog_client):
    client, factory = catalog_client
    assert client.get("/admin/api/systems").status_code == 401
    assert fazer_login(client).status_code == 200

    criado = request_autenticada(
        client,
        "POST",
        "/admin/api/systems",
        json={
            "nome": "Sistema de Protocolo",
            "sigla": "SIP",
            "finalidade": "Registro de processos administrativos.",
            "descricao": "Acesso institucional.",
            "url_oficial": "https://sistemas.tjma.jus.br/protocolo",
            "categoria": "Administrativo",
            "aliases": ["protocolo", "SIP"],
            "setor_responsavel_requisicoes": "",
            "setor_responsavel_incidentes": None,
            "informacoes_requisicao": None,
            "informacoes_incidente": None,
        },
    )
    assert criado.status_code == 201, criado.text
    sistema = criado.json()
    assert sistema["ativo"] is True
    assert sistema["aliases"] == ["protocolo", "SIP"]
    assert sistema["setor_responsavel_requisicoes"] is None

    detalhe = client.get(f"/admin/api/systems/{sistema['id']}")
    assert detalhe.status_code == 200
    assert detalhe.json()["nome"] == "Sistema de Protocolo"
    filtrado = client.get(
        "/admin/api/systems",
        params={"busca": "protocolo", "categoria": "Administrativo", "ativo": "true"},
    )
    assert [item["id"] for item in filtrado.json()] == [sistema["id"]]
    busca_vazia = client.get("/admin/api/systems", params={"busca": "   "})
    assert [item["id"] for item in busca_vazia.json()] == [sistema["id"]]

    editado = request_autenticada(
        client,
        "PATCH",
        f"/admin/api/systems/{sistema['id']}",
        json={"finalidade": "Finalidade atualizada.", "aliases": ["SIP novo"]},
    )
    assert editado.status_code == 200
    assert editado.json()["aliases"] == ["SIP novo"]
    assert editado.json()["finalidade"] == "Finalidade atualizada."

    aliases_limpos = request_autenticada(
        client,
        "PATCH",
        f"/admin/api/systems/{sistema['id']}",
        json={"aliases": None},
    )
    assert aliases_limpos.status_code == 200
    assert aliases_limpos.json()["aliases"] == []

    desativado = request_autenticada(
        client,
        "PATCH",
        f"/admin/api/systems/{sistema['id']}/status",
        json={"ativo": False},
    )
    assert desativado.status_code == 200
    assert desativado.json()["ativo"] is False
    assert client.get("/admin/api/systems", params={"ativo": "true"}).json() == []
    reativado = request_autenticada(
        client,
        "PATCH",
        f"/admin/api/systems/{sistema['id']}/status",
        json={"ativo": True},
    )
    assert reativado.status_code == 200
    assert reativado.json()["ativo"] is True

    with factory() as session:
        auditorias = session.query(Auditoria).all()
        assert {registro.acao for registro in auditorias} >= {
            "cadastro",
            "edicao",
            "desativacao",
            "reativacao",
        }
        assert all(registro.entidade == "sistema_institucional" for registro in auditorias)


def test_operador_pode_manter_sistema_mas_nao_alterar_status(catalog_client):
    client, _ = catalog_client
    assert fazer_login(
        client,
        "operador.catalogo",
        "senha-operador-catalogo-segura",
    ).status_code == 200

    criado = request_autenticada(
        client,
        "POST",
        "/admin/api/systems",
        json={"nome": "Sistema de Atendimento"},
    )
    assert criado.status_code == 201
    sistema_id = criado.json()["id"]
    alterado = request_autenticada(
        client,
        "PATCH",
        f"/admin/api/systems/{sistema_id}",
        json={"categoria": "Atendimento"},
    )
    assert alterado.status_code == 200
    status = request_autenticada(
        client,
        "PATCH",
        f"/admin/api/systems/{sistema_id}/status",
        json={"ativo": False},
    )
    assert status.status_code == 403


def test_alteracao_de_sistema_exige_csrf(catalog_client):
    client, _ = catalog_client
    assert fazer_login(client).status_code == 200
    resposta = client.post("/admin/api/systems", json={"nome": "Sistema"})

    assert resposta.status_code == 403


def test_migracao_aditiva_idempotente_preserva_tabelas_existentes():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE unidades (id INTEGER PRIMARY KEY, nome TEXT NOT NULL)"
        )
        connection.exec_driver_sql(
            "INSERT INTO unidades (id, nome) VALUES (7, 'Unidade preservada')"
        )

    assert criar_tabelas_catalogo_sistemas(engine) is True
    assert criar_tabelas_catalogo_sistemas(engine) is False
    with engine.begin() as connection:
        assert connection.exec_driver_sql(
            "SELECT id, nome FROM unidades"
        ).all() == [(7, "Unidade preservada")]
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []

    tabelas = set(inspect(engine).get_table_names())
    assert "sistemas_institucionais" in tabelas
    assert "sistemas_institucionais_aliases" in tabelas
    engine.dispose()


def test_migracao_recusa_tabela_de_catalogo_incompativel_sem_altera_la():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE sistemas_institucionais (id INTEGER PRIMARY KEY, nome TEXT)"
        )

    with pytest.raises(RuntimeError, match="estrutura incompatível"):
        criar_tabelas_catalogo_sistemas(engine)

    assert set(inspect(engine).get_table_names()) == {"sistemas_institucionais"}
    engine.dispose()
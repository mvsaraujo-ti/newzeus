from pathlib import Path


FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend" / "admin"


def test_painel_expoe_catalogo_e_campos_previstos_no_backend():
    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    script = (FRONTEND_DIR / "admin.js").read_text(encoding="utf-8")

    assert 'data-view="systems"' in html
    assert 'id="systems-view"' in html
    for field_id in (
        "system-name",
        "system-acronym",
        "system-purpose",
        "system-description",
        "system-url",
        "system-category-input",
        "system-aliases",
        "system-request-sector",
        "system-incident-sector",
        "system-request-info",
        "system-incident-info",
    ):
        assert f'id="{field_id}"' in html

    assert '"/admin/api/systems"' in script
    assert '"/admin/api/systems?limit=500"' in script
    assert '`/admin/api/systems/${systemId}/status`' in script
    assert "headers.set(\"X-CSRF-Token\", state.csrfToken)" in script
    assert 'if (state.user.perfil === "administrador")' in script


def test_catalogo_renderiza_dados_com_text_nodes_e_filtra_por_status():
    script = (FRONTEND_DIR / "admin.js").read_text(encoding="utf-8")

    assert 'badge.textContent = system.ativo ? "Ativo" : "Inativo"' in script
    assert 'params.set("ativo", active)' in script
    assert 'name.textContent = system.nome' in script
    assert "element.textContent = value ??" in script
    assert 'link.rel = "noopener noreferrer"' in script
    assert '["http:", "https:"]' in script
    assert "innerHTML" not in script
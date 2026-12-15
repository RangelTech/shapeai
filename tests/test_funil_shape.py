"""Funil do Shape (spec 106): quiz, prévia, cardápio calculado e PDF de cada porta."""
import itertools
import json
import os
from pathlib import Path

os.environ["SHAPEAI_SEM_APP"] = "1"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import funil_shape, plano28  # noqa: E402
from app.config import Config  # noqa: E402
from app.main import criar_app  # noqa: E402

CORPO = {"nome": "Maria Aparecida", "sexo": "f", "idade": "38", "altura": "162", "peso": "74,5", "atividade": "leve",
         "local": "casa_sem", "dias": "3", "restricoes": ["nenhuma"]}
RESP = {"emagrecer": CORPO, "barriga": dict(CORPO, incomoda="gordura"),
        "pelvico": {"nome": "Ana Paula", "sexo": "f", "situacao": "pos_parto", "escape": "as_vezes", "idade": "34", "tempo": "10"}}


@pytest.fixture
def c(tmp_path):
    return TestClient(criar_app(Config(dados=str(tmp_path), segredo_sessao="s", dev=True)))


@pytest.mark.parametrize("porta", list(RESP))
def test_pagina_quiz_e_previa(c, porta):
    assert c.get(f"/q/{porta}").status_code == 200
    q = c.get(f"/api/funil/quiz/{porta}").json()
    assert q["passos"] and q["marca"] == "Shape"
    assert "zap" not in [o["codigo"] for o in q["ofertas"]]
    r = c.post("/api/funil/lead", json={"porta": porta, "respostas": RESP[porta], "dados": {"email": "a@b.com"}})
    assert r.status_code == 200, r.text
    pv = r.json()["previa"]
    assert pv["titulo"].startswith("Maria" if porta != "pelvico" else "Ana") and pv["bloqueado"]


def test_dado_errado_da_erro_legivel(c):
    r = c.post("/api/funil/lead", json={"porta": "emagrecer", "respostas": dict(CORPO, altura="1,62"), "dados": {"email": "a@b.com"}})
    assert r.status_code == 422 and "altura" in r.text


def test_cardapio_bate_a_meta_e_respeita_restricoes():
    for kg, sexo in ((58, "f"), (74.5, "f"), (95, "m"), (130, "m")):
        p = plano28.pessoa({"porta": "emagrecer", "respostas": dict(CORPO, peso=str(kg), sexo=sexo, restricoes=["vegetariano", "sem_lactose", "sem_gluten"])})
        dias, media = plano28.cardapio(p)
        assert abs(media - p["num"]["calorias_alvo"]) / p["num"]["calorias_alvo"] < 0.08, (kg, media, p["num"])
        nomes = {a for d in dias for v in d.values() for a, q, m in v}
        assert not nomes & {"frango", "patinho moído", "tilápia", "atum em água", "iogurte natural", "leite desnatado", "queijo branco",
                            "pão francês", "pão integral", "macarrão", "aveia"}


def test_agenda_tem_os_dias_pedidos():
    for d in (2, 3, 4, 5):
        ag = plano28._agenda(d)
        assert len(ag) == 7 and sum(x in "AB" for x in ag) >= 2


def test_todo_exercicio_dos_treinos_existe_com_foto():
    ids = {x for t in plano28.TREINOS.values() for v in t.values() for x in v} | set(plano28.ABDOMEN)
    for i in ids:
        assert i in plano28.EX and (plano28.EX_DIR / i / "0.webp").exists(), i


def test_toda_combinacao_de_adicionais_tem_oferta():
    raiz = Path(__file__).resolve().parent.parent / "funil_ofertas.json"
    ofs, combos = funil_shape.carregar(raiz)
    for porta, it in ofs.items():
        extras = [k for k in it if k not in ("principal", "zap")]
        for n in range(1, len(extras) + 1):
            for comb in itertools.combinations(sorted(extras), n):
                assert combos[porta].get("+".join(comb)), (porta, comb)


@pytest.mark.parametrize("porta,itens,n", [("emagrecer", ["principal", "receitas"], 2), ("barriga", ["principal"], 1), ("pelvico", ["principal", "barriga"], 2)])
def test_gera_os_pdfs(monkeypatch, porta, itens, n):
    pytest.importorskip("weasyprint")
    lead = {"porta": porta, "respostas": RESP[porta], "dados": {}}
    arqs = funil_shape.gerar(lead, itens)
    assert len(arqs) == n and all(b[:4] == b"%PDF" for _, b, _ in arqs)


def test_quizzes_validos():
    for f in (Path(__file__).resolve().parent.parent / "quizzes").glob("*.json"):
        q = json.loads(f.read_text(encoding="utf-8"))
        assert q["passos"][-1]["tipo"] == "dados" and not q["resultado"].get("contador")

"""Diário de calorias: a pessoa fotografa o prato (ou descreve), a IA de visão estima alimentos, porções, kcal e macros,
e o painel soma o dia contra a meta calculada em app/fitness.py. A estimativa é editável: a pessoa corrige e o total refaz."""
from __future__ import annotations

import json
import re

from app.db import Banco, agora

ESQUEMA = """
CREATE TABLE IF NOT EXISTS refeicoes (id INTEGER PRIMARY KEY, usuario INTEGER NOT NULL, dia TEXT NOT NULL, foto TEXT NOT NULL DEFAULT '',
  nome TEXT NOT NULL DEFAULT '', itens TEXT NOT NULL DEFAULT '[]', kcal REAL NOT NULL DEFAULT 0, proteina REAL NOT NULL DEFAULT 0,
  carbo REAL NOT NULL DEFAULT 0, gordura REAL NOT NULL DEFAULT 0, origem TEXT NOT NULL DEFAULT 'foto', criado REAL NOT NULL);
CREATE INDEX IF NOT EXISTS refeicoes_usuario ON refeicoes(usuario, dia);
"""

PROMPT = """Você é nutricionista e estima calorias de refeições brasileiras {modo}.
Liste cada alimento visível com porção em gramas ou medida caseira, kcal e macros (g). Seja realista com porções de prato feito.
Se não for comida, responda {{"comida":false}}.
Responda SÓ com JSON:
{{"comida":true,"nome":"nome curto da refeição","itens":[{{"alimento":"arroz branco","porcao":"4 colheres (100 g)","kcal":130,"proteina":2.5,"carbo":28,"gordura":0.3}}],
"dica":"uma frase curta e gentil para a meta da pessoa"}}"""

FOTOS_GRATIS_DIA = 3


def preparar(db: Banco) -> None:
    db.con.executescript(ESQUEMA)


def prompt(foto: bool) -> str:
    return PROMPT.format(modo="pela foto do prato" if foto else "pela descrição da pessoa")


def _num(v) -> float:
    try:
        return max(0.0, round(float(v), 1))
    except (TypeError, ValueError):
        return 0.0


def ler(txt: str) -> dict:
    txt = re.sub(r"```(json)?", "", txt or "")
    try:
        d = json.loads(re.sub(r",\s*([}\]])", r"\1", txt[txt.find("{"):txt.rfind("}") + 1]), strict=False)
    except ValueError:
        return {"comida": False}
    if d.get("comida") is False:
        return {"comida": False}
    itens = []
    for it in (d.get("itens") if isinstance(d.get("itens"), list) else [])[:15]:
        if isinstance(it, dict) and str(it.get("alimento") or "").strip():
            itens.append({"alimento": str(it["alimento"])[:80], "porcao": str(it.get("porcao") or "")[:60],
                          **{k: _num(it.get(k)) for k in ("kcal", "proteina", "carbo", "gordura")}})
    if not itens:
        return {"comida": False}
    return {"comida": True, "nome": str(d.get("nome") or "Refeição")[:60], "itens": itens, "dica": str(d.get("dica") or "")[:200]}


def totais(itens: list[dict]) -> dict:
    return {k: round(sum(_num(i.get(k)) for i in itens), 1) for k in ("kcal", "proteina", "carbo", "gordura")}


def salvar(db: Banco, usuario: int, dia: str, d: dict, foto: str = "", origem: str = "foto") -> dict:
    t = totais(d["itens"])
    rid = db.exec("INSERT INTO refeicoes(usuario,dia,foto,nome,itens,kcal,proteina,carbo,gordura,origem,criado) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (usuario, dia, foto, d.get("nome") or "Refeição", json.dumps(d["itens"], ensure_ascii=False), t["kcal"], t["proteina"],
                   t["carbo"], t["gordura"], origem, agora())).lastrowid
    return um(db, usuario, rid)


def um(db: Banco, usuario: int, rid: int) -> dict | None:
    r = db.um("SELECT * FROM refeicoes WHERE id=? AND usuario=?", (rid, usuario))
    if r:
        r["itens"] = json.loads(r["itens"])
        r["url"] = f"/api/fotos/{r['foto']}" if r["foto"] else ""
    return r


def atualizar(db: Banco, usuario: int, rid: int, b: dict) -> dict:
    r = um(db, usuario, rid)
    if not r:
        raise KeyError(rid)
    itens = ler(json.dumps({"comida": True, "itens": b.get("itens")}))["itens"] if b.get("itens") else r["itens"]
    t = totais(itens)
    db.exec("UPDATE refeicoes SET nome=?, itens=?, kcal=?, proteina=?, carbo=?, gordura=? WHERE id=? AND usuario=?",
            (str(b.get("nome") or r["nome"])[:60], json.dumps(itens, ensure_ascii=False), t["kcal"], t["proteina"], t["carbo"], t["gordura"], rid, usuario))
    return um(db, usuario, rid)


def apagar(db: Banco, usuario: int, rid: int) -> None:
    db.exec("DELETE FROM refeicoes WHERE id=? AND usuario=?", (rid, usuario))


def fotos_hoje(db: Banco, usuario: int, dia: str) -> int:
    return db.um("SELECT COUNT(*) n FROM refeicoes WHERE usuario=? AND dia=? AND origem='foto'", (usuario, dia))["n"]


def do_dia(db: Banco, usuario: int, dia: str) -> dict:
    lista = db.todos("SELECT * FROM refeicoes WHERE usuario=? AND dia=? ORDER BY criado", (usuario, dia))
    for r in lista:
        r["itens"] = json.loads(r["itens"])
        r["url"] = f"/api/fotos/{r['foto']}" if r["foto"] else ""
    return {"dia": dia, "refeicoes": lista, "total": {k: round(sum(r[k] for r in lista), 1) for k in ("kcal", "proteina", "carbo", "gordura")}}


def semana(db: Banco, usuario: int, desde: str) -> list[dict]:
    return db.todos("SELECT dia, ROUND(SUM(kcal)) kcal, ROUND(SUM(proteina)) proteina FROM refeicoes WHERE usuario=? AND dia>=? GROUP BY dia ORDER BY dia",
                    (usuario, desde))

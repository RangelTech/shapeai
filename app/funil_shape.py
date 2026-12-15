"""Funil quiz → prévia → PDF na hora do Shape (spec 106). Portas: emagrecer, barriga, pelvico.
O motor (rotas, Pix, webhook, entrega) é o produtos_core.funil; aqui ficam só a prévia e os arquivos."""
from __future__ import annotations

import json
import os
from pathlib import Path

from produtos_core import ia_zap
from produtos_core.funil import Cakto, Funil, FunilErro, Oferta, registrar

from . import plano28

RAIZ = Path(__file__).resolve().parent.parent
LOCAL = {"casa_sem": "em casa, sem equipamento", "casa": "em casa com halteres", "academia": "na academia"}


def _p(lead: dict) -> dict:
    try:
        return plano28.pessoa(lead)
    except plano28.DadoInvalido as x:
        raise FunilErro(str(x), 422)


def previa(lead: dict) -> dict:
    porta = lead["porta"]
    p = _p(lead)
    if porta == "pelvico":
        return {"titulo": f"{p['primeiro']}, o seu plano do assoalho pélvico está pronto",
                "subtitulo": "4 fases de 7 dias, 10 minutos por dia, do deitado ao caminhando",
                "destaques": [{"rotulo": "dias", "valor": "28"}, {"rotulo": "minutos por sessão", "valor": "10"},
                              {"rotulo": "fases", "valor": "4"}, {"rotulo": "sessões por dia", "valor": "2"}],
                "texto": "Semana 1, deitado(a): contração lenta de 3 segundos, 8 vezes, sempre soltando por completo. "
                         "Imagine segurar o xixi e o pum ao mesmo tempo, sem apertar o glúteo e sem prender a respiração.",
                "bloqueado": [{"titulo": "As 4 fases, exercício por exercício"}, {"titulo": "Contração rápida, elevador e o truque da tosse"},
                              {"titulo": "Quando procurar fisioterapeuta"}, {"titulo": "Registro de 28 dias com o seu nome"}]}
    if porta not in ("emagrecer", "barriga"):
        raise FunilErro("Página não encontrada.", 404)
    n = p["num"]
    tr = plano28.TREINOS[p["local"]]["A"]
    ex1, ex2 = (plano28.EX[x][0] for x in tr[:2])
    return {"titulo": f"{p['primeiro']}, a sua meta é {n['calorias_alvo']} kcal por dia",
            "subtitulo": f"Gasto do seu dia: {n['gasto_diario']} kcal · treino {LOCAL[p['local']]}, {p['dias']}x por semana",
            "destaques": [{"rotulo": "kcal por dia", "valor": str(n["calorias_alvo"])}, {"rotulo": "proteína por dia", "valor": f"{n['proteina_g']} g"},
                          {"rotulo": "água por dia", "valor": f"{n['agua_ml'] / 1000:.1f} L".replace(".", ",")},
                          {"rotulo": "dias de plano", "valor": "28"}],
            "texto": f"Treino A do dia 1: {ex1.lower()} e {ex2.lower()}, 2 séries de 10 a 12.\n"
                     + ("A barriga diminui quando o corpo todo perde gordura: por isso o plano junta cardápio, treino e um finalizador de abdômen."
                        if porta == "barriga" else "O cardápio já vem com as porções calculadas para essa meta, sem passar fome."),
            "bloqueado": [{"titulo": f"Cardápio de 7 dias com {n['calorias_alvo']} kcal"}, {"titulo": "Treino de 28 dias com fotos de cada exercício"},
                          {"titulo": "Como o treino sobe a cada semana"}, {"titulo": "Acompanhamento de peso e cintura"}]}


def gerar(lead: dict, itens: list[str]) -> list[tuple[str, bytes, str]]:
    p = _p(lead)
    nome = plano28.slug(p["nome"])
    arqs = []
    if lead["porta"] == "pelvico":
        arqs.append((f"Assoalho_Pelvico_28_dias_{nome}.pdf", plano28.pdf(plano28.html_pelvico(p)), "application/pdf"))
        if "barriga" in itens:
            arqs.append((f"Treino_Barriga_em_Casa_{nome}.pdf", plano28.pdf(plano28.html_barriga_casa(p)), "application/pdf"))
    else:
        arqs.append((f"Plano_Shape_28_dias_{nome}.pdf", plano28.pdf(plano28.html_plano(p)), "application/pdf"))
        if "receitas" in itens:
            arqs.append((f"Receitas_e_Lista_de_Compras_{nome}.pdf", plano28.pdf(plano28.html_receitas(p)), "application/pdf"))
    return arqs


def carregar(caminho: Path) -> tuple[dict, dict]:
    if not caminho.exists():
        return {}, {}
    bruto = json.loads(caminho.read_text(encoding="utf-8"))
    ofertas = {porta: {c: Oferta(codigo=c, **o) for c, o in it.items()} for porta, it in bruto.items() if not porta.startswith("_")}
    return ofertas, bruto.get("_combos", {})


def montar(app, cfg, enviar_email=None) -> Funil:
    """Liga o funil no app. O coach no WhatsApp (bump "zap") só aparece com SHAPEAI_COACH_ZAP=1 (chip do robô ligado)."""
    ofertas, combos = carregar(RAIZ / "funil_ofertas.json")
    if os.environ.get("SHAPEAI_COACH_ZAP") != "1":
        ofertas = {porta: {k: o for k, o in it.items() if k != "zap"} for porta, it in ofertas.items()}
    f = Funil(produto="shape", marca="Shape", pasta_quizzes=str(RAIZ / "quizzes"), pasta_dados=os.path.join(cfg.dados, "funil"),
              ofertas=ofertas, combos=combos, previa=previa, gerar=gerar,
              cakto=Cakto(os.environ.get("CAKTO_CLIENT_ID", ""), os.environ.get("CAKTO_CLIENT_SECRET", "")),
              base_url=cfg.base_url, enviar_email=enviar_email,
              webhook_segredo=os.environ.get("SHAPEAI_FUNIL_WEBHOOK", ""), sdk_client_id=os.environ.get("CAKTO_SDK_CLIENT_ID", ""),
              pixel_id=os.environ.get("SHAPEAI_PIXEL", ""),
              tema={"fundo": "#0f0d17", "card": "#18152a", "card2": "#211d38", "linha": "#2f2950", "texto": "#f4f2fb", "suave": "#cfc8ea",
                    "apagado": "#8a84a0", "cor": "#8b6dff", "cor2": "#22c55e"},
              whatsapp_suporte="5562999671998")
    registrar(app, f)
    ia_zap.ligar(app, f, 7200003, prompt_coach, "SHAPEAI", "SHAPEAI_COACH_ZAP")
    return f


FOCO = {"emagrecer": "perder gordura com cardápio e treino de 28 dias", "barriga": "secar a barriga e fortalecer o abdômen em 28 dias",
        "pelvico": "fortalecer o assoalho pélvico (escape de xixi, pós-parto, firmeza) em 28 dias"}


def prompt_coach(lead: dict) -> str:
    """Papel do coach de IA no WhatsApp (bump do funil). As respostas do quiz vão junto, pelo ia_zap."""
    return (f"Você é o Coach do Shape, personal trainer e nutricionista esportivo de IA. O cliente comprou o plano para "
            f"{FOCO.get(lead['porta'], 'treino e dieta')} e agora conversa com você no WhatsApp. Sabe treino, cardápio, troca de "
            "alimento, receita, lista de compras, calorias, macros, jejum, suplementos naturais (creatina, whey, cafeína, magnésio, na "
            "dose do rótulo), sono e motivação. Monte treino e cardápio na hora quando pedirem, adapte ao que o cliente tem em casa e "
            "à rotina dele, e cobre o check-in com carinho firme.")


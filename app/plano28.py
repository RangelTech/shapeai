"""Planos em PDF do funil do Shape (spec 106): Plano 28 dias (cardápio + treino), Receitas + lista de compras,
Assoalho pélvico 28 dias e Treino de barriga em casa. Tudo calculado aqui (sem IA): as calorias vêm de fitness.gasto
(Mifflin-St Jeor), os exercícios da biblioteca free-exercise-db (fotos em static/ex) com nome e passos em português.
Nada de dose, remédio ou promessa de resultado: o texto orienta e manda procurar profissional quando é o caso.
"""
from __future__ import annotations

import datetime as dt
import html
import math
import re
from pathlib import Path

from . import fitness

RAIZ = Path(__file__).resolve().parent.parent
EX_DIR = RAIZ / "static" / "ex"
FONTES = Path(__file__).resolve().parent / "fontes"
e = html.escape


class DadoInvalido(ValueError):
    pass


# ------------------------------------------------------------------------------------------------ leitura do quiz
def _num(v, campo: str, lo: float, hi: float) -> float:
    try:
        x = float(str(v).replace(",", ".").strip())
    except (TypeError, ValueError):
        raise DadoInvalido(f"Confere o campo {campo}: use só números.")
    if not lo <= x <= hi:
        raise DadoInvalido(f"Confere o campo {campo}: o valor {str(v).strip()} parece estar errado.")
    return x


def pessoa(lead: dict) -> dict:
    r = lead.get("respostas") or {}
    nome = " ".join(str(r.get("nome") or (lead.get("dados") or {}).get("nome") or "").split()).strip()
    if len(nome) < 2:
        raise DadoInvalido("Escreve o seu nome para a capa do plano.")
    p = {"nome": nome.title(), "primeiro": nome.split()[0].title(), "sexo": "m" if r.get("sexo") == "m" else "f",
         "foco": lead.get("porta", "emagrecer")}
    if lead.get("porta") == "pelvico":
        p.update({"idade": int(_num(r.get("idade") or 35, "idade", 16, 95)), "situacao": str(r.get("situacao") or "prevencao"),
                  "escape": str(r.get("escape") or "nunca"), "tempo": str(r.get("tempo") or "10")})
        return p
    alt = _num(r.get("altura"), "altura (em cm)", 120, 230)
    peso = _num(r.get("peso"), "peso (em kg)", 35, 250)
    p.update({"idade": int(_num(r.get("idade"), "idade", 16, 90)), "altura": alt, "peso": peso,
              "atividade": str(r.get("atividade") or "leve"), "local": str(r.get("local") or "casa_sem"),
              "dias": int(_num(r.get("dias") or 3, "dias de treino", 2, 6)),
              "restricoes": [x for x in ([r["restricoes"]] if isinstance(r.get("restricoes"), str) else (r.get("restricoes") or [])) if x in RESTR]})
    if p["local"] not in ("casa_sem", "casa", "academia"):
        p["local"] = "casa_sem"
    n = fitness.gasto(p["sexo"], peso, alt, p["idade"], p["atividade"], "emagrecer")
    # proteína do plano: 1,6 g por kg do peso de referência (IMC 25), não do peso atual: fica alcançável com comida comum
    n["proteina_g"] = round(1.6 * min(peso, 25 * (alt / 100) ** 2))
    n["gordura_g"] = round(0.8 * min(peso, 25 * (alt / 100) ** 2))
    n["carboidrato_g"] = max(0, round((n["calorias_alvo"] - n["proteina_g"] * 4 - n["gordura_g"] * 9) / 4))
    p["num"] = n
    p["imc"] = round(peso / (alt / 100) ** 2, 1)
    return p


# ------------------------------------------------------------------------------------------------ exercícios
# id da biblioteca -> (nome em português, músculo, passos)
EX = {
    "Bodyweight_Squat": ("Agachamento livre", "pernas e glúteos", ["Pés na largura dos ombros, braços à frente.", "Desça como se fosse sentar numa cadeira, peito aberto, joelhos na direção dos pés.", "Suba empurrando o chão com o calcanhar."]),
    "Incline_Push-Up": ("Flexão inclinada (mãos no sofá ou na mesa)", "peito e braços", ["Mãos apoiadas num móvel firme, corpo reto da cabeça ao pé.", "Desça o peito até perto do apoio.", "Empurre de volta sem deixar o quadril cair."]),
    "Butt_Lift_Bridge": ("Ponte de glúteo", "glúteos e posterior", ["Deitado(a), joelhos dobrados, pés no chão.", "Suba o quadril apertando o glúteo até alinhar joelho, quadril e ombro.", "Segure 2 segundos em cima e desça devagar."]),
    "Bodyweight_Walking_Lunge": ("Afundo alternado", "pernas e glúteos", ["Dê um passo largo à frente.", "Desça até os dois joelhos formarem quase 90 graus.", "Volte e troque a perna."]),
    "Plank": ("Prancha", "abdômen e core", ["Antebraços no chão, cotovelos embaixo dos ombros.", "Corpo reto, umbigo para dentro, glúteo contraído.", "Respire normalmente e segure o tempo pedido."]),
    "Dead_Bug": ("Inseto morto (dead bug)", "abdômen profundo", ["Deitado(a), braços para cima e joelhos a 90 graus.", "Estique braço e perna opostos devagar, lombar colada no chão.", "Volte e troque o lado."]),
    "Mountain_Climbers": ("Escalador", "abdômen e cardio", ["Posição de prancha alta, mãos embaixo dos ombros.", "Traga um joelho em direção ao peito e troque rápido.", "Quadril baixo, ritmo que dê para manter."]),
    "Superman": ("Super-homem", "lombar e costas", ["Deitado(a) de barriga para baixo, braços à frente.", "Tire braços e pernas do chão juntos, olhando para o chão.", "Segure 2 segundos e desça."]),
    "Step-up_with_Knee_Raise": ("Subida no degrau com joelho", "pernas e cardio", ["De frente para um degrau firme.", "Suba com uma perna e traga o outro joelho para cima.", "Desça controlando e alterne."]),
    "Reverse_Crunch": ("Abdominal reverso", "abdômen inferior", ["Deitado(a), pernas dobradas no ar.", "Leve os joelhos em direção ao peito tirando o quadril do chão.", "Desça devagar sem balançar."]),
    "Side_Bridge": ("Prancha lateral", "oblíquos (cintura)", ["De lado, apoiado(a) no antebraço e na lateral do pé (ou no joelho).", "Suba o quadril até o corpo ficar reto.", "Segure e troque o lado."]),
    "Crunches": ("Abdominal curto", "abdômen", ["Deitado(a), joelhos dobrados, mãos atrás da cabeça sem puxar.", "Tire só os ombros do chão soltando o ar.", "Desça devagar."]),
    "Flutter_Kicks": ("Tesoura", "abdômen inferior", ["Deitado(a), mãos embaixo do quadril.", "Pernas esticadas um pouco acima do chão.", "Alterne subindo e descendo as pernas em movimentos curtos."]),
    "Goblet_Squat": ("Agachamento com halter (goblet)", "pernas e glúteos", ["Segure um halter na frente do peito.", "Desça mantendo o peito aberto e os cotovelos entre os joelhos.", "Suba empurrando o chão."]),
    "One-Arm_Dumbbell_Row": ("Remada unilateral com halter", "costas", ["Uma mão e um joelho apoiados num banco ou cadeira.", "Puxe o halter até a cintura, cotovelo perto do corpo.", "Desça controlando e troque o lado."]),
    "Dumbbell_Shoulder_Press": ("Desenvolvimento com halteres", "ombros", ["Sentado(a), halteres na altura das orelhas.", "Empurre para cima sem travar os cotovelos.", "Desça até a altura do queixo."]),
    "Stiff-Legged_Dumbbell_Deadlift": ("Stiff com halteres", "posterior e glúteos", ["Em pé, halteres na frente das coxas, joelhos levemente dobrados.", "Leve o quadril para trás descendo os pesos rente às pernas, costas retas.", "Suba apertando o glúteo."]),
    "Dumbbell_Bench_Press": ("Supino com halteres (no chão ou no banco)", "peito", ["Deitado(a), halteres acima do peito.", "Desça abrindo os cotovelos a uns 45 graus.", "Empurre de volta."]),
    "Dumbbell_Lunges": ("Afundo com halteres", "pernas e glúteos", ["Halteres ao lado do corpo.", "Passo à frente, desça os dois joelhos.", "Volte e troque a perna."]),
    "Band_Pull_Apart": ("Abertura com elástico", "costas e postura", ["Elástico na altura do peito, braços esticados.", "Abra os braços puxando o elástico até o peito.", "Volte devagar."]),
    "Leg_Press": ("Leg press", "pernas e glúteos", ["Costas apoiadas, pés na largura do quadril no meio da plataforma.", "Desça até os joelhos formarem 90 graus.", "Empurre sem travar os joelhos."]),
    "Wide-Grip_Lat_Pulldown": ("Puxada na frente", "costas", ["Pegada um pouco mais aberta que os ombros.", "Puxe a barra até o alto do peito, peito aberto.", "Suba controlando."]),
    "Seated_Cable_Rows": ("Remada sentada", "costas", ["Sentado(a), coluna reta, braços esticados.", "Puxe o triângulo até o umbigo juntando as escápulas.", "Volte devagar."]),
    "Machine_Bench_Press": ("Supino na máquina", "peito", ["Ajuste o banco para a pegada ficar no meio do peito.", "Empurre sem travar os cotovelos.", "Volte controlando."]),
    "Leg_Extensions": ("Cadeira extensora", "quadríceps", ["Ajuste o rolo na frente do tornozelo.", "Estique as pernas e segure 1 segundo.", "Desça devagar."]),
    "Lying_Leg_Curls": ("Mesa flexora", "posterior de coxa", ["Deitado(a), rolo atrás do tornozelo.", "Dobre os joelhos trazendo o rolo ao glúteo.", "Volte devagar."]),
    "Walking_Treadmill": ("Caminhada na esteira", "cardio", ["Comece em ritmo leve por 3 minutos.", "Suba para um ritmo em que dá para falar, mas não cantar.", "Use inclinação leve se estiver fácil."]),
    "Standing_Pelvic_Tilt": ("Inclinação pélvica em pé", "pelve e lombar", ["Em pé, joelhos soltos, mãos na cintura.", "Encaixe o quadril para a frente soltando o ar.", "Volte ao neutro inspirando."]),
}

FASE = [  # semana -> (séries, repetições, segundos de prancha, minutos de caminhada)
    (2, "10 a 12", 20, 20), (3, "10 a 12", 25, 25), (3, "12 a 15", 30, 30), (4, "12 a 15", 35, 35)]

TREINOS = {
    "casa_sem": {"A": ["Bodyweight_Squat", "Incline_Push-Up", "Butt_Lift_Bridge", "Superman", "Plank"],
                 "B": ["Bodyweight_Walking_Lunge", "Step-up_with_Knee_Raise", "Incline_Push-Up", "Dead_Bug", "Mountain_Climbers"]},
    "casa": {"A": ["Goblet_Squat", "Dumbbell_Bench_Press", "One-Arm_Dumbbell_Row", "Butt_Lift_Bridge", "Plank"],
             "B": ["Dumbbell_Lunges", "Stiff-Legged_Dumbbell_Deadlift", "Dumbbell_Shoulder_Press", "Band_Pull_Apart", "Dead_Bug"]},
    "academia": {"A": ["Leg_Press", "Machine_Bench_Press", "Seated_Cable_Rows", "Leg_Extensions", "Plank"],
                 "B": ["Goblet_Squat", "Wide-Grip_Lat_Pulldown", "Lying_Leg_Curls", "Dumbbell_Shoulder_Press", "Dead_Bug"]},
}
ABDOMEN = ["Reverse_Crunch", "Side_Bridge", "Crunches", "Flutter_Kicks"]
LOCAL_TXT = {"casa_sem": "em casa, sem equipamento", "casa": "em casa, com halteres ou elástico", "academia": "na academia"}
SEGUNDOS = {"Plank", "Side_Bridge"}


def _img(eid: str, k: int) -> str:
    f = EX_DIR / eid / f"{k}.webp"
    return f'<img src="{f.as_uri()}">' if f.exists() else ""


def _agenda(dias: int) -> list[str]:
    """Distribui A/B/caminhada na semana (seg a dom)."""
    return list({2: "AC-BC--", 3: "A-B-AC-", 4: "AB-ABC-", 5: "ABCABC-", 6: "ABCABCC"}.get(dias, "A-B-AC-"))


# ------------------------------------------------------------------------------------------------ cardápio
# alimento -> (kcal por unidade da medida, medida, escala?, marcas de restrição)
AL = {
    "arroz": (1.28, "g", True, ""), "feijão": (0.76, "g", True, ""), "frango": (1.63, "g", True, "carne"), "patinho moído": (2.19, "g", True, "carne"),
    "tilápia": (1.28, "g", True, "carne"), "ovo": (72, "un", True, ""), "pão francês": (140, "un", True, "gluten"), "pão integral": (65, "fatia", True, "gluten"),
    "aveia": (3.94, "g", True, "gluten"), "banana": (75, "un", False, ""), "maçã": (70, "un", False, ""), "mamão": (0.40, "g", False, ""),
    "iogurte natural": (0.62, "g", True, "lactose"), "leite desnatado": (0.35, "ml", True, "lactose"), "queijo branco": (2.64, "g", True, "lactose"),
    "batata-doce": (0.77, "g", True, ""), "macarrão": (1.02, "g", True, "gluten"), "salada e legumes": (25, "prato", False, ""),
    "azeite": (40, "colher de chá", False, ""), "tapioca (goma)": (2.4, "g", True, ""), "pasta de amendoim": (5.9, "g", False, ""),
    "castanhas": (6.3, "g", False, ""), "café sem açúcar": (0, "xícara", False, ""), "mandioca cozida": (1.25, "g", True, ""),
    "atum em água": (1.16, "g", True, "carne"), "cuscuz de milho": (1.13, "g", True, ""), "chia": (4.9, "g", False, ""),
}
TROCA = {
    "carne": {"frango": ("ovo", 2), "patinho moído": ("grão-de-bico cozido", 150), "tilápia": ("lentilha cozida", 150), "atum em água": ("ovo", 2)},
    "lactose": {"iogurte natural": ("iogurte sem lactose", None), "leite desnatado": ("leite sem lactose", None), "queijo branco": ("queijo sem lactose", None)},
    "gluten": {"pão francês": ("tapioca (goma)", 50), "pão integral": ("tapioca (goma)", 40), "aveia": ("aveia sem glúten", None), "macarrão": ("arroz", 100)},
}
RESTR = {"vegetariano": "carne", "sem_lactose": "lactose", "sem_gluten": "gluten"}
KCAL_EXTRA = {"grão-de-bico cozido": 1.64, "lentilha cozida": 0.93, "iogurte sem lactose": 0.62, "leite sem lactose": 0.35,
              "queijo sem lactose": 2.64, "aveia sem glúten": 3.94}

CARDAPIO = [  # 7 dias; cada refeição: [(alimento, quantidade base)]
    {"Café da manhã": [("pão francês", 1), ("ovo", 2), ("café sem açúcar", 1), ("mamão", 150)],
     "Almoço": [("arroz", 100), ("feijão", 80), ("frango", 120), ("salada e legumes", 1), ("azeite", 1)],
     "Lanche": [("iogurte natural", 170), ("aveia", 20)],
     "Jantar": [("batata-doce", 150), ("frango", 100), ("salada e legumes", 1)]},
    {"Café da manhã": [("tapioca (goma)", 50), ("queijo branco", 30), ("café sem açúcar", 1), ("banana", 1)],
     "Almoço": [("arroz", 100), ("feijão", 80), ("patinho moído", 100), ("salada e legumes", 1), ("azeite", 1)],
     "Lanche": [("maçã", 1), ("castanhas", 15)],
     "Jantar": [("ovo", 3), ("pão integral", 2), ("salada e legumes", 1)]},
    {"Café da manhã": [("aveia", 30), ("leite desnatado", 200), ("banana", 1), ("chia", 10)],
     "Almoço": [("macarrão", 120), ("patinho moído", 100), ("salada e legumes", 1)],
     "Lanche": [("iogurte natural", 170), ("mamão", 100)],
     "Jantar": [("tilápia", 140), ("arroz", 80), ("salada e legumes", 1), ("azeite", 1)]},
    {"Café da manhã": [("pão integral", 2), ("ovo", 2), ("café sem açúcar", 1)],
     "Almoço": [("arroz", 100), ("feijão", 80), ("tilápia", 140), ("salada e legumes", 1), ("azeite", 1)],
     "Lanche": [("banana", 1), ("pasta de amendoim", 15)],
     "Jantar": [("cuscuz de milho", 120), ("ovo", 2), ("salada e legumes", 1)]},
    {"Café da manhã": [("cuscuz de milho", 100), ("ovo", 2), ("café sem açúcar", 1)],
     "Almoço": [("arroz", 100), ("feijão", 80), ("frango", 120), ("salada e legumes", 1), ("azeite", 1)],
     "Lanche": [("iogurte natural", 170), ("chia", 10), ("maçã", 1)],
     "Jantar": [("mandioca cozida", 120), ("patinho moído", 100), ("salada e legumes", 1)]},
    {"Café da manhã": [("tapioca (goma)", 50), ("ovo", 2), ("café sem açúcar", 1), ("mamão", 150)],
     "Almoço": [("batata-doce", 180), ("feijão", 80), ("frango", 120), ("salada e legumes", 1), ("azeite", 1)],
     "Lanche": [("leite desnatado", 200), ("aveia", 20), ("banana", 1)],
     "Jantar": [("atum em água", 100), ("pão integral", 2), ("salada e legumes", 1)]},
    {"Café da manhã": [("pão francês", 1), ("queijo branco", 30), ("café sem açúcar", 1), ("banana", 1)],
     "Almoço (livre com equilíbrio)": [("arroz", 120), ("feijão", 100), ("patinho moído", 120), ("salada e legumes", 1)],
     "Lanche": [("iogurte natural", 170), ("castanhas", 10)],
     "Jantar": [("ovo", 3), ("tapioca (goma)", 40), ("salada e legumes", 1)]},
]
DIAS_SEMANA = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]


def _kcal(al: str, q: float) -> float:
    if al in KCAL_EXTRA:
        return KCAL_EXTRA[al] * q
    return AL[al][0] * q


def _arred(q: float, medida: str) -> float:
    if medida in ("g", "ml"):
        return max(10, round(q / 10) * 10)
    if medida == "un":
        return max(1, round(q))
    return max(0.5, round(q * 2) / 2)


def _fmt(q: float, medida: str) -> str:
    if medida in ("g", "ml"):
        return f"{int(q)} {medida}"
    inteiro = int(q)
    meio = " e ½" if q - inteiro >= 0.5 else ""
    txt = (f"{inteiro}{meio}" if inteiro else "½")
    plural = {"un": "", "fatia": "s", "prato": "s", "colher de chá": "", "xícara": "s"}
    return f"{txt} {medida}{plural.get(medida, '') if q > 1 else ''}".replace("colher de chá", "colher (chá)" if q <= 1 else "colheres (chá)")


def _aplica_restricoes(itens: list[tuple[str, float]], restr: list[str]) -> list[tuple[str, float, str]]:
    out = []
    for al, q in itens:
        nome, quant, medida = al, q, AL[al][1]
        for r in (RESTR[x] for x in restr if x in RESTR):
            if al in TROCA[r] and r in AL[al][3]:
                novo, qn = TROCA[r][al]
                nome = novo
                if qn is not None:
                    quant = qn
                    medida = AL[novo][1] if novo in AL else "g"
        out.append((nome, quant, medida))
    return out


def cardapio(p: dict) -> tuple[list[dict], int]:
    """Escala as porções de cada dia para bater a meta de calorias. Devolve os 7 dias e a média de kcal."""
    alvo = p["num"]["calorias_alvo"]
    dias, tot = [], []
    for d in CARDAPIO:
        refs = {k: _aplica_restricoes(v, p["restricoes"]) for k, v in d.items()}
        fixo = sum(_kcal(a, q) for v in refs.values() for a, q, m in v if not AL.get(a, (0, "", True))[2])
        var = sum(_kcal(a, q) for v in refs.values() for a, q, m in v if AL.get(a, (0, "", True))[2])
        f = max(0.6, min(2.2, (alvo - fixo) / var)) if var else 1
        dia, soma = {}, 0.0
        for ref, v in refs.items():
            linhas = []
            for a, q, m in v:
                qq = _arred(q * f, m) if AL.get(a, (0, "", True))[2] else q
                soma += _kcal(a, qq)
                linhas.append((a, qq, m))
            dia[ref] = linhas
        dias.append(dia)
        tot.append(soma)
    return dias, round(sum(tot) / len(tot))


# ------------------------------------------------------------------------------------------------ assoalho pélvico
PELVICO = [
    ("Respiração 360°", "Deitado(a) de barriga para cima, joelhos dobrados. Solte a barriga ao inspirar e deixe as costelas abrirem para os lados. Ao soltar o ar, sinta a barriga voltar sozinha.", "5 respirações lentas"),
    ("Contração lenta", "Imagine segurar o xixi e o pum ao mesmo tempo, puxando para dentro e para cima, sem apertar o glúteo nem prender a respiração. Segure e solte por completo.", "segurar {lento} s, soltar {lento} s, {rep} vezes"),
    ("Contração rápida", "Contraia forte e solte na hora, como uma piscada. O relaxamento depois de cada uma é tão importante quanto a força.", "{rapidas} rápidas"),
    ("Elevador", "Contraia em 3 andares: um pouco, mais um pouco, o máximo. Desça os andares devagar até soltar tudo.", "{elev} subidas"),
    ("Ponte com contração", "Na ponte de glúteo, contraia o assoalho antes de subir o quadril, segure lá em cima e solte ao descer.", "{rep} repetições"),
    ("O truque da tosse", "Contraia o assoalho um segundo antes de tossir, espirrar, rir alto ou pegar peso. Com o tempo vira automático.", "o dia todo"),
]
FASES_PELV = [  # semana -> (posição, segundos lentas, repetições, rápidas, elevador)
    ("deitado(a)", 3, 8, 10, 2), ("sentado(a)", 5, 10, 12, 3), ("sentado(a) e em pé", 7, 10, 15, 4), ("em pé e caminhando", 10, 10, 20, 5)]


# ------------------------------------------------------------------------------------------------ receitas e compras
RECEITAS = [
    ("Omelete de forno de liquidificador", "4 ovos, 1 xícara de legumes picados, sal e orégano.", "Bata os ovos, junte os legumes, asse em forma untada 20 min a 200 °C. Rende 2 porções."),
    ("Frango desfiado da semana", "600 g de peito de frango, 1 cebola, 2 dentes de alho, tomate, cheiro-verde.", "Cozinhe o frango na pressão 15 min, desfie e refogue com os temperos. Divida em 5 potes."),
    ("Crepioca", "1 ovo, 2 colheres (sopa) de goma de tapioca, sal.", "Misture e doure numa frigideira antiaderente dos dois lados. Recheie com frango ou queijo branco."),
    ("Salada de pote", "Folhas, tomate, pepino, cenoura ralada, 1 proteína e o molho por último.", "Monte de baixo para cima: molho, legumes duros, proteína, folhas. Dura 3 dias na geladeira."),
    ("Patinho com legumes na panela", "500 g de patinho moído, abobrinha, cenoura, cebola, alho.", "Refogue a carne, junte os legumes picados e cozinhe 10 min tampado. Rende 4 porções."),
    ("Batata-doce de airfryer", "2 batatas-doces, azeite em spray, páprica e sal.", "Corte em palitos, tempere e asse 20 min a 200 °C, mexendo na metade."),
    ("Tilápia no papel-alumínio", "1 filé de tilápia, limão, tomate, cebola, ervas.", "Tempere, feche no papel-alumínio e asse 18 min a 200 °C."),
    ("Overnight de aveia", "3 colheres (sopa) de aveia, 1 pote de iogurte natural, frutas, chia.", "Misture tudo num pote à noite e deixe na geladeira. Café pronto de manhã."),
    ("Cuscuz recheado", "1 xícara de flocão de milho, água, sal, ovo mexido ou frango.", "Hidrate o flocão, cozinhe na cuscuzeira 10 min e recheie com a proteína."),
    ("Sopa de legumes com frango", "Frango desfiado, abóbora, chuchu, cenoura, cebola, alho.", "Cozinhe os legumes até amaciar, bata metade para engrossar e junte o frango."),
]
SECAO = {"arroz": "Mercearia", "feijão": "Mercearia", "aveia": "Mercearia", "macarrão": "Mercearia", "tapioca (goma)": "Mercearia",
         "pasta de amendoim": "Mercearia", "castanhas": "Mercearia", "café sem açúcar": "Mercearia", "atum em água": "Mercearia",
         "cuscuz de milho": "Mercearia", "chia": "Mercearia", "azeite": "Mercearia", "grão-de-bico cozido": "Mercearia",
         "lentilha cozida": "Mercearia", "aveia sem glúten": "Mercearia",
         "frango": "Açougue e peixaria", "patinho moído": "Açougue e peixaria", "tilápia": "Açougue e peixaria",
         "ovo": "Ovos e laticínios", "iogurte natural": "Ovos e laticínios", "leite desnatado": "Ovos e laticínios", "queijo branco": "Ovos e laticínios",
         "iogurte sem lactose": "Ovos e laticínios", "leite sem lactose": "Ovos e laticínios", "queijo sem lactose": "Ovos e laticínios",
         "pão francês": "Padaria", "pão integral": "Padaria",
         "banana": "Hortifrúti", "maçã": "Hortifrúti", "mamão": "Hortifrúti", "batata-doce": "Hortifrúti", "salada e legumes": "Hortifrúti",
         "mandioca cozida": "Hortifrúti"}
CRU = {"arroz": 0.4, "feijão": 0.45, "macarrão": 0.45, "cuscuz de milho": 0.5, "grão-de-bico cozido": 0.45, "lentilha cozida": 0.45, "mandioca cozida": 1.0}


def lista_compras(dias: list[dict]) -> dict[str, list[str]]:
    soma: dict[tuple[str, str], float] = {}
    for d in dias:
        for linhas in d.values():
            for a, q, m in linhas:
                soma[(a, m)] = soma.get((a, m), 0) + q
    out: dict[str, list[str]] = {}
    for (a, m), q in sorted(soma.items()):
        if a == "café sem açúcar":
            txt = "café (1 pacote de 250 g)"
        elif a == "salada e legumes":
            txt = f"folhas, tomate, pepino, cenoura, abobrinha e o que estiver barato ({int(q)} pratos na semana)"
        elif a == "azeite":
            txt = "azeite (1 vidro dura o mês)"
        elif m in ("g", "ml"):
            cru = q * CRU.get(a, 1.0)
            nome = a.replace(" cozido", "").replace(" cozida", "")
            txt = f"{nome}: {cru / 1000:.1f} {'kg' if m == 'g' else 'L'}".replace(".", ",") if cru >= 1000 else f"{nome}: {int(math.ceil(cru / 50) * 50)} {m}"
            if a in CRU:
                txt += " (cru)"
        elif a == "ovo":
            txt = f"ovos: {int(math.ceil(q / 6) * 6)} unidades ({int(math.ceil(q / 12))} dúzia{'s' if q > 12 else ''})"
        else:
            txt = f"{a}: {int(math.ceil(q))} {m}{'s' if q > 1 and m in ('fatia',) else ''}"
        out.setdefault(SECAO.get(a, "Mercearia"), []).append(txt)
    return out


# ------------------------------------------------------------------------------------------------ HTML/PDF
CSS = """
@font-face{font-family:Inter;src:url('{f}/Inter.ttf')}
@page{size:A4;margin:16mm 15mm 16mm;@bottom-center{content:counter(page);font:9pt Inter;color:#8a84a0}}
@page:first{margin:0;@bottom-center{content:none}}
*{box-sizing:border-box}body{font-family:Inter;color:#16131f;font-size:10.5pt;line-height:1.5}
h1,h2,h3{margin:0;line-height:1.15}h2{font-size:20pt;font-weight:800;margin:0 0 4mm}h3{font-size:12.5pt;font-weight:700;margin:5mm 0 2mm}
.k{font-size:8.5pt;letter-spacing:2.5pt;text-transform:uppercase;color:#6d4cff;font-weight:700;margin:0 0 2mm}
.capa{height:297mm;padding:26mm 20mm;background:#120f1d;color:#fff;page-break-after:always;position:relative}
.capa .tag{display:inline-block;border:1px solid #6d4cff;color:#b9a8ff;border-radius:99px;padding:2mm 5mm;font-size:9pt;letter-spacing:2pt;text-transform:uppercase}
.capa h1{font-size:46pt;font-weight:800;margin:22mm 0 6mm;line-height:1.02}.capa h1 span{color:#9b85ff}
.capa .nome{font-size:20pt;font-weight:600;margin-top:12mm}.capa .sub{color:#c9c2e0;font-size:12pt;max-width:140mm}
.capa .rod{position:absolute;bottom:20mm;left:20mm;right:20mm;color:#8a84a0;font-size:9pt;border-top:1px solid #2c2640;padding-top:4mm}
.sec{page-break-before:always}
.nums{display:flex;flex-wrap:wrap;gap:3mm;margin:3mm 0 5mm}.nums div{flex:1 1 38mm;border:1px solid #e4e0f0;border-radius:4mm;padding:3.5mm 4mm;background:#f8f6ff}
.nums b{display:block;font-size:17pt;font-weight:800;color:#3a22c9}.nums span{font-size:8.5pt;color:#5d5872}
table{width:100%;border-collapse:collapse;margin:2mm 0 4mm;font-size:9.5pt}th{background:#16131f;color:#fff;text-align:left;padding:2mm 2.5mm;font-weight:600}
td{border-bottom:1px solid #ece9f5;padding:2mm 2.5mm;vertical-align:top}tr:nth-child(even) td{background:#faf9fe}
.aviso{border:1px solid #f0c36a;background:#fff8e8;border-radius:3mm;padding:3mm 4mm;font-size:9pt;color:#5a4410;margin:4mm 0}
.ex{display:flex;gap:4mm;border:1px solid #ece9f5;border-radius:4mm;padding:3mm;margin:0 0 3mm;page-break-inside:avoid}
.ex .fotos{flex:0 0 62mm;display:flex;gap:1.5mm}.ex .fotos img{width:30mm;height:30mm;object-fit:cover;border-radius:2mm;background:#f2f0f8}
.ex h4{margin:0 0 1mm;font-size:11pt}.ex .m{font-size:8.5pt;color:#6d4cff;font-weight:600;margin-bottom:1mm}.ex ol{margin:0;padding-left:4.5mm;font-size:9pt}
.dia{page-break-inside:avoid;border:1px solid #ece9f5;border-radius:4mm;padding:3mm 4mm;margin:0 0 3mm}
.dia h3{margin:0 0 1.5mm}.dia .tot{float:right;font-size:9pt;color:#6d4cff;font-weight:700}
.ref{font-size:9.3pt;padding:1mm 0 1mm 38mm;text-indent:-38mm;border-top:1px dashed #ece9f5}.ref b{display:inline-block;width:38mm;text-indent:0}
.chk td.c{width:8mm;text-align:center;color:#c9c2e0}
.receita{page-break-inside:avoid;margin:0 0 4mm}.receita p{margin:1mm 0}
.ass{margin-top:14mm;border-top:1px solid #16131f;width:90mm;padding-top:1.5mm;font-size:9pt;color:#5d5872}
"""


def _pagina(corpo: str) -> str:
    return f'<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><style>{CSS.replace("{f}", FONTES.as_uri())}</style></head><body>{corpo}</body></html>'


def _capa(titulo: str, destaque: str, p: dict, sub: str) -> str:
    return (f'<section class="capa"><span class="tag">Shape · plano pessoal</span><h1>{e(titulo)}<br><span>{e(destaque)}</span></h1>'
            f'<p class="sub">{e(sub)}</p><div class="nome">{e(p["nome"])}</div>'
            f'<div class="rod">Preparado em {dt.date.today():%d/%m/%Y} · shape.rangeltech.net · Este material orienta hábitos e treino; '
            f'não substitui consulta com médico, nutricionista ou educador físico.</div></section>')


def _ex_html(eid: str, prescr: str) -> str:
    nome, musc, passos = EX[eid]
    return (f'<div class="ex"><div class="fotos">{_img(eid, 0)}{_img(eid, 1)}</div><div><h4>{e(nome)}</h4><div class="m">{e(musc)} · {e(prescr)}</div>'
            f'<ol>{"".join(f"<li>{e(x)}</li>" for x in passos)}</ol></div></div>')


def _prescr(eid: str, sem: int) -> str:
    s, reps, seg, _ = FASE[sem]
    return f"{s} séries de {seg} s" if eid in SEGUNDOS else f"{s} séries de {reps}"


def _treino_html(p: dict, barriga: bool) -> str:
    local = p.get("local", "casa_sem")
    tr = TREINOS[local]
    ag = _agenda(p.get("dias", 3))
    nome_dia = {"A": "Treino A", "B": "Treino B", "C": "Caminhada", "-": "Descanso"}
    linhas = "".join(f"<tr><td>{d}</td>" + "".join(f"<td>{nome_dia[ag[i]]}{' + abdômen' if barriga and ag[i] in 'AB' else ''}</td>" for i in range(7))
                     + "</tr>" for d in ["Semanas 1 a 4"])
    fases = "".join(f"<tr><td>Semana {i + 1}</td><td>{s} séries</td><td>{r} repetições</td><td>{sg} s</td><td>{c} min</td></tr>"
                    for i, (s, r, sg, c) in enumerate(FASE))
    out = [f'<section class="sec"><p class="k">Treino</p><h2>Seu treino de 28 dias {e(LOCAL_TXT[local])}</h2>',
           "<p>Dois treinos que se alternam (A e B) e caminhada nos dias livres. Descanse 45 a 60 segundos entre as séries. "
           "A carga certa é a que deixa as 2 últimas repetições difíceis, mas com o movimento bem feito.</p>",
           f'<table><tr><th></th>{"".join(f"<th>{d[:3]}</th>" for d in DIAS_SEMANA)}</tr>{linhas}</table>',
           '<h3>Como o treino sobe a cada semana</h3><table><tr><th>Semana</th><th>Séries</th><th>Repetições</th><th>Pranchas</th><th>Caminhada</th></tr>'
           f'{fases}</table><p>Aquecimento de 5 minutos antes (marcha no lugar, giro de braços, agachamento leve) e 3 minutos de alongamento no fim.</p>']
    for t in ("A", "B"):
        out.append(f'<h3>Treino {t}</h3>' + "".join(_ex_html(x, _prescr(x, 0) + " na semana 1") for x in tr[t]))
    if barriga:
        out.append('<h3>Finalizador de abdômen (depois do A e do B)</h3><p>3 voltas seguidas, 30 segundos de descanso entre as voltas.</p>'
                   + "".join(_ex_html(x, "30 s" if x in SEGUNDOS else "12 a 15 repetições") for x in ABDOMEN))
    out.append("</section>")
    return "".join(out)


def _dieta_html(p: dict) -> str:
    dias, media = cardapio(p)
    n = p["num"]
    restr = {"vegetariano": "vegetariano", "sem_lactose": "sem lactose", "sem_gluten": "sem glúten"}
    obs = ", ".join(restr[r] for r in p["restricoes"] if r in restr)
    out = [f'<section class="sec"><p class="k">Alimentação</p><h2>Seu cardápio de 7 dias (repita nas 4 semanas)</h2>',
           f"<p>Porções ajustadas para cerca de <b>{n['calorias_alvo']} kcal por dia</b> (média do cardápio: {media} kcal)"
           f"{f', em versão {obs}' if obs else ''}. Salada e legumes são à vontade. Pese a comida na primeira semana: depois o olho aprende.</p>"]
    for i, d in enumerate(dias):
        kc = sum(_kcal(a, q) for v in d.values() for a, q, m in v)
        refs = "".join(f'<div class="ref"><b>{e(ref)}</b><span>{e(" · ".join(f"{a} {_fmt(q, m)}" for a, q, m in v))}</span></div>' for ref, v in d.items())
        out.append(f'<div class="dia"><span class="tot">≈ {round(kc)} kcal</span><h3>{DIAS_SEMANA[i]}</h3>{refs}</div>')
    out.append('<h3>Trocas que valem</h3><table><tr><th>No lugar de</th><th>Pode usar</th></tr>'
               '<tr><td>100 g de arroz</td><td>100 g de macarrão · 130 g de batata-doce · 100 g de mandioca · 90 g de cuscuz</td></tr>'
               '<tr><td>120 g de frango</td><td>100 g de patinho · 140 g de tilápia · 3 ovos · 120 g de atum em água</td></tr>'
               '<tr><td>1 pão francês</td><td>2 fatias de pão integral · 50 g de goma de tapioca · 30 g de aveia</td></tr>'
               '<tr><td>1 fruta</td><td>qualquer fruta da estação, 1 unidade ou 1 fatia média</td></tr></table>'
               '<div class="aviso">Se você tem diabetes, pressão alta, doença nos rins, está grávida ou amamentando, ou usa remédio para '
               'emagrecer, mostre este cardápio para o seu médico ou nutricionista antes de começar.</div></section>')
    return "".join(out)


def _numeros_html(p: dict, foco: str) -> str:
    n = p["num"]
    agua = n["agua_ml"] / 1000
    barriga = foco == "barriga"
    return (f'<section><p class="k">Para você</p><h2>{e(p["primeiro"])}, aqui estão os seus números</h2>'
            f'<div class="nums"><div><b>{n["calorias_alvo"]}</b><span>kcal por dia</span></div><div><b>{n["proteina_g"]} g</b><span>de proteína por dia</span></div>'
            f'<div><b>{f"{agua:.1f}".replace(".", ",")} L</b><span>de água por dia</span></div><div><b>{p["dias"]}x</b><span>treinos por semana</span></div></div>' +
            f'<table><tr><th>Medida</th><th>Valor</th><th>O que é</th></tr>'
            f'<tr><td>Gasto em repouso</td><td>{n["tmb"]} kcal</td><td>o que o corpo gasta só para funcionar (fórmula de Mifflin-St Jeor)</td></tr>'
            f'<tr><td>Gasto do dia</td><td>{n["gasto_diario"]} kcal</td><td>com o seu nível de atividade</td></tr>'
            f'<tr><td>Meta do plano</td><td>{n["calorias_alvo"]} kcal</td><td>um déficit moderado, sem passar fome</td></tr>'
            f'<tr><td>Carboidrato / gordura</td><td>{n["carboidrato_g"]} g / {n["gordura_g"]} g</td><td>a divisão do resto das calorias</td></tr>'
            f'<tr><td>IMC hoje</td><td>{str(p["imc"]).replace(".", ",")}</td><td>referência geral; não mede gordura nem músculo</td></tr></table>'
            + ('<div class="aviso"><b>Sobre a barriga:</b> não existe exercício que queime gordura só de um lugar. A barriga diminui quando o '
               'corpo todo perde gordura (cardápio + treino), e o abdômen forte melhora a postura e o contorno da cintura. Por isso o plano '
               'junta as duas coisas.</div>' if barriga else "")
            + '<h3>Como usar o plano</h3><p>1. Comece numa segunda. 2. Siga o cardápio e o treino do jeito que estão por 7 dias antes de mudar '
            'qualquer coisa. 3. Pese-se uma vez por semana, no mesmo dia, em jejum. 4. Perdeu um dia? Siga do dia seguinte, sem compensar. '
            '5. Dormir 7 horas conta tanto quanto treinar.</p>'
            '<h3>Seu ritmo</h3><p>Um ritmo saudável costuma ficar entre 0,5% e 1% do peso por semana, e varia de pessoa para pessoa. '
            'Mais importante que a balança: medida da cintura, roupa e disposição. Anote as três no começo e no fim do plano.</p>'
            '<table class="chk"><tr><th></th><th>Peso</th><th>Cintura</th><th>Como me sinto</th></tr>'
            '<tr><td>Dia 1</td><td></td><td></td><td></td></tr><tr><td>Dia 8</td><td></td><td></td><td></td></tr>'
            '<tr><td>Dia 15</td><td></td><td></td><td></td></tr><tr><td>Dia 22</td><td></td><td></td><td></td></tr>'
            '<tr><td>Dia 28</td><td></td><td></td><td></td></tr></table></section>')


def html_plano(p: dict) -> str:
    barriga = p["foco"] == "barriga"
    titulo = ("Barriga e cintura", "em 28 dias") if barriga else ("Plano Shape", "28 dias")
    sub = "Cardápio com as suas calorias, treino " + LOCAL_TXT[p["local"]] + " e acompanhamento semana a semana."
    return _pagina(_capa(*titulo, p, sub) + _numeros_html(p, p["foco"]) + _dieta_html(p) + _treino_html(p, barriga)
                   + '<section class="sec"><p class="k">Compromisso</p><h2>Os próximos 28 dias</h2>'
                   + '<table class="chk"><tr><th>Semana</th>' + "".join(f"<th>{d[:3]}</th>" for d in DIAS_SEMANA) + "</tr>"
                   + "".join(f"<tr><td>Semana {s}</td>" + '<td class="c">○</td>' * 7 + "</tr>" for s in range(1, 5))
                   + f'</table><p>Marque cada dia em que você seguiu o plano (treino ou caminhada + cardápio). 80% dos dias já é um mês muito bom.</p>'
                   f'<div class="ass">{e(p["nome"])} · início em ___/___/______</div></section>')


def html_receitas(p: dict) -> str:
    dias, _ = cardapio(p)
    lista = lista_compras(dias)
    secoes = "".join(f"<h3>{e(s)}</h3><table>" + "".join(f'<tr><td class="c" style="width:8mm">☐</td><td>{e(x)}</td></tr>' for x in itens) + "</table>"
                     for s, itens in sorted(lista.items()))
    rec = "".join(f'<div class="receita"><h3>{i + 1}. {e(n)}</h3><p><b>Ingredientes:</b> {e(ing)}</p><p><b>Preparo:</b> {e(mod)}</p></div>'
                  for i, (n, ing, mod) in enumerate(RECEITAS))
    return _pagina(_capa("Receitas e", "lista de compras", p, "As compras da semana já nas quantidades do seu cardápio e 10 receitas rápidas para a marmita.")
                   + f'<section><p class="k">Compras</p><h2>Lista da semana (repita a cada 7 dias)</h2><p>Quantidades para 1 pessoa seguir o cardápio de '
                   f'{p["num"]["calorias_alvo"]} kcal. Grãos e massas já estão em peso cru.</p>{secoes}</section>'
                   + '<section class="sec"><p class="k">Cozinha</p><h2>10 receitas para a semana</h2>'
                   '<p>Dica: cozinhe no domingo o frango, o arroz e o feijão da semana e congele em potes. Em 1 hora a semana está pronta.</p>'
                   f'{rec}</section>')


def html_pelvico(p: dict) -> str:
    sit = {"pos_parto": "depois do parto", "escape": "escapes de xixi ao tossir, rir ou fazer força", "menopausa": "a menopausa",
           "prevencao": "prevenção", "prostata": "depois de cirurgia de próstata", "intimidade": "mais firmeza e sensibilidade"}.get(p["situacao"], "prevenção")
    exs = "".join(f"<li><b>{e(n)}</b>: {e(t)}</li>" for n, t, d in PELVICO)
    prog = ('<table><tr><th>Semana</th><th>Posição</th><th>Contração lenta</th><th>Rápidas</th><th>Elevador</th><th>Ponte</th></tr>'
            + "".join(f"<tr><td>{s + 1}</td><td>{e(pos)}</td><td>segura {lento} s, solta {lento} s, {rep}x</td><td>{rap}</td><td>{elev} subidas</td><td>{rep} repetições</td></tr>"
                      for s, (pos, lento, rep, rap, elev) in enumerate(FASES_PELV)) + "</table>")
    linhas = [f'<ol>{exs}</ol><h3>Como sobe a cada semana</h3>{prog}<p>Comece sempre pela respiração e termine soltando tudo por 1 minuto. '
              'Se a contração cansar antes do tempo, faça menos repetições bem feitas: qualidade vale mais que número.</p>']
    agenda = ('<table class="chk"><tr><th>Semana</th>' + "".join(f"<th>{d[:3]}</th>" for d in DIAS_SEMANA) + "</tr>"
              + "".join(f"<tr><td>Semana {s}</td>" + '<td class="c">○ ○</td>' * 7 + "</tr>" for s in range(1, 5)) + "</table>")
    return _pagina(_capa("Assoalho pélvico", "28 dias", p, "Exercícios de Kegel em 4 fases, 10 minutos por dia, do deitado ao caminhando.")
                   + f'<section><p class="k">Para você</p><h2>{e(p["primeiro"])}, por onde começar</h2>'
                   f'<p>Você contou que o seu foco é <b>{e(sit)}</b>. O assoalho pélvico é um conjunto de músculos que sustenta bexiga, '
                   'intestino e órgãos da pelve. Como todo músculo, ele responde a treino: devagar, todo dia, com atenção ao relaxamento.</p>'
                   '<h3>Como achar o músculo certo</h3><p>Imagine que vai segurar o xixi e o pum ao mesmo tempo. A sensação é de fechar e puxar '
                   'para dentro e para cima. Glúteo, coxa e barriga ficam soltos, e a respiração continua. Não treine fazendo xixi: isso '
                   'atrapalha o esvaziamento da bexiga.</p>'
                   '<div class="aviso">Procure um(a) fisioterapeuta pélvico(a) ou o seu médico antes de começar se você está grávida, teve '
                   'parto há menos de 6 semanas, fez cirurgia na pelve, sente dor ao contrair, tem sangramento, infecção urinária, ou se os '
                   'escapes pioram. Este plano é de exercícios gerais e não trata doença.</div>'
                   '<h3>Rotina diária (cerca de 10 minutos, 2 vezes ao dia)</h3>'
                   + "".join(linhas) +
                   '<h3>Exercício de apoio: ponte</h3>' + _ex_html("Butt_Lift_Bridge", "com a contração do assoalho antes de subir")
                   + _ex_html("Standing_Pelvic_Tilt", "10 repetições lentas, ao acordar") + '</section>'
                   '<section class="sec"><p class="k">Registro</p><h2>Marque as duas sessões de cada dia</h2>' + agenda +
                   '<h3>Como saber se está funcionando</h3><p>Anote no dia 1 e no dia 28: quantas vezes teve escape na semana, por quanto tempo '
                   'consegue segurar a contração lenta, e se sente o músculo com mais clareza. A maioria das pessoas percebe a contração mais '
                   'fácil nas primeiras semanas; ganhos de força costumam levar de 6 a 12 semanas de treino regular.</p>'
                   '<table><tr><th></th><th>Escapes na semana</th><th>Segura por (s)</th><th>Sinto o músculo (0 a 10)</th></tr>'
                   '<tr><td>Dia 1</td><td></td><td></td><td></td></tr><tr><td>Dia 28</td><td></td><td></td><td></td></tr></table>'
                   f'<div class="ass">{e(p["nome"])} · início em ___/___/______</div></section>')


def html_barriga_casa(p: dict) -> str:
    q = dict(p, local="casa_sem", dias=4, foco="barriga")
    return _pagina(_capa("Treino de barriga", "em casa", q, "28 dias sem equipamento: treino do corpo todo + finalizador de abdômen.")
                   + '<section><p class="k">Antes de começar</p><h2>Como usar</h2><p>4 dias por semana, 25 minutos. O abdômen forte '
                   'ajuda a postura e a sustentar a pelve; para a barriga diminuir, o corpo todo precisa gastar energia, por isso o treino '
                   'trabalha pernas, costas e peito junto.</p><div class="aviso">Se você está no pós-parto, sente a barriga "abrir" no meio '
                   'ao fazer força (diástase) ou tem dor lombar, troque o abdominal curto e a tesoura pelo inseto morto e pela prancha nos joelhos, '
                   'e converse com um(a) fisioterapeuta.</div></section>' + _treino_html(q, True))


def pdf(html_txt: str) -> bytes:
    from weasyprint import HTML  # importa só aqui: os testes que não geram PDF rodam sem a biblioteca
    return HTML(string=html_txt, base_url=str(RAIZ)).write_pdf()


def slug(nome: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", nome.split()[0]).strip("_") or "voce"

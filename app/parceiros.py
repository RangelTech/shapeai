"""Parceiros (spec 76 §3): a academia, pelo Caixaí, dá o Shape ao aluno.

O parceiro manda e-mail ou WhatsApp, o plano e até quando vale (a mensalidade paga). O Shape cria ou reaproveita a
conta, libera o plano até essa data e devolve um link de entrada assinado. Mensalidade atrasada: o Caixaí não renova e
o acesso vence sozinho; cancelada: o Caixaí manda `ate` = agora.
"""
import hashlib
import hmac
import json
import re
import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

LINK_S = 30 * 86400
PLANOS_PARCEIRO = ("pro", "elite")


def agora() -> float:
    return time.time()


def _assinar(segredo: str, corpo: str) -> str:
    return hmac.new(("parceiro:" + segredo).encode(), corpo.encode(), hashlib.sha256).hexdigest()[:32]


def token_entrada(segredo: str, usuario: int, ate: float | None = None) -> str:
    exp = int(ate or agora() + LINK_S)
    corpo = f"{usuario}.{exp}"
    return f"{corpo}.{_assinar(segredo, corpo)}"


def ler_token(segredo: str, token: str) -> int | None:
    m = re.fullmatch(r"(\d+)\.(\d+)\.([0-9a-f]{32})", token or "")
    if not m:
        return None
    corpo = f"{m[1]}.{m[2]}"
    if not hmac.compare_digest(m[3], _assinar(segredo, corpo)) or int(m[2]) < agora():
        return None
    return int(m[1])


def email_do_whatsapp(whatsapp: str) -> str:
    """Aluno sem e-mail: a conta fica presa ao WhatsApp (endereço interno, nunca recebe mensagem)."""
    d = re.sub(r"\D", "", whatsapp or "")
    if len(d) in (10, 11):
        d = "55" + d
    if not 12 <= len(d) <= 13:
        raise HTTPException(422, "WhatsApp inválido")
    return f"w{d}@aluno.shape.rangeltech.net"


PAGINA = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Shape AI</title><meta name="robots" content="noindex"><style>
body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b0b12;color:#fff;font:16px/1.5 system-ui,sans-serif}}
main{{max-width:380px;padding:32px;text-align:center}}h1{{font-size:28px;margin:0 0 8px}}p{{color:#b8b8c8;margin:0 0 28px}}
button{{width:100%;height:56px;border:0;border-radius:16px;background:#7c5cff;color:#fff;font-size:17px;font-weight:700;cursor:pointer}}
</style></head><body><main><h1>{titulo}</h1><p>{texto}</p>{acao}</main>
<script>document.querySelector('button')?.addEventListener('click',async e=>{{e.target.disabled=true;
const r=await fetch('/api/parceiros/entrar',{{method:'POST',headers:{{'content-type':'application/json'}},body:JSON.stringify({{token:{token}}})}});
if(r.ok)location.href='/painel';else{{document.querySelector('p').textContent='O link venceu. Peça um novo na recepção.';e.target.remove()}}}})</script>
</body></html>"""


def rotas(db, cfg, criar_usuario, login) -> APIRouter:
    r = APIRouter()

    def parceiro(request: Request) -> str:
        tk = (request.headers.get("authorization") or "").removeprefix("Bearer ").strip()
        for nome, seg in (cfg.parceiros or {}).items():
            if seg and hmac.compare_digest(tk, seg):
                return nome
        raise HTTPException(401, "parceiro")

    @r.post("/api/parceiros/alunos")
    async def liberar(request: Request):
        """Cria ou reaproveita a conta do aluno e libera o plano até `ate` (epoch). `ate` no passado revoga."""
        nome_parceiro = parceiro(request)
        b = await request.json()
        plano = str(b.get("plano") or "pro")
        if plano not in PLANOS_PARCEIRO:
            raise HTTPException(422, "plano")
        try:
            ate = float(b["ate"])
        except (KeyError, TypeError, ValueError):
            raise HTTPException(422, "ate")
        academia = re.sub(r"[^\w-]", "", str(b.get("academia") or ""))[:64]
        if not academia:
            raise HTTPException(422, "academia")
        email = str(b.get("email") or "").strip().lower()
        if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise HTTPException(422, "e-mail inválido")
        if not email:
            email = email_do_whatsapp(str(b.get("whatsapp") or ""))
        u = criar_usuario(email)
        pedido = f"parceiro:{nome_parceiro}:{academia}"
        a = db.um("SELECT * FROM assinaturas WHERE usuario=?", (u["id"],))
        # assinatura própria (Cakto) mais longa não é encurtada pela academia
        if a and not str(a.get("pedido") or "").startswith("parceiro:") and a["ativo_ate"] > max(ate, agora()):
            return {"ok": True, "usuario": u["id"], "email": email, "plano": a["plano"], "propria": True,
                    "link": f"{cfg.base_url}/entrar/{token_entrada(cfg.segredo_sessao, u['id'])}"}
        db.exec("INSERT INTO assinaturas(usuario,plano,ativo_ate,pedido) VALUES(?,?,?,?) ON CONFLICT(usuario) DO UPDATE SET plano=excluded.plano, ativo_ate=excluded.ativo_ate, pedido=excluded.pedido",
                (u["id"], plano, ate, pedido))
        return {"ok": True, "usuario": u["id"], "email": email, "plano": plano, "ativo": ate > agora(),
                "link": f"{cfg.base_url}/entrar/{token_entrada(cfg.segredo_sessao, u['id'])}"}

    @r.get("/entrar/{token}", response_class=HTMLResponse)
    def pagina_entrar(token: str):
        if not ler_token(cfg.segredo_sessao, token):
            return HTMLResponse(PAGINA.format(titulo="Link vencido", texto="Peça um novo link na recepção da sua academia.", acao="", token='""'), status_code=410)
        return HTMLResponse(PAGINA.format(titulo="Seu Shape está pronto", texto="Treino, dieta e evolução no celular, liberados pela sua academia.",
                                          acao="<button>Entrar no Shape</button>", token=json.dumps(token)))

    @r.post("/api/parceiros/entrar")
    async def entrar(request: Request):
        b = await request.json()
        uid = ler_token(cfg.segredo_sessao, str(b.get("token") or ""))
        u = db.um("SELECT * FROM usuarios WHERE id=?", (uid,)) if uid else None
        if not u:
            raise HTTPException(410, "link vencido")
        return login(u)

    return r


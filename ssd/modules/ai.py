"""IA opcional: llama-server (llama.cpp) + modelo LFM, carregado sob demanda e descarregado ocioso.
Responde com base nos guias (RAG via FTS5)."""
import json
import logging
import re
import os
import shutil
import subprocess
import threading
import time
import urllib.request

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route

from .. import config
from . import guides, wiki

PORT = 8766
BASE = f"http://127.0.0.1:{PORT}"
MODELS = {
    "tiny":   {"repo": "LiquidAI/LFM2-350M-GGUF:Q4_K_M",         "label": "Mínimo (350M, ~250 MB) — PCs muito antigos", "ram": "≈0,6 GB"},
    "small":  {"repo": "LiquidAI/LFM2.5-1.2B-Instruct-GGUF:Q4_K_M", "label": "Equilibrado (1,2B, ~0,7 GB) — recomendado", "ram": "≈1,5 GB"},
    "medium": {"repo": "LiquidAI/LFM2.5-2.6B-GGUF:Q4_K_M",       "label": "Melhor qualidade (2,6B, ~1,6 GB)", "ram": "≈2,5 GB"},
}
SYSTEM = (
    "Você é o assistente do S.S.D., um kit offline de sobrevivência e primeiros socorros. "
    "Responda SEMPRE em português do Brasil, de forma curta, clara e em passos numerados. "
    "Use o CONTEXTO (guias do S.S.D., páginas do MDA Wiki sobre Desbravadores e Aventureiros e artigos da Wikipédia offline) quando existir; em primeiros socorros, os guias "
    "têm prioridade. Se o contexto não cobrir a pergunta, diga que não tem certeza "
    "e não invente doses, medicamentos ou procedimentos. Em risco de vida, comece mandando ligar 192 (SAMU) ou 193 (Bombeiros)."
)

_proc = None
_state = {"state": "stopped", "msg": "", "last_used": 0.0}
_lock = threading.Lock()

log = logging.getLogger("ssd.ia")


def binary():
    local = config.DIRS["bin"] / f"llama-server{config.EXE}"
    return config.which("llama-server") or (str(local) if local.exists() else None)


def _healthy():
    try:
        return urllib.request.urlopen(f"{BASE}/health", timeout=1).status == 200
    except Exception:
        return False


_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|[\x00-\x08\x0b-\x1f]")


def _reader(p):
    """Lê o registro do llama-server: guarda a última linha (para erros) e mostra ao usuário só o essencial."""
    for raw in p.stderr:
        for line in raw.split("\r"):
            line = _ANSI.sub("", line).strip()
            if not line:
                continue
            _state["log"] = line[-200:]
            if _state["state"] == "ready":
                continue
            pct = re.search(r"(\d{1,3}(?:\.\d+)?)\s*%", line)
            if "download" in line.lower() or (pct and _state["state"] == "downloading"):
                _state["state"] = "downloading"
                _state["msg"] = f"(só na primeira vez) {pct.group(1)}%" if pct else "(só na primeira vez)"
            elif _state["state"] in ("loading", "downloading"):
                _state.update(state="loading", msg="")


def stop():
    global _proc
    with _lock:
        if _proc and _proc.poll() is None:
            log.info("Assistente: desligando o modelo (libera a memória)")
            _proc.terminate()
            try: _proc.wait(5)
            except subprocess.TimeoutExpired: _proc.kill()
        _proc = None
        _state.update(state="stopped", msg="")


def ensure_running():
    global _proc
    exe = binary()
    if not exe:
        from .. import hints
        raise HTTPException(503, f"llama-server não encontrado. Instale com: {hints.llama()}")
    with _lock:
        if _proc and _proc.poll() is None and _state["state"] == "ready":
            _state["last_used"] = time.time(); return
        if not (_proc and _proc.poll() is None):
            cfg = config.load()
            repo = MODELS.get(cfg["ai_model"], {}).get("repo", cfg["ai_model"])
            threads = cfg["ai_threads"] or max(1, (os.cpu_count() or 2) - 1)
            env = dict(os.environ, LLAMA_CACHE=str(config.DIRS["models"]))
            cmd = [exe, "-hf", repo, "--host", "127.0.0.1", "--port", str(PORT), "-c", "8192", "-t", str(threads), "--no-webui"]
            _state.update(state="loading", msg="", log="", t0=time.time())
            log.info("Assistente: ligando o modelo %s (%d threads)…", cfg["ai_model"], threads)
            _proc = subprocess.Popen(cmd, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", env=env)
            threading.Thread(target=_reader, args=(_proc,), daemon=True).start()
    # espera (o primeiro uso baixa o modelo, pode demorar bastante)
    while _proc and _proc.poll() is None:
        if _healthy():
            if _state["state"] != "ready":
                log.info("Assistente: modelo pronto em %.0f s", time.time() - _state.get("t0", time.time()))
            _state.update(state="ready", last_used=time.time(), msg=""); return
        time.sleep(1)
    _state.update(state="error", msg=_state.get("log") or "llama-server encerrou")
    log.error("Assistente: o llama-server parou — %s", _state["msg"])
    raise HTTPException(500, _state["msg"])


def _watchdog():
    while True:
        time.sleep(20)
        idle = config.load()["ai_idle_minutes"] * 60
        if _state["state"] == "ready" and time.time() - _state["last_used"] > idle:
            stop()


def _article_system(slug):
    """Mensagem de sistema quando a conversa é sobre um guia específico. É sempre idêntica para o mesmo guia,
    então o llama-server reaproveita o artigo já lido (cache do prompt) a cada pergunta."""
    is_wiki, is_mda = slug.startswith("wiki:"), slug.startswith("mda:")
    if is_mda:
        from . import mda
        art = mda.article(slug[4:])
    else:
        art = wiki.article(slug[5:]) if is_wiki else guides.article(slug)
    if not art:
        return None, []
    title, body = art
    what = "a página do MDA Wiki" if is_mda else "o artigo da Wikipédia" if is_wiki else "o guia"
    is_wiki = is_wiki or is_mda
    return ({"role": "system", "content": f"{SYSTEM}\n\nO usuário está lendo {what} abaixo e vai fazer perguntas sobre ele. "
                                          f"Explique com base nele.\n\n{'ARTIGO' if is_wiki else 'GUIA'}: {title}\n{body}"},
            [{"title": title, "slug": slug}])


def build_messages(history, context=None):
    if context:
        sys_msg, sources = _article_system(context)
        if sys_msg:
            return [sys_msg] + history[-6:], sources
    q = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
    chunks = guides.search_chunks(q, n=3)
    try:
        wchunks = wiki.search_for_ai(q, n=2)
    except Exception:
        log.debug("Wikipédia indisponível para o assistente", exc_info=True)
        wchunks = []
    try:  # páginas do MDA Wiki salvas (Desbravadores e Aventureiros)
        from . import mda
        mchunks = mda.search_for_ai(q, n=2)
    except Exception:
        log.debug("MDA Wiki indisponível para o assistente", exc_info=True)
        mchunks = []
    ctx = "\n\n".join([f"[Guia: {c['title']}]\n{c['text']}" for c in chunks] +
                       [f"[MDA Wiki: {c['title']}]\n{c['text']}" for c in mchunks] +
                       [f"[Wikipédia: {c['title']}]\n{c['text']}" for c in wchunks]) or "(nenhum trecho encontrado)"
    chunks = chunks + mchunks + wchunks
    msgs = [{"role": "system", "content": f"{SYSTEM}\n\nCONTEXTO:\n{ctx}"}] + history[-6:]
    return msgs, [{"title": c["title"], "slug": c["slug"]} for c in chunks]


_warm = {}  # slug -> {"state": "loading"|"ready"|"error", "msg": ...}


def _warm_up(slug):
    """Liga o modelo e faz ele ler o artigo (1 token de resposta): a primeira pergunta já sai rápida."""
    try:
        ensure_running()
        sys_msg, _ = _article_system(slug) if slug else (None, [])
        if sys_msg:
            body = json.dumps({"messages": [sys_msg, {"role": "user", "content": "ok"}], "max_tokens": 1,
                               "cache_prompt": True}).encode()
            req = urllib.request.Request(f"{BASE}/v1/chat/completions", body, {"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=600).read()
        _warm[slug] = {"state": "ready", "msg": ""}
    except HTTPException as e:
        _warm[slug] = {"state": "error", "msg": str(e.detail)}
    except Exception as e:  # noqa
        _warm[slug] = {"state": "error", "msg": str(e)}


async def warm(request):
    if not config.load()["ai_enabled"]:
        raise HTTPException(403, "IA desativada nas configurações")
    slug = (await request.json()).get("context") or ""
    if _warm.get(slug, {}).get("state") != "loading":
        _warm[slug] = {"state": "loading", "msg": ""}
        threading.Thread(target=_warm_up, args=(slug,), daemon=True).start()
    return JSONResponse(_warm[slug])


async def warm_status(request):
    slug = request.query_params.get("context", "")
    st = dict(_warm.get(slug, {"state": "idle", "msg": ""}))
    if st["state"] == "loading":  # mostra o que o llama-server está fazendo (baixando, carregando…)
        st.update(ai_state=_state["state"], ai_msg=_state["msg"])
    return JSONResponse(st)


async def chat(request):
    if not config.load()["ai_enabled"]:
        raise HTTPException(403, "IA desativada nas configurações")
    payload = await request.json()
    history = [m for m in payload.get("messages", []) if m.get("role") in ("user", "assistant")]
    context = payload.get("context") or None  # slug do guia aberto, quando a conversa é sobre ele
    if not history:
        raise HTTPException(400)

    def gen():
        try:
            ensure_running()
        except HTTPException as e:
            yield f"event: error\ndata: {json.dumps(e.detail)}\n\n"; return
        msgs, sources = build_messages(history, context)
        yield f"event: sources\ndata: {json.dumps(sources)}\n\n"
        body = json.dumps({"messages": msgs, "stream": True, "temperature": 0.2, "top_k": 50, "cache_prompt": True,
                           "repeat_penalty": 1.1, "max_tokens": 700}).encode()
        req = urllib.request.Request(f"{BASE}/v1/chat/completions", body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=300) as r:
            for raw in r:
                raw = raw.decode().strip()
                if not raw.startswith("data:") or raw.endswith("[DONE]"):
                    continue
                try:
                    t = json.loads(raw[5:])["choices"][0]["delta"].get("content")
                except (ValueError, KeyError, IndexError):
                    continue
                if t:
                    _state["last_used"] = time.time()
                    yield f"data: {json.dumps(t)}\n\n"
        yield "event: done\ndata: {}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


async def status(request):
    cfg = config.load()
    return JSONResponse({"binary": bool(binary()), **{k: _state[k] for k in ("state", "msg")},
                         "enabled": cfg["ai_enabled"], "model": cfg["ai_model"],
                         "models": {k: {"label": v["label"], "ram": v["ram"]} for k, v in MODELS.items()}})


async def stop_route(request):
    stop()
    return JSONResponse({"ok": True})


def startup():
    threading.Thread(target=_watchdog, daemon=True).start()


def shutdown():
    stop()


def info():
    return {"state": _state["state"] if binary() else "missing"}


def routes():
    return [Route("/chat", chat, methods=["POST"]), Route("/status", status), Route("/stop", stop_route, methods=["POST"]),
            Route("/warm", warm, methods=["POST"]), Route("/warm", warm_status)]

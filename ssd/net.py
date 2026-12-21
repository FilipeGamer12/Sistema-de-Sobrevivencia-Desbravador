"""Downloads HTTP com um User-Agent próprio.
Vários servidores (ex.: build.protomaps.com, atrás do Cloudflare) recusam com 403 o User-Agent
padrão do Python ("Python-urllib/3.x"); por isso todo acesso externo passa por aqui."""
import shutil
import urllib.request

from . import __version__

USER_AGENT = f"SSD/{__version__} (kit offline)"


_ctx = None


def ssl_context():
    """Verifica certificados com o próprio sistema (Windows/Linux), via truststore. O OpenSSL do Python no Windows
    não completa cadeias novas (ex.: Let's Encrypt "YE2", usada pela Geofabrik) e acusa "certificate has expired"."""
    global _ctx
    if _ctx is None:
        import ssl
        try:
            import truststore
            _ctx = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        except ImportError:
            _ctx = ssl.create_default_context()
    return _ctx


def request(url, headers=None):
    return urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})


def urlopen(url, timeout=60, headers=None):
    return urllib.request.urlopen(request(url, headers), timeout=timeout, context=ssl_context())


def get(url, timeout=60) -> bytes:
    with urlopen(url, timeout) as r:
        return r.read()


CONNS = 8            # conexões simultâneas por download
MIN_PARALLEL = 16 << 20  # abaixo de 16 MB, uma conexão só basta


def _state_file(part):
    return part.with_name(part.name + ".json")


def partial_total(part):
    """Tamanho final de um download pela metade (0 se não se sabe)."""
    import json
    try:
        from pathlib import Path
        return json.loads(_state_file(Path(part)).read_text(encoding="utf-8"))["total"]
    except (OSError, ValueError, KeyError):
        return 0


def partial_size(part):
    """Quanto de um download pela metade já está no disco (o arquivo parcial já nasce com o tamanho final)."""
    import json
    from pathlib import Path
    part = Path(part)
    try:
        st = json.loads(_state_file(part).read_text(encoding="utf-8"))
        return sum(pos - a for a, b, pos in st["segs"])
    except (OSError, ValueError, KeyError):
        return part.stat().st_size if part.exists() else 0


def _probe(url, timeout):
    """Descobre o endereço final (depois dos redirecionamentos para o espelho) e se o servidor aceita pedaços."""
    import re
    with urlopen(url, timeout, headers={"Range": "bytes=0-0"}) as r:
        final = r.geturl()
        m = re.search(r"/(\d+)$", r.headers.get("Content-Range") or "")
        if r.status == 206 and m:
            return final, int(m.group(1)), True
        return final, int(r.headers.get("Content-Length") or 0), False


def download(url, dest, timeout=60, progress=None, label="Baixando", cancel=None, conns=CONNS):
    """Baixa url para dest com várias conexões ao mesmo tempo (cada uma busca um pedaço do arquivo).
    Uma conexão só costuma ficar bem abaixo da internet disponível, ainda mais com servidores longe (Europa).
    Se cair ou o programa fechar, continua de onde parou: o andamento de cada pedaço fica em dest.part.json.
    cancel: função que devolve True para parar (o arquivo parcial fica no disco)."""
    import json
    import threading
    import time
    from pathlib import Path
    dest = Path(dest); part = dest.with_name(dest.name + ".part"); sf = _state_file(part)
    try:
        final, total, ranges = _probe(url, timeout)
    except OSError as e:
        if getattr(e, "code", None) == 416 and part.exists():
            part.replace(dest); sf.unlink(missing_ok=True); return dest
        raise
    if not ranges or total < MIN_PARALLEL:
        sf.unlink(missing_ok=True)
        return _download_single(url, dest, timeout, progress, label, cancel)

    st, stale = None, False
    try:
        st = json.loads(sf.read_text(encoding="utf-8"))
        if st.get("total") != total or not part.exists() or part.stat().st_size != total:
            st, stale = None, True
    except (OSError, ValueError):
        pass
    if st is None:
        # parcial antigo (de uma conexão só): aproveita o que já veio e divide só o resto.
        # Se havia um parcial em pedaços de outro tamanho, o arquivo no servidor mudou (a Geofabrik troca o
        # "-latest" todo dia) e o parcial já nasceu com o tamanho antigo, cheio de buracos: começa do zero,
        # senão o resultado sai corrompido (e a montagem das rotas falha sempre).
        have = 0 if stale else part.stat().st_size if part.exists() else 0
        if have >= total:
            have = 0
        if not have:
            part.unlink(missing_ok=True)
        step = max(1, -(-(total - have) // conns))
        st = {"total": total, "segs": [[a, min(a + step, total), a] for a in range(have, total, step)]}
        if have:
            st["segs"].insert(0, [0, have, have])
        with open(part, "r+b" if part.exists() else "wb") as f:
            f.truncate(total)
        sf.write_text(json.dumps(st), encoding="utf-8")
    segs = st["segs"]
    lock, stop, errors = threading.Lock(), threading.Event(), []

    def worker(seg):
        fails = 0
        with open(part, "r+b") as f:
            while seg[2] < seg[1] and not stop.is_set():
                try:
                    with urlopen(final, timeout, headers={"Range": f"bytes={seg[2]}-{seg[1] - 1}"}) as r:
                        if r.status != 206:
                            raise ConnectionError("o servidor parou de aceitar pedaços")
                        f.seek(seg[2])
                        while seg[2] < seg[1] and not stop.is_set():
                            chunk = r.read(min(1 << 20, seg[1] - seg[2]))
                            if not chunk:
                                break
                            f.write(chunk)
                            with lock:
                                seg[2] += len(chunk)
                    fails = 0
                except OSError as e:
                    fails += 1
                    if fails > 8 or getattr(e, "code", 0) in (403, 404):
                        errors.append(e); stop.set(); return
                    time.sleep(min(30, 3 * fails))

    def save():
        with lock:
            sf.write_text(json.dumps(st), encoding="utf-8")

    threads = [threading.Thread(target=worker, args=(s,), daemon=True) for s in segs if s[2] < s[1]]
    for t in threads:
        t.start()
    start_done = sum(s[2] - s[0] for s in segs); t0 = time.time(); last_save = 0; cancelled = False
    try:
        while any(t.is_alive() for t in threads):
            time.sleep(0.7)
            if cancel and cancel():
                cancelled = True; stop.set()
            got = sum(s[2] - s[0] for s in segs); now = time.time()
            if now - last_save > 3:
                save(); last_save = now
            if progress:
                sp = (got - start_done) / max(now - t0, 1e-3)
                left = (total - got) / sp if sp else 0
                progress(int(100 * got / total), 100,
                         f"{label}: {got / 1e6:.0f} de {total / 1e6:.0f} MB · {sp / 1e6:.1f} MB/s"
                         + (f" · faltam {left / 60:.0f} min" if left > 90 else f" · faltam {left:.0f} s" if left else ""))
    finally:
        stop.set()
        for t in threads:
            t.join(5)
        save()
    if cancelled:
        raise InterruptedError("Download cancelado")
    if errors:
        raise errors[0]
    if any(s[2] < s[1] for s in segs):
        raise ConnectionError("a conexão terminou antes do fim")
    part.replace(dest); sf.unlink(missing_ok=True)
    return dest


def _download_single(url, dest, timeout=120, progress=None, label="Baixando", cancel=None):
    """Baixa url para dest em blocos, mostrando MB e velocidade. Se cair, continua de onde parou (até 6 tentativas).
    O arquivo fica como dest.part até terminar."""
    import time
    from pathlib import Path
    dest = Path(dest); part = dest.with_name(dest.name + ".part")
    for attempt in range(6):
        have = part.stat().st_size if part.exists() else 0
        try:
            with urlopen(url, timeout, headers={"Range": f"bytes={have}-"} if have else None) as r:
                if have and r.status != 206:
                    have = 0
                total = have + int(r.headers.get("Content-Length") or 0)
                got, t0, last = have, time.time(), 0
                with open(part, "ab" if have else "wb") as f:
                    while chunk := r.read(1 << 20):
                        if cancel and cancel():
                            raise InterruptedError("Download cancelado")
                        f.write(chunk); got += len(chunk)
                        if progress and time.time() - last > 0.7:
                            last = time.time(); sp = (got - have) / max(last - t0, 1e-3)
                            progress(int(100 * got / total) if total else None, 100 if total else None,
                                     f"{label}: {got / 1e6:.0f}{f' de {total / 1e6:.0f}' if total else ''} MB · {sp / 1e6:.1f} MB/s")
            if total and got < total:
                raise ConnectionError("conexão terminou antes do fim")
            part.replace(dest)
            return dest
        except InterruptedError:
            raise
        except OSError as e:
            if getattr(e, "code", None) == 416 and have:
                part.replace(dest); return dest
            if attempt == 5 or getattr(e, "code", 0) in (403, 404):
                raise
            if progress:
                progress(msg=f"Conexão caiu ({e}); tentando de novo…")
            time.sleep(3 * (attempt + 1))

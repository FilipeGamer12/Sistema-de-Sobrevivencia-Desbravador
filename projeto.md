# S.S.D. — Sistema de Sobrevivência Desbravador

Kit offline de sobrevivência: mapas com busca e rotas, guias de primeiros socorros e sobrevivência, livros em PDF, Bíblia,
Wikipédia offline, assistente de IA local, chat da rede local e malha criptografada (Reticulum). Funciona sem internet.
Um computador roda o servidor; celulares e outros PCs da mesma rede acessam pelo navegador.

O projeto se chamava **Nomad**. O nome foi trocado para S.S.D. em todo o código. O nome antigo só aparece em 3 lugares,
e de propósito: para achar os dados antigos e para apagar as regras antigas do firewall. As pastas `micro nomad\nomad` e
o arquivo `Resumo do projeto Nomad.md` são seus e não foram renomeados.

---

## 1. Como usar

| O quê | Como |
|---|---|
| Instalar (Windows) | `instalar-windows.bat`: pergunta a pasta de instalação (Enter = pasta atual), cria o `.venv`, instala os pacotes, baixa os componentes do mapa e libera o firewall (pede administrador) |
| Instalar (Linux/CachyOS) | `./install.sh`: também pergunta a pasta; cria o atalho `ssd` e a entrada no menu |
| Abrir | `ssd.bat`: abre a janela própria (pywebview) |
| Só o servidor | `.venv\Scripts\python -m ssd serve --open` (opções: `--host`, `--port`) |
| Importar livro PDF | pela tela Guias, ou `python -m ssd import-pdf arquivo.pdf --name x --title "Título"` |
| Liberar a rede de novo | `liberar-rede-windows.bat` (como administrador) |
| Desinstalar | Ajustes → Desinstalar (só no próprio computador) |

**Endereços:** `http://127.0.0.1:8765` neste PC. Pela rede: `http://<ip>:8765` ou `http://ssd.local:8765`.
O HTTPS fica em `https://<ip>:8443`; os celulares precisam dele para liberar o GPS, e o certificado é próprio (aceitar o aviso uma vez).

**Pastas:**
- Dados: `~/.local/share/ssd` (no Windows: `C:\Users\<você>\.local\share\ssd`). Contém mapas, rotas, Wikipédia (zim), modelos da IA, Bíblia, guias importados, malha e `logs/ssd.log`.
- Configuração: `~/.config/ssd/config.json`.
- Variáveis para testes: `SSD_DATA` (pasta de dados), `XDG_CONFIG_HOME` (configuração), `SSD_DEBUG=1` (console detalhado).

---

## 2. Arquitetura

- **Python 3.12+** (o venv atual usa 3.14) com **Starlette + uvicorn**. A janela usa **pywebview** (`text_select=True` para permitir selecionar texto).
- **Interface:** `ssd/web/` (`index.html`, `app.js`, `style.css`) em JavaScript puro, sem framework. As rotas da interface usam hash: `#/guias`, `#/mapa`, `#/sala`…
- **Módulos** (`ssd/modules/*.py`), montados em `/api/<nome>`. Cada um tem `routes()`, `info()` e, se precisar, `startup()`/`shutdown()`:
  - `system`: informações, ajustes, textos, tarefas, acesso, desinstalação
  - `guides`: guias em Markdown, busca (SQLite FTS5) e livros PDF
  - `bible`: Bíblia, com gravuras de Doré em `dore.py`
  - `wiki`: Wikipédia offline (Kiwix/ZIM, libzim)
  - `maps`: mapas PMTiles, busca de lugares e rotas (Valhalla)
  - `gps`: localização separada por aparelho
  - `ai`: assistente com llama.cpp (`llama-server`) e RAG nos guias e na Wikipédia
  - `mesh`: sala local, apelidos, Reticulum/LXMF
- **Arquivos centrais:**
  - `config.py`: caminhos, padrões e migração das pastas antigas
  - `app.py`: monta os módulos e os middlewares
  - `access.py`: telas liberadas para os outros aparelhos
  - `log.py`: registro no console e em arquivo, mais o resumo periódico
  - `tasks.py`: tarefas em segundo plano (threads, que morrem quando o programa fecha)
  - `net.py`: downloads com User-Agent, truststore e retomada
  - `tls.py`: certificado HTTPS próprio
  - `geoindex.py`: leitor de PMTiles e índice de busca de lugares
  - `uninstall.py`: script de desinstalação
  - `vendor.py`: baixa maplibre, pmtiles, fontes e pdf.js
- **Ordem dos middlewares:** RequestLog → AccessControl → GZip.
- **Cada aparelho tem um id** (cabeçalho `X-SSD-Client`, guardado no navegador). Ele é usado para o GPS, o apelido e para marcar as mensagens como "minhas".
- **Configuração (`config.json`):**
  - `host` (`0.0.0.0` = rede liberada), `port` 8765, `https_port` 8443, `mdns`
  - `ai_*`
  - `allow_ip_geolocation`, `online_search`, `log_interval_min` (5)
  - `mesh_enabled`, `mesh_name`
  - `client_menus` (telas liberadas para os outros aparelhos)

---

## 3. O que cada parte faz hoje

### Tela inicial e interface
- Visual inspirado nos Desbravadores: azul-marinho, vermelho e dourado, com emblema triangular genérico (não é o logo oficial). Tema claro e escuro conforme o sistema.
- **Tela inicial:**
  - Faixa com saudação, data e posição.
  - Ação rápida: Primeiros socorros, Onde estou?, Perguntar ao assistente, Achar e tratar água.
  - Cartões das especialidades com o estado de cada uma.
  - Dica do desbravador (muda todo dia).
  - Endereços de acesso pela rede.
- **Responsiva:**
  - Celular (até 760 px): menu embaixo com ícones, cartões em 2 colunas (1 coluna abaixo de 330 px).
  - Tablet ou janela estreita (761–1100 px): menu lateral só com ícones, com o nome ao passar o mouse.
- Faixa de emergência sempre visível no topo (192, 193, 190, 199).

### Guias e livros
- 22 guias (`ssd/content/guides`): 15 de primeiros socorros e 7 de sobrevivência, todos ampliados. Cada um tem menos de 7.000 caracteres para caber inteiro na IA.
- Livros PDF importados mostram a página original (pdf.js) com o texto selecionável. Cada livro conta como 1 guia.
- **Tela cheia do livro:**
  - Roda do mouse: zoom no ponto do cursor.
  - Ctrl + roda: troca de página.
  - Shift + roda, ou arrastar com o botão do meio: move a página ampliada.
  - Celular: pinça para zoom e deslizar para trocar de página.
  - O botão "?" explica os atalhos.
- Qualquer imagem abre ampliada com zoom (lightbox).
- **"Pedir explicação":** abre um chat flutuante já com o guia (ou artigo da Wikipédia) carregado na IA.

### Mapas
- **Regiões:**
  - Mundo base (leve).
  - Brasil completo.
  - Norte, Nordeste, Centro-Oeste, Sudeste e Sul.
  - Mundo completo (mais de 100 GB).
- **Recorte pelas regiões oficiais:** os mapas regionais e o do Brasil são recortados pelo contorno oficial (arquivo `.poly` da Geofabrik convertido em GeoJSON e passado ao `pmtiles extract --region`). Assim, a Região Sul traz só PR, SC e RS. Os contornos ficam em `maps/contornos/`. Se não der para baixar o contorno, o download usa o retângulo.
- **Busca de lugares:**
  - A barra no topo do mapa busca offline num índice SQLite FTS5 (`maps/busca.db`, montado sozinho depois do download, cerca de 1 min por região).
  - Os nomes são traduzidos por categoria ("farmácia", "posto"…) e ordenados pela distância.
  - Endereço com número usa a internet (Nominatim, se `online_search` estiver ligado).
  - Coordenadas digitadas funcionam direto.
- **Rotas (Valhalla, pacote `pyvalhalla`):**
  - Ficam prontas junto com o mapa. Os dados de ruas da Geofabrik baixam **ao mesmo tempo** que o mapa, com retomada.
  - A montagem usa todos os núcleos menos um e mostra "etapa X de 10".
  - O arquivo `.osm.pbf` fica em `routing/` até a montagem terminar; se ela falhar, não é preciso baixar de novo.
  - Modos: carro, a pé e bicicleta, com instruções passo a passo.
- **Localização:** cada aparelho usa a própria (GPS do celular via HTTPS, receptor GPS no PC, toque no mapa ou IP opcional).

### Wikipédia
- Catálogo Kiwix. Os downloads continuam de onde pararam (Range, 8 tentativas) e são retomados sozinhos ao abrir o programa. Os downloads em andamento aparecem com Continuar e Cancelar.
- O assistente consulta os artigos baixados: busca libzim, extração do texto e trechos mais relevantes, com o link da fonte.

### Assistente (IA)
- Usa `llama-server` (llama.cpp). O modelo baixa no primeiro uso e sai da memória depois de alguns minutos parado. Botão "Nova conversa".
- Contexto: trechos dos guias (palavras comuns são ignoradas) mais trechos da Wikipédia.

### Sala local, rede e malha
- **Sala:** tela própria. Cada aparelho tem um **apelido fixo guardado no servidor** (ex.: "Desbravador-563"). Ele pode ser trocado, e um apelido já usado por outro aparelho é recusado.
- **Rede:** mostra os endereços, o link para a sala e a malha Reticulum.
- **Malha:**
  - O botão **Desligar malha** desliga na hora: as interfaces são fechadas e as portas UDP liberadas.
  - Para religar é preciso reiniciar o S.S.D. Isso é uma limitação do Reticulum, que só inicia uma vez por processo.
  - No Windows, só as placas físicas conectadas são usadas. Isso evita o erro "No multicast echoes".

### Ajustes
- Informações do sistema, rede, IA, localização e busca na internet.
- **Acesso dos outros aparelhos:**
  - Você marca quais telas celulares e outros PCs podem abrir. Por padrão, todas menos Ajustes.
  - O bloqueio vale no servidor: o aparelho recebe 403 "acesso negado".
  - O próprio computador sempre vê tudo. Só ele pode mudar `client_menus` e `host`.
- **Desinstalar:**
  - Só pelo próprio computador, digitando DESINSTALAR.
  - Apaga os dados e os ajustes, o `.venv` e as regras do firewall (inclusive as com o nome antigo).
  - **Nunca apaga a pasta do projeto.**
  - Funciona assim: um script em `%TEMP%` espera o programa fechar e apaga; se algum arquivo estiver em uso, tenta de novo.

### Console e registro (log)
- Ao abrir: versão, pasta de dados e endereços.
- Durante o uso: aparelhos que conectam, tarefas (início, fim, erro), IA ligando e desligando, erros 5xx e pedidos lentos.
- **Resumo a cada 5 min:** tempo no ar, aparelhos, pedidos, CPU, memória e estado dos módulos.
- Arquivo com rodízio em `logs/ssd.log`.

---

## 4. Histórico (rodadas de pedidos)

1. **Correções iniciais:**
   - Erro 403 ao baixar mapas.
   - PDF passou a mostrar a página original.
   - Acesso pelo celular (firewall, bloqueios do `python.exe`).
   - Erro repetido de multicast da malha.
   - Apagado o "the-20book" antigo.
2. Tela cheia nos livros; acesso pelo celular e malha.
3. **Desempenho:** interface leve, cache de estado, GZip.
4. **Livros, imagens, guias e IA:**
   - Seleção de texto e zoom nos livros; lightbox nas imagens.
   - Guias ampliados; cada livro conta como 1 guia.
   - Tela do assistente com "Nova conversa"; popup "Pedir explicação".
   - Rotas instaladas por padrão; localização por aparelho com HTTPS na porta 8443.
5. **Mapa, console, Wikipédia, livro e desinstalação:**
   - Busca no mapa.
   - Console com registro e resumo.
   - Wikipédia com retomada e integrada à IA.
   - Zoom pela roda / Ctrl + roda para trocar de página.
   - Botão de desinstalar.
6. Nome S.S.D.; visual Desbravadores; escolha da pasta na instalação.
7. **Última rodada:**
   - Retirada do nome antigo.
   - Mapas recortados pelas regiões oficiais.
   - Interface responsiva; sem "Sempre alerta"; seleção de texto liberada.
   - Sala em tela própria com apelido fixo.
   - Menus liberados para os outros aparelhos.
   - Rotas mais rápidas.
   - Botão Desligar malha.

---

## 5. Importante lembrar

- **Firewall:** quem roda `liberar-rede-windows.bat` é você (precisa de administrador); as mudanças de firewall ficam com você. Se alguém clicar em "Cancelar" no aviso do Windows, ele cria regras "python.exe – Bloquear", e o script as remove.
- **OneDrive:** o projeto está numa pasta sincronizada. Às vezes, escrever arquivo pelo terminal falha. Se renomear as pastas do projeto, **rode o instalador de novo**, porque o `.venv` guarda o caminho absoluto.
- **Finais de linha misturados:** alguns arquivos usam CRLF e outros LF. Os `.bat` precisam continuar com CRLF.
- **Testes automáticos** (`tests/test_smoke.py`): precisam de `pytest` e `httpx2`, que não estão instalados no `.venv`. Os testes recentes foram feitos com o programa aberto no navegador.
- **Coisas que dependem da internet** (só quando você pede):
  - downloads de mapas (Protomaps), rotas (Geofabrik), Wikipédia (Kiwix) e modelos de IA
  - busca de endereço com número (Nominatim; manda o texto buscado)
  - localização por IP (desligada por padrão)
- **Ainda não verificado com dados reais:**
  - um download completo de região com o recorte novo (só o contorno foi testado)
  - a montagem das rotas de uma região grande (só Monaco foi testado: 7 s)
  - a seleção de texto dentro da janela própria (no navegador funciona)
  - a remoção das regras do firewall pela desinstalação (precisa de administrador)
- **Problemas conhecidos pequenos:**
  - na busca do mapa, "Porto Alegre" aparece duas vezes
  - o menu de baixo do celular tem 9 itens e rola para o lado
- **Para outro computador:** copie a pasta do projeto (sem `.venv`) e rode o instalador. Os dados baixados ficam na pasta de dados e podem ser copiados à parte.

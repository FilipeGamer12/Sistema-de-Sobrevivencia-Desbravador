# S.S.D.

Kit offline em Python com interface web (janela própria via pywebview, ou qualquer navegador):
**mapas** (PMTiles + rotas Valhalla), **guias** de primeiros socorros e sobrevivência, **Bíblia** (clássica + linguagem atual),
**Wikipédia offline** opcional (arquivos Kiwix .zim), **assistente de IA** opcional (LFM via llama.cpp) e **rede** local/mesh
(sala de chat + Reticulum). Interface em pt-BR.

| Módulo | O que tem | Download |
| --- | --- | --- |
| Guias | 22 guias de primeiros socorros e sobrevivência, mais a **Biblioteca importada** (seus livros em PDF) | já incluso |
| Bíblia | ACF (clássica) e Bíblia Livre (atual), busca, comparação, 98 gravuras de Doré | ~10 MB + 3 MB |
| Wikipédia | catálogo do Kiwix em português (completa, sem imagens ou resumida) | 1 GB a 40+ GB |
| Mapas | Brasil por região, Brasil completo e mundo, com busca de lugares e **rotas offline** | 100 MB a 100+ GB |
| Mapas próprios | PDF ou imagem (trilha, croqui) por cima do mapa, posicionado por 2 pontos | já incluso |
| Assistente | LFM2 350M / LFM2.5 1.2B / LFM2.5 2.6B, escolhido em Ajustes; lê guias, livros, Wikipédia e MDA Wiki salvos | 0,25 a 1,6 GB |
| Rede | sala de chat local, malha Reticulum (Wi-Fi, cabo, LoRa/BT via RNode), internet compartilhada e sincronização entre estações | já incluso |
| MDA Wiki | páginas do mda.wiki.br: online quando há internet; cada página aberta fica salva para ler offline | conforme o uso |
| Céu noturno | estrelas, constelações, Cruzeiro do Sul, Lua e planetas calculados no próprio aparelho; bússola e modo imersivo (céu desenhado ou câmera) | já incluso |
| App Android | abre o S.S.D. do computador no celular, com GPS (pasta `ssd/android`) | gerar o APK |

## Funções em destaque

- **Rotas offline**: ao baixar a região do mapa, o S.S.D. monta também as rotas (a pé, de carro, de bicicleta). A montagem mostra cada etapa com o progresso e, se o motor de rotas falhar no meio, retoma da etapa dos blocos, sem ler o arquivo de ruas de novo.
- **Céu noturno**: mapa do céu para o lugar e a hora atuais (ou escolhidos), com constelações, Cruzeiro do Sul, Lua e planetas. Tudo é calculado no aparelho, sem internet.
  - **Girar com a bússola**: com o celular deitado, o mapa funciona como uma bússola (N, L, S e O apontam para as direções reais); em pé, na sua frente, o que está embaixo no mapa fica à sua frente.
  - **Modo imersivo** (botão ao lado do Modo noturno): tela cheia; aponte o celular para qualquer direção e veja as estrelas, constelações, planetas, Lua e Sol daquela direção, com o horizonte e o chão. Dois fundos: **céu desenhado** (só os sensores de movimento; de dia ele mostra o céu como se fosse noite) e **câmera** (a imagem da câmera de trás por baixo das estrelas; ajuste o encaixe com − e +). A câmera só é pedida ao escolher esse fundo e precisa do endereço https (ou do app Android 0.2+). No computador, arraste para olhar em volta.
- **Internet compartilhada**: em Rede, o computador pode criar uma rede Wi-Fi (hotspot), com nome e senha escolhidos na própria tela. Os celulares entram nela para usar o S.S.D. e, se o computador tiver internet, a internet também. A senha só aparece no próprio computador.
- **Sincronização entre estações**: em Rede → Sincronizar estações, um S.S.D. compara o que tem com outro da mesma rede e copia o que falta (mapas, Wikipédia, mapas próprios e páginas da MDA Wiki), sem internet. Cada estação escolhe se deixa as outras copiarem dela.
- **MDA Wiki**: lê as páginas do mda.wiki.br. Com internet, abre a versão atual; cada página aberta fica salva e pode ser lida (e consultada pelo assistente) offline.
- **Importar livros**: em Guias → Importar livro em PDF, digite o nome do livro e escolha o PDF. O livro aparece com esse nome na seção **Biblioteca importada**.
- **App Android**: veja [ssd/android/README.md](ssd/android/README.md). Na primeira vez, o app pede o IP do computador e depois entra direto. Requer Android 7.0 ou mais novo.

## Instalar no Linux

Arch/CachyOS/Manjaro, Debian/Ubuntu/Mint, Fedora e openSUSE (o instalador reconhece o gerenciador de pacotes):

```bash
bash install.sh       # pacotes do sistema, ambiente Python, motor de rotas e componentes do mapa
ssd                   # janela própria
ssd serve --open      # só servidor + abre o navegador
```

O `install.sh` também libera o acesso pela rede no firewall, se o **ufw** ou o **firewalld** estiver ativo: portas 8765/tcp (página), 8443/tcp (página segura, GPS do celular), 5353/udp (ssd.local) e 29716/udp e 42671/udp (malha). Para liberar à mão:

```bash
# ufw
for p in 8765/tcp 8443/tcp 5353/udp 29716/udp 42671/udp; do sudo ufw allow $p; done
# firewalld
for p in 8765/tcp 8443/tcp 5353/udp 29716/udp 42671/udp; do sudo firewall-cmd --permanent --add-port=$p; done; sudo firewall-cmd --reload
```

## Instalar no Windows

1. Instale o [Python 3.12](https://www.python.org/downloads/)+ marcando **Add python.exe to PATH**.
2. Extraia o projeto e clique duas vezes em `instalar-windows.bat`.
3. Abra com `ssd.bat` (janela própria) ou, no terminal, `ssd.bat serve --open` (navegador).
4. Opcional, para o Assistente: `winget install llama.cpp`.
5. Para abrir no celular: rode `liberar-rede-windows.bat` (pede administrador). Ele libera no Firewall do Windows a porta 8765 (página), 8443 (página segura), 5353 (ssd.local) e 29716/42671 (malha). Sem isso, numa rede marcada como "Pública", o Windows recusa as conexões vindas de outros aparelhos.

No Windows não funciona o GPS por receptor (gpsd); as rotas offline funcionam (testado). O resto é igual ao Linux.

**GPS do celular:** o navegador só entrega a localização a páginas seguras. Abra no celular o endereço `https://IP-DO-COMPUTADOR:8443` (aparece na tela inicial). Como o S.S.D. funciona sem internet, o certificado é criado por ele mesmo: na primeira vez, toque em "Avançado" e "Continuar". Cada aparelho usa a própria localização.

Dados em `~/.local/share/ssd`, configuração em `~/.config/ssd/config.json`.

**No celular** a interface tem o menu ☰ e o botão SOS no topo, e funciona em pé e deitado. Abra pelo navegador ou pelo app Android.

## Testes automáticos

`testar.bat` (Windows) ou `.venv/bin/python -m pytest -q tests` (Linux). Além do servidor, os testes abrem cada tela no Chrome ou no Edge
do computador (via Playwright), em tamanho de celular em pé, deitado e de computador, e acusam erro de JavaScript, texto sem tradução,
conteúdo saindo da tela e problemas no menu. Sem Chrome/Edge, esses testes são pulados.

## Importar Livros

Pela interface: **Guias → Importar livro em PDF**. Digite o nome do livro (é o nome que aparece na lista) e escolha o PDF. Ou pelo terminal:

```bash
ssd import-pdf "/caminho/livro.pdf" --name meu-livro --title "Meu livro"
```

Cada página do PDF é exibida como está no livro (seção "Biblioteca importada"), com botões Anterior/Próxima. O texto das páginas fica só no índice de busca e no assistente. O visualizador (pdf.js) é baixado uma vez junto com os componentes do mapa.
Se o livro é em inglês: busque com termos em inglês (ex.: *soap*, *water*); o assistente responde em português.

## Busca no mapa, registro e desinstalação

- **Busca no mapa**: a barra no topo do mapa acha cidades, bairros, ruas, praias e lugares (farmácia, hospital, mercado…) nos mapas baixados, sem internet. O índice é montado sozinho depois de baixar uma região (cerca de 1 minuto). Endereço com número usa o OpenStreetMap quando há internet (pode desligar em Ajustes).
- **Registro (log)**: o console mostra aparelhos conectados, tarefas, erros e um resumo a cada 5 minutos (`log_interval_min` na configuração; 0 desliga). O registro completo fica em `<dados>/logs/ssd.log`. Para mais detalhes no console: `set SSD_DEBUG=1` antes de abrir.
- **Wikipédia**: downloads continuam de onde pararam (inclusive depois de fechar o S.S.D.). O assistente consulta os artigos baixados.
- **Desinstalar**: Ajustes → Desinstalar (só no próprio computador). Apaga os dados, o ambiente `.venv` e as regras do firewall; a pasta do projeto fica, para você apagar à mão.

## Como economiza recursos

- Um único processo Python (Starlette/uvicorn); módulos pesados só carregam quando usados.
- Guias e Bíblia: SQLite FTS5. Mapas: um arquivo PMTiles por região, lido por faixas (sem servidor de tiles).
- IA: `llama-server` é iniciado ao primeiro uso e encerrado após o tempo ocioso (padrão 5 min).
- Rotas: Valhalla lê os tiles por mmap; construir o grafo é a única etapa pesada (feche outros programas).

## Estrutura

```
ssd/app.py        registra módulos     ssd/gui.py       janela pywebview
ssd/modules/      guides bible dore wiki mda maps custommaps gps ai mesh sync system
ssd/hotspot.py    internet por Wi-Fi   ssd/hints.py     comandos de instalação de cada sistema
ssd/content/      guias em Markdown    ssd/web/app.js   base da interface; ssd/web/js/ uma tela por arquivo
ssd/locales/      todos os textos      tests/           testes do servidor e das telas
ssd/android/      app Android (WebView)
```

Para adicionar um guia: crie um `.md` em `~/.local/share/ssd/guides/` com cabeçalho `title`, `category`, `order`.

## Licenças e créditos

Código do S.S.D.: licença MIT (arquivo `LICENSE`).
Mapas © colaboradores do OpenStreetMap (ODbL) via Protomaps. Céu: dados do d3-celestial © Olaf Frohn (BSD-3). MDA Wiki: conteúdo de mda.wiki.br, salvo só quando aberto. Bíblia Livre: CC BY 3.0 BR. Gravuras de Gustave Doré:
domínio público (Project Gutenberg #8710). Wikipédia: CC BY-SA, pacotes do Kiwix. Modelos LFM: licença LFM Open License
(confira os termos para uso comercial). Guias iniciais: texto original, **a revisar com fontes oficiais** (Ministério da Saúde, SAMU, Cruz Vermelha).

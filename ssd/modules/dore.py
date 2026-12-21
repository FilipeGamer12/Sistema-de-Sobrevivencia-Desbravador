"""Gravuras de Gustave Doré (domínio público, Project Gutenberg #8710) associadas aos capítulos.
(n.º da gravura, livro, capítulo, título em pt-BR). Referências conferidas; erros de impressão do original corrigidos.
As gravuras 55 (Bel e o Dragão) e 56 (2 Macabeus) ilustram livros deuterocanônicos, ausentes da ACF e da BLIVRE."""

URL = "https://www.gutenberg.org/cache/epub/8710/images/{n:03d}.jpg"

PLATES = [
 (1, 1, 2, "A criação de Eva"), (2, 1, 3, "A expulsão do jardim"), (3, 1, 4, "A morte de Abel"),
 (4, 1, 7, "O dilúvio"), (5, 1, 9, "Noé amaldiçoa Cam"), (6, 1, 11, "A torre de Babel"),
 (7, 1, 18, "Abraão recebe três visitantes"), (8, 1, 19, "A destruição de Sodoma"), (9, 1, 21, "A expulsão de Agar"),
 (10, 1, 21, "Agar no deserto"), (11, 1, 22, "A prova da fé de Abraão"), (12, 1, 23, "O sepultamento de Sara"),
 (13, 1, 24, "Eliézer e Rebeca"), (14, 1, 27, "Isaque abençoa Jacó"), (15, 1, 29, "Jacó cuidando dos rebanhos"),
 (16, 1, 37, "José é vendido para o Egito"), (17, 1, 41, "José interpreta o sonho do faraó"),
 (18, 1, 45, "José se revela aos irmãos"), (19, 2, 2, "Moisés entre os juncos"), (20, 6, 10, "A guerra contra Gibeom"),
 (21, 7, 4, "Sísera morto por Jael"), (22, 7, 5, "O cântico de Débora"), (23, 7, 11, "Jefté recebido pela filha"),
 (24, 7, 11, "A filha de Jefté e suas companheiras"), (25, 7, 14, "Sansão mata o leão"), (26, 7, 16, "Sansão e Dalila"),
 (27, 7, 16, "A morte de Sansão"), (28, 8, 1, "Noemi e suas noras"), (29, 8, 2, "Rute e Boaz"),
 (30, 9, 6, "O retorno da arca"), (31, 9, 18, "Saul e Davi"), (32, 9, 24, "Davi poupa Saul"), (33, 9, 31, "A morte de Saul"),
 (34, 10, 18, "A morte de Absalão"), (35, 10, 18, "Davi chora por Absalão"), (36, 11, 2, "Salomão"),
 (37, 11, 3, "O julgamento de Salomão"), (38, 11, 5, "Os cedros destinados ao templo"),
 (39, 11, 13, "O profeta morto por um leão"), (40, 12, 1, "Elias destrói os mensageiros de Acazias"),
 (41, 12, 2, "Elias sobe num carro de fogo"), (42, 12, 9, "A morte de Jezabel"), (43, 17, 7, "Ester confunde Hamã"),
 (44, 23, 1, "Isaías"), (45, 12, 19, "A destruição do exército de Senaqueribe"), (46, 24, 36, "Baruque"),
 (47, 26, 2, "Ezequiel profetizando"), (48, 26, 37, "A visão de Ezequiel"), (49, 27, 1, "Daniel"),
 (50, 27, 3, "A fornalha ardente"), (51, 27, 5, "O banquete de Belsazar"), (52, 27, 6, "Daniel na cova dos leões"),
 (53, 30, 1, "O profeta Amós"), (54, 32, 3, "Jonas chama Nínive ao arrependimento"),
 (57, 42, 2, "O nascimento de Jesus"), (58, 40, 2, "A estrela do Oriente"), (59, 40, 2, "A fuga para o Egito"),
 (60, 40, 2, "O massacre dos inocentes"), (61, 42, 2, "Jesus entre os doutores"), (62, 40, 4, "Jesus cura os enfermos"),
 (63, 40, 5, "O Sermão da Montanha"), (64, 40, 8, "Jesus acalma a tempestade"), (65, 40, 9, "O mudo endemoninhado"),
 (66, 40, 13, "Jesus na sinagoga"), (67, 41, 2, "Os discípulos colhem espigas no sábado"),
 (68, 41, 6, "Jesus anda sobre as águas"), (69, 40, 21, "A entrada de Jesus em Jerusalém"),
 (70, 41, 12, "Jesus e o tributo"), (71, 41, 12, "A oferta da viúva"), (72, 41, 5, "A filha de Jairo"),
 (73, 42, 10, "O bom samaritano"), (74, 42, 10, "O samaritano chega à hospedaria"), (75, 42, 15, "O filho pródigo"),
 (76, 42, 16, "Lázaro e o rico"), (77, 42, 18, "O fariseu e o publicano"), (78, 43, 4, "Jesus e a mulher samaritana"),
 (79, 43, 8, "Jesus e a mulher adúltera"), (80, 43, 11, "A ressurreição de Lázaro"), (81, 42, 7, "Maria Madalena"),
 (82, 40, 26, "A Última Ceia"), (83, 42, 22, "A agonia no jardim"), (84, 40, 26, "A oração no Getsêmani"),
 (85, 41, 14, "A traição"), (86, 42, 23, "Jesus cai sob a cruz"), (87, 43, 19, "A flagelação"),
 (88, 40, 27, "A crucificação"), (89, 40, 27, "O fim da crucificação"), (90, 40, 27, "O sepultamento de Jesus"),
 (91, 40, 28, "O anjo no sepulcro"), (92, 42, 24, "A caminho de Emaús"), (93, 44, 1, "A ascensão"),
 (94, 44, 7, "O martírio de Estêvão"), (95, 44, 9, "A conversão de Saulo"), (96, 44, 12, "A libertação de Pedro"),
 (97, 44, 19, "Paulo em Éfeso"), (98, 44, 21, "Paulo ameaçado pelos judeus"), (99, 44, 27, "O naufrágio de Paulo"),
 (100, 66, 6, "A morte no cavalo amarelo"),
]

BY_CHAPTER: dict = {}
for _n, _b, _c, _t in PLATES:
    BY_CHAPTER.setdefault((_b, _c), []).append({"src": f"{_n:03d}.jpg", "title": _t})

# S.S.D. no Android

App Android que abre a interface web do S.S.D. que roda no computador. Não copia nada para o celular:
é um navegador interno (WebView) apontado para o servidor da rede local.

## Como funciona

- **Primeira vez** (ou quando não consegue falar com o servidor): aparece a tela **Conectar ao S.S.D.**
  pedindo o IP do computador, por exemplo `192.168.1.45`.
  - Sem porta, o app tenta `https://IP:8443` (é o único jeito de o GPS do celular funcionar no Mapa)
    e, se não der, `http://IP:8765`.
  - Também aceita `192.168.1.45:8443`, `192.168.1.45:8765` ou o endereço completo `https://...`.
- O endereço que funcionou fica salvo; nas próximas aberturas o app entra direto.
- O certificado https do S.S.D. é autoassinado (não há internet para pedir um oficial). O app aceita esse
  certificado **só para o servidor salvo**; qualquer outro site com certificado inválido continua bloqueado.
- **Desconectar** (último item do menu ☰): esquece o servidor salvo e volta para a tela que pede o IP.
- **Voltar** navega para a tela anterior. Na primeira tela, aparece a opção **Trocar servidor**, **Desconectar** ou **Sair**.
- Links para fora do S.S.D. (sites, telefone de emergência) abrem no app certo do celular.
- O Mapa pede a permissão de localização do Android na primeira vez que precisar.
- A câmera (fundo **Câmera** do Céu imersivo) só é pedida quando você toca em Câmera, e só funciona pelo endereço https.

## Gerar o APK

Precisa do **Android Studio** (ou só do Android SDK + JDK 17 ou mais novo).

- Android Studio: *File → Open* nesta pasta `android`, espere o Gradle sincronizar e use
  *Build → Build App Bundle(s) / APK(s) → Build APK(s)*.
- Linha de comando (Windows): `gradlew.bat assembleDebug` · (Linux/Mac): `./gradlew assembleDebug`

O APK sai em `app/build/outputs/apk/debug/app-debug.apk`. Copie para o celular e abra para instalar
(o Android pede para permitir "instalar apps desconhecidos" na primeira vez).

## Requisitos

- Android 7.0 ou mais novo.
- Celular e computador na mesma rede Wi-Fi (ou o celular ligado ao hotspot do S.S.D.).
- No Windows, a porta precisa estar liberada no firewall (`liberar-rede-windows.bat`).

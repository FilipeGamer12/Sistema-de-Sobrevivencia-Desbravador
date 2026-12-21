package br.desbravador.ssd;

import java.net.HttpURLConnection;
import java.net.URL;
import java.security.SecureRandom;
import java.security.cert.X509Certificate;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

/** Entende o que a pessoa digitou (IP, IP:porta ou endereço completo) e testa se o S.S.D. responde. */
final class Servidor {
    static final int PORTA_HTTP = 8765;
    static final int PORTA_HTTPS = 8443;

    private Servidor() {}

    /**
     * Devolve os endereços a tentar, na ordem, sempre terminando em "/".
     * Sem porta: primeiro https na 8443 (o GPS do celular só funciona em https), depois http na 8765.
     * Devolve null se o texto não parecer um endereço.
     */
    static List<String> candidatos(String digitado) {
        if (digitado == null) return null;
        String s = digitado.trim().toLowerCase(Locale.ROOT);
        String esquema = null;
        if (s.startsWith("https://")) { esquema = "https"; s = s.substring(8); }
        else if (s.startsWith("http://")) { esquema = "http"; s = s.substring(7); }
        int barra = s.indexOf('/');
        if (barra >= 0) s = s.substring(0, barra);
        if (s.isEmpty()) return null;

        String host = s;
        int porta = -1;
        int dois = s.lastIndexOf(':');
        if (dois >= 0) {
            host = s.substring(0, dois);
            try { porta = Integer.parseInt(s.substring(dois + 1)); } catch (NumberFormatException e) { return null; }
            if (porta < 1 || porta > 65535) return null;
        }
        if (host.isEmpty() || !host.matches("[a-z0-9.-]+")) return null;

        List<String> r = new ArrayList<>();
        if (esquema != null && porta > 0) {
            r.add(esquema + "://" + host + ":" + porta + "/");
        } else if (esquema != null) {
            r.add(esquema + "://" + host + ":" + ("https".equals(esquema) ? PORTA_HTTPS : PORTA_HTTP) + "/");
        } else if (porta == PORTA_HTTP) {
            r.add("http://" + host + ":" + porta + "/");
            r.add("https://" + host + ":" + porta + "/");
        } else if (porta > 0) {
            r.add("https://" + host + ":" + porta + "/");
            r.add("http://" + host + ":" + porta + "/");
        } else {
            r.add("https://" + host + ":" + PORTA_HTTPS + "/");
            r.add("http://" + host + ":" + PORTA_HTTP + "/");
        }
        return r;
    }

    /** true se o endereço responde como um S.S.D. (a API /api/modules devolve 200). Roda fora da thread principal. */
    static boolean responde(String base) {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(base + "api/modules").openConnection();
            if (c instanceof HttpsURLConnection) {
                // O S.S.D. usa um certificado autoassinado (não há internet para pedir um "oficial").
                // Aceitamos qualquer certificado, mas só nesta conexão com o servidor que a pessoa digitou.
                HttpsURLConnection h = (HttpsURLConnection) c;
                h.setSSLSocketFactory(fabricaQueConfia());
                h.setHostnameVerifier((nome, sessao) -> true);
            }
            c.setConnectTimeout(3000);
            c.setReadTimeout(5000);
            c.setInstanceFollowRedirects(false);
            int cod = c.getResponseCode();
            if (cod != 200) ultimoErro = base + " respondeu " + cod;
            return cod == 200;
        } catch (Exception e) {
            ultimoErro = base + ": " + e.getClass().getSimpleName() + (e.getMessage() == null ? "" : " (" + e.getMessage() + ")");
            return false;
        } finally {
            if (c != null) c.disconnect();
        }
    }

    /** Motivo da última falha, para mostrar na tela e ajudar a descobrir o problema. */
    static volatile String ultimoErro = "";

    private static SSLSocketFactory fabrica;

    private static synchronized SSLSocketFactory fabricaQueConfia() throws Exception {
        if (fabrica == null) {
            TrustManager[] confia = {new X509TrustManager() {
                @Override public void checkClientTrusted(X509Certificate[] c, String t) {}
                @Override public void checkServerTrusted(X509Certificate[] c, String t) {}
                @Override public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
            }};
            SSLContext ctx = SSLContext.getInstance("TLS");
            ctx.init(null, confia, new SecureRandom());
            fabrica = ctx.getSocketFactory();
        }
        return fabrica;
    }
}

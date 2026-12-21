package br.desbravador.ssd;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.graphics.Insets;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowInsets;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.webkit.GeolocationPermissions;
import android.webkit.PermissionRequest;
import android.webkit.SslErrorHandler;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Tela única: um navegador interno (WebView) que abre a interface web do S.S.D.
 * Na primeira vez, ou quando não consegue falar com o servidor, mostra a tela que pede o IP.
 */
public class MainActivity extends Activity {
    private static final int PEDIDO_GPS = 1;
    private static final int PEDIDO_ARQUIVO = 2;
    private static final int PEDIDO_CAMERA = 3;
    private static final String PREFS = "ssd";
    private static final String CHAVE_DIGITADO = "digitado";
    private static final String CHAVE_BASE = "base";

    private WebView web;
    private View telaIp;
    private EditText campoIp;
    private Button botao;
    private ProgressBar girando;
    private TextView status;
    private SharedPreferences prefs;

    private final ExecutorService fundo = Executors.newSingleThreadExecutor();
    private final Handler principal = new Handler(Looper.getMainLooper());
    private int tentativa;          // ignora respostas de tentativas antigas
    private String base;            // ex.: https://192.168.1.45:8443/
    private String host;            // ex.: 192.168.1.45 (o único servidor cujo certificado aceitamos)
    private String digitado = "";
    private boolean limparHistorico;

    private GeolocationPermissions.Callback gpsPendente;
    private String gpsOrigem;
    private ValueCallback<Uri[]> arquivoPendente;
    private PermissionRequest cameraPendente;

    @Override
    protected void onCreate(Bundle salvo) {
        super.onCreate(salvo);
        setContentView(R.layout.activity_main);
        web = findViewById(R.id.web);
        telaIp = findViewById(R.id.setup);
        campoIp = findViewById(R.id.ip);
        botao = findViewById(R.id.conectar);
        girando = findViewById(R.id.girando);
        status = findViewById(R.id.status);
        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);

        ajustarBordas(findViewById(R.id.raiz));
        prepararWeb();

        botao.setOnClickListener(v -> conectarDigitado());
        campoIp.setOnEditorActionListener((v, acao, ev) -> {
            if (acao == EditorInfo.IME_ACTION_GO || acao == EditorInfo.IME_ACTION_DONE
                    || (ev != null && ev.getKeyCode() == KeyEvent.KEYCODE_ENTER && ev.getAction() == KeyEvent.ACTION_DOWN)) {
                conectarDigitado();
                return true;
            }
            return false;
        });

        digitado = prefs.getString(CHAVE_DIGITADO, "");
        String salva = prefs.getString(CHAVE_BASE, null);
        campoIp.setText(digitado);
        if (salva != null) {
            // Já conectou antes: tenta direto o endereço que funcionou, depois as outras portas.
            List<String> c = new ArrayList<>();
            c.add(salva);
            List<String> outras = Servidor.candidatos(digitado);
            if (outras != null) for (String o : outras) if (!o.equals(salva)) c.add(o);
            conectar(digitado, c);
        } else {
            mostrarTelaIp(null);
        }
    }

    /** No Android 15+ o app desenha atrás das barras do sistema; aqui devolvemos o espaço delas (e do teclado). */
    private void ajustarBordas(View raiz) {
        if (Build.VERSION.SDK_INT < 35) return;
        raiz.setOnApplyWindowInsetsListener((v, ins) -> {
            Insets i = ins.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime()
                    | WindowInsets.Type.displayCutout());
            v.setPadding(i.left, i.top, i.right, i.bottom);
            return WindowInsets.CONSUMED;
        });
    }

    @SuppressLint("SetJavaScriptEnabled")
    private void prepararWeb() {
        if ((getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            WebView.setWebContentsDebuggingEnabled(true); // permite inspecionar pelo chrome://inspect no PC
        }
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setGeolocationEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE);
        s.setAllowFileAccess(false);

        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedSslError(WebView v, SslErrorHandler h, SslError erro) {
                // Certificado autoassinado do S.S.D.: aceito só para o servidor que a pessoa escolheu.
                String deQuem = Uri.parse(erro.getUrl()).getHost();
                if (host != null && host.equalsIgnoreCase(deQuem)) h.proceed();
                else h.cancel();
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest req, WebResourceError erro) {
                if (req.isForMainFrame()) mostrarTelaIp(getString(R.string.setup_lost, digitado)
                        + "\n\n" + erro.getDescription());
            }

            @Override
            public void onPageFinished(WebView v, String url) {
                if (limparHistorico) { v.clearHistory(); limparHistorico = false; } // "voltar" não cai na página vazia
                if (base != null && url != null && url.startsWith(base)) v.evaluateJavascript(BOTAO_DESCONECTAR, null);
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest req) {
                Uri u = req.getUrl();
                if (ESQUEMA_APP.equals(u.getScheme())) { perguntarDesconectar(); return true; }
                Uri b = base == null ? null : Uri.parse(base);
                if (b != null && b.getHost() != null && b.getHost().equalsIgnoreCase(u.getHost())
                        && b.getPort() == u.getPort()) {
                    return false; // continua dentro do app
                }
                abrirFora(u); // links externos (sites, telefone, mapas) vão para o app certo do celular
                return true;
            }
        });

        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onGeolocationPermissionsShowPrompt(String origem, GeolocationPermissions.Callback cb) {
                if (temGps()) {
                    cb.invoke(origem, true, false);
                } else {
                    gpsPendente = cb;
                    gpsOrigem = origem;
                    requestPermissions(new String[]{Manifest.permission.ACCESS_FINE_LOCATION,
                            Manifest.permission.ACCESS_COARSE_LOCATION}, PEDIDO_GPS);
                }
            }

            @Override
            public void onPermissionRequest(PermissionRequest pedido) {
                // A página pediu a câmera (getUserMedia): acontece quando a pessoa toca em "Câmera" no Céu imersivo.
                boolean soVideo = true;
                for (String r : pedido.getResources()) soVideo &= PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(r);
                Uri origem = pedido.getOrigin();
                if (!soVideo || host == null || origem == null || !host.equalsIgnoreCase(origem.getHost())) {
                    pedido.deny(); // só a câmera, e só para o servidor do S.S.D.
                    return;
                }
                if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
                    pedido.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE});
                } else {
                    if (cameraPendente != null) cameraPendente.deny();
                    cameraPendente = pedido;
                    requestPermissions(new String[]{Manifest.permission.CAMERA}, PEDIDO_CAMERA);
                }
            }

            @Override
            public void onPermissionRequestCanceled(PermissionRequest pedido) {
                if (pedido == cameraPendente) cameraPendente = null;
            }

            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
                // Ex.: enviar um PDF na tela de Guias
                if (arquivoPendente != null) arquivoPendente.onReceiveValue(null);
                arquivoPendente = cb;
                try {
                    startActivityForResult(p.createIntent(), PEDIDO_ARQUIVO);
                } catch (ActivityNotFoundException e) {
                    arquivoPendente = null;
                    return false;
                }
                return true;
            }
        });

        web.setDownloadListener((url, agente, disp, tipo, tamanho) -> abrirFora(Uri.parse(url)));
    }

    /** Endereço especial que o botão "Desconectar" do menu abre; o app intercepta e não sai para a rede. */
    private static final String ESQUEMA_APP = "ssd-app";

    /**
     * Põe "Desconectar" no fim do menu lateral da interface web (#rail). O menu é redesenhado pela página
     * a cada troca de tela, então um observador recoloca o item sempre que ele some.
     */
    private static final String BOTAO_DESCONECTAR = "(function(){if(window.__ssdApp)return;window.__ssdApp=1;"
            + "var r=document.getElementById('rail');if(!r)return;"
            + "function add(){if(r.querySelector('.ssd-app-sair'))return;var a=document.createElement('a');"
            + "a.href='" + ESQUEMA_APP + "://desconectar';a.className='ssd-app-sair';a.title='Desconectar';"
            + "a.innerHTML='<i class=\"ic\" aria-hidden=\"true\">\u23CF</i><span>Desconectar</span>';r.appendChild(a);}"
            + "add();new MutationObserver(add).observe(r,{childList:true});})();";

    private void perguntarDesconectar() {
        new AlertDialog.Builder(this)
                .setTitle(R.string.disc_title)
                .setMessage(getString(R.string.disc_msg, digitado))
                .setPositiveButton(R.string.disc_ok, (d, i) -> desconectar())
                .setNegativeButton(R.string.exit_cancel, null)
                .show();
    }

    /** Esquece o servidor salvo e volta para a tela que pede o IP. */
    private void desconectar() {
        prefs.edit().remove(CHAVE_BASE).remove(CHAVE_DIGITADO).apply();
        base = null;
        host = null;
        digitado = "";
        mostrarTelaIp(null);
        web.loadUrl("about:blank");
        web.clearHistory();
        campoIp.setText("");
    }

    private void conectarDigitado() {
        String texto = campoIp.getText().toString().trim();
        if (texto.isEmpty()) { mostrarTelaIp(getString(R.string.setup_empty)); return; }
        List<String> c = Servidor.candidatos(texto);
        if (c == null) { mostrarTelaIp(getString(R.string.setup_invalid)); return; }
        esconderTeclado();
        conectar(texto, c);
    }

    private void conectar(String texto, List<String> candidatos) {
        mostrarTelaIp(null);         // (incrementa tentativa: cancela qualquer tentativa anterior)
        final int minha = ++tentativa; // tem de vir DEPOIS, senão a resposta desta tentativa é descartada
        girando.setVisibility(View.VISIBLE);
        botao.setEnabled(false);
        status.setTextColor(getColor(R.color.texto_fraco));
        status.setText(getString(R.string.setup_connecting, texto));
        fundo.execute(() -> {
            for (String c : candidatos) {
                if (Servidor.responde(c)) {
                    principal.post(() -> { if (minha == tentativa) abrir(texto, c); });
                    return;
                }
            }
            principal.post(() -> {
                if (minha == tentativa) mostrarTelaIp(getString(R.string.setup_failed, texto)
                        + "\n\n" + Servidor.ultimoErro);
            });
        });
    }

    private void abrir(String texto, String endereco) {
        digitado = texto;
        base = endereco;
        host = Uri.parse(endereco).getHost();
        prefs.edit().putString(CHAVE_DIGITADO, texto).putString(CHAVE_BASE, endereco).apply();
        girando.setVisibility(View.GONE);
        botao.setEnabled(true);
        telaIp.setVisibility(View.GONE);
        web.setVisibility(View.VISIBLE);
        limparHistorico = true;
        web.loadUrl(endereco);
    }

    private void mostrarTelaIp(String mensagem) {
        tentativa++;
        web.stopLoading();
        web.setVisibility(View.INVISIBLE);
        telaIp.setVisibility(View.VISIBLE);
        girando.setVisibility(View.GONE);
        botao.setEnabled(true);
        status.setTextColor(getColor(R.color.erro));
        status.setText(mensagem == null ? "" : mensagem);
    }

    private void abrirFora(Uri u) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, u));
        } catch (ActivityNotFoundException e) {
            Toast.makeText(this, R.string.no_app, Toast.LENGTH_SHORT).show();
        }
    }

    private boolean temGps() {
        return checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED
                || checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED;
    }

    private void esconderTeclado() {
        InputMethodManager imm = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
        if (imm != null) imm.hideSoftInputFromWindow(campoIp.getWindowToken(), 0);
    }

    @Override
    public void onRequestPermissionsResult(int codigo, String[] perms, int[] resultados) {
        super.onRequestPermissionsResult(codigo, perms, resultados);
        if (codigo == PEDIDO_GPS && gpsPendente != null) {
            boolean ok = false;
            for (int r : resultados) ok |= r == PackageManager.PERMISSION_GRANTED;
            gpsPendente.invoke(gpsOrigem, ok, false);
            gpsPendente = null;
        } else if (codigo == PEDIDO_CAMERA && cameraPendente != null) {
            if (resultados.length > 0 && resultados[0] == PackageManager.PERMISSION_GRANTED) {
                cameraPendente.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE});
            } else {
                cameraPendente.deny();
            }
            cameraPendente = null;
        }
    }

    @Override
    protected void onActivityResult(int codigo, int resultado, Intent dados) {
        super.onActivityResult(codigo, resultado, dados);
        if (codigo == PEDIDO_ARQUIVO && arquivoPendente != null) {
            arquivoPendente.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(resultado, dados));
            arquivoPendente = null;
        }
    }

    @Override
    public void onBackPressed() {
        if (telaIp.getVisibility() == View.VISIBLE) {
            if (girando.getVisibility() == View.VISIBLE) { mostrarTelaIp(null); return; } // cancela a tentativa
            super.onBackPressed();
            return;
        }
        if (web.canGoBack()) { web.goBack(); return; }
        new AlertDialog.Builder(this)
                .setTitle(R.string.exit_title)
                .setItems(new CharSequence[]{getString(R.string.exit_change), getString(R.string.disc_ok),
                        getString(R.string.exit_quit)}, (d, i) -> {
                    if (i == 0) { campoIp.setText(digitado); mostrarTelaIp(null); }
                    else if (i == 1) perguntarDesconectar();
                    else finish();
                })
                .setNegativeButton(R.string.exit_cancel, null)
                .show();
    }

    @Override protected void onPause() { web.onPause(); super.onPause(); }
    @Override protected void onResume() { super.onResume(); web.onResume(); }

    @Override
    protected void onDestroy() {
        fundo.shutdownNow();
        web.destroy();
        super.onDestroy();
    }
}

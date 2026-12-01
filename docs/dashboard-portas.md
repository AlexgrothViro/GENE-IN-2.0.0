# Portas do dashboard

O atalho Windows cria um recibo exclusivo de abertura em `tmp/launcher-*.url`. O servidor escreve nele a URL da porta efetivamente selecionada; o atalho aguarda esse recibo e abre essa URL. Assim, uma porta padrão ocupada não faz o navegador abrir outro aplicativo. Recibos existentes são rejeitados, sem sobrescrita. A opção `--ready-file` também permite verificar essa ligação diretamente.

Execute `make ux` ou `make ux PORT=8765`. A porta solicitada é a primeira opção; se estiver ocupada ou se o sistema negar permissão de uso, o inicializador tenta as próximas 19 portas, sem ultrapassar 65535. Abra o endereço completo impresso pelo inicializador: ele contém a porta efetivamente usada e a chave de sessão (`?t=...`).

No WSL, o inicializador consulta também os listeners TCP do Windows via PowerShell, pois uma porta disponível no Linux pode apontar para outro aplicativo no navegador do Windows. Se essa consulta não estiver disponível, um aviso informa que somente o WSL será verificado. A consulta é uma fotografia do momento da inicialização; não diagnostica bloqueios de firewall ou mudanças posteriores na rede.

Para exigir uma porta específica sem alternativas:

```bash
python3 scripts/ux_dashboard.py --host 127.0.0.1 --port 8000 --strict-port
```

A lógica fica em `scripts/dashboard/server.py`: `_windows_listener_ports` consulta o Windows e `_bind_server` faz as tentativas limitadas de abertura. Erros alheios à disponibilidade/permissão da porta continuam sendo propagados. Os testes ficam em `scripts/tests/test_dashboard_server.py`.

## Chave de sessão

Cada início do painel gera uma chave nova, impressa na URL (`http://127.0.0.1:PORTA/?t=CHAVE`) e gravada no recibo do atalho Windows com permissão só do usuário. Na primeira abertura, a chave vira um cookie `HttpOnly; SameSite=Strict` e sai da barra de endereço. Sem esse cookie, ou com `Host`, `Origin` ou `Sec-Fetch-Site` de outro site, o painel responde 403; um POST que não seja JSON responde 415. Isso impede que outro site aberto no mesmo navegador mude a configuração ou dispare trabalhos (CSRF), inclusive por um nome de DNS que aponte para 127.0.0.1. Se você abrir o painel num navegador novo, use de novo o endereço completo do terminal.

O servidor permanece restrito a loopback. Nenhum processo que ocupa outra porta é encerrado.

# Dona Areia

Assistente de voz para Windows: uma ampulheta holográfica no canto da tela, sempre visível.

## Usar
- Abrir: `iniciar.cmd`.
- Iniciar com o Windows: `iniciar-com-windows.ps1` (com `-Remover`, desfaz).
- Chamar: diga "Dona Areia, ..." ou clique nela e fale.
- Arraste para mudar de lugar. Clique enquanto ela fala para calar. Botão direito: dormir ou encerrar.

Resolvidos no próprio computador: horas, data, "me lembre em 5 minutos de ...", "pare de ouvir", "encerrar"
e "abra ..." para qualquer aplicativo do Menu Iniciar (e a batalha naval). Desinstaladores, reparo e
atalhos de energia ficam de fora. Programas que pedem administrador mostram a confirmação do Windows.
A lista fica em `comandos.py`.

Spotify (aplicativo do computador): "toque a música", "pause", "próxima música", "música anterior",
"que música é essa?", "toque Beatles" (procura e toca: a coletânea "This Is", o nome exato ou o primeiro
resultado parecido), "procure Beatles no Spotify" (só abre a busca)
e "aumente/abaixe o volume" (volume geral do Windows). Ela pausa a música enquanto fala, e também quando
você clica nela ou diz só o nome. Com música alta nas caixas, a voz pode não ser entendida: clique nela.

Os demais pedidos vão (pelo modelo Haiku, o mais rápido; veja `MODELO_CLAUDE`) para o agente `dona-areia` (`~/.claude/agents/dona-areia.md`), que lê os arquivos
de todos os discos fixos e pesquisa na web. Ele não altera nada nem acessa seus conectores (Gmail etc.).

## Interromper
Pode falar por cima dela: ela cala, cancela o que estava fazendo e atende você, sem precisar do nome.
"Pare", "chega" ou "silêncio" só interrompem. Enquanto ela está ocupada, conversa ao redor e TV também
podem interrompê-la. Para não se confundir com a própria voz, ela compara o que ouve com o que está dizendo;
com fone de ouvido isso funciona melhor. A voz dela sai direto na saída "LG ULTRAWIDE" (`SAIDA` em
`voz.py`), sem o FxSound, que distorce o áudio e impede o cancelamento de eco.

## Modo digitação
"Dona Areia, modo digitação" e depois clique onde quer escrever. O texto entra a cada pausa curta.
Fale "vírgula", "ponto final", "ponto de interrogação", "nova linha", "novo parágrafo" ou "apagar isso".
Para sair: "parar digitação", clique nela, ou 2 minutos sem falar. "Dona Areia, digite ..." escreve uma vez só.
Tudo que o microfone ouvir é digitado, inclusive conversa e TV. Em um terminal, uma quebra de linha executa o comando.
Janelas abertas como administrador não recebem o texto.

## Aprendizado
- "Quando eu disser modo festa, faça toque Beatles" ensina um jeito novo de pedir.
- "Não era isso, eu quis dizer ..." corrige o último pedido, e ela lembra.
- Sozinha: se um pedido falha e em seguida você pede de outro jeito e funciona, duas vezes, ela aprende (só se os nomes forem parecidos; para apelidos diferentes, ensine).
  Também corrige pedidos e nomes muito parecidos com os que já deram certo.
- "O que você aprendeu?", "esqueça isso", "esqueça tudo que você aprendeu".

Ela só aprende comandos que ela mesma executa. Eles ficam em texto em `aprendizado.json`, neste computador;
perguntas ao Claude e textos ditados não são guardados.

## Privacidade e custo
- O áudio é transcrito no computador (Whisper `large-v3-turbo` na placa NVIDIA; `small` se não houver) e não é gravado. Fala sem a palavra de ativação é descartada.
- O microfone fica aberto enquanto ela estiver rodando. Dormindo, o som é ignorado.
- O texto dos pedidos não resolvidos localmente vai para o Claude e consome a sua assinatura.
- O agente pode ler o computador inteiro (`--add-dir` em `assistente.py`; apague a linha para voltar atrás),
  inclusive arquivos com senhas e chaves. O que ele lê vai para a Anthropic; o que fala, para a Microsoft.
- A voz é a neural "Francisca", gerada online: o texto de tudo que ela fala é enviado à Microsoft
  (pacote `edge-tts`, um serviço não oficial). Sem internet, usa a voz do Windows.
- Os lembretes se perdem se ela for encerrada.

## Testes
`calibrar.py` testa o reconhecimento com a sua voz, sem gravar o áudio.
`.venv\Scripts\python.exe testes.py` (com `--claude`, faz uma pergunta real ao agente).

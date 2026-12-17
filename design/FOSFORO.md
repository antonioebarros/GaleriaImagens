# Fósforo • Instruções para o agente de desenvolvimento

## Pedido pronto para copiar

> Estou criando [nome e finalidade do programa] para [plataforma]. Implemente [telas e fluxos desejados] seguindo o Fósforo descrito em FOSFORO.md. Use previa.png como referência de acabamento e index.html como exemplo de interação. Adapte a composição ao meu programa. Inclua em Aparência as sete cores e o controle de brilho ambiente, com prévia imediata e preferência salva. Preserve as funções existentes. Ao finalizar, teste os estados descritos no guia e informe o que conseguiu verificar.

Exemplo de escopo para substituir os colchetes — “Estou criando um organizador de documentos para Windows. Implemente a navegação por pastas, a busca, a lista de arquivos e o painel de detalhes.”

## 1. Interprete a referência

Consulte a [captura de referência](previa.png), o [guia de aplicação](GUIA.md) e o [protótipo interativo](index.html). A captura mostra duas composições aprovadas. O Tubee em Prata separa busca e acervo. A Rádio Pirata em Mel reúne título, estado e reprodução em um painel compacto. As cores ilustram preferências independentes.

O usuário deve reconhecer a mesma família de programas em uma tela de trabalho, mesmo sem o logotipo e com o brilho desligado. Preserve o grafite, a luz suave nas bordas, a tipografia limpa e os pequenos detalhes de equipamento antigo. A fita cassete, as ondas de áudio, o nome Fósforo e as abas do protótipo pertencem à demonstração. Use o nome e as ações reais do produto.

Antes de editar, identifique o sistema de temas, os componentes compartilhados e o armazenamento de preferências do projeto. Reutilize esses recursos. Em projeto web, aproveite tema.css ou incorpore suas variáveis ao tema existente. Em Qt, Flutter, SwiftUI ou outro ambiente, traduza os valores abaixo para recursos nativos. Centralize as decisões em um tema compartilhado por todas as telas, inclusive menus, diálogos e janelas secundárias.

## 2. Construa primeiro em Prata, com brilho zero

| Papel | Especificação |
|---|---|
| Fundo e campos | #101113 |
| Painel sólido | #1C1D20 |
| Vidro | RGB 27, 28, 31 a 83%, desfoque do fundo de 20 px |
| Contorno decorativo | 1 px branco a 13%, reflexo superior branco a 9% |
| Texto principal e auxiliar | #F5F3ED e #B3B3B6 |
| Texto sobre botão de destaque | #111315 |
| Tipografia | Inter ou fonte do sistema, corpo 15–16 px, títulos de tela 24–32 px, peso 600 |
| Dados técnicos | Monoespaçada do sistema, 12 px para rótulos curtos, 15 px para código |
| Espaços | Múltiplos de 4 px. Use 8 entre ícone e texto, 16 entre controles, 24–32 entre seções |
| Cantos | 9 px em controles e 20 px na moldura principal |

Use os tamanhos como unidades lógicas. Respeite o dimensionamento do sistema. Organize o conteúdo pela tarefa mais frequente. Deixe listas densas em uma superfície contínua, com divisórias discretas. Reserve o vidro à moldura ou barra lateral. Evite empilhar painéis translúcidos. Quando o desfoque estiver indisponível ou a transparência reduzida, use o painel sólido.

## 3. Inclua Aparência em cada programa

Coloque o ajuste em Configurações → Aparência ou em um menu equivalente de fácil acesso. Mostre o nome da cor selecionada, sete amostras, uma marca de seleção visível e um controle deslizante “Brilho ambiente” com percentual. Permita navegação por teclado e forneça nomes acessíveis. Em telas estreitas, permita quebra de linha.

| Menta | Gelo | Lavanda | Rosa | Damasco | Mel | Prata |
|---|---|---|---|---|---|---|
| #96E6BC | #99D5FF | #C6B4FF | #FFADCA | #FFBE93 | #F1D581 | #DEDDE0 |

- Inicie em Menta e 50% quando não houver preferência válida. Restaure a escolha local do usuário ao abrir o aplicativo. Exemplo de dados salvos em `fosforo.aparencia.v1` — `{"cor":"Lavanda","brilho":35}`. Se o armazenamento falhar, mantenha os ajustes em memória durante a sessão.
- Ao selecionar uma cor, atualize em tempo real a luz, o botão principal, o foco e os pequenos indicadores ativos. Preserve a cor dos textos de leitura, dos fundos neutros e dos avisos semânticos.
- O brilho controla somente a iluminação decorativa. Em 0%, remova o halo. Em 50%, reproduza a referência. Em 100%, dobre a intensidade de referência. Preserve a legibilidade dos controles em toda a faixa.
- Para simular a luz do player, desenhe dentro da moldura, atrás da capa ou do disco, um gradiente radial da cor escolhida até transparente, centrado próximo ao conteúdo em destaque. Comece com raio de 68% da área, desfoque de 44 px e opacidade de 0,38 multiplicada por brilho/50. Na web, o protótipo usa --brilho como multiplicador de 0 a 2. Mantenha a luz longe dos textos longos.
- Em reprodução, uma pulsação lenta e discreta pode acompanhar a atividade. Ao pausar, estabilize a luz. Em telas de trabalho ou com movimento reduzido, mantenha a luz estática. Se houver adaptação à mídia, ofereça-a como opção separada e preserve a escolha manual.

## 4. Integre a janela ao desktop

- Use uma única moldura flutuante com raio de 20 px, cantos externos transparentes e sombra curta neutra. Reserve 12 px transparentes em volta para a sombra e o redimensionamento. A sombra permanece com brilho zero.
- Integre título, estado e comandos ao cabeçalho. Alinhe minimizar, maximizar/restaurar e fechar à direita, com ícones discretos, alvos de 28 × 28 px e intervalo de 2 px. O player compacto pode omitir maximizar. Forneça nomes acessíveis e dicas.
- Preserve arraste pela área livre, redimensionamento pelas bordas e cantos, duplo clique para maximizar/restaurar quando disponível e atalhos do sistema. Botões e campos devem receber o clique sem mover a janela. Respeite o comportamento existente de fechar ou recolher à bandeja.
- Ao maximizar ou entrar em tela cheia, retire margem, sombra e arredondamento externos. Ao voltar, restaure geometria e estado. Se a plataforma impedir uma moldura própria funcional, use a decoração nativa e evite duplicar os comandos. Em páginas web comuns, deixe esses comandos com o navegador.

## 5. Dê comportamento aos componentes

- **Ação principal com texto** (Pesquisar) — destaque preenchido, texto escuro, reflexo suave no topo e sombra curta na base. Ao pressionar, desloque 1 px. Ações secundárias têm fundo neutro.
- **Navegação** — marque o destino atual com uma superfície elevada e texto claro. Reserve a marca persistente para o destino, a faixa ou a opção realmente ativa.
- **Foco** — mostre um único indicador de 2 px ao navegar por teclado. Na web use `:focus-visible` com afastamento de 4 px. Em Qt, use uma borda de destaque e suprima o retângulo interno duplicado. Ao abrir a janela, clicar ou cancelar um diálogo com o mouse, evite que o último botão pareça selecionado. Preserve a ordem de Tab, o cursor dos campos e os estados marcados.
- **Reprodução** — use um círculo plano de 48 px na cor de destaque com símbolo sólido escuro de play ou pausa. Dispense relevo, aro interno e deslocamento ao pressionar. Deixe os comandos vizinhos transparentes. Dê mais espaço ao progresso que ao volume. Consulte as medidas no [guia](GUIA.md#player-compacto).
- **Formulários** — rótulo permanente acima do campo, mensagem de erro junto à entrada e instrução de correção. Combine ícone e texto para sucesso, alerta e erro.
- **Detalhe nostálgico** — escolha um elemento funcional por contexto. Em arquivos, pastas com aba e leve relevo. Em áudio, medidor de nível. Em terminal, cursor em bloco e caminho monoespaçado. Evite ruído, linhas de varredura e brilho sobre letras.
- **Exemplo de adaptação** — em um editor, coloque a árvore de arquivos numa lateral fosca, o código sobre grafite sólido e a posição do cursor numa barra de estado monoespaçada. Restrinja a luz à borda da janela. Deixe o realce de sintaxe independente do seletor de aparência.

## 6. Verifique antes de entregar

- [ ] Comparar com a captura em janela estreita e ampla, nas escalas de 100% e 150%. Conferir cantos sobre fundos claros e escuros, títulos longos e acesso ao botão de fechar.
- [ ] Testar arraste, bordas, cantos, minimizar, maximizar, restaurar, tela cheia e bandeja conforme o programa. Verificar que a tarefa em andamento continua.
- [ ] Abrir o app, clicar em Abrir arquivos, cancelar e mover o ponteiro. Verificar que o botão voltou ao repouso. Percorrer com Tab e Shift+Tab e ativar com teclado. Confirmar um foco por vez e seleção preservada.
- [ ] Em players, testar capa ausente, pausa, busca na faixa, volume e mudo. Conferir a hierarquia das barras e o medidor reagindo ao áudio.

- [ ] Abrir em Prata com brilho zero. Ainda é fácil localizar a ação principal, a seleção, o foco e os erros?
- [ ] Trocar as sete cores e verificar a atualização em telas e diálogos sem reiniciar.
- [ ] Testar brilho em 0%, 50% e 100%. Confirmar que o texto e o foco permanecem legíveis.
- [ ] Selecionar Lavanda e 35%, fechar e reabrir. Confirmar a restauração dos dois valores.
- [ ] Conferir teclado, escala de texto, janela estreita, movimento reduzido e alternativa sem desfoque.
- [ ] Medir o contraste sobre o fundo final. Buscar pelo menos 4,5:1 para texto comum e 3:1 para elementos essenciais de interface.
- [ ] Executar os testes disponíveis e informar telas verificadas, limitações e arquivos alterados.

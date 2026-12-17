# Fósforo

![Tubee em Prata e Rádio Pirata em Mel com janelas flutuantes](previa.png)

A [captura ampliada](previa.png) orienta o acabamento atual. Abra o [protótipo](index.html) para testar Aparência e os controles. A [ilustração original do cassete](previa-cassete.png) registra a origem do tema. Para iniciar um projeto, use o pedido e a lista de verificação em [FOSFORO.md](FOSFORO.md).

A assinatura do tema é a combinação de luz difusa, superfícies de grafite e pequenos detalhes de equipamento analógico. O símbolo de cinco barras lembra um medidor de áudio e o cursor do terminal. Use a versão monocromática para avaliar cada tela nova.

## Como montar uma tela

1. Comece com fundo grafite #101113 e painel #1C1D20. Use branco quente #F5F3ED nos títulos e cinza #B3B3B6 nos textos auxiliares.
2. Organize os elementos em múltiplos de 4 px. Deixe 8 px entre ícone e rótulo, 16 px entre controles e 24 a 32 px entre grupos.
3. Use a fonte do sistema em 15 ou 16 px no corpo e 24 a 32 px nos títulos de trabalho. Reserve títulos maiores para o conteúdo em destaque. Use monoespaçada de 12 px em metadados e 15 px em código.
4. Aplique vidro fosco à moldura externa ou à barra lateral. Use raio de 20 px na janela e 9 px nos controles. Mantenha campos e áreas de leitura opacos se houver uma imagem atrás.
5. Escolha um detalhe tátil por contexto. No player, o vinil e o medidor. No gerenciador de arquivos, uma pasta com aba e brilho superior. No terminal, o cursor em bloco e o caminho monoespaçado.

## Janela ampla

No Tubee, a primeira linha identifica o aplicativo e agrupa as ações globais. A segunda mantém busca e Pesquisar juntos. O acervo começa 24 px abaixo, com margem lateral de 32 px. Cada miniatura reúne progresso fino, título e metadados. Deixe espaço livre quando houver poucos itens. Em larguras menores, reduza as colunas e quebre a barra de ações antes de cortar os comandos da janela.

No Lêgal, use lombada ou marcador, autor e progresso. Preserve as preferências de leitura e a neutralidade da página. No internet_, dê prioridade à navegação por serviço e aos estados com ícone e descrição. Mantenha as cores de alerta independentes do destaque.

## Player compacto

Na Rádio Pirata, o painel de cerca de 412 px tem 16 px de respiro lateral. Na primeira linha ficam título, estado, minimizar e fechar. A segunda reúne Lista, Abrir e ações auxiliares. A lista expandida ocupa uma coluna ao lado, preservando o player.

| Elemento | Tratamento |
| --- | --- |
| Mídia | Capa quadrada ou vinil de reserva com halo localizado. Preserve as barras que reagem ao áudio e deixe-as em repouso na pausa. |
| Identificação | Título central em 24 px, artista e álbum em cinza. Na lista, evite repetir o artista já presente no nome do álbum. Reserve espaço para as ações e ofereça o título completo em uma dica se precisar abreviar. |
| Progresso | Ocupe a largura entre os tempos monoespaçados. Use trilho de 5 px e indicador de 17 px. |
| Transporte | Play/pausa plano de 48 px, símbolo de 24 px, vizinhos de 36 px sem fundo em repouso. Agrupe ±10 s e velocidade abaixo. |
| Volume | Após uma divisória fina, centralize mudo, barra de cerca de 52% da largura útil e percentual. Use trilho de 4 px e indicador de 14 px. Mantenha uma área de interação maior que o trilho. |

## Integração no desktop

Neste projeto, consulte [desktop/fosforo.py](../desktop/fosforo.py) para reutilizar a moldura e o tema Qt. Em outro projeto Qt, combine `FramelessWindowHint` e `WA_TranslucentBackground` com um painel arredondado. Deixe a margem externa transparente. Prefira operações de movimento e redimensionamento do sistema. Preserve a decoração nativa onde esses recursos forem inviáveis.

**Teste de foco.** Ao abrir o Tubee, “Abrir arquivos” tem o mesmo acabamento neutro dos botões vizinhos. Passe o mouse para ver realce temporário. Clique e cancele o diálogo com o mouse. Retire o ponteiro e confirme que o realce sumiu. Com Tab, deve aparecer uma única borda de destaque. Um item escolhido na biblioteca continua marcado mesmo quando o foco avança.

## Cores intercambiáveis

| Nome | Valor | Contraste com #111315 |
| --- | --- | --- |
| Menta | #96E6BC | 12,72:1 |
| Gelo | #99D5FF | 11,81:1 |
| Lavanda | #C6B4FF | 10,08:1 |
| Rosa | #FFADCA | 10,71:1 |
| Damasco | #FFBE93 | 11,56:1 |
| Mel | #F1D581 | 12,92:1 |
| Prata | #DEDDE0 | 13,77:1 |

Os valores comparam cores sólidas. Verifique o contraste novamente sobre imagens e transparências. Use uma cor por vez no botão principal, no foco e na luz ambiente. Para seleção, combine fundo elevado e marca de seleção. Para avisos, use ícone e texto explícito, como “Falha ao salvar”.

## Luz e movimento

Em Aparência, ofereça as sete amostras com nome e marca de seleção, além de Brilho ambiente com percentual. Aplique e salve cada mudança automaticamente por aplicativo. Restaure os dois valores ao abrir. O padrão é Menta a 50%.

Posicione o halo atrás da mídia ou junto à borda do painel. A intensidade de referência é 0,38 × (percentual / 50). Em zero a luz desaparece e o contraste dos textos, controles e foco permanece. Mantenha a luz estável por padrão. Respeite movimento e transparência reduzidos. Preserve as cores originais de capas e vídeos.

## Uso em outro programa web

Copie [tema.css](tema.css) e importe antes dos estilos do aplicativo. Para mudar a cor, sobrescreva a variável na raiz.

```html
<link rel="stylesheet" href="tema.css">
<style>
  :root { --acento: #C6B4FF; --brilho: .7 } /* Lavanda, 35% */
  body { background: var(--fundo); color: var(--texto); font: 16px var(--fonte) }
  .janela { padding: 24px }
  button { padding: 12px 20px }
</style>
<main class="vidro janela">
  <span class="rotulo">Acervo local</span>
  <h1>Biblioteca</h1>
  <button class="tecla">Abrir arquivos</button>
</main>
```

O exemplo mostra a estrutura visual. Consulte [index.html](index.html) para o controle de brilho, a persistência local e o uso de `.transporte .reproduzir`, `.progresso` e `.volume`. O protótipo simula os comandos de janela dentro da página e usa controles de faixa do navegador. As medidas da tabela orientam o acabamento nativo.

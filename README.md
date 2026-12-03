# Recorte Studio

Editor local para transformar vídeos longos em cortes. O navegador serve para importar, marcar e revisar os trechos. A transcrição, a análise e a renderização rodam em um worker separado.

## Abrir no Windows

Requer Python 3.11 ou 3.12 e Node.js 20.19+ ou 22.12+. O FFmpeg e o FFprobe são obtidos com as dependências nas plataformas com binários disponíveis. A primeira instalação precisa de internet.

```powershell
.\iniciar.ps1 -PrepararModelos
```

O script instala as dependências, prepara os modelos, compila a interface e abre o estúdio em `http://127.0.0.1:8765`. Em instalações já preparadas, execute apenas o servidor.

```powershell
.\.venv\Scripts\python.exe -m studio serve --open
```

Em outro sistema, crie e ative um ambiente virtual com `python -m venv .venv`, instale com `python -m pip install -r requirements.txt` e execute `npm ci`, `npm run build` e `python -m studio serve`. Use `python -m studio prepare` para baixar os modelos antes da primeira análise. Se o binário empacotado da sua plataforma estiver indisponível, instale FFmpeg com `libx264`, `libass` e `zscale` e disponibilize `ffmpeg` e `ffprobe` no `PATH`.

## Criar e exportar cortes

1. Importe um vídeo do computador. O projeto mostra duração, resolução, proporção e tamanho. Se o formato exigir conversão para o navegador, a fila prepara uma cópia leve para reprodução e preserva o arquivo original para renderização.
2. Em **Cortes personalizados**, escolha **Consecutivos** e informe 15 cortes de 60 segundos para dividir 15 minutos. Em **Intervalos**, insira os tempos ou marque início e fim com o cursor da linha do tempo. É possível informar durações diferentes e delimitar faixas permitidas ou excluídas.
3. Em **Cortes com IA**, descreva o conteúdo que procura. Por exemplo, `Encontre 8 explicações claras sobre o tema em cortes entre 30 e 45 segundos`. Os campos avançados permitem informar quantidade, duração alvo e duração máxima. A pontuação indica relevância editorial. A fila informa quantos trechos distintos encontrou.
4. Abra um corte para ajustar os limites, editar palavras, selecionar estilo de legenda, escolher 9:16, 16:9, 1:1 ou a proporção original e adicionar textos sobrepostos. Para priorizar alguém, ative o rastreamento, escolha **Identificar pessoas** e selecione um sujeito. A **Prévia renderizada** usa o mesmo processamento do arquivo final, inclusive legendas e enquadramento em movimento.
5. Escolha os cortes para exportar, a resolução, a qualidade e se deseja legendas e ZIP. A resolução é um limite para o lado menor do vídeo e preserva o tamanho disponível quando a fonte é menor. As saídas são MP4 com H.264 e AAC quando há áudio.
6. Acompanhe a fila em **Histórico** e baixe os arquivos em **Exportações**. O worker segue trabalhando com o navegador fechado enquanto o estúdio estiver em execução. Um lote cancelado mantém os MP4 concluídos. **Retomar** reaproveita esses arquivos e reinicia o item que estava em processamento.

## Importar do YouTube

Na biblioteca, selecione **Importar do YouTube**, cole o link e consulte a prévia. São aceitos links de vídeos individuais, como `youtube.com/watch`, `youtu.be` e `youtube.com/shorts`. O YouTube pode disponibilizar título e miniatura na prévia. A duração e a lista de qualidades vêm da consulta de formatos, quando disponíveis.

Use a importação somente com autorização prévia por escrito do YouTube para o acesso automatizado e o download por este método, e com permissão do titular para baixar e editar quando aplicável. A instalação inclui o yt-dlp. O importador aceita apenas vídeos públicos com áudio e vídeo acessíveis por HTTPS, sem cookies, login ou mecanismos para contornar bloqueios. Alguns vídeos públicos podem não oferecer formatos compatíveis. Para arquivos do seu canal, o YouTube Studio oferece a exportação oficial, que pode ser enviada pelo computador. [Termos do YouTube](https://www.youtube.com/t/terms) · [Exportação oficial pelo YouTube Studio](https://support.google.com/youtube/answer/56100?hl=pt-BR) · [yt-dlp](https://github.com/yt-dlp/yt-dlp)

A fila de importação roda localmente e aparece no **Histórico**. Ao terminar, o vídeo é registrado como um projeto normal com as mesmas ferramentas de edição e exportação. Se o download for interrompido, é possível reenfileirar a tarefa pelo histórico.

## Modelos locais

- **Fala.** Faster Whisper `base` em CPU, com áudio monofônico em blocos, detecção de voz e marcações por palavra. `RECORTE_WHISPER_MODEL=small` troca o modelo por uma opção mais pesada. Trechos com fala sobreposta, ruído ou sotaques podem precisar de revisão. [Faster Whisper](https://github.com/SYSTRAN/faster-whisper)
- **Seleção.** Embeddings multilíngues ONNX classificam o conteúdo por aderência ao pedido e coerência. A aplicação delimita os candidatos usando pausas e pontuação e remove sobreposições e repetições. `RECORTE_SEMANTICS=rules` usa as regras locais quando o modelo semântico estiver indisponível. [FastEmbed](https://qdrant.github.io/fastembed/examples/Supported_Models/)
- **Rastreamento.** OpenCV detecta rostos e pessoas e acompanha sua posição. No automático, a prioridade combina movimento na boca, tamanho e continuidade. A escolha de um sujeito é visual e pode variar quando a pessoa sai do quadro, muda de ângulo ou reaparece após outra tomada. O aplicativo usa o enquadramento manual quando não encontra detecções utilizáveis. [OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)
- **Ollama opcional.** Instale o Ollama, baixe um modelo compatível, por exemplo `ollama pull qwen2.5:7b`, e defina `RECORTE_SEMANTICS=ollama`. `RECORTE_OLLAMA_MODEL` seleciona o modelo e `RECORTE_OLLAMA_URL` define o serviço, com padrão `http://127.0.0.1:11434`. O adaptador usa excertos da transcrição para reclassificar candidatos e volta à classificação local em caso de falha do provedor. [Saídas estruturadas do Ollama](https://docs.ollama.com/capabilities/structured-outputs)

`RECORTE_OFFLINE=1` impede downloads automáticos de modelos. Prepare as dependências e os pesos antes de ativá-lo. O processamento padrão roda no próprio computador. A configuração opcional de um serviço Ollama remoto encaminha os excertos a esse endereço.

## Armazenamento e operação

Vite produz uma interface React e TypeScript estática. A API FastAPI vincula-se ao endereço de loopback, grava uploads em fluxo e serve mídia com requisições por faixa. O SQLite usa WAL para persistir projetos, revisões, fila, resultados e checkpoints. Um worker por pasta de dados limita a concorrência de tarefas pesadas e recupera trabalhos após reinício. FFmpeg executa os cortes, a composição e a renderização de legendas ASS. [FFmpeg](https://ffmpeg.org/ffmpeg-filters.html)

- `data/studio.sqlite3` armazena os registros. Cada original, cópia de reprodução, transcrição e resultado fica em `data/projects/<projeto>`. Os MP4 e o ZIP ficam em `jobs/<lote>` dentro do projeto.
- O histórico dá acesso aos logs de cada tarefa. Diretórios temporários de renderização são removidos ao terminar ou ao recuperar a tarefa. O servidor remove uploads interrompidos e descarta segmentos de upload abandonados há mais de um dia na inicialização.
- `RECORTE_DATA` troca a pasta de dados, `RECORTE_MODELS` troca o cache de modelos e `RECORTE_MAX_UPLOAD_BYTES` ajusta o limite de upload, configurado inicialmente em 100 GiB. Originais, prévias, MP4 e ZIP ocupam espaço em disco.
- `RECORTE_FFMPEG` e `RECORTE_FFPROBE` selecionam binários específicos. `RECORTE_WHISPER_DEVICE` seleciona o dispositivo, com CPU como padrão. `RECORTE_LANGUAGE` define o idioma de transcrição, com `pt` como padrão.
- Para desenvolvimento, execute `python -m studio serve` e `npm run dev` em terminais separados. O Vite encaminha `/api` à porta 8765. Para rodar API e worker sob supervisores separados, use `python -m studio api` e `python -m studio worker` com a mesma pasta de dados.

## Validação

Um trecho de 15 minutos de uma entrevista da TV BrasilGov foi importado em um MP4 de 173 MiB. O modo manual gerou 15 MP4 de 60 segundos. O modelo semântico local selecionou 15 cortes distintos com média de 57,34 segundos. A exportação inteligente foi cancelada e retomada após o primeiro arquivo, que foi reaproveitado. Os 15 MP4 e os dois pacotes ZIP passaram pela verificação do FFprobe e da integridade dos arquivos. [Entrevista da TV BrasilGov, CC BY 3.0](https://commons.wikimedia.org/wiki/File:Programa_fala_sobre_os_direitos_humanos_no_Brasil.webm)

No Chrome, o fluxo com uma versão AVI da entrevista passou por upload, reprodução, ajuste dos tempos, edição de palavras, seleção de sujeito, prévia 9:16 com legenda e texto incorporados e downloads de MP4 e ZIP. Também foi verificada a exportação 1:1 com legendas desligadas.

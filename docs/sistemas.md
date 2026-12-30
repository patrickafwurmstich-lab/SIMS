# Integração dos sistemas de áudio

## Núcleo C++20

Adicione a raiz pelo CMake com add_subdirectory e vincule o alvo SIMS::audio. O núcleo é fornecido em cabeçalhos. Inclua audio/mic/group.hpp para obter audio::front::GroupMic e audio::Mixer. A referência vem da pasta v5 do MIC172. Foram ajustados os caminhos de inclusão. MIC153 permanece experimental fora da versão principal.

GroupMic trabalha com 128 canais em blocos de 128 amostras a 48 ou 96 kHz. Prepare as instâncias antes do processamento. Entregue as fontes e os eventos por canal a capture_block, verifique o retorno e processe o mixer. A taxa de saída do dispositivo é responsabilidade da aplicação. A conversão simulada não equivale a medir um microfone físico.

## Referência acústica Python

Na raiz, instale as dependências com python -m pip install -r requirements.txt. Exemplo de propagação a dois metros com saída em pascals para a calibração padrão.

```python
import numpy as np
from audio.physics import render_path

x = np.zeros(1024)
x[0] = 1.0
pressao = render_path(x, 48000, 2.0, "Lagrange3")
```

Para blocos sucessivos mantenha uma instância de audio.physics.StaticPath. Para o receptor móvel use audio.doppler.MovingReceiverPath ou HybridMovingReceiverPath e forneça a process um vetor de amostras e uma matriz de posições em metros com três coordenadas por amostra. A fonte fica parada. A distância mínima é 0,5 m. O modelo assume campo livre e velocidade do som de 343 m/s.

Os módulos acústicos foram extraídos dos pacotes fisica_som_campo_livre_v01.zip (conteúdo v0.4) e fisica_som_float32_cost_v041.zip. O código da fonte móvel v0.51b não foi localizado. Os filtros de atraso não implementam o equalizador da mesa. A referência Python ainda precisa de integração e avaliação de desempenho para uso em tempo real.

## Entrada MIC e mixagem em uma chamada

Inclua audio/mic_mixer.hpp. Construa audio::MicMixer fora do processamento de áudio com a taxa, o ajuste inicial e 128 configurações MicConfig. Use identificadores físicos distintos de 0 a 127 e uma semente definida pelo simulador. Mantenha a instância entre blocos e use uma única thread para operá-la.

process recebe 128 planos de 128 amostras em volts, uma saída mono de 128 floats e comandos opcionais por canal. Os comandos usam deslocamentos em ordem crescente ou igual de 0 a 127, ganho de 5 a 60 dB e PAD de 20 dB. A saída é uma soma sem limitador e pode exceder a faixa de reprodução. Reserve um buffer de saída separado. Em caso de erro de formato ou comando inválido, process retorna false, silencia a saída e preserva o relógio e os últimos medidores. Consulte stats() após sucesso. smooth_gain ajusta o ganho linear do mixer entre blocos.

Antes de ligar a saída acústica em pascals a essa entrada elétrica, defina a sensibilidade do microfone em volts por pascal.

## Pressão acústica até a saída mono

A classe C++ audio::PressureMixer em audio/pressure_mixer.hpp recebe sensibilidades positivas em V/Pa em circuito aberto. Para cada amostra, tensão = pressão instantânea em Pa × sensibilidade. A entrada elétrica aplica a carga uma vez. Não compense a impedância antes da chamada. O modelo é linear, sem diretividade ou resposta própria de cápsula. A pressão já deve incluir atenuação e atraso. Valores não finitos ou fora da faixa de float na conversão rejeitam o bloco inteiro sem avanço do estado.

A interface Python para processamento offline usa NumPy, SciPy e uma biblioteca compartilhada local. Na raiz execute:

```sh
cmake -S . -B build -DSIMS_PYTHON=ON -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release
```

Exemplo no Linux com o primeiro canal a dois metros e os demais recebendo pressão zero. O ruído elétrico dos 128 canais permanece ativo. A sensibilidade de 10 mV/Pa é ilustrativa.

```python
import numpy as np
from audio.physics import render_path
from audio.pressure import PressureMixer

x = np.zeros(2048)
x[0] = 1
pa = render_path(x, 48000, 2.0, "Sinc63_Kaiser8.6")
planes = np.zeros((128, 128), dtype=np.float32)
blocks = []
with PressureMixer("build/libsims_pressure.so", 48000, 0.010, 40) as mixer:
    for block in pa.reshape(-1, 128):
        planes[0] = block
        blocks.append(mixer.process(planes))
mono = np.concatenate(blocks)
```

Em outros sistemas use o caminho da biblioteca produzida pelo compilador. A matriz é organizada por canal e depois por amostra. Uma instância por fluxo e por thread, sem uso ou fechamento concorrente. O Python permite uma sensibilidade comum ou 128 valores. Usa 150 ohms por padrão e semente 2046, com IDs de 0 a 127. Ganho e PAD iniciais são comuns. Para automação por canal use comandos no bloco. A saída mono pode ultrapassar a escala nominal.

## Microfone móvel e fontes simultâneas

Use uma instância de audio.scene.MovingMicrophone por receptor. Cada linha de entrada é uma fonte estacionária em ordem fixa, com pressão de referência a 1 m no instante de emissão. A trajetória tem uma linha XYZ em metros por amostra. A soma das pressões com sinal ocorre antes da conversão elétrica. A distância de cada fonte deve ficar entre 0,5 m e max_distance (100 m por padrão). Um bloco rejeitado não avança os históricos da cena. Use sinais com margem de banda para o deslocamento Doppler.

```python
import numpy as np
from audio.scene import MovingMicrophone
from audio.pressure import PressureMixer

scene = MovingMicrophone(48000, [[0, 0, 0], [8, 0, 0]])
planes = np.zeros((128, 128), dtype=np.float32)
with PressureMixer("build/libsims_pressure.so", 48000, 0.010, 40) as mixer:
    # Cada item contém duas linhas de 128 amostras e 128 posições XYZ.
    for emissions, positions in blocos_da_cena:
        planes[0] = scene.process(emissions, positions)
        mono = mixer.process(planes)
```

A aplicação fornece blocos_da_cena e consome mono a cada iteração. Preserve ambas as instâncias ao longo da trajetória. O modelo usa campo livre, fonte fixa e receptor ideal sem diretividade. Não inclui reflexões nem correção geral de aliasing.

### Passagem lateral em linha reta

Para velocidade constante use `scene.process_linear(emissions, origin_m=(-2, 1, 0), velocity_m_s=(2, 0, 0))` em cada bloco. O primeiro vetor representa a posição no instante zero da cena. Mantenha a mesma origem entre blocos. O método calcula a posição pelo índice absoluto da amostra. Com uma fonte na origem, o microfone passa a um metro dela após um segundo. Nesse instante a velocidade radial é zero e o deslocamento Doppler se anula.

A velocidade deve ser subsônica. Para curvas ou mudanças de velocidade, forneça uma trajetória contínua com `scene.process`. Trocar o vetor velocidade de process_linear de um bloco para o outro sem recalcular a origem pode produzir um salto de posição.

### Curvas e paradas

Use uma trajetória com tempos em segundos, posições em metros e velocidades em m/s. Cada vetor contém as três coordenadas XYZ. Neste exemplo, o receptor faz uma curva, para de 0,8 a 1,2 s e retorna.

```python
from audio.trajectory import Trajectory
from audio.scene import MovingMicrophone

scene = MovingMicrophone(48000, [[-2, 0, 0], [2, 0, 0]])
path = Trajectory(
    [0, .4, .8, 1.2, 1.6, 2],
    [[-1,1,0], [0,1.5,0], [1,1,0], [1,1,0], [0,1.5,0], [-1,1,0]],
    [[0,0,0], [2,0,0], [0,0,0], [0,0,0], [-2,0,0], [0,0,0]],
)
# Para cada bloco de emissões com duas linhas, na ordem das fontes
# planes[0] = scene.process_trajectory(emissions, path)
```

A interpolação cúbica de Hermite mantém posição e velocidade contínuas. A aceleração pode mudar nos pontos de controle. Para pausar, repita a posição com velocidades nulas nas duas extremidades. A última velocidade deve ser zero e a posição final se mantém após o último instante. A verificação conservadora de velocidade pode rejeitar curvas próximas da velocidade do som. Garanta distância válida das fontes também entre os pontos de controle.

### Automação do ganho e PAD no receptor móvel

Recompile a biblioteca compartilhada após atualizar. O segundo argumento opcional de process aceita comandos por canal. No exemplo abaixo a primeira entrada passa de 40 dB sem PAD para 60 dB com PAD de 20 dB na amostra 64 do bloco, contando a partir de zero.

```python
planes[0] = scene.process_trajectory(emissions, path)
mono = mixer.process(planes, commands=[(0, 64, 60, True)])
```

Cada tupla contém canal (0–127), deslocamento (0–127), ganho inteiro (5–60 dB) e PAD booleano. A interface Python ordena os eventos e rejeita duplicatas no mesmo canal e amostra. O ajuste persiste entre blocos. A rampa dura 3 ms e admite novo comando antes de terminar. A compensação preserva o ganho nominal do sinal e pode elevar o ruído. Em caso de lote inválido, corrija e reenvie as mesmas pressões ao mixer sem avançar a cena novamente.

### Resistência da fonte

Recompile a biblioteca para usar `source_ohms` em PressureMixer. O argumento opcional aceita um valor de 0 a 600 Ω ou 128 valores na ordem dos canais. Por exemplo, `PressureMixer(lib, 48000, 0.010, 40, source_ohms=300)`. A resistência permanece fixa durante a instância. A sensibilidade se refere à tensão em circuito aberto. O núcleo calcula a carga e o ruído térmico. A impedância aqui é puramente resistiva, sem variação com frequência.

O PAD muda a carga da fonte. A compensação de 20 dB mantém o ganho nominal a 150 Ω. Para outras resistências pode restar uma pequena diferença. O ruído do circuito também é amplificado pelo ganho adicional. Ajuste a resistência conforme a fonte simulada.

### Conexão e Phantom Power no processamento offline

Crie uma instância de MicPower por mixer e mantenha ambas entre blocos. Para usar a simulação opcional, substitua a chamada direta do mixer por power.process. Todos os canais começam desconectados.

```python
from audio.mic_power import MicPower
power = MicPower(48000, startup_ms=250, fade_ms=5)
mono = power.process(mixer, planes, switches=[
    (0, 0, "dynamic", False),
    (1, 64, "condenser", True),
])
```

Cada evento define canal, amostra no bloco, tipo e chave P48. Envie somente mudanças. Use None para desconexão. O dinâmico independe da chave. O condensador modelado aguarda a alimentação e reinicia a espera se ela for interrompida. A transição atua sobre o sinal antes do pré e preserva o ruído eletrônico. Os tempos são ilustrativos e configuráveis. O modelo não calcula tensão, corrente ou transientes elétricos reais.

### Medição MIC por bloco
Recompile a ponte C++ e consulte PressureMixer.meters() após processar um bloco. A leitura copia o último bloco aceito em ordem física dos 128 canais. Margens negativas indicam excesso na entrada ou no pré simulado. adc_peak_dbfs mede a demanda antes da quantização e pode passar de 0 dBFS. full_samples inclui o limite exato. clip indica somente excesso (over_samples > 0). A consulta não aplica saturação nem desenha a interface.

### Histórico opcional de ganho MIC
Use mixer.track_peaks() para começar do zero antes do próximo bloco. mixer.peak_history() devolve max_dbfs (−inf sem sinal), clip_latched e over_samples acumulados por canal, inclusive entre consultas. mixer.clear_peaks(0) limpa o primeiro canal e mixer.clear_peaks() limpa todos. mixer.track_peaks(False) descarta o histórico e desativa a coleta. O recurso começa desligado. Use na mesma thread do processamento offline.

### Sequências repetidas de ganho e PAD
Para repetir os mesmos eventos em vários blocos, crie uma vez `from audio.pressure import MicCommands` e `plano = MicCommands(eventos)` antes do processamento. Use `mixer.process(planes, plano)` ou `power.process(mixer, planes, commands=plano)`. Cada chamada reaplica os eventos com deslocamentos relativos ao bloco. Alterar a lista original não modifica o plano. Para controles ao vivo, continue enviando somente as mudanças em lista.

### Rampas P48 em grupos (experimental)
Use `MicPower(96000, batch_ramps=True)` para habilitar a seleção de rampas em grupos. A opção reserva 32 KiB por instância para curvas contíguas. Canais dispersos podem exigir memória temporária adicional. O padrão permanece desligado. A seleção considera 16 ou mais estados ou deslocamentos distintos. Os testes offline não garantem operação em tempo real.

### SIMS Mix • perfil inicial de oito entradas MIC
Recompile a ponte com SIMS_PYTHON habilitado. O número de entradas é fixado ao criar cada instância, de 1 a 128. O padrão de 128 preserva os clientes anteriores. O DSP processa somente as entradas configuradas, inclusive o ruído das entradas desconectadas. Algumas estruturas internas mantêm reserva para 128 canais. O bloco continua com 128 amostras e a saída desta ponte é mono.

```python
from audio.pressure import PressureMixer
from audio.mic_power import MicPower
import numpy as np

power = MicPower(48000, channels=8)
with PressureMixer(library, 48000, .01, 40, channels=8) as mixer:
    planes = np.zeros((8, 128), dtype=np.float32)
    mono = power.process(mixer, planes, switches=[(0, 0, "dynamic", False)])
    levels = mixer.meters()
```

Use a mesma contagem para alimentação e mistura. Para mudar de tamanho, crie outra instância fora do processamento. A entrada é pressão em Pa. A leitura de WAV e o master estéreo ainda precisam de integração.

### Prévia offline de uma a oito pistas WAV
Na raiz do SIMS, com a ponte compilada, substitua o caminho da biblioteca pelo arquivo local e execute por exemplo

```sh
python -m audio.wav_mic sims_pressure.dll previa.wav voz.wav baixo.wav --gain 40 --pa-per-fs 1
```

Use arquivos separados WAV PCM mono de 16 ou 24 bits, todos na mesma taxa, 48000 Hz ou 96000 Hz com --rate 96000. Início comum, silêncio de entrada após o fim de cada pista e duração da mais longa. O motor mantém o ruído eletrônico. A calibração virtual padrão associa 1 de amplitude digital a 1 Pa e usa 10 mV/Pa. Não recupera o nível acústico da gravação. A linha de comando aplica ganho e PAD (--pad) comuns. Para ajustes por canal use blocks e os comandos do PressureMixer. O leitor não aplica Phantom automaticamente.
A prévia é mono PCM24 com limitação digital na escrita e contagem de excessos da soma separada dos medidores ADC. O histórico MIC inclui o preenchimento do último bloco. Escolha um arquivo de saída novo. Sem reprodução ao vivo, reamostragem ou processamento de WAV estéreo.

### Bancada estéreo SIMS Mix 8
No Windows, use Python com Tk, CMake e compilador C++20. Na raiz do repositório execute

```powershell
python -m pip install -r requirements.txt sounddevice
cmake -S . -B build -DSIMS_PYTHON=ON
cmake --build build --config Release
python -m audio.desk build/Release/sims_pressure.dll
```

Ajuste o caminho da DLL se o gerador produzir outro diretório. Abra até oito WAV mono PCM16/24 de 48 kHz. Os nomes aparecem na ordem dos canais. A mesa inicia com Master a −12 dB. Reproduzir recomeça do início e usa a saída padrão. PAN usa potência constante, Mute prevalece sobre Solo, e é possível solar vários canais. As mudanças de nível passam por uma rampa de 128 amostras. Exportar LR usa os ajustes do instante do clique e grava WAV estéreo PCM24 em arquivo novo. A soma é limitada somente na saída e o contador mostra excessos. Pré MIC inicial de 40 dB com PAD desligado. A leitura de disco e a reprodução compartilham uma thread de trabalho. Não há garantia de baixa latência. O dispositivo físico e a janela ainda precisam de validação no Windows.

### Prática de ganho na bancada
Fonte dB ajusta a pressão virtual antes do microfone (±24 dB sobre 1 Pa por unidade digital). Ganho dB ajusta o pré de 5 a 60 dB. PAD atenua 20 dB. Condens. seleciona um condensador virtual que exige 48 V. O dinâmico funciona com a chave nas duas posições. Na abertura do transporte a alimentação já está estabilizada. Ligar durante a reprodução simula 250 ms de espera e uma rampa de 5 ms. Nenhum comando controla tensão física.

Os picos MIC mostram a demanda antes da quantização do ADC, mesmo em Mute. L e R mostram a saída após o Master. Os indicadores CLIP ficam acesos até limpar ou iniciar outra execução. Para praticar, use uma pista forte, abaixe o Master e eleve Fonte e Ganho até o CLIP MIC. Acione PAD e limpe o indicador para conferir o novo pico. Baixar o fader muda o Master e preserva a leitura MIC. A exportação congela os controles no instante do clique.

### Polaridade e filtros por canal
Abra Ø / HPF / EQ no canal carregado. A inversão troca o sinal da forma de onda. O passa-altas Butterworth de segunda ordem tem corte de 20 a 500 Hz, com queda de 12 dB/oitava. EQ ativo habilita quatro bandas de pico independentes (20 Hz a 20 kHz, ±15 dB, Q de 0,3 a 10). Os três controles começam desligados. Restaurar canal EQ reinicia apenas esses controles.

A ordem é ADC, polaridade e filtros, fader e PAN, Master. Os picos MIC são anteriores aos filtros. Confira excessos após reforços no LR. Mudanças de coeficientes usam transição de 128 amostras com um bloco de histórico, que pode ser curto para graves com Q alto. A janela usa 48 kHz. A reprodução física ainda precisa de validação.

### Gate e compressor
Recompile a ponte C++ antes de usar a dinâmica. Em Gate / Comp, cada canal tem dois processadores independentes, desligados por padrão. O Gate recebe o sinal após o EQ. Quando o pico chega ao limiar ele abre. Para fechar, precisa permanecer abaixo do limiar menos 3 dB pelo tempo de espera. Atenuação define a redução máxima. O compressor recebe o sinal após o Gate, com detecção de pico, decaimento de 10 ms e transição rígida no limiar. Razão 4 significa que um aumento de 4 dB acima do limiar resulta em 1 dB na saída estabilizada. Os tempos de suavização são constantes exponenciais em dB (63% da mudança). A compensação vem depois da redução.

G e C mostram a maior redução em dB desde a última leitura, antes da compensação. Os picos MIC continuam antes dos filtros e da dinâmica. O Master mostra o resultado final. A janela de cada canal permite restaurar apenas a dinâmica. Mudanças feitas durante a reprodução não são gravadas como automação.

### Comparar duas mixagens
Abra as pistas e ajuste A. Clique em **Copiar A → B**, confirme se solicitado e selecione B. Experimente mudar o ganho, o PAD ou o EQ. Alterne entre A e B para ouvir a diferença durante a reprodução. Cada edição fica na mix ativa, inclusive o Master. A cópia substitui a outra mix. A troca fecha os painéis de EQ e dinâmica. Reabra-os para editar a seleção atual.

As pistas continuam na mesma posição. Os medidores acumulam os excessos das duas mixagens até limpar CLIP. As rampas, a alimentação simulada e o histórico dos processadores continuam em funcionamento. Para comparar o mesmo trecho desde o começo, pare e reproduza de novo. Exportar LR usa a mix ativa no instante do clique. As duas mixagens ficam apenas na memória até abrir pistas ou fechar a janela.

### Salvar e retomar a prática
Com a reprodução parada, escolha **Salvar sessão** e dê um nome novo ao arquivo `.sims8`. Ele guarda a ordem das pistas, as mixagens A e B, os dois ajustes de Master e a seleção ativa. **Abrir sessão** mostra a lista de pistas antes de substituir a prática atual. A reprodução recomeça do início, com medidores e histórico dos processadores reiniciados.

O arquivo de sessão referencia os WAV originais. Para levar a prática a outro computador, mantenha a sessão e as pistas na mesma pasta e copie a pasta toda. Se faltar uma pista, restaure o arquivo no caminho indicado e abra a sessão novamente. A janela aceita WAV mono PCM de 16 ou 24 bits a 48 kHz. Para gerar o áudio estéreo da mix selecionada, use **Exportar LR**.

### Retornos de palco na Mix 8

Abra **Envios AUX** e ajuste quanto de cada pista vai para cada um dos dois retornos mono. Todos os envios começam desligados em −90 dB. Suba aos poucos. Em **Escutar**, selecione AUX 1 ou AUX 2 para ouvir o retorno nos dois lados do fone. Selecione LR para voltar à mix principal. A troca de escuta usa uma transição de 128 amostras. Os medidores AUX mostram os picos de cada retorno e mantêm CLIP até a limpeza ou o início de outra execução.

O sinal sai após o EQ, Gate e compressor, antes do fader do canal. Ganho MIC e PAD afetam LR e retornos. Mute corta o canal nos três. PAN, Solo, fader e Master LR só afetam a mix principal. Para praticar, envie uma voz ao AUX 1 e um instrumento ao AUX 2. Abaixe o fader da voz e alterne a escuta entre LR e AUX 1.

**Exportar AUX 1/2** grava um WAV PCM24 com AUX 1 à esquerda e AUX 2 à direita. **Exportar LR** mantém a mix principal, independentemente da escuta. A reprodução utiliza uma saída estéreo por vez. Não há roteamento simultâneo para várias saídas físicas.

Os envios fazem parte de cada mix A/B. A seleção de escuta volta a LR ao abrir pistas ou sessão. Sessões antigas abrem com os envios desligados. Sessões salvas nesta versão precisam de um leitor compatível com SIMS-Mix8-2.

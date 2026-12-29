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

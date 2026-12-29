# SIMS — simulador de som e palco

O repositório reúne os sistemas recuperados do simulador. A classe audio::MicMixer reúne entrada MIC e mixer em C++20. A acústica é uma referência numérica Python independente. A integração entre as duas partes e a interface do simulador ainda estão em aberto.

| Diretório | Função |
| --- | --- |
| audio/mic | Pré-amplificador de referência MIC133, ganho, PAD, ruído, rampas e conversão simulada |
| audio/mixer | Mixer e suavização dos controles |
| audio/delay | Atrasos fracionários Lagrange, Thiran e sinc |
| audio/physics | Propagação em campo livre com fonte fixa |
| audio/doppler | Receptor móvel com fonte fixa, precisão dupla e híbrida |

Consulte [a integração dos módulos](docs/sistemas.md). As bancadas ficam arquivadas separadamente na Biblioteca.

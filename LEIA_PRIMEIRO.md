# Gene-In 2.0.2 — comece aqui

1. Leia o [README em português](README.pt-BR.md) (ou o [README em inglês](README.md)). Ele explica o que o programa faz, como funciona, como instalar e o que ele não afirma.
2. Instale em Linux x86_64 ou em Windows x86_64 com WSL2/Ubuntu. No Windows, extraia o pacote inteiro numa pasta permanente e execute `INSTALAR_GENEIN.bat`, depois `ABRIR_GENEIN.bat`. No Linux, use `bash bundle/install_wsl.sh` e `bash run_linux.sh`.
3. O pacote não inclui banco BLAST nem FASTQ de exemplo. Prepare um banco e forneça suas leituras, ou siga a demonstração rápida do README.
4. Guarde a pasta de saída inteira e cite a versão e o commit como indicado em [docs/citacao.md](docs/citacao.md).

Versões: o programa é `2.0.2` (`pyproject.toml`, `RELEASE.json`). O arquivo `VERSION` (`2.0.0-alpha.2`) identifica o contrato de resultados Evidence, não o programa. Num checkout Git, `genein --version` mostra o commit. No ZIP, sem a pasta `.git`, o mesmo commit fica na primeira linha de `SOURCE_COMMIT`, gravada por `scripts/ops/build_release.py`.

Licença: [GNU GPL v3.0 ou posterior](LICENSE). Componentes de terceiros: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Limites científicos: [docs/validacao.md](docs/validacao.md).

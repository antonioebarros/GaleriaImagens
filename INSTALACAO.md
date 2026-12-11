# Instalar o Pixora no Linux

Extraia o pacote inteiro, entre na pasta extraída e execute com seu usuário habitual:

```sh
./install.sh
```

Abra **Pixora** no menu de aplicativos ou execute `~/.local/bin/galeria-imagens`.

No gerenciador de arquivos, clique com o botão direito em uma imagem e escolha **Abrir com → Pixora**. Também é possível passar o caminho da imagem para `~/.local/bin/galeria-imagens`. Use as setas para percorrer as imagens da pasta e **F11** para entrar ou sair da tela cheia. A escolha de aplicativo padrão fica no gerenciador de arquivos.

O instalador usa Python 3.10 ou mais recente, `venv`, `lsblk` do util-linux e as bibliotecas gráficas do Qt necessárias à sua sessão X11 ou Wayland. Ele foi pensado para distribuições como Debian, Ubuntu, Mint, Fedora, Arch, Manjaro e openSUSE em arquiteturas que tenham wheels compatíveis. Foi testado no Debian 13, em x86-64. Se faltar uma biblioteca, o instalador indica os pacotes de sistema mais comuns da distribuição.

O script baixa os componentes Python do PyPI e os instala em um ambiente isolado no seu diretório de dados. A galeria funciona offline depois da instalação. Para instalar sem consultar o PyPI, forneça uma pasta com os wheels compatíveis:

```sh
./install.sh --wheelhouse /caminho/para/os/wheels
```

Para atualizar o app, execute o instalador a partir da versão nova. Para remover o app e o atalho, use:

```sh
./install.sh --uninstall
```

As imagens, os favoritos, os álbuns e as lixeiras permanecem nos próprios volumes.

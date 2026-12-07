# Esteira de releases — preparar a homologação e a produção

A tela de Releases (srvdev, 10.23.0.252) atualiza a homologação (10.23.0.253) e a
produção (10.23.0.254) por SSH **com chave, sem senha guardada**. Em cada servidor a
chave só consegue executar um comando: `/usr/local/sbin/sgi-atualizar-servidor`.

## Como funciona

1. O srvdev conecta com a chave `~/.ssh/sgi_esteira` e confere a identidade do servidor
   pelo `~/.ssh/known_hosts` (servidor desconhecido ou com chave trocada é recusado).
2. No servidor, o `authorized_keys` força o comando `sgi-atualizar-servidor`, que só
   aceita `--ramo`, `--commit` e as opções `--copiar-banco-producao`, `--backup-rollback`,
   `--sem-testes` e `--descartar-alteracoes-locais`, cada uma validada.
3. Ele se reexecuta como root pela regra de sudo (só ele, sem senha), busca o branch no
   GitHub, confere que o commit pertence ao branch e roda o `scripts/atualizar-servidor.sh`
   **daquela versão**.

O que a chave **não** permite: abrir um shell, rodar outro comando, encaminhar portas ou
instalar um commit que não esteja no branch do GitHub.

## Instalação (uma vez em cada servidor)

No servidor (homologação ou produção), como `administrador`, na pasta do projeto já
atualizada com o branch que tem `scripts/sgi-atualizar-servidor`:

```bash
# 1. O comando fixo, de dono root
sudo install -o root -g root -m 755 scripts/sgi-atualizar-servidor /usr/local/sbin/sgi-atualizar-servidor

# 2. Sudo sem senha só para ele (conferido pelo visudo antes de valer)
echo 'administrador ALL=(root) NOPASSWD: /usr/local/sbin/sgi-atualizar-servidor' | sudo tee /etc/sudoers.d/sgi-atualizar >/dev/null
sudo chmod 440 /etc/sudoers.d/sgi-atualizar && sudo visudo -c

# 3. A chave da esteira, presa ao comando e ao IP do srvdev (a linha vem do srvdev: ~/.ssh/sgi_esteira.pub)
echo 'command="/usr/local/sbin/sgi-atualizar-servidor",from="10.23.0.252",restrict ssh-ed25519 AAAA... sgi-esteira@10.23.0.252' >> ~/.ssh/authorized_keys
```

No srvdev, o servidor precisa estar no `~/.ssh/known_hosts` (`ssh-keyscan -t ed25519 <ip>`,
conferindo a impressão digital com `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` no servidor).

**Quando o `scripts/sgi-atualizar-servidor` mudar**, repita o passo 1 no servidor: ele não se
reinstala sozinho (de propósito: é o único código que roda como root sem passar pela esteira).

## Produção: alterações locais

A produção fica idêntica ao commit aprovado, como a homologação e o desenvolvimento.
Antes de trocar o código, o backup (`/var/lib/sgi-releases/backup-<data>.dump`) guarda
também `…-codigo-local.tar.gz` (arquivos alterados ou criados fora do git) e
`…-codigo-apagados.txt`. Se a atualização falhar, o rollback devolve o commit anterior, o
banco e essas alterações. Ficam os 5 backups mais recentes.

## Testar a chave sem atualizar nada

```bash
ssh -i ~/.ssh/sgi_esteira administrador@10.23.0.253 '--ramo x --opcao-invalida'
# → ✗ Opção não permitida: --opcao-invalida   (e nada é alterado)
```

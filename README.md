# Graceful Shutdown Coordinator

Coordena o desligamento gracioso de um servico: para de aceitar novas
requisicoes, aguarda as requisicoes em andamento terminarem (drenagem)
dentro de um prazo, e executa ganchos de limpeza em ordem de
prioridade, mesmo se algum deles falhar.

## Funcionalidades

- `accept_request()` / `complete_request(id)`: rastreia requisicoes em
  andamento; `accept_request()` levanta `ShuttingDownError` apos
  `initiate_shutdown()`.
- `initiate_shutdown()`: marca o servico como "nao aceita mais
  requisicoes novas" e registra o instante de inicio do desligamento.
- `is_drain_complete()`: verifica se todas as requisicoes em andamento
  ja terminaram.
- `is_drain_timed_out(timeout)`: verifica se o prazo de drenagem
  expirou, permitindo ao chamador decidir entre continuar esperando ou
  forcar o desligamento com requisicoes ainda pendentes.
- `register_hook(nome, fn, priority)` / `run_hooks()`: executa ganchos
  de limpeza (fechar conexoes, liberar locks) em ordem de prioridade
  crescente, continuando para o proximo gancho mesmo se um deles
  levantar excecao.

## Problema resolvido

Encerrar um processo de servico abruptamente (ex: `kill -9`, ou um
container sendo removido) no meio de requisicoes em andamento causa
erros para os clientes dessas requisicoes e pode deixar recursos
externos (conexoes de banco, locks distribuidos) em estado inconsistente.
Um desligamento gracioso resolve isso coordenando tres fases: parar de
aceitar trabalho novo (para que um balanceador de carga redirecione o
trafego para outras instancias), esperar o trabalho ja aceito terminar
(drenagem, com um prazo maximo para nao travar para sempre se algo
nunca terminar) e so entao liberar os recursos. Continuar executando os
demais ganchos de limpeza mesmo se um deles falhar evita que uma unica
falha de limpeza (ex: erro ao fechar o cache) impeca outras limpezas
criticas (ex: fechar a conexao do banco) de acontecerem.

## Arquitetura

- `src/graceful_shutdown/coordinator.py` —
  `GracefulShutdownCoordinator`: rastreia requisicoes em andamento em um
  `set` de ids; `run_hooks()` ordena os ganchos por prioridade e captura
  excecoes individualmente, retornando um `HookResult` por gancho.

## Instalacao

```powershell
pip install -r requirements.txt
```

## Uso

```python
from graceful_shutdown.coordinator import GracefulShutdownCoordinator, ShuttingDownError
import time

coordinator = GracefulShutdownCoordinator(clock=time.time)
coordinator.register_hook("fechar-banco", fechar_conexao_banco, priority=0)
coordinator.register_hook("fechar-cache", fechar_conexao_cache, priority=1)

# ao receber SIGTERM:
coordinator.initiate_shutdown()
while not coordinator.is_drain_complete() and not coordinator.is_drain_timed_out(30):
    time.sleep(0.5)

coordinator.run_hooks()
```

## Testes

```powershell
pytest -v
```

11 testes cobrindo aceitacao e rejeicao de requisicoes, sobrevivencia
de requisicoes ja aceitas apos o inicio do desligamento, deteccao de
drenagem completa, expiracao do prazo de drenagem, ordem de execucao
dos ganchos por prioridade e continuidade apos falha de um gancho.

## Limitacoes conhecidas

- Nao integra com sinais do sistema operacional (SIGTERM/SIGINT)
  diretamente; cabe ao chamador conectar `initiate_shutdown()` ao
  tratamento de sinais do seu runtime.
- A espera pela drenagem e responsabilidade do chamador (loop externo),
  nao um bloqueio interno, para manter o coordenador testavel sem
  depender de tempo real.

## Licenca

MIT

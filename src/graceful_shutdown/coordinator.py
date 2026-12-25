import itertools
from dataclasses import dataclass, field
from typing import Callable, List, Optional


class ShuttingDownError(Exception):
    pass


class UnknownRequestError(Exception):
    pass


@dataclass
class HookResult:
    name: str
    succeeded: bool
    error: Optional[BaseException] = None


@dataclass
class _Hook:
    name: str
    fn: Callable[[], None]
    priority: int


class GracefulShutdownCoordinator:
    """Coordena o desligamento gracioso de um servico: para de aceitar
    novas requisicoes, aguarda as requisicoes ja em andamento terminarem
    (drenagem) dentro de um prazo, e entao executa ganchos de limpeza
    (ex: fechar conexoes de banco, liberar locks) em ordem de
    prioridade -- a sequencia que evita que um deploy ou reinicio derrube
    requisicoes em andamento no meio do caminho, sem travar o processo
    indefinidamente se alguma requisicao nunca terminar.

    Fluxo tipico: `initiate_shutdown()` marca o servico como "nao aceita
    mais requisicoes novas" (um balanceador de carga tipicamente para de
    rotear para este processo neste momento); as requisicoes ja aceitas
    continuam sendo rastreadas por `accept_request`/`complete_request`;
    `is_drain_timed_out()` permite ao chamador decidir se deve continuar
    esperando ou forcar o desligamento mesmo com requisicoes pendentes;
    `run_hooks()` executa os ganchos de limpeza registrados em ordem de
    prioridade (menor primeiro), continuando para o proximo gancho
    mesmo se um deles falhar, para que uma falha de limpeza nao impeca
    as demais limpezas de acontecerem.
    """

    def __init__(self, clock: Callable[[], float] = None):
        self._clock = clock or (lambda: 0.0)
        self._hooks: List[_Hook] = []
        self._accepting_requests = True
        self._in_flight_request_ids: set = set()
        self._request_id_counter = itertools.count(1)
        self._shutdown_started_at: Optional[float] = None

    def register_hook(self, name: str, fn: Callable[[], None], priority: int = 0) -> None:
        self._hooks.append(_Hook(name=name, fn=fn, priority=priority))

    def is_accepting_requests(self) -> bool:
        return self._accepting_requests

    def accept_request(self) -> int:
        if not self._accepting_requests:
            raise ShuttingDownError("o servico esta em desligamento e nao aceita novas requisicoes")
        request_id = next(self._request_id_counter)
        self._in_flight_request_ids.add(request_id)
        return request_id

    def complete_request(self, request_id: int) -> None:
        if request_id not in self._in_flight_request_ids:
            raise UnknownRequestError(f"requisicao desconhecida ou ja concluida: {request_id}")
        self._in_flight_request_ids.discard(request_id)

    def in_flight_count(self) -> int:
        return len(self._in_flight_request_ids)

    def initiate_shutdown(self) -> None:
        self._accepting_requests = False
        self._shutdown_started_at = self._clock()

    def is_drain_complete(self) -> bool:
        return self.in_flight_count() == 0

    def is_drain_timed_out(self, drain_timeout_seconds: float) -> bool:
        if self._shutdown_started_at is None:
            return False
        return self._clock() - self._shutdown_started_at > drain_timeout_seconds

    def run_hooks(self) -> List[HookResult]:
        results = []
        for hook in sorted(self._hooks, key=lambda h: h.priority):
            try:
                hook.fn()
                results.append(HookResult(name=hook.name, succeeded=True))
            except Exception as exc:
                results.append(HookResult(name=hook.name, succeeded=False, error=exc))
        return results

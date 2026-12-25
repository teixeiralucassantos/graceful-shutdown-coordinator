import pytest

from graceful_shutdown.coordinator import (
    GracefulShutdownCoordinator,
    ShuttingDownError,
    UnknownRequestError,
)


def make_clock(start=0.0):
    state = {"now": start}

    def clock():
        return state["now"]

    def advance(seconds):
        state["now"] += seconds

    return clock, advance


def test_accepts_requests_before_shutdown():
    coordinator = GracefulShutdownCoordinator()
    request_id = coordinator.accept_request()
    assert coordinator.in_flight_count() == 1
    assert request_id is not None


def test_rejects_new_requests_after_shutdown_initiated():
    coordinator = GracefulShutdownCoordinator()
    coordinator.initiate_shutdown()
    with pytest.raises(ShuttingDownError):
        coordinator.accept_request()


def test_in_flight_requests_survive_shutdown_initiation():
    coordinator = GracefulShutdownCoordinator()
    request_id = coordinator.accept_request()
    coordinator.initiate_shutdown()
    assert coordinator.in_flight_count() == 1  # requisicao ja aceita continua rastreada
    coordinator.complete_request(request_id)
    assert coordinator.in_flight_count() == 0


def test_completing_unknown_request_raises():
    coordinator = GracefulShutdownCoordinator()
    with pytest.raises(UnknownRequestError):
        coordinator.complete_request(999)


def test_drain_is_complete_when_no_requests_in_flight():
    coordinator = GracefulShutdownCoordinator()
    assert coordinator.is_drain_complete() is True
    request_id = coordinator.accept_request()
    assert coordinator.is_drain_complete() is False
    coordinator.complete_request(request_id)
    assert coordinator.is_drain_complete() is True


def test_drain_not_timed_out_before_shutdown_initiated():
    coordinator = GracefulShutdownCoordinator()
    assert coordinator.is_drain_timed_out(drain_timeout_seconds=10) is False


def test_drain_times_out_after_timeout_elapses():
    clock, advance = make_clock()
    coordinator = GracefulShutdownCoordinator(clock=clock)
    coordinator.initiate_shutdown()

    advance(5)
    assert coordinator.is_drain_timed_out(drain_timeout_seconds=10) is False

    advance(6)  # total 11s
    assert coordinator.is_drain_timed_out(drain_timeout_seconds=10) is True


def test_hooks_run_in_priority_order():
    execution_order = []
    coordinator = GracefulShutdownCoordinator()
    coordinator.register_hook("fechar-cache", lambda: execution_order.append("fechar-cache"), priority=2)
    coordinator.register_hook("parar-metrica", lambda: execution_order.append("parar-metrica"), priority=0)
    coordinator.register_hook("fechar-db", lambda: execution_order.append("fechar-db"), priority=1)

    coordinator.run_hooks()
    assert execution_order == ["parar-metrica", "fechar-db", "fechar-cache"]


def test_hook_failure_does_not_prevent_subsequent_hooks_from_running():
    execution_order = []

    def failing_hook():
        raise RuntimeError("falha ao fechar conexao")

    coordinator = GracefulShutdownCoordinator()
    coordinator.register_hook("hook-com-falha", failing_hook, priority=0)
    coordinator.register_hook("hook-seguinte", lambda: execution_order.append("hook-seguinte"), priority=1)

    results = coordinator.run_hooks()

    assert execution_order == ["hook-seguinte"]
    assert results[0].succeeded is False
    assert isinstance(results[0].error, RuntimeError)
    assert results[1].succeeded is True


def test_run_hooks_returns_result_for_every_registered_hook():
    coordinator = GracefulShutdownCoordinator()
    coordinator.register_hook("a", lambda: None)
    coordinator.register_hook("b", lambda: None)
    results = coordinator.run_hooks()
    assert len(results) == 2


def test_is_accepting_requests_reflects_shutdown_state():
    coordinator = GracefulShutdownCoordinator()
    assert coordinator.is_accepting_requests() is True
    coordinator.initiate_shutdown()
    assert coordinator.is_accepting_requests() is False

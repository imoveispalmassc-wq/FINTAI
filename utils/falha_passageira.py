"""Falha de fonte (SEC/CVM fora do ar por um instante) não fica guardada como se fosse resposta (23/12/2026).

`st.cache_data` guarda por 24 h o que a função devolve, mas não guarda exceção. Quem busca levanta `FalhaPassageira` com
o que mostrar enquanto isso (`reserva`); `com_pausa` devolve a reserva e só deixa tentar de novo depois da pausa, para a
tela não esperar a fonte caída a cada atualização.
"""
from __future__ import annotations

import time

PAUSA_SEGUNDOS = 300


class FalhaPassageira(Exception):
    def __init__(self, reserva):
        super().__init__("fonte fora do ar")
        self.reserva = reserva


def passageira(erro: Exception) -> bool:
    """404 e parecidos são resposta de verdade (a fonte não tem o documento). O resto pode voltar: rede, 5xx e
    403/408/429, que a SEC usa para excesso de acessos."""
    codigo = getattr(getattr(erro, "response", None), "status_code", None)
    return codigo is None or codigo >= 500 or codigo in (403, 408, 429)


def com_pausa(chave: tuple, buscar, memoria: dict, *, pausa: float = PAUSA_SEGUNDOS, agora=time.time):
    quando, reserva = memoria.get(chave, (None, None))
    if quando is not None and agora() - quando < pausa:
        return reserva
    try:
        r = buscar()
    except Exception as e:  # noqa: BLE001
        if not hasattr(e, "reserva"):      # pelo atributo, não pela classe: app.py recarrega os módulos
            raise
        memoria[chave] = (agora(), e.reserva)
        return e.reserva
    memoria.pop(chave, None)
    return r

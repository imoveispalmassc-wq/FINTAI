"""Consulta lenta que a tela não pode esperar (29/12/2026: com o Banco Central levando 30 s para responder, as ações do Brasil passavam
de 1 minuto para abrir).

A tela espera poucos segundos. Não deu tempo: ela abre sem aquele dado, a consulta continua sozinha e a resposta fica guardada para a
próxima leitura. Um pedido só por consulta, mesmo com várias pessoas abrindo ao mesmo tempo, e fila própria: fonte lenta nunca ocupa as
vagas das consultas ao Yahoo."""
from __future__ import annotations

import concurrent.futures as cf
import threading
import time

MAXIMO = 12              # consultas guardadas; passou disso, sai a mais antiga
DIA = 86400              # resposta boa vencida ainda serve enquanto a nova não chega, até este limite


class SegundoPlano:
    def __init__(self):
        self._itens: dict[object, dict] = {}
        self._trava, self._fila = threading.Lock(), cf.ThreadPoolExecutor(max_workers=4, thread_name_prefix="fundo")

    def ler(self, chave, buscar, serve=lambda r: True, espera: float = 4, validade: float = 3600, nova_tentativa: float = 60):
        """Resposta guardada, ou a nova se chegar em `espera` segundos; senão a parcial (a que não passou em `serve`), ou None.
        Falhou ou veio parcial: pede de novo só depois de `nova_tentativa` segundos, sem ninguém esperar."""
        with self._trava:
            item = self._itens.setdefault(chave, {"boa": None, "quando": 0.0, "parcial": None, "pedido": None, "inicio": None})
            agora = time.monotonic()
            if item["boa"] is not None and agora - item["quando"] < validade:
                return item["boa"]
            parado = item["pedido"] is None or item["pedido"].done()
            if parado and (item["inicio"] is None or item["boa"] is not None and item["quando"] >= item["inicio"] or agora - item["inicio"] >= nova_tentativa):
                item["inicio"], item["pedido"] = agora, self._fila.submit(self._buscar, item, buscar, serve)
            pedido, resta = item["pedido"], max(0.0, item["inicio"] + espera - agora)
            for velha in [k for k, i in self._itens.items() if i["pedido"].done() and k != chave][:max(0, len(self._itens) - MAXIMO)]:
                del self._itens[velha]
        cf.wait([pedido], timeout=resta)
        if item["boa"] is not None and time.monotonic() - item["quando"] < max(validade, DIA):
            return item["boa"]
        return item["parcial"]

    @staticmethod
    def _buscar(item: dict, buscar, serve) -> None:
        try:
            r = buscar()
        except Exception:  # noqa: BLE001 - quem lê recebe None e a tela segue sem o dado
            return
        if serve(r):
            item["quando"], item["boa"] = time.monotonic(), r
        else:
            item["parcial"] = r

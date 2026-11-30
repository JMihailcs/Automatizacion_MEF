#!/usr/bin/env python3
"""Cancelacion cooperativa de un trabajo largo.

Hace falta por dos razones. La primera es un bug real: si la ventana se cierra
mientras el QThread trabaja, Qt destruye el hilo todavia corriendo
("QThread: Destroyed while thread is still running"), que es comportamiento
indefinido y revienta en la destruccion de la aplicacion. La segunda es de
producto: una descarga de gasto son 9,4 GB y hasta dos horas; tiene que poder
cortarse.

No se usa terminate(): matar un hilo a mitad de una escritura deja el archivo
en un estado cualquiera. En vez de eso los bucles largos preguntan si hay que
parar y salen ordenadamente, dejando el archivo parcial intacto para que la
proxima corrida lo reanude.
"""


class Cancelado(Exception):
    """El usuario pidio parar. No es un error: no se reporta como falla."""


def revisar(cancelado):
    """Levanta Cancelado si el callable dice que hay que parar."""
    if cancelado is not None and cancelado():
        raise Cancelado("cancelado por el usuario")

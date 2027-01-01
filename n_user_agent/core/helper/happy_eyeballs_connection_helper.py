"""Open TCP connections and URLs by racing a host's addresses (RFC 8305).

``socket.create_connection``, which ``urllib`` uses, tries a host's addresses one
at a time and waits the whole timeout on each. On a network with broken IPv6,
every request then stalls on the IPv6 addresses before IPv4 is tried. Here the
next address starts after a short delay, or at once when the earlier attempts
have all failed; the first connection to succeed wins and the others are closed.
URLs opened here also start with the address family that last won for the host, so
only a process's first connection to a host waits for a dead family.
"""

from __future__ import annotations

import socket
import threading
from collections.abc import Callable, MutableMapping, Sequence
from functools import cache, partial
from http.client import HTTPConnection, HTTPSConnection
from typing import Any
from urllib.error import HTTPError
from urllib.request import HTTPHandler, HTTPSHandler, OpenerDirector, Request, build_opener

from n_user_agent.core.constant.chrome_user_agent_pool_constant import (
    HAPPY_EYEBALLS_ATTEMPT_DELAY_SECOND_FLOAT,
)

AddressInfo = tuple[Any, ...]


def interleaveAddressFamilyList(
    addressInfoList: Sequence[AddressInfo],
    preferredFamilyInt: int | None = None,
) -> list[AddressInfo]:
    """Alternate address families, starting with the preferred or the resolver's first."""
    if not addressInfoList:
        return []

    familyList = [info[0] for info in addressInfoList]
    firstFamily = preferredFamilyInt if preferredFamilyInt in familyList else familyList[0]
    preferredList = [info for info in addressInfoList if info[0] == firstFamily]
    otherList = [info for info in addressInfoList if info[0] != firstFamily]
    interleavedList: list[AddressInfo] = []
    for indexInt in range(max(len(preferredList), len(otherList))):
        interleavedList.extend(preferredList[indexInt:indexInt + 1])
        interleavedList.extend(otherList[indexInt:indexInt + 1])
    return interleavedList


class _ConnectionRace:
    def __init__(self) -> None:
        self.condition = threading.Condition()
        self.winnerSocket: socket.socket | None = None
        self.errorList: list[OSError] = []
        self.startedCountInt = 0
        self.finishedCountInt = 0
        self.abandonedBool = False

    def start(
        self,
        addressInfo: AddressInfo,
        timeout: object,
        sourceAddress: tuple[str, int] | None,
        socketFactory: Callable[..., socket.socket],
    ) -> None:
        with self.condition:
            self.startedCountInt += 1
        threading.Thread(
            target=self.attempt,
            args=(addressInfo, timeout, sourceAddress, socketFactory),
            name="happy-eyeballs-connect",
            daemon=True,
        ).start()

    def attempt(
        self,
        addressInfo: AddressInfo,
        timeout: object,
        sourceAddress: tuple[str, int] | None,
        socketFactory: Callable[..., socket.socket],
    ) -> None:
        familyInt, typeInt, protocolInt, _, socketAddress = addressInfo
        connectedSocket: socket.socket | None = None
        try:
            connectedSocket = socketFactory(familyInt, typeInt, protocolInt)
            if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                connectedSocket.settimeout(timeout)
            if sourceAddress:
                connectedSocket.bind(sourceAddress)
            connectedSocket.connect(socketAddress)
        except OSError as error:
            if connectedSocket is not None:
                connectedSocket.close()
            with self.condition:
                self.errorList.append(error)
                self.finishedCountInt += 1
                self.condition.notify_all()
            return

        with self.condition:
            self.finishedCountInt += 1
            if self.winnerSocket is None and not self.abandonedBool:
                self.winnerSocket, connectedSocket = connectedSocket, None
            self.condition.notify_all()
        if connectedSocket is not None:
            connectedSocket.close()

    def isSettled(self) -> bool:
        return self.winnerSocket is not None or self.finishedCountInt >= self.startedCountInt

    def waitBeforeNextAttempt(self, delaySecondFloat: float) -> bool:
        """Wait the attempt delay, or less if every started attempt failed. True once one won."""
        with self.condition:
            self.condition.wait_for(self.isSettled, timeout=delaySecondFloat)
            return self.winnerSocket is not None

    def waitForResult(self) -> socket.socket:
        with self.condition:
            self.condition.wait_for(self.isSettled)
            if self.winnerSocket is not None:
                return self.winnerSocket
            raise self.errorList[0]

    def abandon(self) -> None:
        with self.condition:
            self.abandonedBool = True
            winnerSocket, self.winnerSocket = self.winnerSocket, None
        if winnerSocket is not None:
            winnerSocket.close()


def createHappyEyeballsConnection(
    address: tuple[str, int],
    timeout: object = socket._GLOBAL_DEFAULT_TIMEOUT,
    source_address: tuple[str, int] | None = None,
    *,
    attemptDelaySecondFloat: float = HAPPY_EYEBALLS_ATTEMPT_DELAY_SECOND_FLOAT,
    addressInfoResolver: Callable[..., Sequence[AddressInfo]] = socket.getaddrinfo,
    socketFactory: Callable[..., socket.socket] = socket.socket,
    winningFamilyByHostDict: MutableMapping[str, int] | None = None,
) -> socket.socket:
    """Drop-in replacement for ``socket.create_connection`` that races addresses.

    ``timeout`` bounds each connection attempt, as in ``create_connection``, and
    stays set on the returned socket. Raises the first error when all attempts fail.
    With ``winningFamilyByHostDict``, the race starts with the family recorded for
    the host and records the one that wins.
    """
    hostStr, portInt = address
    if winningFamilyByHostDict is None:
        winningFamilyByHostDict = {}
    addressInfoList = interleaveAddressFamilyList(
        addressInfoResolver(hostStr, portInt, 0, socket.SOCK_STREAM),
        winningFamilyByHostDict.get(hostStr),
    )
    if not addressInfoList:
        raise OSError(f"getaddrinfo returned no addresses for {hostStr}")

    race = _ConnectionRace()
    deliveredBool = False
    try:
        for indexInt, addressInfo in enumerate(addressInfoList):
            if indexInt and race.waitBeforeNextAttempt(attemptDelaySecondFloat):
                break
            race.start(addressInfo, timeout, source_address, socketFactory)
        connectedSocket = race.waitForResult()
        winningFamilyByHostDict[hostStr] = connectedSocket.family
        deliveredBool = True
        return connectedSocket
    finally:
        if not deliveredBool:
            race.abandon()


# RFC 8305 section 4: prefer addresses that were used before. Shared by the process.
_winningFamilyByHostDict: dict[str, int] = {}
_createRememberedConnection = partial(
    createHappyEyeballsConnection, winningFamilyByHostDict=_winningFamilyByHostDict
)


class _HappyEyeballsHTTPConnection(HTTPConnection):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._create_connection = _createRememberedConnection


class _HappyEyeballsHTTPSConnection(HTTPSConnection):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._create_connection = _createRememberedConnection


class _HappyEyeballsHTTPHandler(HTTPHandler):
    def http_open(self, req: Request) -> Any:
        return self.do_open(_HappyEyeballsHTTPConnection, req)


class _HappyEyeballsHTTPSHandler(HTTPSHandler):
    def https_open(self, req: Request) -> Any:
        return self.do_open(_HappyEyeballsHTTPSConnection, req, context=self._context)


@cache
def buildHappyEyeballsUrlOpener() -> OpenerDirector:
    """A ``urllib`` opener like ``urlopen``'s default, with racing HTTP(S) connections."""
    return build_opener(_HappyEyeballsHTTPHandler(), _HappyEyeballsHTTPSHandler())


def openHappyEyeballsUrl(requestObject: Request | str, timeout: float) -> Any:
    """``urllib.request.urlopen`` with racing connections; returns the same response object.

    An ``HTTPError`` arrives already closed: no caller reads its body, and left open it
    would hold the connection until it is garbage collected.
    """
    try:
        return buildHappyEyeballsUrlOpener().open(requestObject, timeout=timeout)
    except HTTPError as exc:
        exc.close()
        raise

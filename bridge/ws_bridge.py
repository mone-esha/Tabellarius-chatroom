import asyncio

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from config import (
    DEBUG,
    MAX_LINE_BYTES,
    TCP_HOST,
    TCP_PORT,
    WEB_PORT,
    WS_HOST,
    WS_PORT,
)

ORIGINS= [f"http://127.0.0.1:{WEB_PORT}", f"http://localhost:{WEB_PORT}"]
if DEBUG:
    ORIGINS= ORIGINS+[None]


async def browser_to_server(websocket, writer):
    async for message in websocket:
        if not isinstance(message, str):
            await websocket.close(1003, "Binary frames are not supported")
            return
        writer.write(message.replace("\n", " ").encode("utf-8") + b"\n")
        await writer.drain()


async def server_to_browser(reader, websocket):
    while True:
        line= await reader.readline()
        if not line:
            return
        await websocket.send(line.decode("utf-8", errors="replace").rstrip("\n"))


async def handle_browser(websocket):
    try:
        reader, writer= await asyncio.open_connection(
            TCP_HOST, TCP_PORT, limit=2**20
        )
    except OSError:
        await websocket.close(1011, "Chat server is not running")
        return

    tasks= [
        asyncio.create_task(browser_to_server(websocket, writer)),
        asyncio.create_task(server_to_browser(reader, websocket)),
    ]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            error= task.exception()
            if error and not isinstance(error, (ConnectionClosed, OSError)):
                raise error
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass
        try:
            await websocket.close()
        except (ConnectionClosed, OSError):
            pass


async def main():
    async with serve(
        handle_browser, WS_HOST, WS_PORT, origins=ORIGINS, max_size=MAX_LINE_BYTES
    ):
        print(f"Bridge open on ws://{WS_HOST}:{WS_PORT}")
        await asyncio.get_running_loop().create_future()


if __name__=="__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nBridge closed")
import asyncio

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from config import MAX_LINE_BYTES, TCP_HOST, TCP_PORT, WEB_PORT, WS_HOST, WS_PORT

ORIGINS= [f"http://127.0.0.1:{WEB_PORT}", f"http://localhost:{WEB_PORT}"]


async def browser_to_server(websocket, writer):
    async for message in websocket:
        if isinstance(message, str):
            writer.write(message.replace("\n", " ").encode("utf-8") + b"\n")
            await writer.drain()


async def server_to_browser(reader, websocket):
    while line := await reader.readline():
        await websocket.send(line.decode("utf-8").rstrip("\n"))


async def handle_browser(websocket):
    try:
        reader, writer = await asyncio.open_connection(TCP_HOST, TCP_PORT, limit=2**20)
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
        await websocket.close()


async def main():
    async with serve(handle_browser, WS_HOST, WS_PORT, origins=ORIGINS, max_size=MAX_LINE_BYTES):
        print(f"Bridge open on ws://{WS_HOST}:{WS_PORT}")
        await asyncio.get_running_loop().create_future()  


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nBridge closed")
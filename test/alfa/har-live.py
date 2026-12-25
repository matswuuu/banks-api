"""mitmproxy addon: periodically write the captured flows to a HAR file."""
import asyncio
import json
import logging
import os

OUT = os.environ.get("ALFA_HAR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "session.har"))


def _save_har():
    sh = ctx.master.addons.get("savehar")
    if sh is None or not sh.flows:
        return
    tmp = OUT + ".tmp"
    with open(tmp, "wb") as f:
        f.write(json.dumps(sh.make_har(sh.flows), indent=4).encode())
    os.replace(tmp, OUT)
    logging.info("[har-live] %d flows -> %s", len(sh.flows), OUT)


async def _loop():
    while True:
        await asyncio.sleep(5)
        try:
            _save_har()
        except Exception as e:
            logging.error("[har-live] %s", e)


def load(loader):
    from mitmproxy import ctx as _ctx
    globals()["ctx"] = _ctx
    asyncio.create_task(_loop())


def done():
    _save_har()

import asyncio


def sandbox():
    orders = set()

    async def checkout(request_id, dependency):
        try:
            await asyncio.wait_for(dependency(), timeout=0.08)
        except TimeoutError:
            return 504, len(orders)
        except ConnectionError:
            return 503, len(orders)
        orders.add(request_id)
        return 200, len(orders)

    return checkout

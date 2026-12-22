import asyncio
import os

import httpx

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

BASE = os.getenv("TWIGGY_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


async def main():

    # Create a fresh competition evaluation user.
    async with httpx.AsyncClient(timeout=30, trust_env=False) as http:

        response = await http.post(
            f"{BASE}/api/eval/token",
            json={
                "diet": "veg",
                "allergens": ["peanut"],
                "city": "Bengaluru",
                "budget": 500,
            },
        )

        response.raise_for_status()

        token = response.json()["token"]

    # Connect to the actual MCP endpoint.
    async with httpx.AsyncClient(
        headers={"Authorization": f"Bearer {token}"}, timeout=30, trust_env=False
    ) as http:

        async with streamable_http_client(f"{BASE}/mcp", http_client=http) as (
            read,
            write,
            _,
        ):

            async with ClientSession(read, write) as session:

                # MCP handshake.
                await session.initialize()

                # Discover server tools.
                tools = await session.list_tools()

                print("Discovered:", [tool.name for tool in tools.tools])

                # Execute a real MCP tool call.
                result = await session.call_tool(
                    "search_restaurants",
                    {
                        "max_price": 300,
                        "max_eta": 30,
                        "min_spice": 3,
                        "limit": 3,
                    },
                )

                if result.isError:
                    raise RuntimeError(str(result.content))

                data = result.structuredContent

                print("Matching restaurants:", data["matching_restaurants"])

                for restaurant in data["restaurants"]:

                    dish = restaurant["dishes"][0]

                    print(
                        restaurant["name"],
                        "|",
                        dish["name"],
                        "| INR",
                        dish["price"],
                        "| ETA",
                        dish["eta_minutes"],
                    )

                print("MCP smoke test passed. No order placed.")


if __name__ == "__main__":
    asyncio.run(main())

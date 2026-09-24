from langchain_mcp_adapters.client import MultiServerMCPClient
import os
import dotenv
import asyncio

dotenv.load_dotenv()


async def main():

    client = MultiServerMCPClient({
        "tavily": {
            "transport": "streamable_http",
            "url": f"https://mcp.tavily.com/mcp/?tavilyApiKey={os.getenv('TAVILY_API_KEY')}"
        }
    })

    tools = await client.get_tools()

    for tool in tools:
        print("Available Tool:", tool.name)


if __name__ == "__main__":
    asyncio.run(main())
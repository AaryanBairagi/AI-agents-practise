import asyncio
from langchain_mcp_adapters.client import MultiServerMCPClient

async def main():
    client = MultiServerMCPClient(
    {
        "data_fetcher" : {
            "transport" : "stdio",
            "command" : "python",
            "args" : [r"/Users/aaryanbairagi/Desktop/AI-agent-crash-course/mcp/1_first_basic_mcp-stdio.py"]
        }
    }
    )

    tools = await client.get_tools()
    print("Available Tools : " , tools)

if __name__ == "__main__":
    asyncio.run(main())
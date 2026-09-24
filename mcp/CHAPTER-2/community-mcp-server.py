import os
from langchain_mcp_adapters.client import MultiServerMCPClient
import asyncio

async def main() :
    client = MultiServerMCPClient(
        {
            "data_fetch_mcp_stdio" : {
                "transport" : "stdio",
                "command" : "uvx",
                "args" : ['duckduckgo-mcp-server']
            }
        }
    ) 


    tools = await client.get_tools()

    # for tool in tools:
    #     print("Available tools" , tool.name)

    fetch_tool = tools[0]
    result = await fetch_tool.ainvoke({"query" : "What is the capital of France ?"})
    print(result)
        
if __name__ == "__main__" :
    asyncio.run(main())
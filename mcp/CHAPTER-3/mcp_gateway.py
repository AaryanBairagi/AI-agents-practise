import os
from fastmcp import FastMCP

mcp = FastMCP()

@mcp.tool
async def fetch_data():
    """This tool is used to fetch the data"""
    return {"data" : "Fetched data successfully."}

@mcp.tool
async def process_data():
    """This tool is used to process the data"""
    return {"process_data" : "Processed data successfully"}

mcp.mount(
    FastMCP.as_proxy({
        "mcpServers" : {
            "tavily" : {"transport" : "streamable_http" , "url" : f"https://mcp.tavily.com/mcp/?tavilyApiKey={os.getenv('TAVILY_API_KEY')}"} ,
            "ddg_go" : {"command" : "uvx" , "args" : ["duckduckgo-mcp-server"]}
        }
    })
)


if __name__ == "__main__" :
    mcp.run(transport = "streamable-http" , port = 8050 , host = "0.0.0.0")